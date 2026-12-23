# AGENTS.md

本仓库为 `shijianjs/localai-cn-sources`，目标是在中国大陆网络环境下尽量让
[LocalAI](https://github.com/mudler/LocalAI) 可用：把官方模型库、后端库、附加组件（add-on）注册表、
插件（plugin）marketplace 转换成国内可下载的版本，并提供一个 LocalAI 插件在界面里一键切换。
**用户侧不要求本地跑 Python 脚本**——切换逻辑已在「LocalAI 国内源」插件（`cn-sources`）里实现，
`scripts/apply_sources.py` 仅作为等价命令行备选保留。

**术语不要混用**：UI 里的「附加组件」是 add-on（OCI 包，`/api/library/sources`），
「插件」是 Claude Code plugin format 的 skills/commands（git source，`/api/plugins/marketplaces`）。
两者注册表、API、安装机制都不同，国内化时都要处理。

## 目录结构

| 路径 | 作用 |
| --- | --- |
| `config.yaml` | 唯一配置入口：上游地址、GitHub 代理、hf-mirror、ModelScope 开关、OCI registry 映射、发布仓库/分支。 |
| `scripts/generate.py` | 生成器：拉取官方索引 → 改写 URL / 内联模型基础配置 → 写入 `dist/` 与 `cache/modelscope-matches.json`。 |
| `scripts/apply_sources.py` | 通过 LocalAI 的 `/api/library/sources` 切到本仓库索引（禁用默认源、添加带 mirrors 的 `localai-cn-*` 源），并通过 `/api/plugins/marketplaces` 切到镜像 plugin marketplace。 |
| `scripts/probe_proxies.py` | 读取 `github.proxy_nodes_urls`（如 `https://hubp.tbedu.top/nodes.json`）并测速，输出排序后的 `github.proxies` 配置。 |
| `dist/` | **生成产物，不要手改**。`gallery/` 与 `library/` 两套格式的 models/backends 索引、`addons/index.yaml`、`plugins/marketplace.json`、`localai-cn-sources.json`、`localai-cn.env`、`docker-compose.override.yaml`、`report.json`。 |
| `addons/cn-sources/` | 「LocalAI 国内源」插件：Go idle 可执行文件（`pkg/addons/sdk/idle`）+ 原生 DOM 浏览器 UI（单 shadow root，`adoptedStyleSheets`，`<ish-*>`，`<iconify-icon>`），纯中文界面。 |
| `scripts/build_addon.sh` | 本地一键构建插件：UI bundle + Docker 构建 Go 可执行文件 + 打包 zip（Windows Git Bash 下用 `cygpath -m` 转换构建上下文路径）。 |
| `scripts/package_addon.py` | 打包插件 zip 并生成 LocalAI 必需的 `zip-manifest.json`。 |
| `scripts/install_addon.py` | 本地安装/升级插件到运行中的 LocalAI（`/api/addons/files`、`/api/addons/host-grants/*`、`/api/addons/apps/cn-sources/start`）。 |
| `scripts/generate_addon_index.py` | 生成插件 add-on library index（按 zip sha256 固定 digest，artifact 默认走 `gh-proxy.com`）。 |
| `release/` | 本地插件构建产物（`cn-sources-<version>-linux-amd64.zip`、`addons-index.yaml`），整目录 gitignore；正式资产挂在 GitHub Release。 |
| `docs/` | 中文文档站（Docusaurus + `duckfn-docs-kit` 架子，**仅 `zh-Hans`，无英文版**），通过主题色变量覆盖而非 fork kit；`DeployDocs.yml` 发布到 GitHub Pages。 |
| `docker/Dockerfile.localai-with-git` | 给缺少 git 的 LocalAI v5.2.0 镜像补 git，供插件 inspect/install 使用；不是生成产物。 |
| `cache/modelscope-matches.json` | ModelScope 匹配决策缓存（含已匹配 URL 与未命中记录），提交进仓库让 CI 只查新增文件。 |
| `tests/` | 标准库 `unittest`，不依赖网络。 |
| `.github/workflows/` | `ci.yml`（测试 + 离线校验）、`refresh.yml`（每日刷新并提交 `dist/` 与缓存）、`addon.yml`（`v*` tag 构建并发布插件 zip + `addons-index.yaml`）、`DeployDocs.yml`（`main` 构建并部署中文文档站到 Pages）。 |

## 常用命令

```bash
pip install -r requirements.txt
python scripts/generate.py                 # 增量刷新（用缓存）
python scripts/generate.py --refresh-cache # 重新检查所有 ModelScope 映射
python scripts/generate.py --no-modelscope # 不查 ModelScope，HF 文件全部走 hf-mirror
python scripts/generate.py --validate-only # 离线校验 dist/
python -m unittest discover -s tests -v
python scripts/apply_sources.py --url http://localhost:6547   # 仅命令行备选
python scripts/probe_proxies.py
bash scripts/build_addon.sh                 # 本地构建插件（UI + Go 可执行文件 + zip）
python scripts/generate_addon_index.py      # 按最新 zip 刷新 addons-index.yaml 的 digest
python scripts/install_addon.py --url http://localhost:6547
cd docs && npm ci && npm run typecheck && npm run build
curl http://localhost:6547/api/plugins/marketplaces
curl 'http://localhost:6547/api/plugins/catalog?limit=20'
```

插件页面：`http://localhost:6547/app/addons/cn-sources/setup`。

本机跑生成器用带 PyYAML 的 Python（例如 `S:\software\scoop\apps\python\current\python`）。

## 关键约定（改代码前先看）

- **不要手改 `dist/`**：它由 `scripts/generate.py` 生成；改转换规则后重新生成并提交。
- **两套索引格式都要生成**：LocalAI v5.2 release 默认读 gallery 格式（`index.localai.io/models|backends`），
  master / 后续版本读 library 格式（`gallery/models|backends/index.yaml`）。
- **模型基础配置内联**：`url: github:mudler/LocalAI/gallery/*.yaml` 解析成 `config_file`（gallery）/
  `model.configFile`（library）；`virtual.yaml` 这种只有 name/description/license 的占位直接删掉 `url`
  （与 LocalAI 自己的行为一致）。无法解析的配置回退为「代理前缀 + raw URL」。
- **HF 文件改写规则**：只有 ModelScope 上存在 **sha256 相同** 的文件才改写为 ModelScope 固定 commit 的
  resolve URL；否则改写为 `hf.mirror`（默认 `https://hf-mirror.com`）。`huggingface://` 也要转成显式 https URL。
- **GitHub 资源下载**（`github.com/.../releases/download/...`、`raw.githubusercontent.com/...`）统一加
  `github.proxies[0]` 前缀；信息性链接（`urls`、`icon`、描述里的链接）不改写。默认 gh-proxy 优先、
  fastgit 回退：fastgit 的 raw 缓存会在推送后滞后，曾导致 LocalAI 拉到旧的后端索引。
- **OCI 镜像走 DaoCloud 白名单过滤**：`oci.registry_mirrors` 默认映射到 DaoCloud
  （`quay.io → quay.m.daocloud.io`、`docker.io → docker.m.daocloud.io`），并用 `oci.allowlist_url`
  拉取 DaoCloud `allows.txt`（精确 / `*` 单段 / `**` 任意段）。只有白名单命中的镜像才替换 registry host，
  未命中保持原地址（避免 403 破坏安装）；白名单拉取失败时不做任何改写。保留 digest 与 policy 不变。
  **无 scheme 的镜像引用改写后必须加 `oci://`**：LocalAI 的 `LooksLikeOCI()` 只认硬编码的
  `quay.io` / `ghcr.io` / `docker.io` 裸 host，裸写 `quay.m.daocloud.io` 会走 `http.Get` 并报
  `unsupported protocol scheme ""`；LocalAI 会先剥掉 `oci://` 再交给 registry 客户端。
  截至 2026-12-18 白名单已包含 `docker.io/localai/localai`、`quay.io/go-skynet/local-ai-backends|addons`、
  `docker.io/localai/localai-backends`（DaoCloud#46529），后端/附加组件索引全部改写。
  `allowlist_url` 用 raw URL（`upstream_candidates` 对 raw 先走 GitHub 代理，jsDelivr 只作回退，避免分支缓存滞后）。
- **插件 marketplace 与 add-on 是两个系统**：plugin marketplace 来自
  `upstream.plugin_marketplace`，输出 `dist/plugins/marketplace.json`。只给 `plugins[].source.url`
  的 GitHub 地址加 `github.proxies[0]` 前缀，`sha` / `path` / `git-subdir` 不动；
  `apply_sources.py` 通过 `/api/plugins/marketplaces` 添加 `localai-cn` 并禁用官方 `localai`。
- **v5.2.0 官方镜像缺少 git**：catalog 不需要 git，`inspect` / `install` 需要。遇到
  `git init: exec: "git": executable file not found in $PATH` 时用 `docker/Dockerfile.localai-with-git`
  重建镜像；不要在 `dist/` 里改 marketplace JSON 去绕开 SHA 固定。LocalAI master 已把 git 放进运行时依赖。
- **`cache/modelscope-matches.json` 是决策缓存**：未命中的 key 默认 30 天后再查
  （`modelscope.recheck_after_days`）；`--refresh-cache` 强制全部重查。
- `cache/modelscope-repos.json` 是本机文件列表缓存，已 gitignore，不要提交。
- **插件是用户侧主入口**：`addons/cn-sources/ui/src/domain/apply.ts` 实现了与 `apply_sources.py` 等价的
  切换/恢复逻辑，通过 `sdk.core.fetch` 调 `/api/library/sources` 与 `/api/plugins/marketplaces`；
  浏览器端读取 `dist/localai-cn-sources.json` 的元数据，经 gh-proxy / jsDelivr / raw 三级候选 URL 加载。
  改切换规则时两侧保持一致。
- **文档站只有中文**：`docs/` 下直接写中文内容，`i18n.locales` 只有 `zh-Hans`，不建英文版。
  首页用 `dfk-hero` / `dfk-features` / `dfk-next-steps`，主题色通过 `--ifm-color-primary*` 与 `--duckfn-*`
  覆盖，不 fork `duckfn-docs-kit`。站点的 `url`/`baseUrl` 由 `DeployDocs.yml` 注入。
- 文本文件统一 LF；`README.md` 用中文并保持精简，详细说明放在文档站，结构图用 mermaid。
- 安全边界：本仓库不修改模型/后端的 sha256/digest/policy 字段；add-on 索引的镜像只是原样搬运并可选替换
  registry host，签名策略字段保留。第三方 GitHub 代理是中间人，详见文档站说明。
