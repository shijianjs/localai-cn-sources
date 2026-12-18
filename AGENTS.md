# AGENTS.md

本仓库为 `shijianjs/localai-cn-sources`，目标是在中国大陆网络环境下尽量让
[LocalAI](https://github.com/mudler/LocalAI) 可用：把官方模型库、后端库、插件（add-on）注册表
转换成国内可下载的版本，并提供一键切换脚本。

## 目录结构

| 路径 | 作用 |
| --- | --- |
| `config.yaml` | 唯一配置入口：上游地址、GitHub 代理、hf-mirror、ModelScope 开关、OCI registry 映射、发布仓库/分支。 |
| `scripts/generate.py` | 生成器：拉取官方索引 → 改写 URL / 内联模型基础配置 → 写入 `dist/` 与 `cache/modelscope-matches.json`。 |
| `scripts/apply_sources.py` | 通过 LocalAI 的 `/api/library/sources` 把运行中的实例切到本仓库索引（禁用默认源、添加带 mirrors 的 `localai-cn-*` 源）。 |
| `scripts/probe_proxies.py` | 读取 `github.proxy_nodes_urls`（如 `https://hubp.tbedu.top/nodes.json`）并测速，输出排序后的 `github.proxies` 配置。 |
| `dist/` | **生成产物，不要手改**。`gallery/` 与 `library/` 两套格式的 models/backends 索引、`addons/index.yaml`、`localai-cn-sources.json`、`localai-cn.env`、`docker-compose.override.yaml`、`report.json`。 |
| `cache/modelscope-matches.json` | ModelScope 匹配决策缓存（含已匹配 URL 与未命中记录），提交进仓库让 CI 只查新增文件。 |
| `tests/` | 标准库 `unittest`，不依赖网络。 |
| `.github/workflows/` | `ci.yml`（测试 + 离线校验）、`refresh.yml`（每日刷新并提交 `dist/` 与缓存）。 |

## 常用命令

```bash
pip install -r requirements.txt
python scripts/generate.py                 # 增量刷新（用缓存）
python scripts/generate.py --refresh-cache # 重新检查所有 ModelScope 映射
python scripts/generate.py --no-modelscope # 不查 ModelScope，HF 文件全部走 hf-mirror
python scripts/generate.py --validate-only # 离线校验 dist/
python -m unittest discover -s tests -v
python scripts/apply_sources.py --url http://localhost:6547
python scripts/probe_proxies.py
```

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
  `github.proxies[0]` 前缀；信息性链接（`urls`、`icon`、描述里的链接）不改写。
- **OCI 镜像走 DaoCloud 白名单过滤**：`oci.registry_mirrors` 默认映射到 DaoCloud
  （`quay.io → quay.m.daocloud.io`、`docker.io → docker.m.daocloud.io`），并用 `oci.allowlist_url`
  拉取 DaoCloud `allows.txt`（精确 / `*` 单段 / `**` 任意段）。只有白名单命中的镜像才替换 registry host，
  未命中保持原地址（避免 403 破坏安装）；白名单拉取失败时不做任何改写。保留 digest 与 policy 不变。
  截至 2026-12-18 白名单已包含 `docker.io/localai/localai`、`quay.io/go-skynet/local-ai-backends|addons`、
  `docker.io/localai/localai-backends`（DaoCloud#46529），后端/插件索引全部改写。
  `allowlist_url` 用 raw URL（`upstream_candidates` 对 raw 先走 GitHub 代理，jsDelivr 只作回退，避免分支缓存滞后）。
- **`cache/modelscope-matches.json` 是决策缓存**：未命中的 key 默认 30 天后再查
  （`modelscope.recheck_after_days`）；`--refresh-cache` 强制全部重查。
- `cache/modelscope-repos.json` 是本机文件列表缓存，已 gitignore，不要提交。
- 文本文件统一 LF；`README.md` 用中文，结构图用 mermaid。
- 安全边界：本仓库不修改模型/后端的 sha256/digest/policy 字段；add-on 索引的镜像只是原样搬运并可选替换
  registry host，签名策略字段保留。第三方 GitHub 代理是中间人，详见 README 的安全说明。
