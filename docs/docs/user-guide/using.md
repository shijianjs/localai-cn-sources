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

下方是按类别分组的**源卡片**，分为「模型」「推理引擎」「附加组件」「插件 marketplace」四组：

- 每张卡片以**源的名称**为标题，旁边有信息图标（悬停展示该源的介绍、格式与备用镜像数），右上角是**启用开关**（可直接启用/停用，调用 `/api/library/sources/{id}/enable|disable` 或 `/api/plugins/marketplaces/{id}`）。
- 正文是若干 tag：启用状态（已启用 / 已停用）、归属（国内 / 官方 / 其他）、索引格式（gallery / library），以及 **URL tag**（悬停显示完整地址，点击在新标签页打开）。
- 组内排序为**官方在前、对应国内源紧随其后、同类其他源再之后**，方便对照官方与镜像。

操作步骤与结果会输出到日志面板。

## 注意事项

- 切换模型/后端源后必须**重启 LocalAI**；附加组件目录与插件 marketplace 可即时刷新。
- 插件 marketplace 的 `inspect` / `install` 需要 LocalAI 容器内有 `git`。LocalAI v5.2.0 官方镜像未自带，可用仓库里的 `docker/Dockerfile.localai-with-git` 补一个。
- 本插件只调用 LocalAI 自带 API，不修改模型/后端的 sha256、digest、policy 字段。
