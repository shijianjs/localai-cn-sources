---
sidebar_position: 1
title: 快速开始
---

# 快速开始

## 目录结构

```text
config.yaml                 唯一配置入口：上游地址、代理、hf-mirror、ModelScope、OCI 映射
scripts/generate.py         生成器：拉取官方索引 → 改写 URL / 内联模型配置 → 写入 dist/ 与缓存
scripts/apply_sources.py    命令行切换 LocalAI 源（插件的前身，仍保留）
scripts/probe_proxies.py    代理节点发现与测速
scripts/package_addon.py    打包「LocalAI 国内源」插件 zip
scripts/install_addon.py    安装插件到运行中的 LocalAI
scripts/generate_addon_index.py  生成插件 addons-index.yaml
scripts/build_addon.sh      一键构建插件（UI + Go 可执行文件 + zip）
addons/cn-sources/          「LocalAI 国内源」插件（Go idle 可执行文件 + 原生 DOM UI）
dist/                       生成产物（提交进仓库，每日 CI 刷新）
cache/                      ModelScope 匹配决策缓存
docs/                       文档站（Docusaurus，中文）
docker/                     给缺少 git 的 LocalAI v5.2.0 镜像补 git 的 Dockerfile
tests/                      Python 标准库 unittest
```

## 生成索引

```bash
pip install -r requirements.txt
python scripts/generate.py                  # 增量刷新
python scripts/generate.py --refresh-cache  # 忽略缓存重查 ModelScope（较慢）
python scripts/generate.py --no-modelscope  # 只走 hf-mirror
python scripts/generate.py --validate-only  # 离线校验 dist/
python -m unittest discover -s tests -v
```

## 构建与安装插件

```bash
bash scripts/build_addon.sh                 # UI bundle + Docker 构建 Go 可执行文件 + 打包 zip
python scripts/install_addon.py --url http://localhost:6547
```

插件页面在 `http://localhost:6547/app/addons/cn-sources/setup`。

## 本地调试插件 UI

```bash
cd addons/cn-sources/ui
npm ci
npm run typecheck
npm run build
```
