---
sidebar_position: 1
slug: /intro
title: 项目简介
---

# 项目简介

`localai-cn-sources` 让 [LocalAI](https://github.com/mudler/LocalAI) 在中国大陆网络环境下尽可能可用：把官方的**模型库、后端库、附加组件（add-on）注册表、插件（plugin）marketplace**转换成国内可下载的版本，并提供一个 LocalAI 插件一键切换。

`dist/` 里的索引由 `scripts/generate.py` 从官方索引自动生成（每日 CI 刷新），不是手工维护的 YAML。官方模型库有 2000+ 条目、4700+ 个文件，生成器 + 决策缓存 + CI 才能在跟随上游的同时，把「哪些文件在 ModelScope 上有同 sha256 的副本」这类昂贵查询缓存下来。

## 先分清：附加组件和插件

LocalAI 里的「附加组件」和「插件」不是同一个东西，注册表、API、安装机制都不同，本项目两套都处理：

| | 附加组件 add-on | 插件 plugin |
| --- | --- | --- |
| 本质 | OCI 容器镜像包，提供实际功能/工具 | Claude Code plugin format 的 skills / commands |
| 官方注册表 | `addons-index.yaml`（随 release 发布） | `plugins/.claude-plugin/marketplace.json` |
| 管理 API | `/api/library/sources` | `/api/plugins/marketplaces` |
| 安装机制 | 拉 OCI artifact，按索引里的 digest / policy 校验 | pinned sparse git clone 到指定 SHA，review 文件后安装 |
| 本仓库产物 | `dist/addons/index.yaml` | `dist/plugins/marketplace.json` |
| 国内化方式 | registry host → DaoCloud | `source.url` → GitHub 代理 |

## 覆盖的扩展点

| 扩展点 | 官方位置 | 本仓库处理 |
| --- | --- | --- |
| 模型画廊索引（gallery，v5.2 默认启用） | `https://index.localai.io/models` | `dist/gallery/models/index.yaml` |
| 模型库索引（library，master 默认启用） | `raw.githubusercontent.com/mudler/LocalAI/master/gallery/models/index.yaml` | `dist/library/models/index.yaml` |
| 后端画廊索引（gallery） | `https://index.localai.io/backends` | `dist/gallery/backends/index.yaml` |
| 后端库索引（library） | `raw.githubusercontent.com/mudler/LocalAI/master/gallery/backends/index.yaml` | `dist/library/backends/index.yaml` |
| 附加组件注册表 | `github.com/mudler/LocalAI/releases/download/v5.2.0/addons-index.yaml` | `dist/addons/index.yaml` |
| 插件 marketplace | `raw.githubusercontent.com/mudler/LocalAI/v5.2.0/plugins/.claude-plugin/marketplace.json` | `dist/plugins/marketplace.json` |
| 模型条目里的基础配置 | GitHub raw（57 个文件） | 内联进索引（`config_file` / `model.configFile`） |
| 模型文件 | `huggingface.co/...`、`huggingface://...` | 优先 ModelScope（sha256 一致），否则 `hf-mirror.com` |
| GitHub 资源下载 | `github.com/.../releases/download/...`、`raw.githubusercontent.com/...` | 加可配置代理前缀（默认 `https://gh-proxy.com/`） |
| LocalAI 自身识别 HuggingFace 镜像 | `HF_ENDPOINT` | 生成配置里设 `HF_ENDPOINT=https://hf-mirror.com` |
| 后端 / 附加组件 OCI 镜像 | `quay.io/go-skynet/local-ai-backends:*`、`quay.io/go-skynet/local-ai-addons:*` | 映射到 DaoCloud，按白名单过滤 |

## 下一步

- [安装与切换](./installation.md)：安装「LocalAI 国内源」插件并一键切换。
- [使用插件](./using.md)：状态列表、格式选择、恢复官方源。
