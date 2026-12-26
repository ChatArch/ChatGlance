## 重置卡

展开一个 Codex 账号，选择 **强制用卡…** 可查看该账号的额度、可用卡数、到期时间和最近记录。点击 **刷新状态** 只查询数据。只有点击 **强制用一张卡** 并确认后，服务端才会尝试使用一张卡。取消、查看、刷新和计划任务都不会用卡。

服务端核对登录、同源请求、账号绑定、一次性操作凭据、当前额度和卡片标识。CRS 管理凭据必须已有所选账号的消费权限。请求处理中或当前窗口存在未确认结果时，拒绝重复消费。超时后不要立即重试。历史读数不授权用卡。

0.5.11 起移除自动和按条件用卡。旧配置的 `enabled`、预测和用量阈值不能触发消费。旧网页需重载。正向参数 `--execute-resets` 已移除。旧脚本可删除 `--no-execute-resets`。

## 同源部署

```bash
chatglance account-limits control-serve \
  --public-origin https://dashboard.example.org \
  --port 5679
```

仅监听IPv4 loopback。默认runtime为`$CHATARCH_HOME/glance`，可用`--runtime-home`覆盖；复用该runtime已有Glance登录，不创建账号、不复制密码。

```nginx
location ^~ /_chatglance/reset-policy/ {
    proxy_pass http://127.0.0.1:5679/;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
}
```

反代保留Cookie和Origin，设置同源绝对前缀后重新生成页面：

```dotenv
CHATGLANCE_ACCOUNT_LIMITS_CONTROL_PATH=/_chatglance/reset-policy/
```

## 确认与防重复

`POST /use-credit` 要求 `action=force` 和 `confirm=force-one-credit`，并校验操作、会话与当前账号映射绑定的一次性 CSRF 凭据。只读刷新使用另一枚凭据。旧的开关接口已经移除。页面加载和无 JavaScript 的表单不提交消费确认。

提交时先请求最新用量和重置卡详情，预留精确卡片并再次校验身份、窗口和卡号。只有上游消费结果与读回信息一致才会确认成功。未决记录在原 ChatArch 账本内保留。不要通过删除账本来重试。
