# 个人工作台

主站可直接用 Python 提供工作台，读取现有快照，按登录状态显示页面。访客只能看到公开项目和公开书签。未启用工作台的主站与独立实例继续使用 [Go 部署流程](deployment.md)。

## 安装和启用

在主站使用的 Python 3.10 或更新环境里安装。下面的示例启用只读 Server。若只需工作台，可安装 `ChatGlance[web]` 并从 `modules` 移除 `server`。

```bash
python -m pip install 'ChatGlance[web,server]==0.5.15'
chatglance --version
chatglance --tree
```

主站目录是 `$CHATARCH_HOME/glance`，默认 `~/.chatarch/glance`。把以下配置写入该目录下的 `config/workbench.json`，按实际情况修改域名、书签和模块。只把已配置采集的页面列入 `refresh_pages`。

```json
{
  "enabled": true,
  "host": "127.0.0.1",
  "origins": ["https://glance.example.org"],
  "modules": ["server", "projects", "sites", "account-limits"],
  "refresh_pages": ["servers", "projects", "sites", "account-limits"],
  "uptime_origin": "https://uptime.example.org",
  "public_bookmarks": [{"title": "公开项目", "url": "/projects"}],
  "bookmarks": [{"title": "文档", "url": "https://docs.example.org/"}]
}
```

1. 在 ChatEnv 的 ChatGlance 活动配置中设置 `CHATGLANCE_LOGIN_ACCOUNTS`，仅保留一个带 bcrypt 密码哈希的管理员。配置 Web 端口、控制端监听地址和公共来源。凭据保存在 ChatEnv。
2. `host` 仅使用回环或私有 IPv4。反向代理向 Web 与控制端传递可信 Host，与 `origins` 中的 HTTPS 来源匹配。将 `/_chatglance/reset-policy/` 转发到独立控制服务根路径。每个来源有独立的主机 Cookie、会话范围、Origin 与 CSRF 校验。
3. 运行 `chatglance runtime check` 检查主站，分别通过现有启动项运行 `chatglance runtime serve` 和 `chatglance runtime controls`。上线后运行 `chatglance runtime check --live`，逐个来源验证访客视图、登录、受限页面与退出。配置或密码更新后重启两个进程。修改密码会在重启后使旧会话失效。

## 页面与快照

登录后用“新建页面”创建 `/p/<slug>`，在“编辑页面”中排列组件、便签和 HTTPS 链接。隐藏导航项不会改变访问权限。并发保存冲突时返回 HTTP 409，重新加载后再编辑。升级时保留 `glance/private/layouts.sqlite3`，同一账号在不同入口共享布局。ChatLogin 会话存放在 ChatArch 主目录下的 `tokens/ChatGlance/workbench.sqlite3`。

`modules` 决定工作台可用页面。`chatglance refresh` 无参数时使用 `refresh_pages`，显式页面参数优先。快照保存在主站 `data/` 下，刷新后无需重启。手动和定时刷新均不消耗重置卡。

- **Server** 需要 `ChatServe>=0.2.2,<0.3`、`CHATSERVE_AUTH=glance` 和相同的管理员。ChatServe 自行管理主机清单、SSH 材料和任务记录。`/server/` 和 `/server/tasks` 仅供查询资源、任务和日志，写操作留在独立站。两端共用 `glance/data/server-status.json`，只需一套采集任务。在 `config/server-inventory.yml` 设置 `page.publish: false` 可只采集快照，保留离线历史。采集项仍写 `servers`。
- **项目** 支持 `chatglance refresh projects --projects-owner ChatArch,OmniCAS`。多组织工具栏可筛选组织，访客统计只计算公开仓库。探测已发布包的命令仅限第一个组织。
- **站点** 的可选 `uptime_origin` 指向工作台能访问的 Gatus HTTPS 根地址。只读取默认组前 100 项的名称、成功状态、时间与 HTTP 状态码。未登记站点显示未知，采集失败保留原快照。显式数据库参数优先。

### 仓库分类与标签

在主站创建仅运行用户可读写的 `config/project-catalog.json`，按完整的 `组织/仓库名` 填写人工核对的条目。可先写临时文件再原子替换，重新打开项目页即可生效。定时刷新保留此文件。

```json
{
  "ChatArch/Example": {
    "category": "模板与脚手架",
    "tags": ["包骨架", "占位"],
    "summary": "仅保留命令入口，尚无业务实现。",
    "public": true
  }
}
```

仓库必须先在当前观众的快照中可见。只有明确设置 `public: true` 的条目才允许访客查看注解，发布前需核对摘要与标签。主分类必填且最多 32 字符，标签最多 8 个、每个 24 字符，摘要最多 240 字符。全名大小写不敏感，重复或无效条目忽略。尚未审核的仓库列入「待归类」。没有匹配条目时沿用原有类型分组。

每个仓库按主要用途归入一组。可复用模板标「模板」。ChatArch 的「占位」仅用于空仓、只有骨架或设计方案、功能极弱的示例。用「占位」按钮查看这组项目，或在标签菜单中选「排除占位」。仓库更名、转移、开放访问或补齐功能后，应重新审核条目。标签只影响工作台，不写入 GitHub。

打开 `/projects?org=ChatArch&view=category&tag=占位` 可直达相应分组。可选的 `category` 参数按用途筛选。搜索在浏览器内完成，最近提交、PR-issue、分类与一览表共享条件。PR-issue 只统计有待办的仓库。一览表仍保留采集器判定的项目类型。

## 订阅与浏览器额度

在主站 `config/resource-subscriptions.yml` 的 `sources` 中启用 `azure-student-credit` 或 `openai-api-credit`，为每个来源指定与 ChatBrowser 一致的 `id`。单独配置的 ChatBrowser 每天将结果写入 `private/<type>/<id>.browser.json`。Azure for Students 也支持有日期的手工余额 `private/azure-student-credit/<id>.json`。工作台保留供应商余额日期，显示最近变化和采集错误。浏览器读数超过 36 小时未成功更新时标记为过期。

## 订阅详情

在主站登录后访问 `/account-limits`。默认按开发者赠金、Codex 账号、模型限额和网络流量分区，只显示已配置且有数据或同步状态的来源。点击分类可以单独查看，复制地址可保留当前分类。

- 登录后的个人首页和订阅页会列出刷新异常、原因和最近成功时间。统计包括账号、开发者赠金、模型限额和流量。带有「历史值」的金额不能当作当前余额。ChatBrowser 0.2.8 起，项目核对通过且官方明确显示没有赠金记录时，OpenAI 赠金卡显示 $0.00 和「暂无赠金记录」。付费余额另计。
- 赠金卡显示剩余金额或每月权益面额。展开卡片查看日期、明细和官方链接。原有的 `#gemini-ultra-credit` 链接会自动展开应用状态。
- 账号按行对齐已用比例、北京时间的重置时刻和重置卡数量。有异常时可以只看异常。展开账号可查看最近一次成功记录、错误原因和手动强制用卡入口。
- 模型限额默认显示三个模型。搜索框会匹配所有免费模型，清空后恢复原来的折叠状态。网络流量按服务分列，单独展示各个包的用量和有效期。

这些筛选都在当前浏览器中执行。切换分类、搜索或展开明细不会发起采集或执行用卡。

### 自动更新与采集时间

订阅页可见时每分钟读取最新结果。回到本页时也会更新。顶部「服务端」时间只表示服务端快照的生成时间。「刷新范围」可查看各项更新规则。完成回执短暂显示后会让出位置，最新的服务端时间会随快照更新。任务完成时保留当前筛选和展开项。时间按北京时间显示，余额日期和到期日以供应商给出的日期为准。

- 服务端按计划查询 Codex 账号及重置卡、XMRth 和阿里云流量。展开账号可分别核对上次尝试、上次成功和重置卡检查时间。某个来源失败时，其他来源仍可正常更新。标为历史值的读数来自先前的成功查询。
- Chrome 须保持运行、登录并授权对应站点。ChatBrowser 每天北京时间 09:00 采集赠金和免费模型限额。自 0.2.3 起，扩展还会每小时检查 AI Studio 免费限额。旧版扩展沿用每日计划。
- 临时错误会在首次失败后第 5 和第 30 分钟自动补采。自 0.2.3 起，AI Studio 跳转至地区说明页也会触发补采。若仍失败，AI Studio 免费限额和 Gemini Ultra 赠金会每小时复查，赠金核验成功后恢复每日计划。实际时间以扩展为准。若登录失效、账号不符或缺少授权，请核对账号、项目和站点权限。
- 刷新按钮会触发服务端采集。浏览器来源只读取 ChatBrowser 已保存的结果。页面自动更新和手动刷新都不会消耗重置卡、领取赠金或充值。

主站不显示重置日历，也不请求公开预测。每个账号仍显示额度重置时间和卡片。打开 **强制用卡…** 后，只有选择 **强制用一张卡** 并明确确认才会用卡。

## Kling

可灵 AI 在主站登录后的 `/account-limits#kling` 展示会员类型、灵感值余额和最近查询时间。该数值来自[官方 CLI](https://www.npmjs.com/package/@klingai/cli-cn) 的 `availableRemainCredits`。CLI 没有给出每日赠送明细，页面只计一次余额。赠点在不同创作渠道的使用限制以可灵为准。

1. 在采集机安装官方国内版 CLI，让 `~/.local/bin/kling` 可执行并确认 Node.js 可用。使用已授权的目标账号。后台只运行 `kling account --quiet`，不会启动登录、打开浏览器或提交创作任务。
2. 在主站运行目录下创建仅本人可读写的 `private/kling/account.sha256`，填入字符串 `kling-cn/<userId>` 的 SHA-256 小写十六进制摘要。用 CLI 返回的十进制账号 ID 替换占位符，计算时不含换行。凭据由官方 CLI 保存。
3. 在 `config/resource-subscriptions.yml` 的 `sources` 列表追加 `- {id: kling, type: kling, enabled: true}`。手动刷新订阅数据或等待下次服务端采集。打开页面仅读快照。账号不符时隐藏余额，超过 90 分钟或北京时间跨日的旧读数标记为过期。

## Google AI

登录主站后，打开 `/account-limits#google-ai`。首行是 Antigravity 中 Gemini 模型组的 5 小时与每周已用比例、重置时间。展开可查看其他模型组及核验过的 Google One 套餐。套餐来自带日期的人工核对，月费按当时标价展示。额度随服务端刷新任务更新，超过 90 分钟会标为历史值。Google One 会员、开发者赠金、Gemini API 免费层各自独立。

1. 在运行主站的系统用户下，确认 `~/.local/bin/agy login --status` 使用目标 Google 账号，`agy usage --json` 能读取额度。在 Google One 核对同一账号的方案。
2. 在运行目录创建仅本人可读的 `private/google-ai/plan.json`，填写 `plan`（如 `Google AI Pro`）、`plan_checked_on`（YYYY-MM-DD）和 `account_sha256`（登录邮箱经 casefold 后按 UTF-8 计算 SHA-256 的小写十六进制值）。可另填 `member_since`、`storage_tb`（整数）、`managed_by` 和 `monthly_usd`（两位小数的字符串）。仅保留已核实的字段。
3. 在 `config/resource-subscriptions.yml` 的 `sources` 中添加 `{id: google-ai, type: google-ai, enabled: true}`。刷新订阅页数据。账号不符时停止显示旧额度。网页只读快照，无需登录 Google、提交提示或配置 API 密钥。停用来源立即隐藏该行。

### 独立查询多个 Antigravity 账号

为每个附加账号配置一条来源，例如 `{id: google-ai-team, type: google-ai, enabled: true, label: Team, usage_source: antigravity-cli}`。在 `private/google-ai/google-ai-team.json` 中填写相同的 `id`、套餐、核验日期及上述账号摘要。计划中不能指定命令或登录目录。

每个账号使用独立的 CLI 主目录 `$CHATARCH_HOME/tokens/Antigravity/<id>`，默认根目录为 `~/.chatarch`。创建仅本人可访问的目录（0700），通过已安装的官方 CLI 单独完成该账号的首次授权。只为该进程设置 HOME、USERPROFILE 为此目录以及 `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1`。启用前确认空目录没有继承主账号，并用 `agy login --status` 核对目标登录和默认登录。若本机 CLI 无法隔离这两个账号，请保持来源关闭。

定时刷新时只运行两次身份检查和中间的一次 `agy usage --json`。不启动登录、不切换主账号。缺少授权、账号不符、查询失败、窗口已重置或读数超过 90 分钟时隐藏旧额度。查看页面不会触发 CLI。

### 其他账号的 Gemini 网页用量

如有多个账号，可为原账号设置短名称 `label`。其他账号逐一增加来源，例如 `{id: google-ai-team, type: google-ai, enabled: true, label: Team, usage_source: gemini-web}`。每行独立使用 `private/google-ai/<id>.json`。文件中需有匹配的 `id`、套餐及核验日期。可选的 `gemini_usage` 记录 [Gemini 网页用量](https://gemini.google.com/usage) 的 `observed_at` 时间和 `5h`、`weekly` 两项，每项包含已用百分数 `used_percent` 与可选重置时间 `reset_at`。时间须包含时区。网页读数不会调用本机 Antigravity。重新载入保留原核验时间，窗口重置后隐藏旧数值。

### 按账号自动读取 Gemini 网页用量

保留上面的 `gemini-web` 来源配置。在对应账号的 `private/google-ai/<id>.json` 套餐文件里添加 `"auto_update": true` 和 `"account_sha256"`。摘要为登录邮箱去掉首尾空白、转小写后按 UTF-8 计算的 64 位小写十六进制 SHA-256。用独立浏览器资料登录目标账号，将配对的采集器设为每 30 分钟检查一次。

采集器在同一私有目录原子写入 `<id>.browser.json`。仅允许以下字段。

- `schema` 是整数 1，`id` 和 `account_sha256` 必须匹配上述来源与套餐。
- `attempted_at` 是最近一次自动检查时间。全部时间戳使用 UTC 秒级格式，例如 `2026-12-01T10:00:00Z`。
- `status` 为 `ok` 时，`last_success_at` 等于 `gemini_usage.observed_at` 且不晚于 `attempted_at`。`gemini_usage` 另含 `5h` 和 `weekly`，各含 0 至 100 的数值 `used_percent`，以及重置时间 `reset_at`。未提供重置时间时写入 `null`。
- `status` 为 `auth_error`、`account_mismatch`、`network_error` 或 `invalid_data` 时，`last_success_at` 和 `gemini_usage` 都须为 `null`。

工作台在登录后的订阅页和首页摘要直接读取该文件。自动模式忽略套餐中的手动读数和上次快照。检查失败立即隐藏额度，观测超过 90 分钟标为历史值，窗口重置后隐藏对应读数。套餐核验日期保持独立。页面不展示身份摘要，也不会启动浏览器或切换账号。移除 `auto_update` 或设为 `false` 可恢复单次核验模式。

## Gemini API 免费额度

ChatBrowser 0.2.2 起会单独报告 AI Studio 跳转至地区可用性说明页的情况。此时旧额度带有实际观测时间，当前用量未知。恢复访问后可在扩展中刷新，或等待下一次计划采集。

在主工作台的 ChatBrowser 中绑定免费项目，授权访问 Google AI Studio，并同步一次。确认 `private/gemini-api-free/free.browser.json` 已生成。在主站 `config/resource-subscriptions.yml` 的 `sources` 列表追加 `- {id: free, type: gemini-api-free, enabled: true}`。无需填写密钥、项目 ID 或账号。登录后打开订阅页即可查看。页面只读本地快照，设置 `enabled: false` 可移除卡片。

[AI Studio 限额页](https://aistudio.google.com/rate-limit?timeRange=last-1-day) 展示各模型过去 1 天的峰值与上限，按项目共享。RPM 是每分钟请求数，TPM 是每分钟输入 Token 数，RPD 是每日请求数。每日限额在太平洋时间午夜重置。峰值无法用于计算今天的剩余额度。卡片仅显示有免费额度的模型，区分缺失值和不限量。超过 36 小时提示过期，项目不匹配或退出免费层时隐藏旧数据。

## Gemini Ultra 开发者赠金

在主站 `config/resource-subscriptions.yml` 的 `sources` 列表追加 `- {id: ultra, type: gemini-ultra-credit, enabled: true}`。本卡独立于免费 API 限额，展示 [Google 开发者福利页](https://me.developers.google.com/benefits) 的月度金额、到期日、是否有可选结算账号和应用状态。可用余额需另查账单。Google 会优先消耗适用的赠金，之后可能扣除预存款或产生账单。详情见[计费规则](https://aistudio.google.com/docs/billing#buy-credits)。

在 ChatBrowser 绑定开发者账号摘要，按需授权福利页的独立站点。浏览器只读，无权通过工作台领取或充值。浏览器观测文件为 `private/gemini-ultra-credit/ultra.browser.json`。首次同步前也可以在同目录下新建仅本人可读写的 `ultra.json`，按实际核验结果填写，例如 `{"observed_at":"2028-06-15T01:00:00Z","grant":{"month":"2028-06","monthly_usd":40,"expires_on":"2029-06-15","billing_available":false,"applied":false}}`。禁止填入账号、密钥和付款资料。浏览器文件优先，账号不符时隐藏旧数据。超过 36 小时提示过期，跨月后等待新一期核验。

## XMRth 每日签到与流量

仅主工作台登录后的 `account-limits` 页面显示此卡片。签到由远端 ChatClash 的每日任务完成。ChatGlance 在刷新时只读查询套餐、到期日、中继与专线流量、重置日期及签到回执。它不会登录、签到或改写会话。

1. 在持有 `xmrth` 会话的主机安装 ChatClash 0.1.12，使用 `~/.chatarch/venvs/chatclash-checkin/bin/python`。确认本机代理指向回环地址的 7890 端口，已有每日任务把签到回执写入 `~/.chatarch/chatclash/checkin/xmrth/latest.json`。
2. 将同版本 ChatGlance 的 `src/chatglance/xmrth.py` 原样安装到该主机的 `~/.chatarch/chatclash/checkin/xmrth/glance.py`。在主站刷新任务的系统账号下预先验证 SSH 主机密钥，并配置非交互式访问。凭据和订阅链接留在远端。
3. 把以下来源加入主站 `config/resource-subscriptions.yml`。已有 `sources` 时只追加列表项，将 `quota.example` 换为已验证的 SSH 主机或别名。

```yaml
sources:
  - id: xmrth
    type: chatclash-xmrth
    enabled: true
    ssh_host: quota.example
```

运行 `chatglance refresh account-limits --no-restart` 验证，并确保日常刷新包含 `account-limits`。SSH 两端只接受白名单字段。成功读数超过 90 分钟即标记过期。采集失败时只保留同一来源、同一主机上次成功的数据并提示异常。无有效回执时显示签到未确认。设为 `enabled: false` 可移除此卡片。

## 回退

保留原 Go 模板、二进制、启动项、虚拟环境和反向代理配置。回退时停止工作台进程，恢复原配置、启动项和代理路由，再启动旧服务。天气、RSS 和版本流等旧站组件需另行安排。Linux `runtime install` 仍用于 Go 部署。
