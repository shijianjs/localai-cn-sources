---
sidebar_position: 2
title: 架构与转换规则
---

# 架构与转换规则

## 转换流程

```mermaid
flowchart LR
  A[官方 models gallery] --> T[generate.py]
  B[官方 models library] --> T
  C[官方 backends gallery] --> T
  D[官方 backends library] --> T
  E[官方 addons index] --> T
  G[官方 plugin marketplace] --> T
  F[57 个模型基础配置 yaml] --> T
  M[ModelScope API<br/>sha256 匹配 + 缓存] --> T
  T --> O1[dist/gallery/models]
  T --> O2[dist/library/models]
  T --> O3[dist/gallery/backends]
  T --> O4[dist/library/backends]
  T --> O5[dist/addons]
  T --> O7[dist/plugins/marketplace.json]
  T --> O6[localai-cn-sources.json<br/>localai-cn.env<br/>docker-compose.override.yaml]
```

## 转换规则

### 1. 模型基础配置内联

把 `github:mudler/LocalAI/gallery/qwen3.yaml@master` 这类引用解析后下载，取出里面的 `config_file` YAML 内容，直接写进索引条目的 `config_file`（library 格式为 `model.configFile`），并删掉 `url`。`virtual.yaml` 只有 `name/description/license`，LocalAI 自己也会在 `url` 缺失时用条目元数据补齐，所以直接删掉。少数无法解析的配置（目前只有 `command-r.yaml`）回退成「代理前缀 + raw URL」。这样列表和安装都不再依赖 GitHub 拉配置。

### 2. HuggingFace 文件

解析出 `owner/repo/path/rev`，用条目里的 `sha256` 去 ModelScope 查：

- 先查同名仓库 `owner/repo` 的递归文件列表；文件路径和 sha256 都匹配优先；路径不同但 sha256 相同也接受；
- 同名仓库不存在或缺少文件时，用 ModelScope 搜索接口按仓库名找精确同名候选（例如 `AI-ModelScope/<repo>`）；
- 命中则写成 `https://modelscope.cn/models/<ms-owner>/<ms-repo>/resolve/<commit>/<path>`（固定 commit）；
- 未命中（或条目没有 sha256）则改写为 `https://hf-mirror.com/<owner>/<repo>/resolve/<rev>/<path>`；
- 决策缓存写入 `cache/modelscope-matches.json`；未命中的条目默认 30 天后再查，`--refresh-cache` 强制全查。

### 3. GitHub 资源下载

`files[].uri` 里指向 `github.com/.../releases/download/...` 或 `raw.githubusercontent.com/...` 的地址加 `github.proxies[0]` 前缀。信息性链接（`urls`、`icon`、描述）不改写。

### 4. 后端 / 附加组件 OCI 镜像

默认配置 DaoCloud 映射（`quay.io → quay.m.daocloud.io`、`docker.io → docker.m.daocloud.io`），并用 `oci.allowlist_url` 读取 DaoCloud 的 `allows.txt` 做白名单过滤（精确匹配、`*` 不跨 `/`、`**` 跨 `/`）。只有白名单命中的镜像才替换 registry host，**digest、policy 字段不动**；未命中的保持原地址，避免 DaoCloud 返回 403 把后端/附加组件安装弄坏。白名单拉取失败时也保持原地址（fail-safe）。

注意：后端 gallery 的原始 URI 是**无 scheme** 的 `quay.io/...`。LocalAI 的下载器只硬编码识别 `quay.io` / `ghcr.io` / `docker.io` 这几个裸 host；直接换成 `quay.m.daocloud.io` 会被当成普通 HTTP URL，报 `unsupported protocol scheme ""`。所以生成器对无 scheme 的镜像引用统一加 `oci://` 前缀（LocalAI 会剥掉该前缀再交给 registry 客户端）。

### 5. 插件 marketplace

读取上游 `marketplace.json`，只给 `plugins[].source.url` 中指向 GitHub 的地址加 `github.proxies[0]` 前缀；`sha`、`path`、`source: git-subdir` 全部原样保留，所以仍是 pinned 到具体 commit 的 sparse clone。

## 两套索引格式

LocalAI v5.2 release 默认读 gallery 格式（`index.localai.io/models|backends`），master / 后续版本读 library 格式（`gallery/models|backends/index.yaml`）。两种都生成：

| 文件 | 用途 |
| --- | --- |
| `dist/gallery/models/index.yaml`、`dist/gallery/backends/index.yaml` | LocalAI v5.2 默认 gallery 格式 |
| `dist/library/models/index.yaml`、`dist/library/backends/index.yaml` | LocalAI master / library 格式 |
| `dist/addons/index.yaml` | 镜像后的附加组件注册表 |
| `dist/plugins/marketplace.json` | 镜像后的插件 marketplace |
| `dist/localai-cn-sources.json` | 全部源定义、镜像、上游信息与统计 |
| `dist/localai-cn.env`、`dist/docker-compose.override.yaml` | 环境变量 / compose override |
| `dist/report.json` | 本次生成统计 |

用户自加的 backend 源只有在 **gallery 格式**下才会被 LocalAI 后端画廊读取（library 格式的 backend 源只被 add-on catalog 使用），所以切换插件里两种模式下后端源都用 gallery 格式；`dist/library/backends/index.yaml` 仍会生成，供默认后端库 / 需要 library 索引的场景使用。
