## 重置卡

展开一个 Codex 账号，选择 **强制用卡…** 可查看该账号的额度、可用卡数、到期时间和最近记录。点击 **刷新状态** 只查询数据。只有点击 **强制用一张卡** 并确认后，服务端才会尝试使用一张卡。取消、查看、刷新和计划任务都不会用卡。

服务端核对登录、同源请求、账号绑定、一次性操作凭据、当前额度和卡片标识。CRS 管理凭据必须已有所选账号的消费权限。请求处理中或当前窗口存在未确认结果时，拒绝重复消费。超时后不要立即重试。历史读数不授权用卡。

0.5.11 起移除自动和按条件用卡。旧配置的 `enabled`、预测和用量阈值不能触发消费。旧网页需重载。正向参数 `--execute-resets` 已移除。旧脚本可删除 `--no-execute-resets`。

原有 `target_window_seconds` 仅用于标明总额度窗口。旧策略不能开启用卡。查看[控制端部署与防重复说明](reset-controls.md)。

```bash
chatglance account-limits collect --profiles "work personal" --output account-limits.json
chatglance account-limits render-page --data account-limits.json --output account-limits-page.yml
```

## CRS 服务托管模式（0.1.13）

该模式需要 CRS 服务提供原生 Codex 管理接口，以及 ChatCRS 0.3.5 或更新的兼容客户端（提供 `CrsManagedCodexClient`）；0.3.4 不包含此接口。选择模式不会自动部署服务或升级客户端。

在 ChatGlance typed profile 或进程环境显式配置以下非敏感值：

```dotenv
CHATGLANCE_ACCOUNT_LIMITS_CRS_PROFILE=glance-service
CHATGLANCE_ACCOUNT_LIMITS_CRS_ACCOUNTS={"work":"00000000-0000-4000-8000-000000000001","personal":"00000000-0000-4000-8000-000000000002"}
CHATGLANCE_ACCOUNT_LIMITS_PROFILES="work personal"
```

`glance-service` 选择 ChatCRS 所属的 CRS 配置，只配置服务地址和专用管理 Key；不是本地 Codex OAuth profile。Glance 强制要求该 Key，不读取 Admin 会话、不回退用户名/密码；缺失、失效或越权直接失败。`work`、`personal` 是现有显示/策略标签，映射到固定 CRS 账号 ID，而不是模型自动调度池。所有选中标签都必须有映射。账号 ID 须为1至128个 ASCII 字符，首字符为字母或数字，其余仅允许字母、数字、`_`、`.`、`:`、`-`；不自动修剪或规范化。整份映射的重复键、缺失标签和非法 ID 会在公共预测读取、任何账号请求或消费前统一拒绝，不能先执行前面的合法账号。

此时额度、卡片和消费请求全部交给 CRS 原生管理 API；`CHATGLANCE_ACCOUNT_LIMITS_RESET_BASE_URL` 不参与该模式，不能把调用改回上游反代。页面行使用 `token_service=CRS`；缺少客户端、服务接口或有效管理鉴权时明确失败，绝不回退到页面机的 Codex ENV/token store。CRS profile 为空时仍使用原有本地 Codex 模式。

## 旧版 Go 视图的重置日历缓存

官方重置日历只展示公共来源确认的历史事件，不把账号预计重置窗口采样当作官方重置。
采集时传入 `--history` 指向上次快照；内置 `chatglance refresh` 会自动传入该路径。

```bash
chatglance account-limits collect --profiles "work personal" --history account-limits.json --output account-limits.next.json
```

来源请求失败或解析为空时，保留上次成功的事件、月份和日期高亮，并显示“更新失败，显示缓存”和最后成功时间。
连续失败不会把缓存时间改成本次刷新时间。恢复成功后使用新记录并清除缓存提示。
如果没有有效历史快照，则显示官方记录暂不可用；显式 `--no-public-reset` 不会重新启用旧记录。
同一天多次重置计入多次事件，但只高亮对应的一个日期格。该缓存仅影响展示，不参与重置卡消费决策。
