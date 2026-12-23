---
sidebar_position: 2
title: 安装与切换
---

# 安装与切换

## 1. 安装「LocalAI 国内源」插件

插件 ID 为 `cn-sources`，提供两种安装方式，都不需要在本地跑 Python 脚本。

**方式 A：从 Release zip 安装（最简单）**

1. 打开[最新 Release](https://github.com/shijianjs/localai-cn-sources/releases/latest)，下载 `cn-sources-{{EXTENSION_VERSION}}-linux-amd64.zip`。
2. 在 LocalAI 打开「附加组件 → 从文件安装」，上传该 zip。
3. 安装完成后打开 `http://localhost:6547/app/addons/cn-sources/setup`。

**方式 B：从注册表 URL 安装（方便升级）**

把下面的索引 URL 注册为 `addon` 类型的 library source，然后在「附加组件」目录里安装「LocalAI 国内源」：

```text
https://gh-proxy.com/https://github.com/shijianjs/localai-cn-sources/releases/latest/download/addons-index.yaml
```

索引按 zip 的 SHA256 固定，升级时自动校验。

命令行安装（对运行中的 LocalAI）：

```bash
python scripts/install_addon.py --url http://localhost:6547
# 或指定 zip：
python scripts/install_addon.py --zip release/cn-sources-{{EXTENSION_VERSION}}-linux-amd64.zip
```

若 LocalAI 未开启登录、并因 `no_auth` 拒绝安装插件，临时加 `LOCALAI_ADDON_HOST_UI_GRANTS_WITHOUT_AUTH=true` 启动，装好后再去掉该变量重启。

## 2. 一键切换国内源

打开 `http://localhost:6547/app/addons/cn-sources/setup`：

1. **索引格式**保持「自动检测（推荐）」：LocalAI v5.2 默认读 gallery 格式，master / 新版本默认读 library 格式，插件会按当前启用的官方源自动判断。
2. 点 **一键切换国内源**：插件会调用 `/api/library/sources` 停用官方默认源、添加带 mirrors 的 `localai-cn-*` 源，并调用 `/api/plugins/marketplaces` 把插件 marketplace 切到 `localai-cn`。
3. **重启 LocalAI**（例如 `docker compose restart localai`）。模型库与后端库列表在启动时读取，必须重启；附加组件目录与插件 marketplace 即时生效。

> 若 LocalAI 容器内访问官方源较慢，第一次读取状态或切换时接口可能等待十几秒（LocalAI 会顺带刷新一次源），属正常现象。

## 3. 验证

重启后检查：

```bash
curl http://localhost:6547/models/galleries
curl http://localhost:6547/models/available | head -c 500
curl http://localhost:6547/backends/galleries
curl http://localhost:6547/backends/available | head -c 500
curl http://localhost:6547/api/library/sources
curl http://localhost:6547/api/plugins/marketplaces
```

首次列表需要经代理拉取约 4MB 索引，稍等几秒。

## 切换后会添加哪些源

| 源 ID | 类型 | 内容 |
| --- | --- | --- |
| `localai-cn-models` | model（gallery） | `dist/gallery/models/index.yaml`（gallery 模式） |
| `localai-cn-models-library` | model（library） | `dist/library/models/index.yaml`（library 模式） |
| `localai-cn-backends` | backend（gallery） | `dist/gallery/backends/index.yaml` |
| `localai-cn-addons` | addon | `dist/addons/index.yaml` |

| 插件 marketplace ID | 内容 |
| --- | --- |
| `localai-cn` | `dist/plugins/marketplace.json`（`/api/plugins/marketplaces`，不是 library source） |

每个源都带 `mirrors`（fastgit / jsDelivr / raw 直连），主 URL 走 gh-proxy。插件会把默认的 `localai`、`localai-backends`、`official`、`official-models`、`official-backends` 停用，并禁用官方插件 marketplace `localai`。

## 恢复官方默认源

插件页面的「恢复官方默认源」会停用所有 `localai-cn-*` 源，并按当前构建格式重新启用官方默认源与官方插件 marketplace。

## 命令行等价操作（可选）

插件底层调用的就是 LocalAI 自带接口，原来的 Python 脚本仍然保留：

```bash
python scripts/apply_sources.py --url http://localhost:6547
# 应用后需要重启 LocalAI
```

其它参数：

- `--format auto|gallery|library`：模型索引用哪种格式，默认 `auto`。
- `--keep-official`：保留官方附加组件源和官方插件 marketplace。
- `--dry-run`：只打印将要做的事。

## Docker Compose 环境变量（只切模型/后端画廊）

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

这种方式只替换画廊列表，不处理 add-on 源；不要和插件/脚本方式混用。
