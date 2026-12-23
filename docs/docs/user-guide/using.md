---
sidebar_position: 3
title: 使用插件
---

# 使用插件

打开 `http://localhost:6547/app/addons/cn-sources/setup`。页面只有一个「切换国内源」区域：

- **状态徽章**：右上角显示当前状态——「国内镜像已启用」「当前为官方源」或「混合状态」。
- **索引格式**：`自动检测（推荐）` / `gallery 格式` / `library 格式`。自动检测会按当前启用的官方源判断当前 LocalAI 构建默认读哪种格式。
- **保留官方附加组件与插件源**：勾选后不替换官方 add-on 源、也不禁用官方插件 marketplace（对应脚本的 `--keep-official`）。
- **一键切换国内源**：停用官方默认源，添加带 mirrors 的 `localai-cn-*` 源，并把插件 marketplace 切到 `localai-cn`。
- **刷新状态**：重新读取 `/api/library/sources` 与 `/api/plugins/marketplaces`。
- **恢复官方默认源**：停用国内源并重新启用官方默认源与官方插件 marketplace。

下方状态列表按「模型 / 后端 / 附加组件 source」和「插件 marketplace」分组，每行显示启用状态、归属标签（国内 / 官方 / 其他）、类型、ID 与 URL。操作步骤与结果会输出到日志面板。

## 注意事项

- 切换模型/后端源后必须**重启 LocalAI**；附加组件目录与插件 marketplace 可即时刷新。
- 插件 marketplace 的 `inspect` / `install` 需要 LocalAI 容器内有 `git`。LocalAI v5.2.0 官方镜像未自带，可用仓库里的 `docker/Dockerfile.localai-with-git` 补一个。
- 本插件只调用 LocalAI 自带 API，不修改模型/后端的 sha256、digest、policy 字段。
