---
sidebar_position: 3
title: 构建与发版
---

# 构建与发版

发版完全由 GitHub Actions 使用内置 `GITHUB_TOKEN` 完成，不需要个人 PAT。推送 `v*` tag 会触发插件发布；推送 `main` 会触发文档站部署与每日索引刷新。

## 插件发布 — `.github/workflows/addon.yml`

`permissions: contents: write`。在推送 `v*` tag（或手动触发）时执行：

1. 在 `addons/cn-sources/ui` 中运行 `npm ci`、`npm run typecheck`、`npm run build`，产出浏览器 UI bundle。
2. Checkout `mudler/LocalAI` 指定 commit 作为 Go 构建上下文（`pkg/addons/sdk/idle` 来源）。
3. `docker build --build-context "localai=localai-src" -f addons/cn-sources/Dockerfile --output type=local,dest=addons/cn-sources/dist` 产出 Linux/amd64 的 `cn-sources` 可执行文件。
4. `python scripts/package_addon.py` 打包 `release/cn-sources-<version>-linux-amd64.zip`，内含 LocalAI 必需的 `zip-manifest.json`。
5. `python scripts/generate_addon_index.py` 按 zip 的 sha256 生成 `release/addons-index.yaml`，artifact 默认走 `gh-proxy.com` 加速。
6. `gh release create "$TAG"` 并 `gh release upload` zip 与 `addons-index.yaml`。

用户把该 Release 的 `addons-index.yaml` URL 注册为 `addon` library source，即可从 LocalAI 附加组件目录一键安装「LocalAI 国内源」，**全程不需要在本地跑 Python 或编译代码**。

## 文档站 — `.github/workflows/DeployDocs.yml`

`permissions: pages: write, id-token: write`。推送 `main` 时构建 `docs/` 下的 Docusaurus 站点并发布到 GitHub Pages。`url` 与 `baseUrl` 由 `actions/configure-pages` 注入；站点只有中文版（`zh-Hans`），本地 lunr 搜索索引，无需 Algolia。

一次性设置：仓库 Settings → Pages → Build and deployment → Source：**GitHub Actions**。

## 索引刷新 — `.github/workflows/refresh.yml`

每日定时运行 `scripts/generate.py`，用决策缓存增量刷新 `dist/`（模型库、后端库、附加组件、插件 marketplace 四套索引）并提交回 `main`。

## 本地构建与校验

```bash
# 校验生成产物与单测
python scripts/generate.py --validate-only
python -m unittest discover -s tests -v

# 本地构建插件（UI + Go 可执行文件 + zip）
bash scripts/build_addon.sh
python scripts/generate_addon_index.py

# 本地安装到运行中的 LocalAI
python scripts/install_addon.py --url http://localhost:6547

# 本地预览文档站
cd docs && npm ci && npm run typecheck && npm run build
```

`release/` 下的 zip 与 `addons-index.yaml` 是本地构建产物（整目录已被 `.gitignore` 忽略），正式发布的资产挂在 GitHub Release 上。
