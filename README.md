<div align="center">
    <a href="https://pypi.python.org/pypi/ChatGlance">
        <img src="https://img.shields.io/pypi/v/ChatGlance.svg" alt="PyPI version" />
    </a>
    <a href="https://github.com/ChatArch/ChatGlance/actions/workflows/ci.yml">
        <img src="https://github.com/ChatArch/ChatGlance/actions/workflows/ci.yml/badge.svg" alt="Tests" />
    </a>
</div>

<div align="center">

[English](README.en.md) | [简体中文](README.md)
</div>

[文档站](https://arch.gh.wzhecnu.cn/ChatGlance/) · [源码文档](docs/site/index.md) · [更新记录](CHANGELOG.md)

# ChatGlance

ChatGlance 为个人工作台和 Glance 仪表盘采集项目、服务器、站点与订阅快照。主站可启用带 ChatLogin 的 Python 工作台，登录后自定义页面与组件。访客只能看到公开项目和公开书签。已有 Go 站点和独立实例可沿用原部署。

## 安装个人工作台

在主站的 Python 3.10 或更新环境中安装。只需工作台时选 `ChatGlance[web]`。下面的命令同时安装只读 Server 所需的 ChatServe 0.2.2 或兼容的 0.2.x 版本。

```bash
python -m pip install 'ChatGlance[web,server]==0.5.7'
chatglance --version
chatglance --tree
```

按[工作台部署说明](docs/site/workbench.md)设置 ChatEnv、`config/workbench.json` 和访问来源。运行 `chatglance runtime check` 验证，再用 `chatglance runtime serve` 启动。工作台直接读取快照，刷新数据后无需重启。

- 项目页可按 GitHub 组织筛选。配置[仓库分类与标签](docs/site/workbench.md)后，可搜索用途、筛选标签及查看占位项目。站点状态可来自远端 Gatus。Server 共用现有服务器快照，提供只读的资源、任务和日志视图。
- 登录后可在[订阅账号](docs/site/workbench.md#google-ai)首行查看 Google AI 个人套餐与 Antigravity 额度。仅在主站配置后启用。
- 在订阅详情页按赠金、Codex 账号、模型限额或网络流量查看。账号可以只看异常，输入模型名可以搜索折叠的免费模型。
- 登录后可单独查看 Gemini Ultra 开发者赠金的所属月份、到期日和应用状态。赠金卡不提供可用余额。
- 主站订阅页可通过 ChatBrowser 查看 Gemini API 免费层各模型过去 1 天的峰值与上限。配置见[工作台](docs/site/workbench.md)。ChatGlance 无需读取 Gemini 密钥。
- 主站登录后的订阅页可显示 Azure for Students、ChatGPT Pro API 额度与 XMRth 流量。`chatclash-xmrth` 通过 SSH 只读获取摘要和每日签到回执，超过 90 分钟提示过期。登录和签到由远端 ChatClash 负责。来源示例见[资源配置](examples/resource-subscriptions.example.yml)。

## 重置判据与人工开关

订阅卡片默认折叠重置卡信息，预测只在居中小窗中显示。每个账号只有一个“自动用卡”开关，并纳入同一执行清单与暂停/等待/就绪状态；继承网站字体和配色。开启须明确确认。登录后的控制小窗提供独立的“检查并用卡”与“强制用一张卡”，后者须单独确认且不修改自动策略；详见 [重置控制](docs/reset-controls.md)。

## CRS 托管订阅（0.1.13）

可显式选择包含专用管理 Key 的 CRS 配置与固定账号映射，让订阅采集只调用 CRS 服务、上游 OAuth 留在服务端。该模式需要配套原生 CRS API 和 ChatCRS 0.3.5 或更新的兼容客户端；缺配置/能力/权限时不会回退到本地 OAuth，旧模式不被自动切换。手动刷新仍不消费。配置与迁移边界见 [Codex 重置策略](docs/codex-reset-policy.md)。

## 多账号跟踪订阅（0.4.0）

ChatEnv 可以保存多个 CRS 命名 profile；每条跟踪记录现在独立绑定 `crs_profile + account_id`，不再要求所有账号共用同一把 Key。先通过 ChatCRS/CRS 管理面准备受限的命名 profile，再用原生命令管理跟踪：

```bash
# 默认只预览，--execute 才保存；新账号自动用卡默认关闭
chatglance account-limits subscriptions add work --crs-profile reader-work --account-id account-01
chatglance account-limits subscriptions add work --crs-profile reader-work --account-id account-01 --execute
chatglance account-limits subscriptions list --json-output
chatglance account-limits subscriptions disable work --execute
chatglance account-limits subscriptions enable work --execute
chatglance account-limits subscriptions remove work --execute
```

typed `CHATGLANCE_ACCOUNT_LIMITS_SUBSCRIPTIONS` 是显式选择层，不自动扫描 Env 或收编全部远程账号。未配置时兼容旧映射；首次管理写入会迁移旧记录，保留原策略。明确 `{}` 表示停止全部跟踪，不回退旧快照。移除保留身份引用、策略和台账，不撤销 Key；同名不得换绑账号。`subscriptions --env-profile NAME` 可编辑指定 ChatGlance profile 而不全局激活。配置与权限边界见 [运行与验收](docs/site/operations.md#多账号跟踪订阅)。

## 账号级资源订阅卡

主站 runtime 可选 `config/resource-subscriptions.yml`，缺席时沿用原订阅详情行为。此配置只选择只读数据源，不包含密钥；安装 `ChatGlance[aliyun]` 会同时安装阿里云 SDK 和注册 `Aliyun` typed schema 的 ChatTool。Key 只保存在原机 ChatEnv 的命名 `Aliyun` profile，通过 `EnvStore` 读取，不从命令行、脚本或 YAML 中传递明文。示例配置见 [`examples/resource-subscriptions.example.yml`](examples/resource-subscriptions.example.yml)：

```yaml
sources:
  - id: shared-traffic
    type: aliyun-shared-traffic
    enabled: true
    profile: example
```

原生 `chatglance refresh account-limits --no-restart` 会在既有页面和发布锁内查询账号级阿里云公网共享流量包；资源单独配置时无需 CRS 凭据，也不会抓取 Codex 重置日历。命名实例不会继承主站资源卡。资源卡只读，不提供重置或兑换操作。查询使用 HTTPS `business.aliyuncs.com` 的 BssOpenApi 2017-12-14 `QueryResourcePackageInstances`，分页至多 300 条；只识别 `flowpack-` 资源包 ID，不把 CDN/存储包混合计量。空有效包列表不等同未购买。所需 RAM 读取动作是 `bss:DescribeInstances`（`Resource: *`），不是 ECS 权限；[官方 API 文档](https://help.aliyun.com/zh/user-center/developer-reference/api-bssopenapi-2017-12-14-queryresourcepackageinstances)。缺权时当前用量显示未知，若有上次成功快照会同时标明原观测时间和过期缓存。

分页核对完整有效资源包列表后再筛选共享流量包；API 的 `TotalCount`、`PageNum`、`PageSize` 可为数字字符串。只对 `0 Byte` 余量允许与 GB 总量的单位差异（零在任何单位下都是零），非零混合单位仍拒绝，不盲目换算或合计。一个卡片展示各有余额包的独立进度条；API 仍列出的耗尽包只计数提示，不冒充第三个可用进度。失败后的旧用量仅在来源类型及命名 profile 仍相同时保留，且旧记录会重新校验；切换来源或 profile 不会继承另一个账号的用量。

主站登录后的订阅页支持 Azure for Students 和 ChatGPT Pro 的 API 赠金，可与阿里云流量卡同时启用。参照[配置示例](examples/resource-subscriptions.example.yml)启用对应来源，并让 ChatBrowser 每天将[额度快照](docs/infra.md#browser-credit-cards-optional)写入运行目录。工作台下次加载订阅页时就能看到新结果，页面会分别显示采集时间和官方数据截至日期。采集失败或超过 36 小时未成功时，卡片提示原因并保留上次核实的余额。Azure 仍支持人工快照。Pro 的 `monthly_usd` 只标明计划额度，首次成功采集前余额显示为未知。

订阅详情页以账号额度卡为主内容，保留原重置卡折叠区、自动用卡设置弹窗及弹窗内的只读状态刷新，不再渲染占据半屏的官方重置日历。登录后的主页**保留 Glance 原生 Calendar 组件及原位置**：原左右箭头可连续切换任意月份，原周历和当前日期样式不变，只在当月日期上叠加标记。实线表示官方已确认记录，虚线表示账号 7 天额度窗口的**预计自然重置（非官方确认）**；悬停日期可查看来源及账号，官方记录失败时不把预测当作确认。标记数据仅在已登录主页提供，匿名主页不含私有账号。顶部原有订阅栏目已是入口，不额外插入“订阅概览”书签。

## 可选页面的只读实例（0.5.1）

同一安装版 Python 和 Glance Go 二进制可服务多个独立 runtime。先在 ChatEnv 创建显式命名的 ChatGlance profile，其中订阅表绑定已有的逐账号 CRS profile；实例清单只保存 profile 名、启用页面、固定账号标签、监听地址、ChatEnv home、共享二进制路径与所属服务身份，不保存 Key。以下命令默认预览，`--apply` 才写入：

```bash
chatglance runtime instance init --runtime-home "$CHATARCH_HOME/glance-reader" --name reader --env-profile reader --page account-limits --account alpha --host 127.0.0.1 --port 11080 --origin https://reader.example.invalid --glance-bin "$HOME/.local/bin/glance"
chatglance runtime instance init --runtime-home "$CHATARCH_HOME/glance-reader" --name reader --env-profile reader --page account-limits --account alpha --host 127.0.0.1 --port 11080 --origin https://reader.example.invalid --glance-bin "$HOME/.local/bin/glance" --apply
chatglance runtime instance set-login --runtime-home "$CHATARCH_HOME/glance-reader" --username reader@example.invalid --password-stdin --apply
chatglance runtime instance show --runtime-home "$CHATARCH_HOME/glance-reader"
chatglance runtime instance render-launchd --runtime-home "$CHATARCH_HOME/glance-reader"
```

密码由安全标准输入、指定环境变量名或隐藏交互提示提供，不作为命令参数；真实密码作为敏感 `CHATGLANCE_LOGIN_PASSWORD` 与新生成的独立 64 字节会话密钥写入该命名 ChatEnv profile；Go 子进程通过 YAML 标量引用接收密码，由原生 Go 登录逻辑内部生成 bcrypt hash，生成的 YAML 不含密码。`runtime instance configure --page ... --account ... --apply` 可在同一个命名 profile 内重新选择完整页面和已启用账号集合，既能停用也能重新启用；普通 `refresh` 参数不能扩展已保存的集合。实例保留原生 Glance 的 `server.proxied: true` HTTPS 代理登录语境。安装 Go 二进制及 launchd 模板由操作者另行完成。实例刷新仍走 `chatglance refresh --runtime-home ...` 的 JSON 快照 → Glance YAML → 原生 Go 服务链；只采集允许页面和账号，定时调用也不消费重置卡。`runtime controls`、`runtime maintain` 与配置外页面均被拒绝；未选择实例的原站行为不变。详见[部署说明](docs/site/deployment.md)与[运行说明](docs/site/operations.md)。

## Repo 内容

- `src/chatglance/`：项目页、服务器页、网站服务卡片页生成，Glance YAML patch、runtime maintenance、user-level systemd unit 渲染/安装等辅助代码。
- `tests/`：项目页、Disk root-only patch、runtime/systemd、workflow contract 的回归测试。
- `docs/quickstart.md`：新机器快速开始：以 Glance 前端配置为主、`chatglance` CLI 管理为辅的配置路径。
- `docs/cli-tree.md`：由真实 Click registry 生成并由测试锁定的完整/简洁 CLI 树与副作用边界。
- `docs/site-architecture.md`：ChatGlance 作为 Python 包、Glance runtime、生成配置和 runtime 数据脚本之间的边界。
- `docs/projects.md`：`项目` 页展示内容、PyPI-only 版本规则、entrypoint-only 展示规则、actual CLI tree 分类证据和刷新验收清单。
- `docs/infra.md`：Infra/`服务器` 页的配置机制、外部数据生成链路、刷新方式和 cron/timer 模板。
- `docs/refresh-history.md`：逐服务器身份围栏、last-good/current 时间语义、统一刷新 journal schema、轮转与 API/CLI。
- `docs/site/deployment.md`：公共可携带部署指南；机器特有拓扑、密钥与现场验收保留在仓库外。
- `examples/server-inventory.example.yml` / `examples/site-services.example.yml`：可提交的脱敏 inventory 配置示例；真实 inventory 放在 runtime config 目录。
- `chatglance refresh [PAGES]...`：安装包内置的采集、候选校验与发布入口，不依赖源码 checkout 或机器本地业务脚本。
- `chatglance refresh --scheduled`：供现有 timer 调用的显式计划运行方式；保留每账号自动策略和统一锁。
- `README.md` / `README.en.md` / `CHANGELOG.md`：对外/协作入口；避免写入 live auth、token、password hash 或代理凭据。

## 当前能力

- 通过 ChatGH/GitHub 当前数据刷新 repository inventory JSON，生成带 `generated_at` 的 Glance `项目` page；版本展示只看 PyPI，CLI 主表只展示 package entrypoint，Python early/non-early 分类使用 latest PyPI actual CLI tree/help 证据校正，旧 baseline 只保留为 reviewed audit evidence。
- `项目` 页一览表为每个仓库生成原生点击 `详情` 按钮；详情卡片展示项目 description、基础信息、CLI entrypoint、保留 `# comment` 的 brief CLI tree 代码块，以及真实注册的 ChatEnv Env key、说明、敏感标记和默认存在标记；有 ENV 元数据时 CLI/ENV 可点击切换，但不展示任何值。
- 当前 page tabs 固定为：`最近提交`、`PR-issue`、`分类`、`一览表`。
- 支持显式 public/private 项目视图：authenticated 默认视图保留全量清单，只把字面 boolean 标记显示为 `Public`/`Private`，缺失或畸形值显示 `Unknown`；anonymous 渲染边界自行从 full inventory 投影，发布的 allowlist artifact 不包含 private 行、source/CLI/Env/evidence 元数据、private 派生计数或可见性标记。
- 同址可选登录候选：`chatglance access render-single-origin-optional-login --config PRIVATE.yml --inventory FULL.json --output CANDIDATE.yml`，单 Glance 实例同一 `/项目` slug 按会话选择公开/完整列；私有候选文件不可作为 guest asset 发布。详见 [项目与访问](docs/site/projects.md)。
- 同址可选登录需要 ChatArch/glance 维护版：ChatGlance 0.2.0 对应 `chatarch-v0.2.0`，不依赖新 Go 特性时兼容 0.1.0。原版 Glance v0.8.5 不支持这些字段。`runtime install-binary`/`runtime update` 只接受单独审查的本地归档与显式 SHA256/精确维护版版本号；不假设发布页一定有 checksum 文件，也不下载 unchecked latest。启动前校验配置及访客/登录两种身份。
- `chatglance access render-public` 从显式 full config/inventory 生成 public YAML/JSON 候选；public config 只含静态公开首页和项目页，不继承 `auth`、private server、网站服务、订阅详情、服务器页或原首页 runtime widgets。repository/docs/Web 链接必须是外部 HTTPS URL；两个 mode-`0600` 候选在同一个预先存在的非 symlink 目录内 stage、fsync 并成对原子替换，第二个发布失败时回滚第一个。
- `PR-issue` 只显示 PR/Issue 非 0 的仓库，并按 `(PR, Issue, 最近提交)` 降序。
- 生成 config 副本时清理 legacy generated pages：`Projects`、`ChatArch Projects`、`ChatArch Projects List`。
- 为 Glance `server-stats` 写入“只显示有意义磁盘”的 Disk 配置：当前 live 策略始终保留 `/`，只有当 `/home` 是独立挂载点时才加 `/home`；每个可见 mountpoint 都显式写入 `hide: false`，避免 Disk 显示 `n/a`，同时继续隐藏 snap/loop/tmp/overlay。
- 从 Infra inventory YAML 选择 SSH alias，执行只读采集，生成静态 `server-status.json`，再渲染 Glance `服务器`/Infra page。
- `服务器` 页的收起卡片显示 IP/CPU/内存/硬盘/状态；GPU、挂载目录、filtered `lsblk`、安全 `getdevices` 摘要、`Last Reboot` 放在展开详情中。
- inventory 中可选的显式 `server_id`（缺省时由 alias 与受审 target/user/port 确定性派生）共同围栏逐机 last-good；当前离线状态不变，原卡片以可换行、可读时间标注历史硬件值、最后成功与本次尝试。换目标、新机、坏缓存或已移除成员不会凭 alias 复用。
- 手动、定时和浏览器刷新统一写入 runtime 私有 run journal；`runtime history list/show/prune` 提供只读查询及默认 preview 的 age/byte 轮转，不记录异常原文、凭据或整份账号快照。
- 从 reviewed `site-services.yml` 生成 `网站服务` 页卡片：每个服务一张封面图、简介、健康状态、Uptime 详情和 public 跳转按钮；local host 只用于探测/运维配置，不展示在人类页面里。
- 维护 durable runtime：一次性 `runtime maintain` 可原子更新 live config、备份、校验；服务生命周期动作不放在默认 docs 示例里。
- 渲染并安装 user-level systemd units：主服务仍直接启动 upstream Glance Go binary；维护任务是独立 oneshot/timer，不是 Python wrapper。
- 通过 CLI 安装、启用、启动和回读当前 Glance 页面对应的 user service/timer。

## 快速开始

### 托管可携带运行态（0.2.0 候选，发布另行执行）

五层边界：本仓库源码、安装的 ChatGlance wheel、经过校验的 ChatArch/glance Go fork 二进制、ChatArch home 下的运行配置/快照、最后是可选的 OS 薄入口。Go fork 维护可选登录能力；上游原版不保证支持。所有运行入口均来自已安装包，不引用 checkout。示例只绑定 `127.0.0.1`，不注册服务、不采集外部数据、不消费卡，也不自动发布或部署。

```bash
chatglance runtime paths
chatglance runtime init
chatglance runtime install-binary --archive reviewed-glance.tar.gz --sha256 EXPECTED_64_HEX --binary-version chatarch-vX.Y.Z+40_LOWERCASE_HEX
chatglance runtime install --page projects --interval 30min
# 审查后显式执行：runtime install --page projects --apply
chatglance runtime check
# 显式启动：runtime start --runtime-home "$CHATARCH_HOME/glance" --apply
```

`runtime init --runtime-home DIR` 遵循 `CHATARCH_HOME` 并保留已有文件；重复运行 `--with-auth` 遇到旧无登录配置时拒绝，绝不隐式升级。登录需要 typed ChatEnv 的 `CHATGLANCE_LOGIN_USER`（可为 email）、`CHATGLANCE_LOGIN_SECRET`（**严格 base64 解码后 64 bytes**）及 bcrypt `CHATGLANCE_LOGIN_PASSWORD_HASH`。托管登录只信任选定 typed EnvStore profile，忽略继承的登录/索引认证环境；非认证进程配置优先于 typed 默认值。敏感值只进入 Go 子进程环境，不写入 YAML、unit、脚本或 argv。`CHATGLANCE_PROJECTS_OWNER`、`CHATGLANCE_REFRESH_PAGES`、`CHATGLANCE_REFRESH_INTERVAL` 实际提供 owner/页面/定时默认值；`CHATGLANCE_REFRESH_HISTORY_RETENTION_DAYS=30` 与 `CHATGLANCE_REFRESH_HISTORY_MAX_BYTES=268435456` 是非敏感、受校验的 history 默认值。显式 CLI 参数覆盖；不自动用卡。`CHATGLANCE_PUBLIC_ORIGIN`、`CHATGLANCE_CONTROL_HOST=127.0.0.1`、`CHATGLANCE_CONTROL_PORT` 用于可选 controls（需私有 `/account-limits`）；非回环 bind 必须是显式 RFC1918 IPv4。CRS 与 GitHub 继续共享各自既有 resolver。完整安装、目录树、反向代理、托管启停与迁移边界见 [自包含运行指南](docs/site/deployment.md)。

新机器配置类似当前站点时，先看 [快速开始](docs/site/quickstart.md)：它把 `glance.yml` / widgets / HTML/CSS 作为主要前端配置入口，`chatglance` 只负责采集、渲染、校验、备份和替换这些管理动作。

```bash
pip install -e ".[dev]"
chatglance --help
chatglance --version
chatglance --tree
chatglance --tree-brief
python -m pytest -q
python -m build
python -m twine check dist/*
```

## 手动刷新与 CLI 树

要让其他应用读取服务器快照，可在主站的 `config/server-inventory.yml` 的 `page` 下设置 `publish: false`，并在定时命令中显式保留 `servers`。执行 `chatglance refresh servers` 后，主站撤下服务器页，继续更新 JSON 和最后成功记录。默认发布，独立实例沿用自己的页面选择。

私有项目页的「概览」标题旁、服务器状态摘要行右侧各有一个小刷新图标（无独立操作栏目）。点击服务器卡片名称可打开仅编辑该服务器备注的小窗；保存后更新服务器页。公开项目页不显示控件。页面手动刷新不消耗重置卡。

安装包即可刷新已有 runtime，不再要求进入源码目录运行脚本：

```bash
python -m pip install ChatGlance
chatglance refresh
chatglance refresh account-limits
chatglance refresh projects sites
```

- 不指定页面时，只刷新当前 Glance 配置里的生成页；支持 `projects`、`servers`、`sites`、`account-limits`。
- 默认运行目录为有效 ChatArch home 下的 `glance/`，可用 `--runtime-home` 指定已有实例。
- 使用已有 inventory、ChatEnv/当前快照中的账号列表和 GitHub 凭据。不会重新初始化服务、发现新网站或兑换重置卡。
- 手动刷新与定时器共享锁；先采集、生成候选并校验，再备份替换，保留原页面顺序和非生成内容；最多重启一次已有 Glance 用户服务。
- 失败页面保留原产物，成功页继续更新。部分失败/缓存降级返回非零退出码，不把旧值报告成新鲜成功。
- `--no-restart` 只更新产物；`--json-output` 输出含同一 `run_id` 的机器可读结果。服务器离线默认发布真实当前状态，并只在身份一致时保留标旧的 last-good 硬件；需要旧式整页阻止时显式使用 `--no-allow-offline-regression`。
- 项目页默认复用**相同发行版本、包名和命令入口**的 CLI 树证据，避免每次手动刷新都安装所有包；`--actual-cli-tree` 才重新探测当前发行包。

手动与定时刷新都直接调用安装包 CLI。迁移后停用机器本地和源码目录下的旧业务脚本入口；外部仅保留 ChatEnv/密钥、inventory、数据与薄 systemd 配置。手动刷新不改变既有自动重置策略，也不消费卡片；CRS 托管模式由服务端续期上游 OAuth；旧本地 Codex 模式仍由 ChatCRS 的标准 ChatEnv 流程处理。

```bash
chatglance refresh --scheduled --runtime-home "$HOME/.chatarch/glance" --json-output
```

账号请求使用 profile 中的反向代理 Base URL，ChatCRS 忽略所有本地 Proxy；不在刷新命令前调用 `proxy_on`。可用 `--server-inventory`、`--sites-inventory`、`--gatus-db` 和其他采集参数显式选择非敏感配置。只读诊断不要传 `--scheduled`。

网站服务默认省略 `cover_url`，使用内置 SVG，地址标签来自实际 `public_url`；域名与 Uptime 默认入口通过 runtime inventory 或已有 ChatEnv profile 管理，见[网站服务配置](docs/site-services.md)。用原生 `chatglance refresh sites` 刷新，不依赖仓库脚本或图床。

站点 [分段 CLI 索引](docs/site/cli.md) 按操作边界组织；需要完整注册树可见 [CLI 树](docs/cli-tree.md)，或运行 `chatglance --tree` / `chatglance --tree-brief`。

## CLI 示例

生成 detached public config/inventory 候选（只写显式输出，不发布或刷新）：

```bash
mkdir -p playground
chatglance access render-public \
  --config /path/to/full-glance.yml \
  --inventory /path/to/full-projects.json \
  --config-output playground/public-glance.yml \
  --inventory-output playground/public-projects.json
```

刷新 GitHub/ChatGH 当前项目数据：

```bash
chatglance projects collect \
  --owner ChatArch \
  --output ~/.chatarch/glance/data/chatarch-projects.json
```

多组织可用 `chatglance refresh projects --projects-owner ChatArch,OmniCAS --no-restart`。定时刷新可在 ChatEnv 当前配置中设 `CHATGLANCE_PROJECTS_OWNER=ChatArch,OmniCAS`。组织筛选、访客范围和首个组织的 CLI 探测规则见[项目页指南](docs/site/projects.md)。

只生成 `项目` page YAML：

```bash
chatglance projects render-page \
  --data /path/to/chatarch-projects.json \
  --output playground/projects-page.yml
```

把生成页写入一个 Glance config 副本：

```bash
chatglance projects update-config \
  --data /path/to/chatarch-projects.json \
  --config /path/to/glance.yml \
  --output playground/glance.with-projects.yml
```

把 `server-stats` Disk 改成只显示 root 分区，写入 config 副本：

```bash
chatglance disks root-only \
  --config /path/to/glance.yml \
  --output playground/glance.root-disk.yml
```

查看 Infra 配置选中的服务器 aliases：

```bash
chatglance servers candidates \
  --inventory-config ~/.chatarch/glance/config/server-inventory.yml
```

手动刷新 Infra 静态数据和页面 YAML：

```bash
chatglance servers collect \
  --inventory-config ~/.chatarch/glance/config/server-inventory.yml \
  --output ~/.chatarch/glance/data/server-status.json

chatglance servers render-page \
  --inventory-config ~/.chatarch/glance/config/server-inventory.yml \
  --data ~/.chatarch/glance/data/server-status.json \
  --output ~/.chatarch/glance/data/server-page.yml

chatglance servers update-config \
  --inventory-config ~/.chatarch/glance/config/server-inventory.yml \
  --data ~/.chatarch/glance/data/server-status.json \
  --config ~/.chatarch/glance/config/glance.yml \
  --output ~/.chatarch/glance/config/glance.yml.infra-candidate
```

生成网站服务数据、封面图和页面 YAML：

```bash
chatglance sites collect \
  --inventory-config ~/.chatarch/glance/config/site-services.yml \
  --gatus-db ~/.chatarch/uptime-gatus/data/gatus.db \
  --output ~/.chatarch/glance/data/site-services.json

chatglance sites export-covers \
  --data ~/.chatarch/glance/data/site-services.json \
  --output-dir playground/site-covers \
  --public-base-url https://share.public.example.org/chatglance-site-covers/ \
  --updated-data ~/.chatarch/glance/data/site-services.json

chatglance sites render-page \
  --data ~/.chatarch/glance/data/site-services.json \
  --output ~/.chatarch/glance/data/site-services-page.yml

chatglance sites update-config \
  --data ~/.chatarch/glance/data/site-services.json \
  --config ~/.chatarch/glance/config/glance.yml \
  --output ~/.chatarch/glance/config/glance.yml.sites-candidate
```

维护一个 durable Glance runtime（默认 `~/.chatarch/glance`）：

```bash
chatglance runtime maintain \
  --runtime-home ~/.chatarch/glance
```

生成推荐 systemd user units：

```bash
chatglance runtime render-systemd \
  --runtime-home ~/.chatarch/glance \
  --chatglance-bin ~/.chatarch/venv/bin/chatglance \
  --output-dir playground/systemd
```

安装并启用 user-level systemd units（写入 `~/.config/systemd/user`，不需要 sudo）：

```bash
chatglance runtime install-systemd \
  --runtime-home ~/.chatarch/glance \
  --chatglance-bin ~/.chatarch/venv/bin/chatglance \
  --start
```

启动/回读当前页面对应的 user service/timer：

```bash
chatglance runtime start
chatglance runtime status
```

## 运行态边界

0.2.0 托管拓扑由 systemd 调用安装包 `runtime serve` 环境桥再 exec Go；刷新/控制/维护调用安装包原生 API。采用 `runtime install`、`adopt`、`check`、`update`、`rollback`，见[部署指南](docs/site/deployment.md)。下列直接 Go 拓扑仅保留旧行为兼容，不是托管凭据桥：

- 主服务：`chatarch-glance.service` 直接执行 `~/.chatarch/glance/bin/glance -config ~/.chatarch/glance/config/glance.yml`。
- 可复用源码、脚本、文档都放在 ChatArch/ChatGlance repo 内，例如 `src/chatglance/`、`scripts/`、`docs/`、`examples/`。
- 内容数据：repository inventory JSON、缓存和生成快照放在 ChatArch-owned runtime：`~/.chatarch/glance/data/` 或 `~/.chatarch/glance/cache/`。
- Infra/site inventory：真实 `server-inventory.yml` 和 `site-services.yml` 是 runtime config；生成的 `chatarch-projects.json`、`projects-page.yml`、`server-status.json`、`server-page.yml`、`site-services.json`、`site-services-page.yml` 是 runtime 静态快照，不是源码。
- 私有刷新状态：`private/server-last-good.json` 不参与普通轮转；`private/refresh-history/{runs,snapshots}` 仅存 allowlisted run 元数据并按 30 天与 256 MiB 双界限轮转。
- live config：`~/.chatarch/glance/config/glance.yml`；更新前写备份到 `~/.chatarch/glance/config/backups/`。
- 维护：`chatglance runtime maintain` 是 oneshot，可由 `chatarch-glance-maintenance.timer` 周期触发。
- 安装/启动：`chatglance runtime install-systemd --start` 与 `chatglance runtime start` 只使用 user-level systemd，不写 `/etc/systemd`。
- 不建议加 Python 长驻 wrapper：wrapper 会把 server 生命周期和内容生成耦合，反而不利于服务日志、健康检查和回滚。

## 安全边界

- CLI 默认写 output file，不默认覆盖 live `glance.yml`。
- 不保存或输出 Glance auth、password hash、GitHub token、proxy credential。
- live runtime、logs、backups、全量实时 JSON 快照默认不进源码仓库。
- 后续如需动态表格、搜索、中英文切换，再考虑增加小型静态前端层；当前 Python CLI 是基础层。


## 订阅页额度探测模型

`CHATGLANCE_ACCOUNT_LIMITS_MODELS` 在 typed ChatGlance provider 或进程环境配置为 profile 名称到可用额度模型的 JSON 映射。托管刷新使用有效 provider home，不在 EnvironmentFile 复制凭据。

仅精确匹配的 profile 覆盖额度探测模型；其他 profile、usage GET、凭据和账号名单不变。未设置、空白对象或空白模型值时保留 ChatCRS 默认模型；无效 JSON/非字符串模型返回采集错误。模型 404 不等于 token 失效，应先检查模型可用性，不要反复轮换凭据。


## Codex 重置卡与自动扫描

订阅详情按账号显示可用卡数、最近到期和最近动作。卡片中的“自动用卡设置”打开独立账号小窗，只有一个自动用卡开关；小窗展示上一次计划刷新的独立条件结果和时间，打开或刷新小窗不会重新判断、更不会立即兑换。

默认规则是：主额度窗口已用量 **至少95%**、距下一次自然重置 **超过24小时**、可用卡数 **大于0**，三项同时满足才可用卡。primary/secondary按实际时间判断，不假设哪个是周窗口；额外模型限额不触发。每个profile独立配置，缺省关闭；没有额外的全局开关。

```bash
chatglance account-limits collect --profiles "work personal" --output account-limits.json --no-execute-resets
chatglance account-limits render-page --data account-limits.json --output account-limits-page.yml
```

后端设置可来自进程环境或ChatEnv的ChatGlance schema，明确CLI值优先：

```dotenv
CHATGLANCE_ACCOUNT_LIMITS_RESET_POLICIES={"work":{"enabled":false,"threshold_percent":95,"min_remaining_seconds":86400},"personal":{"enabled":false}}
CHATGLANCE_ACCOUNT_LIMITS_RESET_BASE_URL=https://chatgpt.com/backend-api
```

某账号的`enabled=true`即允许该账号在全部条件满足时自动用卡，不影响其他账号。只读检查传`--no-execute-resets`；`chatglance refresh`也始终不消费。旧全局字段须先迁移，见[重置控制](docs/reset-controls.md)。reset base是可选的显式覆盖，只用于重置卡接口，usage保留Codex profile的base；网络/代理由部署环境提供。

每次计划刷新在同一轮内先GET读取额度、卡片和预测，再按该次新鲜数据判断；只有全部条件满足时才在该次刷新中POST兑换，绝不另起动态重置计时器。手动刷新和查看小窗都不消费。缺字段、失败或陈旧数据不触发用卡；页面保留上次计划检查的通过/未通过结果和时间。相同账号及别名共享持久化去重记录，位于ChatArch home下的`chatglance/`；先落盘请求ID再POST，一轮至多一张，结果不明停止自动重试并明确显示“结果未确认，已阻止重复用卡”。只有明确reset结果且GET读回卡数下降、用量恢复才报成功。用卡会改变自然重置日期，不会购买Credits。

Python接口：`chatglance.codex_collector.collect_account_limits`、`chatglance.codex_resets.scan_profile`、`ResetPolicy`。发布包拥有采集逻辑，旧脚本仅为薄入口。
