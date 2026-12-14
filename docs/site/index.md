# ChatGlance：从场景开始

主站可选择带 ChatLogin 的 [Python 个人工作台](workbench.md)，自定义页面、查看订阅与只读 Server。也可使用 Go Glance 仪表盘，由 ChatGlance 生成项目、服务器、站点与订阅页面。

<div class="grid cards" markdown>

-   :material-account-key-outline: **同一网址，访客可读与登录后完整视图**

    ---

    从 [项目与访问](projects.md) 了解 `public: true`、`authenticated-columns` 和同一路径 `/projects` 的权限边界。候选配置**不是**上线命令。

-   :material-rocket-launch-outline: **新建可定制的站点**

    ---

    [快速开始](quickstart.md) 从受控的 Glance 配置、合成数据和候选校验开始；不会安装服务或发布文件。

-   :material-refresh: **刷新已有页面**

    ---

    [刷新与运行](operations.md) 解释手动只读、定时计划、数据回退和服务生命周期的分界。

-   :material-console: **查命令和责任边界**

    ---

    [分段 CLI 索引](cli.md) 按访问、项目、刷新和运行分组；[架构与能力](architecture.md) 说明源代码与运行时各自负责什么。

</div>

!!! warning "Go 部署所需的 Glance 能力"
    官方 Glance v0.8.5 **没有**这里所需的 `public` 页面和 `authenticated-columns` 服务端会话选择。使用单独审查的 ChatArch/glance 维护版二进制、显式归档 SHA256 与精确 `--version`（优先 0.2.0，不依赖新 Go 特性时可用维护版 0.1.0）；不能假设发布页一定有校验文件。安装 Python 包不会自动替换运行中的 Go 服务；切换前验证配置、匿名访问、登录和登出。

按 [快速开始](quickstart.md) 选择操作路径；服务部署和回滚边界见 [刷新与运行](operations.md)。
