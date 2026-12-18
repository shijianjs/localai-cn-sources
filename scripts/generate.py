#!/usr/bin/env python3
"""Generate China-friendly LocalAI model/backend/add-on indexes.

The script reads the official LocalAI indexes (see config.yaml), rewrites the
URLs that are hard to reach from mainland China, and writes ready-to-use
indexes plus LocalAI configuration snippets into dist/.

Transformations
---------------
* Model base configs (`url: github:mudler/LocalAI/gallery/...`) are inlined as
  `config_file` / `model.configFile`; the pure `virtual.yaml` stub is dropped.
* Model file URIs on HuggingFace are rewritten to ModelScope when a file with
  the same sha256 exists there, otherwise to hf-mirror (configurable).
* GitHub resource downloads (releases/download, raw.githubusercontent.com) are
  prefixed with the configured GitHub proxy.
* Backend/add-on OCI image references can optionally be rewritten through a
  configurable registry mirror map (empty by default).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import copy
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import yaml

UA = "localai-cn-sources/1.0 (+https://github.com/shijianjs/localai-cn-sources)"
DEFAULT_CONFIG = "config.yaml"


# --------------------------------------------------------------------------
# YAML helpers (YAML 1.2-ish scalar rules, readable block output)
# --------------------------------------------------------------------------

class Yaml12Loader(yaml.SafeLoader):
    """SafeLoader without YAML 1.1 bool/date quirks (on/off/yes/no, dates)."""


Yaml12Loader.yaml_implicit_resolvers = {
    key: [
        (tag, regexp)
        for tag, regexp in resolvers
        if tag not in ("tag:yaml.org,2002:bool", "tag:yaml.org,2002:timestamp")
    ]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
Yaml12Loader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"),
)


class PrettyDumper(yaml.SafeDumper):
    """SafeDumper that writes multiline strings as literal blocks."""


def _str_representer(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


PrettyDumper.add_representer(str, _str_representer)


def loads_yaml(text: str) -> Any:
    return yaml.load(text, Loader=Yaml12Loader)


def load_yaml_file(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return loads_yaml(fh.read())


def dump_yaml(data: Any, header: str | None = None) -> str:
    body = yaml.dump(
        data,
        Dumper=PrettyDumper,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
        width=10000,
        indent=2,
    )
    if header:
        return header.rstrip("\n") + "\n" + body
    return body


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

DEFAULT_CONFIG_DATA: dict[str, Any] = {
    "upstream": {
        "models_gallery": "https://index.localai.io/models",
        "backends_gallery": "https://index.localai.io/backends",
        "models_library": "https://raw.githubusercontent.com/mudler/LocalAI/master/gallery/models/index.yaml",
        "backends_library": "https://raw.githubusercontent.com/mudler/LocalAI/master/gallery/backends/index.yaml",
        "addons_index": "https://github.com/mudler/LocalAI/releases/download/v5.2.0/addons-index.yaml",
        # Claude Code plugin format marketplace (skills/commands for agents).
        "plugin_marketplace": "https://raw.githubusercontent.com/mudler/LocalAI/v5.2.0/plugins/.claude-plugin/marketplace.json",
        "localai_version": "v5.2.0",
    },
    "github": {
        "proxies": ["https://fastgit.cc/", "https://gh-proxy.com/"],
        "proxy_nodes_urls": ["https://hubp.tbedu.top/nodes.json"],
    },
    "hf": {"mirror": "https://hf-mirror.com"},
    "modelscope": {
        "enabled": True,
        "base_url": "https://modelscope.cn",
        "search_fallback": True,
        "max_search_candidates": 6,
        "workers": 6,
        "recheck_after_days": 30,
    },
    "models": {"inline_configs": True},
    "oci": {
        "registry_mirrors": {
            "quay.io": "quay.m.daocloud.io",
            "docker.io": "docker.m.daocloud.io",
        },
        "allowlist_url": "https://raw.githubusercontent.com/DaoCloud/public-image-mirror/main/allows.txt",
    },
    "publish": {"repo": "shijianjs/localai-cn-sources", "branch": "main"},
    "cache": {
        "dir": "cache",
        "modelscope_matches": "cache/modelscope-matches.json",
        "modelscope_repos": "cache/modelscope-repos.json",
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return copy.deepcopy(DEFAULT_CONFIG_DATA)
    data = load_yaml_file(path) or {}
    return deep_merge(DEFAULT_CONFIG_DATA, data)


def normalize_proxy(proxy: str) -> str:
    proxy = (proxy or "").strip()
    if not proxy:
        return ""
    if not proxy.endswith("/"):
        proxy += "/"
    return proxy


def get_proxies(cfg: dict[str, Any]) -> list[str]:
    proxies = [normalize_proxy(p) for p in cfg["github"].get("proxies") or []]
    return [p for p in proxies if p]


# --------------------------------------------------------------------------
# HTTP helpers
# --------------------------------------------------------------------------

class FetchError(RuntimeError):
    pass


def http_fetch(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
    retries: int = 2,
) -> bytes:
    req_headers = {"User-Agent": UA}
    if headers:
        req_headers.update(headers)
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code in (400, 401, 403, 404):
                raise FetchError(f"HTTP {exc.code} for {url}") from exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
        except Exception as exc:  # URLError, timeout, connection reset, ...
            last_err = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise FetchError(f"{last_err} ({url})")


def raw_github_to_jsdelivr(url: str) -> str | None:
    m = re.match(
        r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)$", url
    )
    if not m:
        return None
    owner, repo, branch, path = m.groups()
    return f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{branch}/{path}"


def upstream_candidates(url: str, proxies: list[str]) -> list[str]:
    """Candidate download URLs for an upstream file, best first."""
    if url.startswith("https://raw.githubusercontent.com/"):
        # Proxies first: jsDelivr's branch cache can lag behind the commit we
        # just pushed (e.g. an allowlist merge), while the proxies read the
        # current file. jsDelivr stays as a fallback.
        out = [f"{p}{url}" for p in proxies]
        jsd = raw_github_to_jsdelivr(url)
        if jsd:
            out.append(jsd)
        out.append(url)
        return out
    if url.startswith("https://github.com/"):
        out = [f"{p}{url}" for p in proxies]
        out.append(url)
        return out
    return [url]


def fetch_upstream(url: str, proxies: list[str], *, timeout: float = 45.0) -> tuple[bytes, str]:
    errors: list[str] = []
    for candidate in upstream_candidates(url, proxies):
        try:
            return http_fetch(candidate, timeout=timeout, retries=1), candidate
        except Exception as exc:  # try the next source
            errors.append(f"{candidate}: {exc}")
    raise FetchError("all sources failed:\n  " + "\n  ".join(errors))


# --------------------------------------------------------------------------
# URL parsing / rewriting
# --------------------------------------------------------------------------

HF_HTTPS_RE = re.compile(
    r"^https://huggingface\.co/([^/]+)/([^/]+)/resolve/([^/]+)/(.+)$"
)


def parse_hf_file_uri(uri: str) -> tuple[str, str, str, str] | None:
    """Return (owner, repo, path, revision) for a HuggingFace file URI."""
    m = HF_HTTPS_RE.match(uri)
    if m:
        return m.group(1), m.group(2), m.group(4), m.group(3)
    if uri.startswith("huggingface://") or uri.startswith("hf://"):
        rest = uri.split("://", 1)[1]
        parts = rest.split("/", 2)
        if len(parts) < 3 or not parts[2]:
            return None
        owner, repo, path = parts
        rev = "main"
        if "@" in path:
            candidate_path, candidate_rev = path.rsplit("@", 1)
            if candidate_path and candidate_rev:
                path, rev = candidate_path, candidate_rev
        return owner, repo, path, rev
    return None


def quote_path(path: str) -> str:
    return urllib.parse.quote(path, safe="/-._~")


def modelscope_file_url(base_url: str, owner: str, repo: str, revision: str, path: str) -> str:
    base = base_url.rstrip("/")
    return (
        f"{base}/models/{urllib.parse.quote(owner, safe='')}/"
        f"{urllib.parse.quote(repo, safe='')}/resolve/"
        f"{urllib.parse.quote(revision, safe='')}/{quote_path(path)}"
    )


def hf_mirror_url(mirror: str, owner: str, repo: str, revision: str, path: str) -> str:
    base = mirror.rstrip("/")
    return (
        f"{base}/{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(repo, safe='')}"
        f"/resolve/{urllib.parse.quote(revision, safe='')}/{quote_path(path)}"
    )


def is_github_resource_url(uri: str) -> bool:
    return uri.startswith("https://github.com/") or uri.startswith(
        "https://raw.githubusercontent.com/"
    ) or uri.startswith("https://objects.githubusercontent.com/")


def proxy_url(proxies: list[str], url: str) -> str:
    if not proxies:
        return url
    return f"{proxies[0]}{url}"


def parse_github_uri(uri: str) -> str | None:
    """github:org/repo/path@branch -> raw.githubusercontent.com URL."""
    if uri.startswith("github://"):
        rest = uri[len("github://"):]
    elif uri.startswith("github:"):
        rest = uri[len("github:"):]
    else:
        return None
    branch = "main"
    if "@" in rest:
        rest, branch = rest.rsplit("@", 1)
    parts = rest.split("/", 2)
    if len(parts) < 3:
        return None
    org, project, path = parts
    return f"https://raw.githubusercontent.com/{org}/{project}/{branch}/{path}"


IMAGE_HOST_RE = re.compile(r"^[^/]*[.:]")


def split_image_ref(ref: str) -> tuple[str, str]:
    """Split an image reference into (registry_host, remainder)."""
    first, sep, rest = ref.partition("/")
    if sep and (IMAGE_HOST_RE.match(first) or first == "localhost"):
        return first, rest
    return "docker.io", ref


def image_repo_for_allowlist(ref: str) -> str:
    """Normalize an image ref to host/repo (no tag, no digest) for allowlists."""
    bare = ref.split("://", 1)[1] if "://" in ref else ref
    if "@" in bare:
        bare = bare.split("@", 1)[0]
    host, rest = split_image_ref(bare)
    last_slash = rest.rfind("/")
    tail = rest[last_slash + 1:]
    if ":" in tail:
        rest = rest[: last_slash + 1] + tail.split(":", 1)[0]
    return f"{host}/{rest}"


class Allowlist:
    """DaoCloud-style allowlist: exact entries, `*` (one segment), `**` (any)."""

    def __init__(self, entries: list[str]):
        self.exact: set[str] = set()
        self.patterns: list[re.Pattern[str]] = []
        for raw in entries:
            entry = raw.strip()
            if not entry or entry.startswith("#"):
                continue
            if "*" not in entry:
                self.exact.add(entry)
                continue
            parts: list[str] = []
            i = 0
            while i < len(entry):
                if entry.startswith("**", i):
                    parts.append(".*")
                    i += 2
                elif entry[i] == "*":
                    parts.append("[^/]*")
                    i += 1
                else:
                    parts.append(re.escape(entry[i]))
                    i += 1
            self.patterns.append(re.compile("^" + "".join(parts) + "$"))

    @property
    def size(self) -> int:
        return len(self.exact) + len(self.patterns)

    def allows(self, repo: str) -> bool:
        if repo in self.exact:
            return True
        return any(pattern.match(repo) for pattern in self.patterns)


def load_oci_allowlist(url: str, proxies: list[str], log: Any) -> Allowlist | None:
    """Load a mirror allowlist; on failure return an empty allowlist (no rewrites)."""
    if not url:
        return None
    try:
        data, source = fetch_upstream(url, proxies, timeout=30)
        lines = data.decode("utf-8", errors="replace").splitlines()
        allowlist = Allowlist(lines)
        log(f"OCI mirror allowlist: {allowlist.size} pattern(s) via {source}")
        return allowlist
    except Exception as exc:
        log(f"  warn: could not fetch OCI mirror allowlist ({url}): {exc}; OCI refs stay unchanged")
        return Allowlist([])


def rewrite_image_ref(
    ref: str,
    registry_mirrors: dict[str, str],
    allowlist: Allowlist | None = None,
) -> tuple[str, bool]:
    if not registry_mirrors or not ref:
        return ref, False
    scheme = ""
    bare = ref
    if "://" in ref:
        scheme, bare = ref.split("://", 1)
        scheme += "://"
    host, rest = split_image_ref(bare)
    replacement = registry_mirrors.get(host)
    if not replacement:
        return ref, False
    replacement = replacement.rstrip("/")
    if host == "docker.io" and "/" not in bare:
        return ref, False
    if allowlist is not None and not allowlist.allows(image_repo_for_allowlist(ref)):
        return ref, False
    # LocalAI's downloader recognizes only a hardcoded set of bare registry
    # hosts (quay.io, ghcr.io, docker.io). A bare DaoCloud host would be sent
    # to http.Get and fail with `unsupported protocol scheme ""`. Emit the
    # explicit oci:// marker whenever we rewrite a scheme-less reference.
    # LocalAI strips oci:// before handing the ref to the registry client, and
    # add-ons/library backends already use this scheme.
    if not scheme:
        scheme = "oci://"
    return f"{scheme}{replacement}/{rest}", True


# --------------------------------------------------------------------------
# Model base config inlining
# --------------------------------------------------------------------------

STUB_KEYS = {"name", "description", "license"}
CONFIG_KEYS = {"name", "description", "license", "config_file"}


def classify_model_config(outer: Any) -> dict[str, Any] | None:
    """Turn a fetched model config YAML into an inline plan.

    Returns {"kind": "stub"} or {"kind": "config", "config": {...}}, or None
    when the file has a shape we do not want to inline.
    """
    if not isinstance(outer, dict):
        return None
    keys = set(outer.keys())
    if keys <= STUB_KEYS:
        return {"kind": "stub"}
    if keys <= CONFIG_KEYS and isinstance(outer.get("config_file"), str):
        try:
            inner = loads_yaml(outer["config_file"])
        except Exception:
            return None
        if isinstance(inner, dict):
            return {"kind": "config", "config": inner}
        return None
    return None


def build_config_lookup(
    urls: set[str],
    proxies: list[str],
    inline: bool,
    log: Any,
) -> dict[str, dict[str, Any]]:
    """Fetch and classify every github: base-config URL used by model entries."""
    lookup: dict[str, dict[str, Any]] = {}
    github_urls = sorted(u for u in urls if parse_github_uri(u))
    for url in sorted(u for u in urls if not parse_github_uri(u)):
        lookup[url] = {"kind": "other", "url": url}

    if not inline:
        for url in github_urls:
            raw = parse_github_uri(url)
            lookup[url] = {"kind": "proxy", "url": proxy_url(proxies, raw), "raw": raw}
        return lookup

    def handle(url: str) -> tuple[str, dict[str, Any]]:
        raw = parse_github_uri(url)
        assert raw is not None
        try:
            data, source = fetch_upstream(raw, proxies, timeout=45)
            outer = loads_yaml(data.decode("utf-8"))
            plan = classify_model_config(outer)
            if plan is not None:
                plan["raw"] = raw
                plan["source"] = source
                return url, plan
            return url, {
                "kind": "proxy",
                "url": proxy_url(proxies, raw),
                "raw": raw,
                "reason": "unrecognized config shape",
            }
        except Exception as exc:
            log(f"  warn: could not inline {url}: {exc}")
            return url, {
                "kind": "proxy",
                "url": proxy_url(proxies, raw),
                "raw": raw,
                "reason": str(exc),
            }

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for url, plan in pool.map(handle, github_urls):
            lookup[url] = plan
    return lookup


# --------------------------------------------------------------------------
# ModelScope resolver
# --------------------------------------------------------------------------

class ModelScopeResolver:
    def __init__(
        self,
        cfg: dict[str, Any],
        matches_path: Path,
        repos_path: Path,
        *,
        refresh: bool = False,
        log: Any = print,
    ) -> None:
        ms_cfg = cfg["modelscope"]
        self.enabled = bool(ms_cfg.get("enabled", True))
        self.base_url = str(ms_cfg.get("base_url", "https://modelscope.cn")).rstrip("/")
        self.search_fallback = bool(ms_cfg.get("search_fallback", True))
        self.max_search_candidates = int(ms_cfg.get("max_search_candidates", 6))
        self.workers = int(ms_cfg.get("workers", 6))
        self.recheck_after_days = int(ms_cfg.get("recheck_after_days", 30))
        self.refresh = refresh
        self.log = log
        self.matches_path = matches_path
        self.repos_path = repos_path
        self.matches = self._load_json(matches_path) or {"version": 1, "hfRepos": {}}
        self.matches.setdefault("version", 1)
        self.matches.setdefault("hfRepos", {})
        self.repos_cache = self._load_json(repos_path) or {}
        self._repos_dirty = False
        self._files_mem: dict[str, dict[str, list[Any]] | None] = {}
        self._search_mem: dict[str, list[str]] = {}
        self.request_count = 0
        self.errors: list[str] = []

    @staticmethod
    def _load_json(path: Path) -> Any:
        if not path.exists():
            return None
        try:
            with path.open("r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return None

    @staticmethod
    def _write_json(path: Path, data: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)

    def _request_json(self, url: str, *, method: str = "GET", body: Any = None) -> Any:
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        self.request_count += 1
        raw = http_fetch(url, method=method, data=data, headers=headers, timeout=25, retries=3)
        return json.loads(raw.decode("utf-8"))

    def get_repo_files(self, owner: str, repo: str) -> dict[str, list[Any]] | None:
        key = f"{owner}/{repo}"
        if key in self._files_mem:
            return self._files_mem[key]
        cached = self.repos_cache.get(key)
        if cached is not None:
            files = cached.get("files") if not cached.get("missing") else None
            self._files_mem[key] = files
            return files

        files: dict[str, list[Any]] | None = None
        for revision in ("master", "main"):
            url = (
                f"{self.base_url}/api/v1/models/{urllib.parse.quote(owner, safe='')}/"
                f"{urllib.parse.quote(repo, safe='')}/repo/files"
                f"?Revision={revision}&Recursive=true"
            )
            try:
                payload = self._request_json(url)
            except FetchError as exc:
                if "HTTP 404" in str(exc):
                    continue
                raise
            if not isinstance(payload, dict) or payload.get("Code") != 200:
                continue
            data = payload.get("Data") or {}
            raw_files = data.get("Files") or []
            files = {}
            for item in raw_files:
                if not isinstance(item, dict):
                    continue
                path = item.get("Path")
                sha = item.get("Sha256")
                if not path or not sha or item.get("Type") == "tree":
                    continue
                files[path] = [
                    str(sha).lower(),
                    item.get("Revision") or revision,
                    item.get("Size"),
                ]
            break

        self.repos_cache[key] = (
            {"missing": True} if files is None else {"files": files}
        )
        self._repos_dirty = True
        self._files_mem[key] = files
        return files

    def search_repos(self, name: str) -> list[str]:
        if name in self._search_mem:
            return self._search_mem[name]
        if not self.search_fallback or not name:
            self._search_mem[name] = []
            return []
        body = {
            "PageSize": max(20, self.max_search_candidates * 3),
            "PageNumber": 1,
            "SortBy": "Default",
            "Target": "",
            "SingleCriterion": [],
            "Name": name,
        }
        url = f"{self.base_url}/api/v1/dolphin/models"
        try:
            payload = self._request_json(url, method="PUT", body=body)
        except Exception as exc:
            self.errors.append(f"search {name}: {exc}")
            self._search_mem[name] = []
            return []
        models = (
            ((payload or {}).get("Data") or {}).get("Model") or {}
        ).get("Models") or []
        out: list[str] = []
        want = name.lower()
        for item in models:
            if not isinstance(item, dict):
                continue
            item_name = str(item.get("Name") or "")
            namespace = str(item.get("Path") or "")
            if namespace and item_name.lower() == want:
                candidate = f"{namespace}/{item_name}"
                if candidate not in out:
                    out.append(candidate)
            if len(out) >= self.max_search_candidates:
                break
        self._search_mem[name] = out
        return out

    def _match_in_files(
        self,
        candidate: str,
        files: dict[str, list[Any]],
        keys: list[tuple[str, str]],
        found: dict[tuple[str, str], str],
    ) -> None:
        ms_owner, ms_repo = candidate.split("/", 1)
        by_sha: dict[str, str] | None = None
        for path, sha in keys:
            if (path, sha) in found or not sha:
                continue
            entry = files.get(path)
            ms_path = None
            ms_rev = None
            if entry and entry[0] == sha:
                ms_path, ms_rev = path, entry[1]
            else:
                if by_sha is None:
                    by_sha = {}
                    for fpath in sorted(files):
                        by_sha.setdefault(files[fpath][0], fpath)
                alt = by_sha.get(sha)
                if alt is not None:
                    ms_path, ms_rev = alt, files[alt][1]
            if ms_path is not None and ms_rev:
                found[(path, sha)] = modelscope_file_url(
                    self.base_url, ms_owner, ms_repo, str(ms_rev), ms_path
                )

    def _resolve_repo(
        self,
        hf_key: str,
        keys: list[tuple[str, str]],
        cached_repo: dict[str, Any],
    ) -> tuple[str, list[str], dict[str, Any]]:
        hf_owner, hf_repo = hf_key.split("/", 1)
        found: dict[tuple[str, str], str] = {}
        candidates: list[str] = list(cached_repo.get("candidates") or [])

        def try_candidate(candidate: str) -> None:
            files = self.get_repo_files(*candidate.split("/", 1))
            if files is not None:
                self._match_in_files(candidate, files, keys, found)

        if candidates:
            for candidate in candidates:
                try_candidate(candidate)
                if len(found) == len(keys):
                    break
        else:
            same_id = f"{hf_owner}/{hf_repo}"
            files = self.get_repo_files(hf_owner, hf_repo)
            if files is not None:
                candidates.append(same_id)
                self._match_in_files(same_id, files, keys, found)
            if len(found) < len(keys) and self.search_fallback:
                for candidate in self.search_repos(hf_repo):
                    if candidate in candidates:
                        continue
                    candidates.append(candidate)
                    try_candidate(candidate)
                    if len(found) == len(keys):
                        break

        checked: dict[str, str | None] = {}
        for path, sha in keys:
            checked[f"{path}|{sha}"] = found.get((path, sha))
        return hf_key, candidates, checked

    def resolve(self, needed: dict[str, set[tuple[str, str]]]) -> dict[tuple[str, str, str, str], str]:
        """Resolve (owner, repo, path, sha) keys to ModelScope URLs.

        Returns only successful matches; missing keys fall back to hf-mirror.
        """
        if not self.enabled:
            return {}
        today = dt.date.today()
        pending: dict[str, list[tuple[str, str]]] = {}
        hf_repos = self.matches["hfRepos"]

        for hf_key, keys in needed.items():
            cached = hf_repos.get(hf_key) or {}
            checked = cached.get("checked") or {}
            checked_at = cached.get("checkedAt")
            stale = False
            if self.recheck_after_days > 0 and checked_at:
                try:
                    age = (today - dt.date.fromisoformat(checked_at)).days
                    stale = age >= self.recheck_after_days
                except ValueError:
                    stale = False
            todo = []
            for path, sha in keys:
                cache_key = f"{path}|{sha}"
                if self.refresh or cache_key not in checked:
                    todo.append((path, sha))
                elif checked.get(cache_key) is None and stale:
                    todo.append((path, sha))
            if todo:
                pending[hf_key] = sorted(todo)

        results: dict[tuple[str, str, str, str], str] = {}
        if pending:
            self.log(f"ModelScope: checking {len(pending)} HuggingFace repos "
                     f"({sum(len(v) for v in pending.values())} files)")
            done = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=self.workers) as pool:
                futures = {
                    pool.submit(
                        self._resolve_repo,
                        hf_key,
                        keys,
                        hf_repos.get(hf_key) or {},
                    ): hf_key
                    for hf_key, keys in pending.items()
                }
                for future in concurrent.futures.as_completed(futures):
                    hf_key = futures[future]
                    done += 1
                    try:
                        key, candidates, checked_updates = future.result()
                    except Exception as exc:
                        self.errors.append(f"{hf_key}: {exc}")
                        self.log(f"  warn: ModelScope lookup failed for {hf_key}: {exc}")
                        continue
                    repo_entry = hf_repos.setdefault(key, {})
                    repo_entry["candidates"] = candidates
                    checked = repo_entry.setdefault("checked", {})
                    checked.update(checked_updates)
                    repo_entry["checkedAt"] = today.isoformat()
                    if done % 50 == 0 or done == len(pending):
                        self.log(f"  ModelScope progress: {done}/{len(pending)}")

        # Collect results for every requested key from the cache.
        for hf_key, keys in needed.items():
            owner, repo = hf_key.split("/", 1)
            checked = (hf_repos.get(hf_key) or {}).get("checked") or {}
            for path, sha in keys:
                url = checked.get(f"{path}|{sha}")
                if url:
                    results[(owner, repo, path, sha)] = url
        return results

    def save(self) -> None:
        self.matches["updatedAt"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self._write_json(self.matches_path, self.matches)
        if self._repos_dirty:
            self._write_json(self.repos_path, self.repos_cache)
            self._repos_dirty = False


# --------------------------------------------------------------------------
# Index transforms
# --------------------------------------------------------------------------

def collect_model_config_urls(entries: list[dict[str, Any]], library: bool) -> set[str]:
    urls: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        body = entry.get("model") if library else entry
        if not isinstance(body, dict):
            continue
        url = body.get("url")
        if isinstance(url, str) and url:
            urls.add(url)
    return urls


def transform_model_entry(
    entry: dict[str, Any],
    *,
    library: bool,
    config_lookup: dict[str, dict[str, Any]],
    modelscope_lookup: dict[tuple[str, str, str, str], str],
    proxies: list[str],
    hf_mirror: str,
    inline_configs: bool,
    stats: dict[str, int],
) -> None:
    body = entry.get("model") if library else entry
    if not isinstance(body, dict):
        return

    # Base config URL -> inline config_file / configFile
    url = body.get("url")
    if isinstance(url, str) and url:
        plan = config_lookup.get(url) or {}
        kind = plan.get("kind")
        if kind == "stub":
            del body["url"]
            stats["config_stub_dropped"] += 1
        elif kind == "config":
            if library:
                body["configFile"] = copy.deepcopy(plan["config"])
            else:
                body["config_file"] = copy.deepcopy(plan["config"])
            del body["url"]
            stats["config_inlined"] += 1
        elif kind in ("proxy", "other"):
            if kind == "proxy":
                body["url"] = plan["url"]
                stats["config_proxied"] += 1
        else:
            raw = parse_github_uri(url)
            if raw:
                body["url"] = proxy_url(proxies, raw)
                stats["config_proxied"] += 1

    files = body.get("files")
    if isinstance(files, list):
        for file_entry in files:
            if not isinstance(file_entry, dict):
                continue
            uri = file_entry.get("uri")
            if not isinstance(uri, str) or not uri:
                continue
            sha = str(file_entry.get("sha256") or "").lower()
            new_uri = transform_file_uri(
                uri,
                sha,
                modelscope_lookup=modelscope_lookup,
                proxies=proxies,
                hf_mirror=hf_mirror,
                stats=stats,
            )
            if new_uri != uri:
                file_entry["uri"] = new_uri


def transform_file_uri(
    uri: str,
    sha: str,
    *,
    modelscope_lookup: dict[tuple[str, str, str, str], str],
    proxies: list[str],
    hf_mirror: str,
    stats: dict[str, int],
) -> str:
    parsed = parse_hf_file_uri(uri)
    if parsed is not None:
        owner, repo, path, rev = parsed
        if sha:
            ms_url = modelscope_lookup.get((owner, repo, path, sha))
            if ms_url:
                stats["files_modelscope"] += 1
                return ms_url
        stats["files_hf_mirror"] += 1
        return hf_mirror_url(hf_mirror, owner, repo, rev, path)
    if uri.startswith("https://huggingface.co/"):
        stats["files_hf_mirror"] += 1
        return hf_mirror.rstrip("/") + "/" + uri[len("https://huggingface.co/"):]
    if is_github_resource_url(uri):
        if proxies and not uri.startswith(tuple(proxies)):
            stats["files_github_proxied"] += 1
            return proxy_url(proxies, uri)
    return uri


def transform_models_index(
    entries: list[dict[str, Any]],
    *,
    library: bool,
    config_lookup: dict[str, dict[str, Any]],
    modelscope_lookup: dict[tuple[str, str, str, str], str],
    proxies: list[str],
    hf_mirror: str,
    inline_configs: bool,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    stats = {
        "entries": 0,
        "files": 0,
        "config_inlined": 0,
        "config_stub_dropped": 0,
        "config_proxied": 0,
        "files_modelscope": 0,
        "files_hf_mirror": 0,
        "files_github_proxied": 0,
    }
    out = copy.deepcopy(entries)
    for entry in out:
        if not isinstance(entry, dict):
            continue
        if library and entry.get("kind") != "model":
            continue
        stats["entries"] += 1
        body = entry.get("model") if library else entry
        if isinstance(body, dict) and isinstance(body.get("files"), list):
            stats["files"] += len(body["files"])
        transform_model_entry(
            entry,
            library=library,
            config_lookup=config_lookup,
            modelscope_lookup=modelscope_lookup,
            proxies=proxies,
            hf_mirror=hf_mirror,
            inline_configs=inline_configs,
            stats=stats,
        )
    return out, stats


def _rewrite_oci_ref(
    ref: str,
    registry_mirrors: dict[str, str],
    allowlist: Allowlist | None,
    stats: dict[str, int],
) -> str:
    new, changed = rewrite_image_ref(ref, registry_mirrors, allowlist)
    if changed:
        stats["oci_rewritten"] += 1
        return new
    if allowlist is not None and registry_mirrors:
        bare = ref.split("://", 1)[1] if "://" in ref else ref
        host, _rest = split_image_ref(bare)
        if host in registry_mirrors:
            stats["oci_not_allowlisted"] += 1
    return ref


def transform_backend_index(
    entries: list[dict[str, Any]],
    *,
    library: bool,
    registry_mirrors: dict[str, str],
    allowlist: Allowlist | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    stats = {"entries": 0, "oci_rewritten": 0, "oci_not_allowlisted": 0}
    out = copy.deepcopy(entries)
    for entry in out:
        if not isinstance(entry, dict):
            continue
        if library and entry.get("kind") != "backend":
            continue
        stats["entries"] += 1
        if library:
            artifact = entry.get("artifact")
            if isinstance(artifact, str) and artifact:
                entry["artifact"] = _rewrite_oci_ref(artifact, registry_mirrors, allowlist, stats)
            mirrors = entry.get("mirrors")
            if isinstance(mirrors, list):
                entry["mirrors"] = [
                    _rewrite_oci_ref(mirror, registry_mirrors, allowlist, stats)
                    if isinstance(mirror, str) and mirror
                    else mirror
                    for mirror in mirrors
                ]
        else:
            uri = entry.get("uri")
            if isinstance(uri, str) and uri:
                entry["uri"] = _rewrite_oci_ref(uri, registry_mirrors, allowlist, stats)
            mirrors = entry.get("mirrors")
            if isinstance(mirrors, list):
                entry["mirrors"] = [
                    _rewrite_oci_ref(mirror, registry_mirrors, allowlist, stats)
                    if isinstance(mirror, str) and mirror
                    else mirror
                    for mirror in mirrors
                ]
    return out, stats


def transform_addons_index(
    entries: list[dict[str, Any]],
    *,
    registry_mirrors: dict[str, str],
    allowlist: Allowlist | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    stats = {"entries": 0, "oci_rewritten": 0, "oci_not_allowlisted": 0}
    out = copy.deepcopy(entries)
    for entry in out:
        if not isinstance(entry, dict):
            continue
        stats["entries"] += 1
        artifact = entry.get("artifact")
        if isinstance(artifact, str) and artifact:
            entry["artifact"] = _rewrite_oci_ref(artifact, registry_mirrors, allowlist, stats)
    return out, stats


def transform_plugin_marketplace(
    data: dict[str, Any],
    *,
    proxies: list[str],
) -> tuple[dict[str, Any], dict[str, int]]:
    """Prefix plugin source git URLs with the configured GitHub proxy.

    LocalAI installs a plugin with a pinned, partial git clone of source.url.
    The configured proxies (fastgit.cc / gh-proxy.com) serve git smart HTTP, so
    https://github.com/<owner>/<repo>.git becomes
    https://<proxy>https://github.com/<owner>/<repo>.git.
    """
    stats = {"entries": 0, "sources_proxied": 0}
    out = copy.deepcopy(data)
    plugins = out.get("plugins")
    if not isinstance(plugins, list):
        return out, stats
    stats["entries"] = len(plugins)
    for plugin in plugins:
        if not isinstance(plugin, dict):
            continue
        source = plugin.get("source")
        if not isinstance(source, dict):
            continue
        url = source.get("url")
        if isinstance(url, str) and (
            url.startswith("https://github.com/")
            or url.startswith("https://raw.githubusercontent.com/")
        ):
            new = proxy_url(proxies, url)
            if new != url:
                source["url"] = new
                stats["sources_proxied"] += 1
    return out, stats


def collect_hf_needs(entries: list[dict[str, Any]], library: bool) -> dict[str, set[tuple[str, str]]]:
    needed: dict[str, set[tuple[str, str]]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if library and entry.get("kind") != "model":
            continue
        body = entry.get("model") if library else entry
        if not isinstance(body, dict):
            continue
        for file_entry in body.get("files") or []:
            if not isinstance(file_entry, dict):
                continue
            uri = file_entry.get("uri")
            sha = str(file_entry.get("sha256") or "").lower()
            if not isinstance(uri, str) or not sha:
                continue
            parsed = parse_hf_file_uri(uri)
            if parsed is None:
                continue
            owner, repo, path, _rev = parsed
            needed.setdefault(f"{owner}/{repo}", set()).add((path, sha))
    return needed


# --------------------------------------------------------------------------
# Publish metadata
# --------------------------------------------------------------------------

def published_locations(cfg: dict[str, Any]) -> dict[str, Any]:
    repo = cfg["publish"]["repo"]
    branch = cfg["publish"]["branch"]
    proxies = get_proxies(cfg)

    def make(rel_path: str) -> dict[str, Any]:
        raw = f"https://raw.githubusercontent.com/{repo}/{branch}/{rel_path}"
        jsd = f"https://cdn.jsdelivr.net/gh/{repo}@{branch}/{rel_path}"
        urls = [f"{p}{raw}" for p in proxies] + [jsd, raw]
        # Deduplicate while preserving order.
        seen: list[str] = []
        for u in urls:
            if u not in seen:
                seen.append(u)
        return {"url": seen[0], "mirrors": seen[1:], "raw": raw}

    return {
        "models": make("dist/gallery/models/index.yaml"),
        "modelsLibrary": make("dist/library/models/index.yaml"),
        "backends": make("dist/gallery/backends/index.yaml"),
        "backendsLibrary": make("dist/library/backends/index.yaml"),
        "addons": make("dist/addons/index.yaml"),
        "plugins": make("dist/plugins/marketplace.json"),
    }


def write_outputs(
    cfg: dict[str, Any],
    outputs: dict[str, Any],
    stats: dict[str, Any],
    generated_at: str,
    plugin_marketplace: dict[str, Any] | None = None,
) -> None:
    dist = Path("dist")
    (dist / "gallery" / "models").mkdir(parents=True, exist_ok=True)
    (dist / "gallery" / "backends").mkdir(parents=True, exist_ok=True)
    (dist / "library" / "models").mkdir(parents=True, exist_ok=True)
    (dist / "library" / "backends").mkdir(parents=True, exist_ok=True)
    (dist / "addons").mkdir(parents=True, exist_ok=True)
    (dist / "plugins").mkdir(parents=True, exist_ok=True)

    repo = cfg["publish"]["repo"]
    branch = cfg["publish"]["branch"]
    header = (
        f"# Generated by localai-cn-sources (https://github.com/{repo}) on {generated_at}.\n"
        "# Do not edit by hand: run scripts/generate.py to refresh from the official indexes.\n"
    )
    targets = {
        "models": dist / "gallery" / "models" / "index.yaml",
        "modelsLibrary": dist / "library" / "models" / "index.yaml",
        "backends": dist / "gallery" / "backends" / "index.yaml",
        "backendsLibrary": dist / "library" / "backends" / "index.yaml",
        "addons": dist / "addons" / "index.yaml",
    }
    for name, path in targets.items():
        path.write_text(dump_yaml(outputs[name], header=header), encoding="utf-8", newline="\n")
    if plugin_marketplace is not None:
        (dist / "plugins" / "marketplace.json").write_text(
            json.dumps(plugin_marketplace, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    locs = published_locations(cfg)
    addon_policy = None
    for entry in outputs["addons"]:
        if isinstance(entry, dict) and isinstance(entry.get("policy"), dict):
            addon_policy = entry["policy"]
            break

    metadata = {
        "schemaVersion": 1,
        "generatedAt": generated_at,
        "localaiVersion": cfg["upstream"].get("localai_version"),
        "upstream": cfg["upstream"],
        "hfMirror": cfg["hf"]["mirror"],
        "githubProxies": get_proxies(cfg),
        "ociRegistryMirrors": cfg["oci"].get("registry_mirrors") or {},
        "ociAllowlistUrl": cfg["oci"].get("allowlist_url") or "",
        "sources": {
            "models": {
                "kind": "model",
                "id": "localai-cn-models",
                "name": "LocalAI CN models",
                "format": "gallery",
                "url": locs["models"]["url"],
                "mirrors": locs["models"]["mirrors"],
            },
            "modelsLibrary": {
                "kind": "model",
                "id": "localai-cn-models-library",
                "name": "LocalAI CN model library",
                "format": "library",
                "url": locs["modelsLibrary"]["url"],
                "mirrors": locs["modelsLibrary"]["mirrors"],
            },
            "backends": {
                "kind": "backend",
                "id": "localai-cn-backends",
                "name": "LocalAI CN backends",
                "format": "gallery",
                "url": locs["backends"]["url"],
                "mirrors": locs["backends"]["mirrors"],
            },
            "backendsLibrary": {
                "kind": "backend",
                "id": "localai-cn-backends-library",
                "name": "LocalAI CN backend library",
                "format": "library",
                "url": locs["backendsLibrary"]["url"],
                "mirrors": locs["backendsLibrary"]["mirrors"],
            },
            "addons": {
                "kind": "addon",
                "id": "localai-cn-addons",
                "name": "LocalAI CN add-ons",
                "url": locs["addons"]["url"],
                "policy": addon_policy,
            },
        },
        "pluginMarketplace": {
            "id": "localai-cn",
            "name": "LocalAI CN plugins",
            "url": locs["plugins"]["url"],
            "mirrors": locs["plugins"]["mirrors"],
        },
        "defaultSourceIdsToDisable": [
            "localai",
            "localai-backends",
            "official",
            "official-models",
            "official-backends",
        ],
        "stats": stats,
    }
    (dist / "localai-cn-sources.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    # Ready-to-use gallery lists for LOCALAI_GALLERIES / LOCALAI_BACKEND_GALLERIES.
    galleries = [
        {"name": "localai-cn", "url": locs["models"]["url"], "mirrors": locs["models"]["mirrors"]}
    ]
    backend_galleries = [
        {
            "name": "localai-cn",
            "url": locs["backends"]["url"],
            "mirrors": locs["backends"]["mirrors"],
        }
    ]
    galleries_json = json.dumps(galleries, ensure_ascii=False, separators=(",", ":"))
    backends_json = json.dumps(backend_galleries, ensure_ascii=False, separators=(",", ":"))
    hf_mirror = cfg["hf"]["mirror"]

    env_lines = [
        f"HF_ENDPOINT={hf_mirror}",
        f"LOCALAI_GALLERIES={galleries_json}",
        f"LOCALAI_BACKEND_GALLERIES={backends_json}",
    ]
    (dist / "localai-cn.env").write_text("\n".join(env_lines) + "\n", encoding="utf-8", newline="\n")

    compose = {
        "services": {
            "localai": {
                "environment": {
                    "HF_ENDPOINT": hf_mirror,
                    "LOCALAI_GALLERIES": galleries_json,
                    "LOCALAI_BACKEND_GALLERIES": backends_json,
                }
            }
        }
    }
    (dist / "docker-compose.override.yaml").write_text(
        "# Merge with: docker compose -f docker-compose.yaml -f docker-compose.override.yaml up -d\n"
        "# LocalAI's own image (localai/localai) and the backend/add-on images are\n"
        "# on DaoCloud's allowlist; with Docker Desktop registry-mirrors set to\n"
        "# https://docker.m.daocloud.io pulls go through DaoCloud automatically.\n"
        "# The generated backend/add-on indexes point at quay.m.daocloud.io /\n"
        "# docker.m.daocloud.io as well (filtered by DaoCloud's allows.txt).\n"
        + dump_yaml(compose),
        encoding="utf-8",
        newline="\n",
    )

    report = {
        "generatedAt": generated_at,
        "stats": stats,
    }
    (dist / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="config YAML path")
    parser.add_argument(
        "--refresh-cache",
        action="store_true",
        help="ignore cached ModelScope decisions and look every file up again",
    )
    parser.add_argument(
        "--no-modelscope",
        action="store_true",
        help="skip ModelScope lookups and use hf-mirror for every HuggingFace file",
    )
    parser.add_argument(
        "--repo",
        help="override publish.repo (owner/name) used for generated URLs",
    )
    parser.add_argument(
        "--branch",
        help="override publish.branch used for generated URLs",
    )
    parser.add_argument(
        "--github-proxy",
        action="append",
        dest="github_proxies",
        help="override github.proxies (repeatable, first is primary)",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="validate existing dist/ indexes offline (no network)",
    )
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args(argv)


def validate_dist() -> list[str]:
    """Offline sanity checks for committed dist outputs."""
    errors: list[str] = []
    expected = {
        "dist/gallery/models/index.yaml": "gallery",
        "dist/library/models/index.yaml": "library",
        "dist/gallery/backends/index.yaml": "gallery",
        "dist/library/backends/index.yaml": "library",
        "dist/addons/index.yaml": "addons",
    }
    for rel, kind in expected.items():
        path = Path(rel)
        if not path.exists():
            errors.append(f"missing {rel}")
            continue
        try:
            data = load_yaml_file(path)
        except Exception as exc:
            errors.append(f"{rel}: invalid YAML: {exc}")
            continue
        if not isinstance(data, list) or not data:
            errors.append(f"{rel}: expected a non-empty list")
            continue
        if kind == "gallery" and "models" in rel:
            bad = [e for e in data if isinstance(e, dict) and str(e.get("url", "")).startswith("github:")]
            if bad:
                errors.append(f"{rel}: {len(bad)} entries still use github: config URLs")
            for e in data:
                if not isinstance(e, dict):
                    continue
                for f in e.get("files") or []:
                    uri = f.get("uri", "") if isinstance(f, dict) else ""
                    if uri.startswith("https://huggingface.co/"):
                        errors.append(f"{rel}: {e.get('name')} still points at huggingface.co: {uri}")
                        break
        if kind == "library" and "models" in rel:
            bad = []
            for e in data:
                if not isinstance(e, dict):
                    continue
                body = e.get("model") or {}
                if str(body.get("url", "")).startswith("github:"):
                    bad.append(e.get("id"))
                for f in body.get("files") or []:
                    uri = f.get("uri", "") if isinstance(f, dict) else ""
                    if uri.startswith("https://huggingface.co/"):
                        errors.append(f"{rel}: {e.get('id')} still points at huggingface.co: {uri}")
                        break
            if bad:
                errors.append(f"{rel}: {len(bad)} entries still use github: config URLs")
        if kind == "addons":
            for e in data:
                if isinstance(e, dict) and not str(e.get("artifact", "")).startswith("oci://"):
                    errors.append(f"{rel}: addon {e.get('id')} has no oci:// artifact")
                    break
    for rel in (
        "dist/localai-cn-sources.json",
        "dist/localai-cn.env",
        "dist/docker-compose.override.yaml",
        "dist/report.json",
    ):
        if not Path(rel).exists():
            errors.append(f"missing {rel}")
    pm_path = Path("dist/plugins/marketplace.json")
    if not pm_path.exists():
        errors.append("missing dist/plugins/marketplace.json")
    else:
        try:
            pm = json.loads(pm_path.read_text(encoding="utf-8"))
            plugins = pm.get("plugins")
            if not isinstance(plugins, list) or not plugins:
                errors.append("dist/plugins/marketplace.json: expected a non-empty plugins list")
            else:
                for plugin in plugins:
                    if not isinstance(plugin, dict):
                        errors.append("dist/plugins/marketplace.json: plugin entry is not an object")
                        break
                    src = plugin.get("source")
                    url = src.get("url") if isinstance(src, dict) else None
                    if not isinstance(url, str) or not url.startswith("https://"):
                        errors.append(
                            f"dist/plugins/marketplace.json: plugin {plugin.get('name')} has no https source url"
                        )
                        break
        except Exception as exc:
            errors.append(f"dist/plugins/marketplace.json: {exc}")
    meta_path = Path("dist/localai-cn-sources.json")
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            for key in ("models", "modelsLibrary", "backends", "backendsLibrary", "addons"):
                src = (meta.get("sources") or {}).get(key) or {}
                if not src.get("url"):
                    errors.append(f"dist/localai-cn-sources.json: sources.{key}.url missing")
            if not (meta.get("pluginMarketplace") or {}).get("url"):
                errors.append("dist/localai-cn-sources.json: pluginMarketplace.url missing")
        except Exception as exc:
            errors.append(f"dist/localai-cn-sources.json: {exc}")
    return errors


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = load_config(Path(args.config))
    if args.repo:
        cfg["publish"]["repo"] = args.repo
    if args.branch:
        cfg["publish"]["branch"] = args.branch
    if args.github_proxies:
        cfg["github"]["proxies"] = args.github_proxies
    if args.no_modelscope:
        cfg["modelscope"]["enabled"] = False

    if args.validate_only:
        errors = validate_dist()
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print("dist/ validation OK")
        return 0

    log = (lambda *a, **k: None) if args.quiet else print
    proxies = get_proxies(cfg)
    hf_mirror = cfg["hf"]["mirror"]
    registry_mirrors = cfg["oci"].get("registry_mirrors") or {}
    allowlist_url = cfg["oci"].get("allowlist_url") or ""
    inline_configs = bool(cfg["models"].get("inline_configs", True))
    upstream = cfg["upstream"]
    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Fetch upstream indexes.
    log("Fetching official indexes ...")
    fetched: dict[str, bytes] = {}
    fetch_errors: dict[str, str] = {}
    for key in ("models_gallery", "backends_gallery", "models_library", "backends_library", "addons_index"):
        url = upstream[key]
        try:
            data, source = fetch_upstream(url, proxies)
            fetched[key] = data
            log(f"  {key}: {len(data)} bytes via {source}")
        except Exception as exc:
            fetch_errors[key] = str(exc)
            log(f"  warn: {key} failed: {exc}")

    plugin_marketplace: dict[str, Any] | None = None
    plugin_stats: dict[str, int] = {"entries": 0, "sources_proxied": 0}
    if upstream.get("plugin_marketplace"):
        try:
            data, source = fetch_upstream(upstream["plugin_marketplace"], proxies)
            plugin_marketplace, plugin_stats = transform_plugin_marketplace(
                json.loads(data.decode("utf-8")), proxies=proxies
            )
            log(f"  plugin_marketplace: {len(data)} bytes via {source}")
        except Exception as exc:
            fetch_errors["plugin_marketplace"] = str(exc)
            log(f"  warn: plugin_marketplace failed: {exc}")

    if "models_gallery" not in fetched and "models_library" not in fetched:
        print("ERROR: no model index could be fetched", file=sys.stderr)
        return 1
    if "backends_gallery" not in fetched and "backends_library" not in fetched:
        print("ERROR: no backend index could be fetched", file=sys.stderr)
        return 1

    parsed: dict[str, Any] = {}
    for key, raw in fetched.items():
        parsed[key] = loads_yaml(raw.decode("utf-8"))
        if not isinstance(parsed[key], list):
            print(f"ERROR: {key} is not a YAML list", file=sys.stderr)
            return 1

    # 2. Inline model base configs.
    config_urls: set[str] = set()
    if "models_gallery" in parsed:
        config_urls |= collect_model_config_urls(parsed["models_gallery"], library=False)
    if "models_library" in parsed:
        config_urls |= collect_model_config_urls(parsed["models_library"], library=True)
    log(f"Model base configs: {len(config_urls)} distinct URL(s)")
    config_lookup = build_config_lookup(config_urls, proxies, inline_configs, log)
    for url, plan in sorted(config_lookup.items()):
        if plan.get("kind") == "proxy":
            log(f"  config fallback to proxy: {url} ({plan.get('reason', 'inline disabled')})")

    # 3. ModelScope lookups for every HF file referenced by model indexes.
    needed: dict[str, set[tuple[str, str]]] = {}
    if "models_gallery" in parsed:
        for repo, keys in collect_hf_needs(parsed["models_gallery"], library=False).items():
            needed.setdefault(repo, set()).update(keys)
    if "models_library" in parsed:
        for repo, keys in collect_hf_needs(parsed["models_library"], library=True).items():
            needed.setdefault(repo, set()).update(keys)

    cache_cfg = cfg["cache"]
    resolver = ModelScopeResolver(
        cfg,
        Path(cache_cfg["modelscope_matches"]),
        Path(cache_cfg["modelscope_repos"]),
        refresh=args.refresh_cache,
        log=log,
    )
    if resolver.enabled:
        log(f"HuggingFace files to map: {sum(len(v) for v in needed.values())} "
            f"across {len(needed)} repos")
        modelscope_lookup = resolver.resolve(needed)
        resolver.save()
        log(f"ModelScope: {len(modelscope_lookup)} file(s) matched "
            f"({resolver.request_count} HTTP request(s) this run)")
        if resolver.errors:
            log(f"ModelScope warnings: {len(resolver.errors)} (first: {resolver.errors[0]})")
    else:
        modelscope_lookup = {}
        log("ModelScope disabled; all HuggingFace files go to hf-mirror")

    # 4. Transform indexes.
    oci_allowlist = load_oci_allowlist(allowlist_url, proxies, log)
    outputs: dict[str, Any] = {}
    stats: dict[str, Any] = {}
    if "models_gallery" in parsed:
        outputs["models"], stats["models_gallery"] = transform_models_index(
            parsed["models_gallery"],
            library=False,
            config_lookup=config_lookup,
            modelscope_lookup=modelscope_lookup,
            proxies=proxies,
            hf_mirror=hf_mirror,
            inline_configs=inline_configs,
        )
    if "models_library" in parsed:
        outputs["modelsLibrary"], stats["models_library"] = transform_models_index(
            parsed["models_library"],
            library=True,
            config_lookup=config_lookup,
            modelscope_lookup=modelscope_lookup,
            proxies=proxies,
            hf_mirror=hf_mirror,
            inline_configs=inline_configs,
        )
    if "backends_gallery" in parsed:
        outputs["backends"], stats["backends_gallery"] = transform_backend_index(
            parsed["backends_gallery"],
            library=False,
            registry_mirrors=registry_mirrors,
            allowlist=oci_allowlist,
        )
    if "backends_library" in parsed:
        outputs["backendsLibrary"], stats["backends_library"] = transform_backend_index(
            parsed["backends_library"],
            library=True,
            registry_mirrors=registry_mirrors,
            allowlist=oci_allowlist,
        )
    if "addons_index" in parsed:
        outputs["addons"], stats["addons"] = transform_addons_index(
            parsed["addons_index"],
            registry_mirrors=registry_mirrors,
            allowlist=oci_allowlist,
        )

    # Keep existing dist files for an upstream that failed to fetch.
    for key, rel in {
        "models": "dist/gallery/models/index.yaml",
        "modelsLibrary": "dist/library/models/index.yaml",
        "backends": "dist/gallery/backends/index.yaml",
        "backendsLibrary": "dist/library/backends/index.yaml",
        "addons": "dist/addons/index.yaml",
    }.items():
        if key not in outputs:
            if Path(rel).exists():
                outputs[key] = load_yaml_file(Path(rel))
                log(f"  keeping existing {rel} (upstream fetch failed)")
            elif key in ("models", "backends"):
                print(f"ERROR: missing {rel} and no upstream data", file=sys.stderr)
                return 1

    stats["fetchErrors"] = fetch_errors
    stats["plugins"] = plugin_stats
    stats["ociAllowlist"] = {
        "url": allowlist_url,
        "enabled": oci_allowlist is not None,
        "patterns": oci_allowlist.size if oci_allowlist is not None else 0,
    }
    stats["modelscopeRequests"] = resolver.request_count
    stats["modelscopeMatches"] = len(modelscope_lookup)
    stats["modelscopeErrors"] = len(resolver.errors)

    write_outputs(cfg, outputs, stats, generated_at, plugin_marketplace=plugin_marketplace)
    log("Wrote dist/:")
    for key in ("models_gallery", "models_library", "backends_gallery", "backends_library", "addons", "plugins"):
        if key in stats:
            log(f"  {key}: {json.dumps(stats[key], ensure_ascii=False)}")
    log("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
