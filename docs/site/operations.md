# 刷新、运行与验收

**区分三个边界：**本地生成候选、在已有 runtime 发布经校验的快照、启动或重启实际 Glance 服务。前两项不能证明外部网址已更新。

## 手动读取与明确计划

```bash
chatglance refresh projects --no-restart
chatglance refresh sites --no-restart
chatglance refresh --json-output --no-restart
```

[个人工作台](workbench.md) 按 `refresh_pages` 或命令行参数刷新并读取主站快照，无需 Go 校验或重启。账户采集和 XMRth 的只读来源配置见工作台说明。

在 Go 部署中，`refresh` 只对已有 Glance 配置中的受管页面采集并发布快照，按页返回成功/部分失败。候选先用指定 Glance binary 的 `config:validate` 校验，再备份并替换；失败页保留旧文件，运行中使用共享非阻塞锁。`--no-restart` 保留运行进程不变。上例只是**示意**：缺 runtime、凭据或校验程序时命令会失败，绝不自动构建环境。

每次原生、计划或浏览器刷新都有同一个 `run_id`，安全流水位于 runtime
的 `private/refresh-history`。用 `chatglance runtime history list` / `show
RUN_ID` 只读检查；`history prune` 默认预览，只有 `--apply` 才删除确认归属
且未受保护的记录。typed 默认是 30 天和 256 MiB，流水不包含异常原文、
Token/Cookie、配置或整份账号快照。

服务器当前状态与最后成功观测分离：离线仍标离线；`server_id` 可显式
指定，缺省时从 alias 与受审 target/user/port 派生，身份完全一致时原卡片保留并标记历史 CPU/内存/GPU/
磁盘/系统字段，同时显示最后成功和本次尝试；新机或身份变化明确显示无
历史。last-good 与可见快照参加同一校验/发布事务，用户备注仅在渲染时覆盖。

手动与定时刷新都不兑换重置卡。刷新项目若识别到同址可选登录模式，访客列会重新从 Public allowlist 生成，认证列保留全量视图；不匹配布局会拒绝而非覆写私有行。

## 实例的固定页面与只读边界

`runtime instance init` 将显式命名 ChatGlance profile、页面 allowlist 和已启用订阅标签写入私有 `private/instance.json`。所属操作者可用 `runtime instance configure --page ... --account ... --apply` 修改定义，在同一 profile 内停用或重新启用页面和账号。`refresh --runtime-home <实例目录>` 从该 profile 读取原生 collector 设置，只调用已保存的选定模块，并由自身快照重建 Go YAML；执行时的 `pages` / `--profiles` 不能增加清单外内容。account-limits 的 JSON、资源和页面只含选定标签；跟踪表变为空或标签停用时直接失败，不复活旧缓存账号。`runtime serve` 再次核对 YAML 页面、原生服务器与登录定义。

若启用项目页，必须在命名 profile 设置项目 owner，或显式传入 `--projects-owner`；GitHub Token 也必须来自该命名 profile，缺失时在调用 ChatGH 前失败，不借用主站 active、进程或本地 Git 凭据。服务器/网站清单须属于实例目录，不能引用主站清单。

实例即使接收 `refresh --scheduled` 也不执行自动/强制用卡或写策略台账。卡片保留原有用量和日历呈现，但不渲染控制入口；`runtime controls`、旧 `account-limits control-serve` 和 `runtime maintain` 均拒绝该实例。Go 原生登录从唯一命名 profile 读取敏感真实密码与独立 64 字节会话密钥，密码通过私有子进程环境中的 YAML 标量引用传递并由 Go 内部生成 bcrypt hash；旧的仅 hash 模板仍兼容，缺少所选模板要求的字段即失败，不读取 active/主站/进程登录值。主站没有实例清单时仍按旧规则运行。

## 多账号跟踪订阅

跟踪与凭据分开管理：ChatEnv 的 `CRS` 命名 profile 保存 CRS Base URL 和专用管理 Key；ChatGlance 的 `CHATGLANCE_ACCOUNT_LIMITS_SUBSCRIPTIONS` 只保存明确的账号引用。例如：

```json
{"work":{"crs_profile":"reader-work","account_id":"account-01","enabled":true},"personal":{"crs_profile":"reader-personal","account_id":"account-02","enabled":true}}
```

不同记录可指向不同的 CRS profile 或服务。没有账号数为二的限制，也不会自动遍历所有 Env/远程账号。管理 Key 的读取范围必须覆盖对应账号；新监控账号应仅授读取权限，上游 OAuth 始终留在 CRS。注册跟踪不签发或修改 Key。

```bash
chatglance account-limits subscriptions list --json-output
chatglance account-limits subscriptions add work --crs-profile reader-work --account-id account-01 --execute
chatglance account-limits subscriptions disable work --execute
chatglance account-limits subscriptions enable work --execute
chatglance account-limits subscriptions remove work --execute
chatglance refresh account-limits --json-output
```

省略 `--execute` 只预览配置变更。`subscriptions --env-profile dashboard-a` 只编辑该命名 ChatGlance profile，不激活它；`--home` 选择明确的 ChatArch home。启用跟踪不会授予用卡权限。移除停止跟踪和旧小窗访问，但保留策略、台账及身份墓碑，不撤销可能共享的凭据。`list --all` 可查看移除引用；同名不得换绑另一账号。

未配置新字段时兼容原 `PROFILES`、单个 `CRS_PROFILE` 和 `CRS_ACCOUNTS`；首次管理写入会无损迁移明确的旧映射。显式 `{}`、全部停用或全部移除表示零条有效跟踪，不从旧快照复活账号。批次结构错误在任何账号/公共来源请求和采集输出前拒绝；单账号上游失败如实显示 partial/error，不回退本机 OAuth，也不遮蔽其他健康账号。采集、首次迁移、跟踪修改和用卡控制共享同一 ChatArch home 下的配置锁，不依赖 runtime 放置路径；忙碌时本次操作不执行。已有孤立策略但无可证明身份的 label 不能绑定新账号，应使用新 label。

## 页面操作反馈

项目保留原图标；服务器保留同一原位置的可点击 **刷新** 控件，运行时明确显示**刷新中**。点击遇到一个确实包含本页的既有刷新时，按钮会附着并跟踪该次 `run_id` 到结束，再更新父页；不会把这种情形记成无效 busy 点击。若另一项刷新并不包含本页，才明确提示忙碌且不会伪称已开始。短时状态读取失败不会误作刷新失败或放开重复点击，同一浏览器标签页重载后继续跟踪自己启动或已附着的运行。成功后显示**刷新完成**及该次运行的真实完成时间；部分成功、失败和占锁如实显示。打开页面不随后台定时任务自行旋转，完成时间与数据观测时间分别保留。

账号小窗提供只读的 **刷新状态**。手动查询仅更新当前账号的私有缓存，较新的计划读数优先。

点击服务器名称编辑备注。按钮为**保存、取消、清空**；保存成功或取消关闭窗口，取消丢弃未保存的输入，清空先清空输入，点击保存才删除已保存备注。冲突或保存失败会保留窗口与输入。

## 重置卡

展开一个 Codex 账号，选择 **强制用卡…** 可查看该账号的额度、可用卡数、到期时间和最近记录。点击 **刷新状态** 只查询数据。只有点击 **强制用一张卡** 并确认后，服务端才会尝试使用一张卡。取消、查看、刷新和计划任务都不会用卡。

服务端核对登录、同源请求、账号绑定、一次性操作凭据、当前额度和卡片标识。CRS 管理凭据必须已有所选账号的消费权限。请求处理中或当前窗口存在未确认结果时，拒绝重复消费。超时后不要立即重试。历史读数不授权用卡。

0.5.11 起移除自动和按条件用卡。旧配置的 `enabled`、预测和用量阈值不能触发消费。旧网页需重载。正向参数 `--execute-resets` 已移除。旧脚本可删除 `--no-execute-resets`。

## 自动备份轮转

在 `config/backups` 中，刷新批次保存被替换的旧页面和数据，便于回退。先预览，再将第二条命令加入定时任务。默认保留最近 7×24 小时的副本。

```bash
chatglance runtime backups rotate --runtime-home "$HOME/.chatarch/glance"
chatglance runtime backups rotate --runtime-home "$HOME/.chatarch/glance" --retention-days 7 --apply
```

只按 UTC 文件名计算年龄。满七天的旧版 `glance.yml.<时间>.bak` 和清单完整、仅含常规发布文件的 `refresh-<时间>` 目录可轮转。跳过手工归档、部署配置变更、链接、未知文件和不完整批次。应用时与刷新共用互斥锁。若刷新正在运行，等下一轮重试。当前文件、重置卡账本和独立发布回退包不参与。运行记录另由 `runtime history prune` 管理。

## 服务边界

- `projects update-config` 写**显式输出路径**，不是直接部署；同址候选输出不能别名覆盖输入。
- `runtime maintain` 会维护现有运行配置并可选择验证、备份或重启；在真实环境调用前必须确认输入、权限和备份目录。
- `runtime render-systemd` 可审查模板；`runtime install-systemd` 和 `runtime start` 会更改 user-level service/timer。本站文档**不会**启动它们。
- 服务器采集只读取明确列出的 SSH 别名；网站服务清单由运维审定，不自动扫描域名。`server-stats` 只显示有意义的磁盘挂载点。

## 部署后的阅读与安全验收

1. 在目标**同一网址**匿名读公开首页和 `/projects`，检查导航、内容接口、HTML/JSON/缓存均没有 Private 标识、URL、计数或 CLI/Env；验证旧 `/项目` 精确重定向。
2. 用现有 Glance 账号登录，读同一路径确认全量 Public/Private/Unknown；直访未授权页面和内容接口应受服务器保护。
3. 注销并刷新、返回和再次读取，确认私有响应不能从缓存复现；移动/桌面导航均须手工检查。
4. 确认实际 Glance 可执行文件具有 `public`、`authenticated-columns` 能力，并保留升级前配置与回滚方案。**不要**把静态文档站构建成功当作这些结果。

页面发布另有 [GitHub Actions](https://github.com/ChatArch/ChatGlance/actions) 流程；PR 预览目标 `/dev/`，main 根站发布。两者都需在真实 Pages 配置和外部域名读回后才能宣称上线。
