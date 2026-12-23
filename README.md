<div align="center">
  <img src=".idea/icon.svg" alt="localai-cn-sources" width="120" />
</div>

# localai-cn-sources

让 [LocalAI](https://github.com/mudler/LocalAI) 在中国大陆网络环境下尽可能可用：把官方的**模型库、后端库、附加组件（add-on）注册表、插件（plugin）marketplace**转换成国内可下载的索引，并提供一个 LocalAI 插件一键切换，**无需在本地跑 Python 脚本**。

`dist/` 由 `scripts/generate.py` 从官方索引自动生成（每日 CI 刷新），不是手工维护的 YAML。官方模型库有 2000+ 条目、4700+ 个文件，生成器 + 决策缓存 + CI 才能在跟随上游的同时，把「哪些文件在 ModelScope 上有同 sha256 副本」这类昂贵查询缓存下来。

## 能做什么

安装「LocalAI 国内源」插件后，在插件页面点一下即可把 LocalAI 的四类资源源切换到国内镜像：

- **模型库 / 后端库**：优先 ModelScope（sha256 校验一致）与 DaoCloud OCI 镜像，回退 `hf-mirror.com` / GitHub 代理；
- **附加组件与插件 marketplace**：OCI 镜像与 git 源走国内镜像；
- 保留官方源、自动检测 gallery / library 格式、一键恢复官方默认源；
- 全程在 LocalAI 界面里完成，不需要本地编译或跑脚本。

## 快速开始

1. **装插件**：从 [GitHub Release](https://github.com/shijianjs/localai-cn-sources/releases/latest) 下载预编译的 `cn-sources-0.1.1-linux-amd64.zip`，在 LocalAI「附加组件 → 从文件安装」上传；或把插件索引 URL
   `https://gh-proxy.com/https://github.com/shijianjs/localai-cn-sources/releases/latest/download/addons-index.yaml`
   注册为 addon library source 后从目录一键安装。
2. **切换国内源**：打开 [http://localhost:6547/app/addons/cn-sources/setup](http://localhost:6547/app/addons/cn-sources/setup)，确认格式与选项后点「一键切换国内源」，然后重启 LocalAI。
3. **恢复**：需要时点「恢复官方默认源」即可回到官方索引。

完整步骤见[用户文档](https://shijianjs.github.io/localai-cn-sources/docs/user-guide/installation)。

## 文档

- [用户文档](https://shijianjs.github.io/localai-cn-sources/docs/intro) — 项目简介、安装与切换、使用插件
- [开发指南](https://shijianjs.github.io/localai-cn-sources/docs/development/quick-start) — 目录结构、架构与转换规则、构建与发版、验证记录

## 相关链接

- 推理插件示例：[localai-unlimited-svg](https://github.com/shijianjs/localai-unlimited-svg)（Unlimited-SVG 图片转 SVG，国内/国外双版本注册表）
- [LocalAI](https://github.com/mudler/LocalAI)

## License

MIT
