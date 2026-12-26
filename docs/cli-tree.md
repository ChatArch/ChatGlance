# CLI 树

下面两棵树都由 ChatStyle 从真实 Click command registry 生成。测试会直接运行 `chatglance --tree` 与 `chatglance --tree-brief` 并比较 fenced blocks，避免文档与真实命令面漂移。

## 完整树

`chatglance --tree` 保留参数与选项签名：

```text
chatglance
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── access  # Render detached public dashboard candidates.
│   ├── render-public [--config CONFIG-PATH] [--inventory INVENTORY-PATH] [--config-output CONFIG-OUTPUT] [--inventory-output INVENTORY-OUTPUT] [--host HOST] [--port PORT]  # Write public config and inventory candidates without publishing them.
│   └── render-single-origin-optional-login [--config CONFIG-PATH] [--inventory INVENTORY-PATH] [--output OUTPUT-PATH]  # Write a private single-instance optional-login candidate without publishing it.
├── account-limits  # Render the `订阅详情` Glance page.
│   ├── collect [--profiles PROFILES] [--output OUTPUT-PATH] [--history HISTORY-PATH] [--timeout TIMEOUT] [--reset-timeout RESET-TIMEOUT] [--no-public-reset] [--reset-policies RESET-POLICIES] [--reset-base-url RESET-BASE-URL] [--fail-on-profile-error]  # Read usage and reset cards without spending cards or requesting a model.
│   ├── control-serve [--runtime-home RUNTIME-HOME] [--public-origin PUBLIC-ORIGIN] [--host HOST] [--port PORT]  # Serve the authenticated, confirmation-only reset-card panel.
│   ├── json [--data DATA-PATH] [--output OUTPUT-PATH]  # Write normalized, redacted account/quota JSON.
│   ├── render-page [--data DATA-PATH] [--output OUTPUT-PATH] [--page-name PAGE-NAME] [--page-slug PAGE-SLUG] [--widget-title WIDGET-TITLE]  # Write the `订阅详情` page YAML from account-limits JSON.
│   ├── subscriptions [--env-profile ENV-PROFILE] [--home HOME]  # Manage explicit CRS account tracking; not credential or reset permissions.
│   │   ├── add <NAME> [--crs-profile CRS-PROFILE] [--account-id ACCOUNT-ID] [--enabled] [--tag TAG] [--execute] [--json-output]  # Register an account through an existing profile; never rewrite its Key.
│   │   ├── disable <NAME> [--execute] [--json-output]  # Pause tracking and deny stale account controls.
│   │   ├── enable <NAME> [--execute] [--json-output]  # Resume read-only tracking.
│   │   ├── list [--all] [--json-output]  # List tracked account/profile references without reading credentials.
│   │   └── remove <NAME> [--execute] [--json-output]  # Stop tracking; retain history, policy and the label identity fence.
│   └── update-config [--data DATA-PATH] [--config CONFIG-PATH] [--output OUTPUT-PATH] [--page-name PAGE-NAME] [--page-slug PAGE-SLUG] [--widget-title WIDGET-TITLE]  # Write a config copy with the generated account-limits page replaced.
├── disks  # Patch Glance server-stats disk display.
│   └── root-only [--config CONFIG-PATH] [--output OUTPUT-PATH] [--mountpoint MOUNTPOINT] [--name MOUNT-NAME]  # Write a config copy that hides default snap/loop mountpoints.
├── home  # Patch ChatArch home-page widgets.
│   └── remove-widget [--config CONFIG-PATH] [--output OUTPUT-PATH] [--type WIDGET-TYPES] [--home-page-name HOME-PAGE-NAME]  # Write a config copy with unavailable home-page widgets removed.
├── projects  # Generate Glance project dashboard pages.
│   ├── collect [--owner OWNER] [--repo-list-json REPO-LIST-JSON] [--baseline-data BASELINE-DATA] [--output OUTPUT-PATH] [--uvx-bin UVX-BIN] [--limit LIMIT] [--workers WORKERS] [--timeout TIMEOUT] [--actual-cli-tree] [--cli-tree-timeout CLI-TREE-TIMEOUT]  # Write refreshed project inventory JSON from read-only GitHub metadata.
│   ├── render-page [--data DATA-PATH] [--output OUTPUT-PATH] [--page-name PAGE-NAME]  # Write the `项目` page YAML from inventory JSON.
│   └── update-config [--data DATA-PATH] [--config CONFIG-PATH] [--output OUTPUT-PATH] [--page-name PAGE-NAME]  # Write a config copy with the generated project page replaced.
├── refresh [PAGES...] [--runtime-home RUNTIME-HOME] [--glance-bin GLANCE-BIN] [--service-name SERVICE-NAME] [--no-restart] [--scheduled] [--profiles PROFILES] [--actual-cli-tree] [--allow-offline-regression] [--projects-owner PROJECTS-OWNER] [--project-workers PROJECT-WORKERS] [--uvx-bin UVX-BIN] [--cli-tree-timeout CLI-TREE-TIMEOUT] [--server-inventory SERVER-INVENTORY] [--sites-inventory SITES-INVENTORY] [--gatus-db GATUS-DB] [--account-timeout ACCOUNT-TIMEOUT] [--reset-timeout RESET-TIMEOUT] [--no-public-reset] [--reset-base-url RESET-BASE-URL] [--json-output]  # Refresh configured pages without spending reset cards.
├── runtime  # Maintain a durable Glance service runtime.
│   ├── adopt [--runtime-home RUNTIME-HOME] [--public-origin PUBLIC-ORIGIN] [--control-port CONTROL-PORT] [--replace-provider] [--apply]  # Import existing login accounts into typed ChatEnv without losing pages.
│   ├── backups  # Rotate automatic configuration and snapshot backups.
│   │   └── rotate [--runtime-home RUNTIME-HOME] [--retention-days RETENTION-DAYS] [--apply]  # Check dated backup files and refresh manifests before rotation.
│   ├── check [--runtime-home RUNTIME-HOME] [--live]  # Validate the selected web runtime and report deployment evidence.
│   ├── controls [--runtime-home RUNTIME-HOME] [--host HOST]  # Run explicitly provisioned authenticated controls.
│   ├── history  # Inspect and prune package-owned refresh run history.
│   │   ├── list [--runtime-home RUNTIME-HOME] [--limit LIMIT]  # List newest refresh runs without changing journal state.
│   │   ├── prune [--runtime-home RUNTIME-HOME] [--retention-days RETENTION-DAYS] [--max-bytes MAX-BYTES] [--apply]  # Preview age/size pruning, or apply it explicitly.
│   │   └── show <RUN-ID> [--runtime-home RUNTIME-HOME]  # Show one refresh run by its path-safe run ID, read-only.
│   ├── import-env [--runtime-home RUNTIME-HOME] [--file SOURCE] [--replace-provider] [--retire] [--apply]  # Import supported literal legacy settings into typed ChatEnv.
│   ├── init [--runtime-home RUNTIME-HOME] [--with-auth]  # Create a loopback runtime, empty snapshots and non-secret examples.
│   ├── install [--runtime-home RUNTIME-HOME] [--unit-dir UNIT-DIR] [--python-bin PYTHON-BIN] [--page PAGES] [--interval INTERVAL] [--scheduled] [--controls] [--maintenance] [--web-unit WEB-UNIT] [--refresh-unit REFRESH-UNIT] [--refresh-timer REFRESH-TIMER] [--controls-unit CONTROLS-UNIT] [--maintenance-unit MAINTENANCE-UNIT] [--maintenance-timer MAINTENANCE-TIMER] [--adopt-units] [--retire-dropins] [--apply] [--enable] [--start]  # Plan or atomically install the managed user-service bundle.
│   ├── install-binary [--runtime-home RUNTIME-HOME] [--archive ARCHIVE] [--sha256 SHA256] [--binary-version BINARY-VERSION]  # Install a verified, reviewed local Go-fork tar archive without replacement.
│   ├── install-systemd [--runtime-home RUNTIME-HOME] [--chatglance-bin CHATGLANCE-BIN] [--output-dir OUTPUT-DIR] [--service-name SERVICE-NAME] [--maintenance-service-name MAINTENANCE-SERVICE-NAME] [--timer-name TIMER-NAME] [--interval INTERVAL] [--verify] [--enable] [--start]  # Install, verify, enable, and optionally start user-level systemd units.
│   ├── instance  # Plan and manage isolated read-only Glance runtimes.
│   │   ├── configure [--runtime-home RUNTIME-HOME] [--page PAGES] [--account ACCOUNTS] [--host HOST] [--port PORT] [--origin ORIGIN] [--interval-seconds INTERVAL-SECONDS] [--python-bin PYTHON-BIN] [--glance-bin GLANCE-BIN] [--apply]  # Enable or disable modules and accounts in the same named profile.
│   │   ├── init [--runtime-home RUNTIME-HOME] [--name NAME] [--env-profile ENV-PROFILE] [--page PAGES] [--account ACCOUNTS] [--host HOST] [--port PORT] [--origin ORIGIN] [--interval-seconds INTERVAL-SECONDS] [--python-bin PYTHON-BIN] [--glance-bin GLANCE-BIN] [--apply]  # Assemble selected native pages and a secret-free ownership manifest.
│   │   ├── render-launchd [--runtime-home RUNTIME-HOME] [--python-bin PYTHON-BIN] [--output-dir OUTPUT-DIR] [--apply]  # Render owned native serve and refresh launchd templates for review.
│   │   ├── set-login [--runtime-home RUNTIME-HOME] [--username USERNAME] [--password-env PASSWORD-ENV] [--password-stdin] [--apply] [--interactive]  # Provision native Go login without accepting a plaintext password argument.
│   │   └── show [--runtime-home RUNTIME-HOME]  # Show the secret-free instance selection and owned service labels.
│   ├── maintain [--runtime-home RUNTIME-HOME] [--config CONFIG-PATH] [--data DATA-PATH] [--backup-dir BACKUP-DIR] [--page-name PAGE-NAME] [--validate] [--glance-bin GLANCE-BIN] [--restart-service RESTART-SERVICE]  # Update runtime config atomically and optionally restart a service.
│   ├── maintain-managed [--runtime-home RUNTIME-HOME]  # Run opt-in maintenance only while the native collector is idle.
│   ├── paths [--runtime-home RUNTIME-HOME]  # Print effective portable runtime paths (never secret values).
│   ├── refresh-managed [--runtime-home RUNTIME-HOME]  # Run the owned schedule through the shared native refresh pipeline.
│   ├── render-portable [--runtime-home RUNTIME-HOME] [--python-bin PYTHON-BIN] [--page PAGES] [--interval INTERVAL] [--controls] [--output-dir OUTPUT-DIR]  # Render review-only startup and optional refresh/control units.
│   ├── render-systemd [--runtime-home RUNTIME-HOME] [--chatglance-bin CHATGLANCE-BIN] [--service-name SERVICE-NAME] [--maintenance-service-name MAINTENANCE-SERVICE-NAME] [--timer-name TIMER-NAME] [--interval INTERVAL] [--output-dir OUTPUT-DIR]  # Print user units or write them to an output directory.
│   ├── restart [--runtime-home RUNTIME-HOME] [--unit UNITS] [--apply]  # Plan or restart only manifest-owned runtime entries.
│   ├── rollback [--runtime-home RUNTIME-HOME] [--backup BACKUP] [--apply]  # Plan or restore unchanged managed files from a private backup.
│   ├── serve [--runtime-home RUNTIME-HOME]  # Start the configured workbench or legacy Glance server.
│   ├── start [--runtime-home RUNTIME-HOME] [--apply] [--service-name SERVICE-NAME] [--timer-name TIMER-NAME] [--timer]  # Start the current Glance page through systemd user units.
│   ├── status [--runtime-home RUNTIME-HOME] [--live] [--validate] [--service-name SERVICE-NAME] [--timer-name TIMER-NAME]  # Show safe systemd user status for the Glance service and timer.
│   ├── stop [--runtime-home RUNTIME-HOME] [--unit UNITS] [--apply]  # Plan or stop only manifest-owned runtime entries.
│   └── update [--runtime-home RUNTIME-HOME] [--archive ARCHIVE] [--sha256 SHA256] [--binary-version BINARY-VERSION] [--restart] [--apply]  # Plan or verify and update Go binary with private rollback backups.
├── servers  # Collect and render the `服务器` Glance page.
│   ├── candidates [--config SSH-CONFIG] [--inventory-config INVENTORY-CONFIG]  # Print selected server aliases without probing hosts.
│   ├── collect [--alias ALIASES] [--inventory-config INVENTORY-CONFIG] [--default-candidates] [--output OUTPUT-PATH] [--timeout TIMEOUT] [--workers WORKERS]  # Write a server-status JSON snapshot from read-only SSH probes.
│   ├── render-page [--data DATA-PATH] [--output OUTPUT-PATH] [--inventory-config INVENTORY-CONFIG] [--page-name PAGE-NAME] [--page-slug PAGE-SLUG] [--widget-title WIDGET-TITLE]  # Write the `服务器` page YAML from server-status JSON.
│   ├── update-config [--data DATA-PATH] [--config CONFIG-PATH] [--output OUTPUT-PATH] [--inventory-config INVENTORY-CONFIG] [--page-name PAGE-NAME] [--page-slug PAGE-SLUG] [--widget-title WIDGET-TITLE]  # Write a config copy with the generated server page replaced.
│   └── validate-refresh [--previous PREVIOUS-PATH] [--next NEXT-PATH] [--allow-offline-regression]  # Validate a refresh snapshot without modifying either input.
└── sites  # Collect and render the `网站服务` Glance page.
    ├── collect [--inventory-config INVENTORY-CONFIG] [--output OUTPUT-PATH] [--gatus-db GATUS-DB]  # Write reviewed site cards and optional Uptime status to JSON.
    ├── export-covers [--data DATA-PATH] [--output-dir OUTPUT-DIR] [--public-base-url PUBLIC-BASE-URL] [--updated-data UPDATED-DATA]  # Write SVG covers and an optional updated inventory JSON.
    ├── render-page [--data DATA-PATH] [--output OUTPUT-PATH] [--page-name PAGE-NAME] [--page-slug PAGE-SLUG] [--widget-title WIDGET-TITLE]  # Write the `网站服务` page YAML from site-services JSON.
    └── update-config [--data DATA-PATH] [--config CONFIG-PATH] [--output OUTPUT-PATH] [--page-name PAGE-NAME] [--page-slug PAGE-SLUG] [--widget-title WIDGET-TITLE]  # Write a config copy with the generated website-services page replaced.
```

## 简洁树

`chatglance --tree-brief` 保留相同节点与说明，但省略参数和选项签名：

```text
chatglance
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── access  # Render detached public dashboard candidates.
│   ├── render-public  # Write public config and inventory candidates without publishing them.
│   └── render-single-origin-optional-login  # Write a private single-instance optional-login candidate without publishing it.
├── account-limits  # Render the `订阅详情` Glance page.
│   ├── collect  # Read usage and reset cards without spending cards or requesting a model.
│   ├── control-serve  # Serve the authenticated, confirmation-only reset-card panel.
│   ├── json  # Write normalized, redacted account/quota JSON.
│   ├── render-page  # Write the `订阅详情` page YAML from account-limits JSON.
│   ├── subscriptions  # Manage explicit CRS account tracking; not credential or reset permissions.
│   │   ├── add  # Register an account through an existing profile; never rewrite its Key.
│   │   ├── disable  # Pause tracking and deny stale account controls.
│   │   ├── enable  # Resume read-only tracking.
│   │   ├── list  # List tracked account/profile references without reading credentials.
│   │   └── remove  # Stop tracking; retain history, policy and the label identity fence.
│   └── update-config  # Write a config copy with the generated account-limits page replaced.
├── disks  # Patch Glance server-stats disk display.
│   └── root-only  # Write a config copy that hides default snap/loop mountpoints.
├── home  # Patch ChatArch home-page widgets.
│   └── remove-widget  # Write a config copy with unavailable home-page widgets removed.
├── projects  # Generate Glance project dashboard pages.
│   ├── collect  # Write refreshed project inventory JSON from read-only GitHub metadata.
│   ├── render-page  # Write the `项目` page YAML from inventory JSON.
│   └── update-config  # Write a config copy with the generated project page replaced.
├── refresh  # Refresh configured pages without spending reset cards.
├── runtime  # Maintain a durable Glance service runtime.
│   ├── adopt  # Import existing login accounts into typed ChatEnv without losing pages.
│   ├── backups  # Rotate automatic configuration and snapshot backups.
│   │   └── rotate  # Check dated backup files and refresh manifests before rotation.
│   ├── check  # Validate the selected web runtime and report deployment evidence.
│   ├── controls  # Run explicitly provisioned authenticated controls.
│   ├── history  # Inspect and prune package-owned refresh run history.
│   │   ├── list  # List newest refresh runs without changing journal state.
│   │   ├── prune  # Preview age/size pruning, or apply it explicitly.
│   │   └── show  # Show one refresh run by its path-safe run ID, read-only.
│   ├── import-env  # Import supported literal legacy settings into typed ChatEnv.
│   ├── init  # Create a loopback runtime, empty snapshots and non-secret examples.
│   ├── install  # Plan or atomically install the managed user-service bundle.
│   ├── install-binary  # Install a verified, reviewed local Go-fork tar archive without replacement.
│   ├── install-systemd  # Install, verify, enable, and optionally start user-level systemd units.
│   ├── instance  # Plan and manage isolated read-only Glance runtimes.
│   │   ├── configure  # Enable or disable modules and accounts in the same named profile.
│   │   ├── init  # Assemble selected native pages and a secret-free ownership manifest.
│   │   ├── render-launchd  # Render owned native serve and refresh launchd templates for review.
│   │   ├── set-login  # Provision native Go login without accepting a plaintext password argument.
│   │   └── show  # Show the secret-free instance selection and owned service labels.
│   ├── maintain  # Update runtime config atomically and optionally restart a service.
│   ├── maintain-managed  # Run opt-in maintenance only while the native collector is idle.
│   ├── paths  # Print effective portable runtime paths (never secret values).
│   ├── refresh-managed  # Run the owned schedule through the shared native refresh pipeline.
│   ├── render-portable  # Render review-only startup and optional refresh/control units.
│   ├── render-systemd  # Print user units or write them to an output directory.
│   ├── restart  # Plan or restart only manifest-owned runtime entries.
│   ├── rollback  # Plan or restore unchanged managed files from a private backup.
│   ├── serve  # Start the configured workbench or legacy Glance server.
│   ├── start  # Start the current Glance page through systemd user units.
│   ├── status  # Show safe systemd user status for the Glance service and timer.
│   ├── stop  # Plan or stop only manifest-owned runtime entries.
│   └── update  # Plan or verify and update Go binary with private rollback backups.
├── servers  # Collect and render the `服务器` Glance page.
│   ├── candidates  # Print selected server aliases without probing hosts.
│   ├── collect  # Write a server-status JSON snapshot from read-only SSH probes.
│   ├── render-page  # Write the `服务器` page YAML from server-status JSON.
│   ├── update-config  # Write a config copy with the generated server page replaced.
│   └── validate-refresh  # Validate a refresh snapshot without modifying either input.
└── sites  # Collect and render the `网站服务` Glance page.
    ├── collect  # Write reviewed site cards and optional Uptime status to JSON.
    ├── export-covers  # Write SVG covers and an optional updated inventory JSON.
    ├── render-page  # Write the `网站服务` page YAML from site-services JSON.
    └── update-config  # Write a config copy with the generated website-services page replaced.
```

## 边界

- `access render-public` 只读取显式 full config/inventory，并把 detached public candidates 写到同一个预先存在的非 symlink 目录内的两个不同路径；它以 mode `0600` stage/fsync 后成对原子替换，失败时回滚，但不发布到 live config、不触发 refresh。
- `access render-single-origin-optional-login` 从既有私有 config 和完整 inventory 生成**同一实例**私有候选配置；输出必须是显式安全路径，不是公开下载文件，不能用旧双实例候选代替。
- 页面采集/渲染命令只写显式输出路径；`account-limits subscriptions` 管理 ChatEnv 中的跟踪引用，写操作默认预览、`--execute` 才保存，不签发凭据或消费卡片。所有命令均不得输出 Token、代理凭据或密码。
- `runtime maintain` 可替换 runtime config，并可按显式选项重启 service。
- `runtime instance` 的 init/configure/set-login/render-launchd 默认只计划；`--apply` 分别创建私有只读实例、在同一命名 profile 内停用或重新启用页面与已启用账号、向命名 ChatEnv profile 保存敏感真实密码与独立会话密钥，由原生 Go 内部生成 bcrypt hash，或将 launchd 模板写入审核目录。`show` 只读。实例仍经原有 `refresh` / `runtime serve` 服务，执行时不能扩展已保存的清单。
- `runtime install-systemd` 与 `runtime start` 会修改或启动 user-level systemd 状态；`runtime status` 只回读安全状态字段。
