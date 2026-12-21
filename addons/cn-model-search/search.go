// SPDX-License-Identifier: MIT

package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"path"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/mudler/LocalAI/pkg/addons/contract"
	"github.com/mudler/LocalAI/pkg/addons/sdk/protocol"
	"github.com/mudler/LocalAI/pkg/httpclient"
)

// Mode selects the upstream model source of this executable.
type Mode string

const (
	ModeHFMirror  Mode = "hf-mirror"
	ModeModelScope Mode = "modelscope"

	toolSearch = "search"

	hfBase   = "https://hf-mirror.com"
	msBase   = "https://www.modelscope.cn"
	userAgent = "LocalAI CN model search (+https://github.com/shijianjs/localai-cn-sources)"

	maxBody      = 4 << 20
	maxQuery     = 200
	maxLimit     = 50
	defaultLimit = 20
	fileCacheTTL = 10 * time.Minute
	maxParallel  = 8
)

var operationShape = regexp.MustCompile(`^[A-Za-z0-9_-]{1,64}$`)

// Row is one result of the model-search slot. The field names are the wire
// names the LocalAI host reads.
type Row struct {
	ID           string   `json:"id"`
	Title        string   `json:"title"`
	URI          string   `json:"uri"`
	URL          string   `json:"url,omitempty"`
	Downloads    int64    `json:"downloads,omitempty"`
	Likes        int64    `json:"likes,omitempty"`
	Tags         []string `json:"tags,omitempty"`
	PipelineTag  string   `json:"pipeline_tag,omitempty"`
	License      string   `json:"license,omitempty"`
	LastModified string   `json:"last_modified,omitempty"`
	Gated        bool     `json:"gated,omitempty"`
}

type args struct {
	Tool     string         `json:"tool"`
	Query    string         `json:"q"`
	Limit    int            `json:"limit"`
	Sort     string         `json:"sort"`
	Format   string         `json:"format"`
	Variants string         `json:"variants"`
	Filters  map[string]any `json:"filters"`
}

type runtime struct {
	mode   Mode
	client *http.Client

	mu    sync.Mutex
	files map[string]cachedFile
	sem   chan struct{}
}

type cachedFile struct {
	uri string
	at  time.Time
}

// New returns the runtime of one of the two add-on executables.
func New(mode Mode) contract.Runtime {
	return &runtime{
		mode:   mode,
		client: httpclient.NewWithTimeout(25*time.Second, httpclient.WithFollowRedirects()),
		files:  map[string]cachedFile{},
		sem:    make(chan struct{}, maxParallel),
	}
}

func (r *runtime) Read(ctx context.Context, env contract.Envelope) (contract.Result, error) {
	var a args
	if json.Unmarshal(env.Request.Arguments, &a) != nil || a.Tool != toolSearch ||
		!operationShape.MatchString(env.Request.OperationID) {
		return contract.Result{}, protocol.ErrBadRequest
	}
	if a.Variants != "" {
		// Both sources publish a single importable .gguf per row; there is no
		// variants page behind them.
		return contract.Result{Payload: protocol.Payload(map[string]any{"variants": []any{}, "error": "this source has no variants"})}, nil
	}
	q := strings.TrimSpace(a.Query)
	if len(q) > maxQuery {
		q = q[:maxQuery]
	}
	limit := a.Limit
	if limit <= 0 {
		limit = defaultLimit
	}
	limit = min(limit, maxLimit)

	rows, err := r.search(ctx, q, limit, a.Sort)
	if err != nil {
		if errors.Is(err, context.Canceled) {
			return contract.Result{}, err
		}
		return answer(nil, err.Error()), nil
	}
	if r.mode == ModeModelScope {
		// ModelScope's search API has no file list, so ask for one per repo.
		rows = r.attachFiles(ctx, rows)
		if len(rows) > limit {
			rows = rows[:limit]
		}
	}
	sortRows(rows, a.Sort)
	return answer(rows, ""), nil
}

func answer(rows []Row, errText string) contract.Result {
	if errText != "" {
		return contract.Result{Payload: protocol.Payload(map[string]any{"results": []Row{}, "error": errText})}
	}
	if rows == nil {
		rows = []Row{}
	}
	return contract.Result{Payload: protocol.Payload(map[string]any{"results": rows})}
}

func (r *runtime) search(ctx context.Context, q string, limit int, sortBy string) ([]Row, error) {
	switch r.mode {
	case ModeHFMirror:
		return r.searchHF(ctx, q, limit, sortBy)
	case ModeModelScope:
		return r.searchMS(ctx, q, limit)
	default:
		return nil, fmt.Errorf("unknown source %q", r.mode)
	}
}

// searchHF mirrors the query of the built-in Hugging Face provider, but sends
// it to hf-mirror.com. LocalAI hardcodes huggingface.co in that provider and
// ignores HF_ENDPOINT, so this add-on is the only way to use the mirror in the
// model-search panel without rebuilding LocalAI.
func (r *runtime) searchHF(ctx context.Context, q string, limit int, sortBy string) ([]Row, error) {
	v := url.Values{}
	if q != "" {
		v.Set("search", q)
	}
	hfSort := map[string]string{
		"downloads": "downloads",
		"likes":     "likes",
		"updated":   "lastModified",
		"trending":  "trendingScore",
		"latest":    "createdAt",
	}
	if s, ok := hfSort[strings.ToLower(sortBy)]; ok {
		v.Set("sort", s)
	} else {
		v.Set("sort", "downloads")
	}
	v.Set("direction", "-1")
	// Ask for more repositories than the host wants: many repositories have no
	// GGUF and are dropped below, so the first page would otherwise be thin.
	v.Set("limit", strconv.Itoa(min(limit*3, maxLimit)))
	for _, f := range []string{"author", "downloads", "likes", "tags", "pipeline_tag", "lastModified", "gated", "siblings"} {
		v.Add("expand[]", f)
	}
	var models []struct {
		ID           string `json:"id"`
		ModelID      string `json:"modelId"`
		Downloads    int64  `json:"downloads"`
		Likes        int64  `json:"likes"`
		Tags         []string `json:"tags"`
		PipelineTag  string `json:"pipeline_tag"`
		LastModified string `json:"lastModified"`
		Private      bool   `json:"private"`
		Gated        any    `json:"gated"`
		Siblings     []struct {
			Rfilename string `json:"rfilename"`
		} `json:"siblings"`
	}
	if err := r.json(ctx, http.MethodGet, hfBase+"/api/models?"+v.Encode(), nil, &models); err != nil {
		return nil, err
	}
	rows := make([]Row, 0, len(models))
	for _, m := range models {
		id := m.ID
		if id == "" {
			id = m.ModelID
		}
		if id == "" || m.Private || !validRepoID(id) {
			continue
		}
		files := make([]string, 0, len(m.Siblings))
		for _, s := range m.Siblings {
			if strings.HasSuffix(strings.ToLower(s.Rfilename), ".gguf") {
				files = append(files, s.Rfilename)
			}
		}
		file := pickGGUF(files, nil)
		if file == "" {
			continue
		}
		rows = append(rows, Row{
			ID:           id,
			Title:        id,
			URI:          hfBase + "/" + id + "/resolve/main/" + file,
			URL:          hfBase + "/" + id,
			Downloads:    m.Downloads,
			Likes:        m.Likes,
			Tags:         capTags(m.Tags),
			PipelineTag:  m.PipelineTag,
			License:      licenseFromTags(m.Tags),
			LastModified: m.LastModified,
			Gated:        isGated(m.Gated),
		})
		if len(rows) >= limit {
			break
		}
	}
	return rows, nil
}

// searchMS uses the ModelScope search API. SortBy is left at Default because
// the API only accepts a fixed set of values; the host sort is applied locally.
func (r *runtime) searchMS(ctx context.Context, q string, limit int) ([]Row, error) {
	body := map[string]any{
		"PageSize":        min(limit*3, maxLimit),
		"PageNumber":      1,
		"SortBy":          "Default",
		"Target":          "",
		"SingleCriterion": []any{},
		"Name":            q,
	}
	var payload struct {
		Code int `json:"Code"`
		Data struct {
			Model struct {
				Models []struct {
					Path           string   `json:"Path"`
					Name           string   `json:"Name"`
					Downloads      int64    `json:"Downloads"`
					Stars          int64    `json:"Stars"`
					Libraries      []string `json:"Libraries"`
					Tasks          []struct {
						DomainName string `json:"DomainName"`
					} `json:"Tasks"`
					ModelType     []string `json:"ModelType"`
					License       string   `json:"License"`
					LastUpdatedTime int64  `json:"LastUpdatedTime"`
					Revision      string   `json:"Revision"`
				} `json:"Models"`
			} `json:"Model"`
		} `json:"Data"`
	}
	if err := r.json(ctx, http.MethodPut, msBase+"/api/v1/dolphin/models", body, &payload); err != nil {
		return nil, err
	}
	if payload.Code != 200 {
		return nil, fmt.Errorf("ModelScope search returned code %d", payload.Code)
	}
	models := payload.Data.Model.Models
	rows := make([]Row, 0, len(models))
	for _, m := range models {
		id := strings.Trim(m.Path, "/") + "/" + m.Name
		if strings.Trim(m.Path, "/") == "" || m.Name == "" || !validRepoID(id) {
			continue
		}
		tags := capTags(m.Libraries)
		for _, t := range m.ModelType {
			tags = appendTag(tags, "modeltype:"+t)
		}
		for _, t := range m.Tasks {
			tags = appendTag(tags, "task:"+t.DomainName)
		}
		modified := ""
		if m.LastUpdatedTime > 0 {
			modified = time.Unix(m.LastUpdatedTime, 0).UTC().Format(time.RFC3339)
		}
		rows = append(rows, Row{
			ID:           id,
			Title:        id,
			URL:          msBase + "/models/" + id,
			Downloads:    m.Downloads,
			Likes:        m.Stars,
			Tags:         tags,
			License:      m.License,
			LastModified: modified,
		})
	}
	return rows, nil
}

// attachFiles turns a repository row into a row that LocalAI can import: a
// direct .gguf URL. Both upstreams reject a bare model page as an import URI,
// and the host's import route only matches a .gguf suffix without a metadata
// call to huggingface.co (which is unreachable in China).
func (r *runtime) attachFiles(ctx context.Context, rows []Row) []Row {
	out := make([]Row, 0, len(rows))
	var mu sync.Mutex
	var wg sync.WaitGroup
	for _, row := range rows {
		wg.Add(1)
		go func(row Row) {
			defer wg.Done()
			select {
			case r.sem <- struct{}{}:
				defer func() { <-r.sem }()
			case <-ctx.Done():
				return
			}
			uri, err := r.ggufURI(ctx, row.ID)
			if err != nil || uri == "" {
				return // a row without an importable file is not useful here
			}
			row.URI = uri
			mu.Lock()
			out = append(out, row)
			mu.Unlock()
		}(row)
	}
	wg.Wait()
	return out
}

func (r *runtime) ggufURI(ctx context.Context, repo string) (string, error) {
	r.mu.Lock()
	cached, ok := r.files[repo]
	r.mu.Unlock()
	if ok && time.Since(cached.at) < fileCacheTTL {
		return cached.uri, nil
	}

	var file string
	var err error
	switch r.mode {
	case ModeHFMirror:
		file, err = r.hfGGUF(ctx, repo)
	case ModeModelScope:
		file, err = r.msGGUF(ctx, repo)
	default:
		err = fmt.Errorf("unknown source %q", r.mode)
	}
	if err != nil || file == "" {
		return "", err
	}
	uri := hfBase + "/" + repo + "/resolve/main/" + file
	if r.mode == ModeModelScope {
		uri = msBase + "/models/" + repo + "/resolve/master/" + file
	}
	r.mu.Lock()
	r.files[repo] = cachedFile{uri: uri, at: time.Now()}
	r.mu.Unlock()
	return uri, nil
}

func (r *runtime) hfGGUF(ctx context.Context, repo string) (string, error) {
	var entries []struct {
		Type string `json:"type"`
		Path string `json:"path"`
		Size int64  `json:"size"`
	}
	u := hfBase + "/api/models/" + repo + "/tree/main?recursive=true"
	if err := r.json(ctx, http.MethodGet, u, nil, &entries); err != nil {
		return "", err
	}
	files := make([]string, 0, len(entries))
	sizes := map[string]int64{}
	for _, e := range entries {
		if e.Type != "file" || !strings.HasSuffix(strings.ToLower(e.Path), ".gguf") {
			continue
		}
		files = append(files, e.Path)
		sizes[e.Path] = e.Size
	}
	return pickGGUF(files, sizes), nil
}

func (r *runtime) msGGUF(ctx context.Context, repo string) (string, error) {
	var payload struct {
		Data struct {
			Files []struct {
				Path string `json:"Path"`
				Type string `json:"Type"`
				Size int64  `json:"Size"`
			} `json:"Files"`
		} `json:"Data"`
	}
	u := msBase + "/api/v1/models/" + repo + "/repo/files?Revision=master&Recursive=true"
	if err := r.json(ctx, http.MethodGet, u, nil, &payload); err != nil {
		return "", err
	}
	files := make([]string, 0, len(payload.Data.Files))
	sizes := map[string]int64{}
	for _, f := range payload.Data.Files {
		if f.Type != "blob" || !strings.HasSuffix(strings.ToLower(f.Path), ".gguf") {
			continue
		}
		files = append(files, f.Path)
		sizes[f.Path] = f.Size
	}
	return pickGGUF(files, sizes), nil
}

// pickGGUF prefers a single-file quantization over a shard, a common mid-size
// quantization over exotic ones, and a first shard over other shards. A lone
// shard still gets offered: it is the only URI the host can import without an
// upstream metadata lookup.
func pickGGUF(files []string, sizes map[string]int64) string {
	if len(files) == 0 {
		return ""
	}
	score := func(f string) int {
		name := strings.ToLower(path.Base(f))
		s := 0
		if !isShard(f) {
			s += 100
		} else if strings.Contains(name, "-00001-of-") {
			s += 50
		}
		switch {
		case strings.Contains(name, "q4_k_m"):
			s += 40
		case strings.Contains(name, "q8_0"):
			s += 35
		case strings.Contains(name, "q5_k_m"):
			s += 30
		case strings.Contains(name, "q6_k"):
			s += 25
		case strings.Contains(name, "q4"):
			s += 20
		case strings.Contains(name, "bf16"), strings.Contains(name, "f16"):
			s += 10
		}
		return s
	}
	sort.Slice(files, func(i, j int) bool {
		if score(files[i]) != score(files[j]) {
			return score(files[i]) > score(files[j])
		}
		if sizes != nil && sizes[files[i]] != sizes[files[j]] {
			return sizes[files[i]] > sizes[files[j]]
		}
		return files[i] < files[j]
	})
	return files[0]
}

func isShard(name string) bool {
	base := strings.ToLower(path.Base(name))
	return strings.Contains(base, "-00001-of-") || strings.Contains(base, "-0001-of-")
}

func sortRows(rows []Row, sortBy string) {
	switch strings.ToLower(sortBy) {
	case "downloads":
		sort.SliceStable(rows, func(i, j int) bool { return rows[i].Downloads > rows[j].Downloads })
	case "likes":
		sort.SliceStable(rows, func(i, j int) bool { return rows[i].Likes > rows[j].Likes })
	case "updated", "latest":
		sort.SliceStable(rows, func(i, j int) bool { return rows[i].LastModified > rows[j].LastModified })
	}
}

func (r *runtime) json(ctx context.Context, method, u string, body any, out any) error {
	var reader io.Reader
	if body != nil {
		raw, err := json.Marshal(body)
		if err != nil {
			return err
		}
		reader = bytes.NewReader(raw)
	}
	req, err := http.NewRequestWithContext(ctx, method, u, reader)
	if err != nil {
		return errors.New("the search address is not valid")
	}
	req.Header.Set("User-Agent", userAgent)
	req.Header.Set("Accept", "application/json")
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := r.client.Do(req)
	if err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		return fmt.Errorf("%s did not answer", r.mode)
	}
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("%s answered status %d", r.mode, resp.StatusCode)
	}
	b, err := io.ReadAll(io.LimitReader(resp.Body, maxBody+1))
	if err != nil {
		return fmt.Errorf("%s answer could not be read", r.mode)
	}
	if len(b) > maxBody {
		return fmt.Errorf("%s answer is larger than %d bytes", r.mode, maxBody)
	}
	if err := json.Unmarshal(b, out); err != nil {
		return fmt.Errorf("could not parse the %s answer: %w", r.mode, err)
	}
	return nil
}

func validRepoID(id string) bool {
	if len(id) == 0 || len(id) > 200 || strings.Contains(id, "..") {
		return false
	}
	parts := strings.Split(id, "/")
	return len(parts) == 2 && parts[0] != "" && parts[1] != "" && !strings.ContainsAny(id, "?# \t\r\n")
}

func capTags(tags []string) []string {
	out := []string{}
	for _, t := range tags {
		out = appendTag(out, t)
	}
	return out
}

func appendTag(tags []string, tag string) []string {
	tag = strings.TrimSpace(strings.ToLower(tag))
	if tag == "" || len(tag) > 64 || len(tags) >= 32 {
		return tags
	}
	for _, t := range tags {
		if t == tag {
			return tags
		}
	}
	return append(tags, tag)
}

func licenseFromTags(tags []string) string {
	for _, t := range tags {
		if l, ok := strings.CutPrefix(strings.ToLower(t), "license:"); ok && l != "" {
			return l
		}
	}
	return ""
}

func isGated(v any) bool {
	switch g := v.(type) {
	case bool:
		return g
	case string:
		return g != "" && g != "false"
	}
	return false
}

var errNoTool = errors.New("this operation is not served by the CN model search add-on")

func (*runtime) Preview(context.Context, contract.Envelope) (contract.Preview, error) {
	return contract.Preview{}, errNoTool
}
func (*runtime) Apply(context.Context, contract.Envelope, contract.Revision) (contract.Receipt, error) {
	return contract.Receipt{}, errNoTool
}
func (*runtime) Receipt(context.Context, string) (contract.Receipt, error) {
	return contract.Receipt{}, errNoTool
}
func (*runtime) OpenOutput(context.Context, contract.Envelope, string) (io.ReadCloser, error) {
	return nil, errNoTool
}
