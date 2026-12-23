---
sidebar_position: 4
title: 验证记录
---

# 验证记录

下面列出本项目实际跑通的端到端验证里程碑。

## 插件端到端（Playwright + 运行中 LocalAI）

- 安装 `cn-sources` 插件（generation 2）后打开 `/app/addons/cn-sources/setup`。
- 点击「一键切换国内源」：等待 `/api/library/sources` 刷新完成，状态徽章显示「国内镜像已启用」，操作日志无报错（`errors: []`）。
- 点击「恢复官方默认源」：恢复后状态徽章回到「当前为官方源」，官方默认源完整保留。
- 状态判定按 `default` 标记与固定官方 ID 列表区分「官方源 / 其他」，第三方用户源不会造成「混合状态」误判。
- 索引格式自动检测按当前启用的官方源判断 LocalAI 默认读取 gallery 还是 library。

## 插件 UI

- 单一 shadow root + `adoptedStyleSheets`，`<ish-*>` 语义标签，`<iconify-icon>` 图标，纯中文界面。
- 状态徽章、格式选择、保留官方源勾选、一键切换/恢复、源状态列表、操作日志、说明与链接。

## 测试与构建

```bash
python -m unittest discover -s tests -v   # 索引生成单测
python scripts/generate.py --validate-only
cd addons/cn-sources/ui && npm run typecheck && npm run build
cd docs && npm ci && npm run typecheck && npm run build
```

## 本地安装注意事项

- 若 LocalAI 以 `no_auth` 模式运行，安装插件前需临时允许 Add-on host UI grants（详见 `scripts/install_addon.py`），安装后恢复配置。
- Windows Git Bash 下 `scripts/build_addon.sh` 用 `cygpath -m` 转换 Docker 构建上下文路径，避免 `/s/...` 路径无法识别。
