<div align="center">
  <img src=".idea/icon.svg" alt="localai-cn-sources" width="120" />
</div>

# localai-cn-sources

让 [LocalAI](https://github.com/mudler/LocalAI) 在中国大陆网络环境下尽可能可用：
把官方的**模型库、后端库、插件（add-on）注册表**转换成国内可下载的版本，并提供一键切换脚本。

本仓库里的 `dist/` 是**脚本从官方索引自动生成**的（每日 CI 刷新），不是手工维护的 YAML。
官方模型库目前有 2000+ 模型条目、4700+ 个模型文件，手工维护必然过期；生成器 + 决策缓存 + CI
才能在跟随上游的同时，把「哪些文件在 ModelScope 上有同 sha256 的副本」这类昂贵查询缓存下来。

当前一次生成（2026-12-18，LocalAI v5.2.0）：模型索引 2158 条 / 4761 个文件，其中 **2901 个文件**
改写到 ModelScope（sha256 校验一致），**1723 个**回退 `hf-mirror`，**137 个** GitHub 资源下载走代理；
2136 处模型基础配置里 2134 处内联（1409 个占位直接删 `url`，725 个内联 `config_file`），2 处回退代理 URL。
OCI 镜像已接入 DaoCloud 白名单过滤（`allows.txt` 1425 条规则，后端/插件镜像已通过
[DaoCloud#46529](https://github.com/DaoCloud/public-image-mirror/pull/46529) 加入白名单）：
后端索引 1787 处引用、后端库 2071 处、插件 128 处全部改写为 `quay.m.daocloud.io` / `docker.m.daocloud.io`。

## 覆盖了哪些扩展点（以及容易漏掉的）

LocalAI 的资源来源不止「模型库」一个，下面这些都会影响国内可用性：

| 扩展点 | 官方位置 | 本仓库处理 |
| --- | --- | --- |
| 模型画廊索引（gallery，v5.2 默认启用） | `https://index.localai.io/models` | 生成 `dist/gallery/models/index.yaml` |
| 模型库索引（library，master 默认启用） | `raw.githubusercontent.com/mudler/LocalAI/master/gallery/models/index.yaml` | 生成 `dist/library/models/index.yaml` |
| 后端画廊索引（gallery） | `https://index.localai.io/backends` | 生成 `dist/gallery/backends/index.yaml` |
| 后端库索引（library） | `raw.githubusercontent.com/mudler/LocalAI/master/gallery/backends/index.yaml` | 生成 `dist/library/backends/index.yaml` |
| 插件注册表（add-on library） | `github.com/mudler/LocalAI/releases/download/v5.2.0/addons-index.yaml` | 生成 `dist/addons/index.yaml` |
| **模型条目里的基础配置** `url: github:mudler/LocalAI/gallery/*.yaml` | GitHub raw（57 个文件，2136 处引用） | **内联**进索引（`config_file` / `model.configFile`），不再逐条去 GitHub 拉取；纯占位 `virtual.yaml` 直接删除 `url` |
| **模型文件** | `huggingface.co/...`、`huggingface://...` | 优先 **ModelScope**（仅当 sha256 完全一致，且固定到具体 commit）；找不到则换 `hf-mirror.com` |
| **GitHub 资源下载** | `github.com/.../releases/download/...`、`raw.githubusercontent.com/...` | 加可配置的 GitHub 代理前缀（默认 `https://fastgit.cc/`，可换成 `https://gh-proxy.com/` 等） |
| LocalAI 自身识别 HuggingFace 镜像 | `HF_ENDPOINT` / `HF_MIRROR` | 生成配置里同时设置 `HF_ENDPOINT=https://hf-mirror.com` |
| 后端 / 插件 OCI 镜像 | `quay.io/go-skynet/local-ai-backends:*`、`quay.io/go-skynet/local-ai-addons:*` | 映射到 **DaoCloud**（`quay.m.daocloud.io` / `docker.m.daocloud.io`），按 `allows.txt` 白名单过滤；后端/插件镜像已加入白名单，当前全部改写 |
| LocalAI 自身 Docker 镜像 | `localai/localai:latest-*` | 已在 DaoCloud 白名单，Docker Desktop 配 `https://docker.m.daocloud.io` 或直接用 `docker.m.daocloud.io/localai/localai:<tag>` |

## 转换流程

```mermaid
flowchart LR
  A[官方 models gallery] --> T[generate.py]
  B[官方 models library] --> T
  C[官方 backends gallery] --> T
  D[官方 backends library] --> T
  E[官方 addons index] --> T
  F[57 个模型基础配置 yaml] --> T
  M[ModelScope API<br/>sha256 匹配 + 缓存] --> T
  T --> O1[dist/gallery/models]
  T --> O2[dist/library/models]
  T --> O3[dist/gallery/backends]
  T --> O4[dist/library/backends]
  T --> O5[dist/addons]
  T --> O6[localai-cn-sources.json<br/>localai-cn.env<br/>docker-compose.override.yaml]
```

规则细节：

1. **模型基础配置内联**：把 `github:mudler/LocalAI/gallery/qwen3.yaml@master` 这类引用解析后下载，
   取出里面的 `config_file` YAML 内容，直接写进索引条目的 `config_file`（library 格式为 `model.configFile`），
   并删掉 `url`。`virtual.yaml` 只有 `name/description/license`，LocalAI 自己也会在 `url` 缺失时用条目
   元数据补齐，所以直接删掉。少数无法解析的配置（目前只有 `command-r.yaml`）回退成「代理前缀 + raw URL」。
   这样列表和安装都不再依赖 GitHub 拉配置。
2. **HuggingFace 文件**：解析出 `owner/repo/path/rev`，用条目里的 `sha256` 去 ModelScope 查：
   - 先查同名仓库 `owner/repo` 的递归文件列表；文件路径和 sha256 都匹配优先；路径不同但 sha256 相同也接受；
   - 同名仓库不存在或缺少文件时，用 ModelScope 搜索接口按仓库名找精确同名候选（例如 `AI-ModelScope/<repo>`）；
   - 命中则写成 `https://modelscope.cn/models/<ms-owner>/<ms-repo>/resolve/<commit>/<path>`（固定 commit）；
   - 未命中（或条目没有 sha256）则改写为 `https://hf-mirror.com/<owner>/<repo>/resolve/<rev>/<path>`。
   - 决策缓存写入 `cache/modelscope-matches.json`；未命中的条目默认 30 天后再查，`--refresh-cache` 强制全查。
3. **GitHub 资源下载**：`files[].uri` 里指向 `github.com/.../releases/download/...` 或
   `raw.githubusercontent.com/...` 的地址加 `github.proxies[0]` 前缀。信息性链接（`urls`、`icon`、描述）不改写。
4. **后端 / 插件 OCI 镜像**：默认配置 DaoCloud 映射（`quay.io → quay.m.daocloud.io`、`docker.io → docker.m.daocloud.io`），
   并用 `oci.allowlist_url` 读取 DaoCloud 的 `allows.txt` 做白名单过滤（精确匹配、`*` 不跨 `/`、`**` 跨 `/`）。
   只有白名单命中的镜像才替换 registry host，**digest、policy 字段不动**；未命中的保持原地址，
   避免 DaoCloud 返回 403 把后端/插件安装弄坏。白名单拉取失败时也保持原地址（fail-safe）。

## 快速使用

### 方式 A：一键切换运行中的 LocalAI（推荐）

生成的索引托管在本仓库 `main` 分支的 `dist/` 下，LocalAI 通过 GitHub 代理或 jsDelivr 拉取。
`apply_sources.py` 调用 LocalAI 自带的 `/api/library/sources` 接口：禁用官方默认源，添加带 mirrors 的
`localai-cn-*` 源。

```bash
python scripts/apply_sources.py --url http://localhost:6547
# 应用后需要重启 LocalAI，模型/后端画廊列表在启动时读取
docker compose restart localai     # 或 docker restart <容器名>
```

默认会在 local-owner（无鉴权）模式下直接生效；若启用了 API Key，加 `--api-key` 或设置 `LOCALAI_API_KEY`。
其它参数：

- `--format auto|gallery|library`：模型索引用哪种格式，默认 `auto`。LocalAI v5.2 Docker 镜像默认读
  library（`official-models` 开），此时自动选 library；如果当前启用的官方源是 gallery（`localai` 开），
  自动选 gallery。`--library` 是 `--format library` 的别名。
- `--keep-official`：保留官方 add-on 源，不添加镜像的 add-on 源。
- `--dry-run`：只打印将要做的事。

脚本会把默认的 `localai`、`localai-backends`、`official`、`official-models`、`official-backends` 关掉，
然后添加：

| 源 ID | 类型 | 内容 |
| --- | --- | --- |
| `localai-cn-models` | model（gallery） | `dist/gallery/models/index.yaml`（gallery 模式） |
| `localai-cn-models-library` | model（library） | `dist/library/models/index.yaml`（library 模式） |
| `localai-cn-backends` | backend（gallery） | `dist/gallery/backends/index.yaml` |
| `localai-cn-addons` | addon | `dist/addons/index.yaml` |

说明：用户自加的 backend 源只有在 **gallery 格式**下才会被 LocalAI 后端画廊读取（library 格式的
backend 源只被 add-on catalog 使用），所以两种模式下后端源都用 gallery 格式；`dist/library/backends/index.yaml`
仍会生成，供默认后端库 / 需要 library 索引的场景使用。

验证（重启后）：

```bash
curl http://localhost:6547/models/galleries
curl http://localhost:6547/models/available | head -c 500
curl http://localhost:6547/backends/galleries
curl http://localhost:6547/backends/available | head -c 500
curl http://localhost:6547/api/library/sources
```

首次列表需要经代理拉取约 4MB 索引，稍等几秒。`/backends` 返回的是**已安装**的后端列表，
画廊里可选后端看 `/backends/available`。

### 方式 B：Docker Compose 环境变量（只切模型/后端画廊）

`dist/docker-compose.override.yaml` 是生成好的 override 文件，包含：

```yaml
services:
  localai:
    environment:
      HF_ENDPOINT: https://hf-mirror.com
      LOCALAI_GALLERIES: '[{"name":"localai-cn","url":"...","mirrors":[...]}]'
      LOCALAI_BACKEND_GALLERIES: '[{"name":"localai-cn","url":"...","mirrors":[...]}]'
```

```bash
docker compose -f docker-compose.yaml -f docker-compose.override.yaml up -d
```

`LOCALAI_GALLERIES` / `LOCALAI_BACKEND_GALLERIES` 支持 mirrors 回退，会替换默认画廊列表；
但**不处理 add-on 源**，add-on 仍需用方式 A 或手动关闭官方源。用环境变量方式不需要重启以外的额外操作，
重启后生效即可；如果用方式 A，两者不要混用（方式 A 会把源写入 `sources.json`）。

### 方式 C：手动 `local-ai library` 命令

```bash
docker exec localai-localai-1 /local-ai library disable localai
docker exec localai-localai-1 /local-ai library disable localai-backends
docker exec localai-localai-1 /local-ai library disable official
docker exec localai-localai-1 /local-ai library add \
  "https://fastgit.cc/https://raw.githubusercontent.com/shijianjs/localai-cn-sources/main/dist/gallery/models/index.yaml" \
  --kind model --id localai-cn-models --name "LocalAI CN models" --format gallery
docker exec localai-localai-1 /local-ai library add \
  "https://fastgit.cc/https://raw.githubusercontent.com/shijianjs/localai-cn-sources/main/dist/gallery/backends/index.yaml" \
  --kind backend --id localai-cn-backends --name "LocalAI CN backends" --format gallery
docker exec localai-localai-1 /local-ai library add \
  "https://fastgit.cc/https://raw.githubusercontent.com/shijianjs/localai-cn-sources/main/dist/addons/index.yaml" \
  --kind addon --id localai-cn-addons --name "LocalAI CN add-ons"
```

注意：`library add` 命令行没有 `--mirrors` 参数，镜像回退需要走方式 A 的 API；add-on 签名策略限制见下文。

## 配置（`config.yaml`）

| 配置项 | 说明 |
| --- | --- |
| `upstream.*` | 五个官方索引地址与 `localai_version`；默认即上表所列官方地址。 |
| `github.proxies` | GitHub 代理列表，**第一个**写入资源 URL 前缀，全部用于索引 mirrors。默认 `https://fastgit.cc/`、`https://gh-proxy.com/`。 |
| `github.proxy_nodes_urls` | 公共节点列表地址（默认 `https://hubp.tbedu.top/nodes.json`），供 `probe_proxies.py` 发现与测速；不会自动写进索引。 |
| `hf.mirror` | HuggingFace 回退域名，默认 `https://hf-mirror.com`。 |
| `modelscope.enabled` | 是否查询 ModelScope；关闭后所有 HF 文件走 `hf.mirror`。 |
| `modelscope.search_fallback` / `max_search_candidates` | 同名仓库缺失时是否按仓库名搜索及候选数量。 |
| `modelscope.recheck_after_days` | 未命中缓存的复查周期（默认 30 天）。 |
| `models.inline_configs` | 是否内联模型基础配置（默认 true；false 时改成代理 URL）。 |
| `oci.registry_mirrors` | OCI registry host 映射，默认 `quay.io: quay.m.daocloud.io`、`docker.io: docker.m.daocloud.io`（DaoCloud public-image-mirror）。 |
| `oci.allowlist_url` | 镜像白名单文件，默认 DaoCloud `allows.txt` 的 raw URL（经 GitHub 代理优先拉取，jsDelivr 仅作回退，避免分支缓存滞后）；仅白名单命中的镜像会改写，置空则不做过滤。 |
| `publish.repo` / `publish.branch` | 生成 URL 使用的仓库与分支，默认 `shijianjs/localai-cn-sources@main`。 |

代理节点发现与测速：

```bash
python scripts/probe_proxies.py --top 8
# 输出的 github.proxies 列表复制回 config.yaml，再重新生成
python scripts/generate.py
```

节点列表来源可用 `github.proxy_nodes_urls` 配置（支持 `{"data": ["host", ...]}` 形式的 JSON 或纯文本每行一个地址）。
除 `https://hubp.tbedu.top/nodes.json` 外，也可按需加入 [hubp.org](https://www.hubp.org/) /
[github.akams.cn](https://github.akams.cn/) 上列出的可用节点；它们没有稳定的机器可读接口时，直接把域名写进
`github.proxies` 即可。

## 本地生成与测试

```bash
pip install -r requirements.txt
python scripts/generate.py                  # 增量刷新
python scripts/generate.py --refresh-cache  # 忽略缓存重查 ModelScope（较慢）
python scripts/generate.py --no-modelscope  # 只走 hf-mirror
python scripts/generate.py --validate-only  # 离线校验 dist/
python -m unittest discover -s tests -v
```

`generate.py` 的其它参数：`--repo owner/name`、`--branch`、`--github-proxy URL`（可重复）可临时覆盖配置，
不改文件；`--quiet` 减少日志。

生成的产物（`dist/`）：

| 文件 | 用途 |
| --- | --- |
| `gallery/models/index.yaml`、`gallery/backends/index.yaml` | LocalAI v5.2 默认 gallery 格式 |
| `library/models/index.yaml`、`library/backends/index.yaml` | LocalAI master / library 格式（模型库与后端库源） |
| `addons/index.yaml` | 镜像后的插件注册表 |
| `localai-cn-sources.json` | 全部源定义、镜像、上游信息与统计（`apply_sources.py` 读取） |
| `localai-cn.env`、`docker-compose.override.yaml` | 环境变量 / compose override |
| `report.json` | 本次生成统计（内联数量、ModelScope 命中数、回退数等） |

`.github/workflows/refresh.yml` 每日 04:10（北京时间）自动跑生成器并提交 `dist/` 与
`cache/modelscope-matches.json`；也可在 Actions 页面手动触发，选择是否 `--refresh-cache`。

## 局限与注意事项

- **后端 / 插件 OCI 镜像走 DaoCloud 镜像**：`quay.io/go-skynet/local-ai-backends:*` 和
  `quay.io/go-skynet/local-ai-addons:*` 是容器镜像，不是模型文件。生成的后端/插件索引已改写为
  [DaoCloud public-image-mirror](https://github.com/DaoCloud/public-image-mirror)：
  - `quay.io/...` → `quay.m.daocloud.io/...`
  - `localai/localai-backends:...`（Docker Hub）→ `docker.m.daocloud.io/localai/localai-backends:...`
  - `quay.io/go-skynet/local-ai-addons:...` → `quay.m.daocloud.io/go-skynet/local-ai-addons:...`
  白名单限制：DaoCloud 只服务 `allows.txt` 中的镜像，未命中会返回 `403 DENIED`。生成器每次都会拉取
  `allows.txt` 做过滤（精确 / `*` 单段 / `**` 任意段），未命中或拉取失败时保持原地址（fail-safe）。
  `docker.io/localai/localai`（LocalAI 主镜像）与后端/插件镜像均已加入白名单（后者见
  [DaoCloud#46529](https://github.com/DaoCloud/public-image-mirror/pull/46529)，2026-12-18 合并）；
  实测 `quay.m.daocloud.io/go-skynet/local-ai-backends:latest-cpu-llama-cpp`、
  `quay.m.daocloud.io/go-skynet/local-ai-addons:calendar-5.2.0`、`docker.m.daocloud.io/localai/localai-backends:latest-cpu-llama-cpp`
  均返回 200。注意 DaoCloud 是懒加载缓存：hash 与源站一致，但首次拉冷门 tag 会回源 quay.io / Docker Hub，
  高峰期（北京时间 09–11、14–17 点）较拥挤；本机 Docker Desktop 已配置
  `registry-mirrors: ["https://docker.m.daocloud.io/"]`，主镜像会自动走 DaoCloud。
- **LocalAI 自身镜像**（`localai/localai:latest-gpu-*`）：已在 DaoCloud 白名单，可用
  `docker.m.daocloud.io/localai/localai:<tag>` 或让 Docker Desktop 的 `docker.m.daocloud.io` mirror 生效。
- **add-on 签名策略**：LocalAI 的 `/api/library/sources` 与 `library add` 只允许对 `oci://` 源设置
  `requireSignature`；镜像的 add-on 索引是 https 源，所以通过脚本添加时**不做 sigstore 签名校验**
  （包仍按索引里的 digest 固定）。若必须校验签名：保留官方 `official` 源，或手动编辑
  `/data/addons/sources.json` 给 `localai-cn-addons` 补上和官方相同的 `policy`（issuer +
  `addons-package.yml@refs/tags/v5.2.0` identity）后重启；索引里的 `policy` 字段原样保留在
  `dist/localai-cn-sources.json` 的 `sources.addons.policy` 中。
- **第三方代理是中间人**：模型库索引本身没有签名，经代理拉取的索引理论上可被替换（模型文件仍会按索引里的
  sha256 校验，但索引被改则 sha256 也会被改）。介意的话可以把 `dist/` 自己托管到可信地址，或在配置里
  换成你信任的代理/自建代理；模型基础配置已内联，减少了一次 GitHub 请求。
- **ModelScope 只接受 sha256 完全一致的文件**；同名仓库缺失时按仓库名精确搜索（不保证覆盖所有模型），
  找不到就回退 hf-mirror。ModelScope 上的非 HuggingFace URL 会让 LocalAI 跳过 HF 安全扫描接口，但 sha256 校验仍生效。
- **版本漂移**：上游 master 每日变化；本仓库按 `v5.2.0` 生成 gallery 索引，同时生成 library 索引。
  升级 LocalAI 后如索引格式变化，重新运行生成器或提 issue。
- **图标与说明链接**不改写，UI 里个别图标（GitHub user-images / avatars）可能加载慢，不影响安装和使用。
- `command-r.yaml` 的基础配置内联失败（YAML 转义问题），仅 2 个条目回退为代理 URL，不影响使用。

## License

MIT
