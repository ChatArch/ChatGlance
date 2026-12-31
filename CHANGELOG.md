# Changelog

## Unreleased

## Unreleased

## 0.5.17 - 2026-12-31

- Add a read-only Qiniu Cloud resource-pack source backed by the ChatEnv `Qiniu` profile. Display monthly totals, used amounts and remaining quota in the traffic section.

## Unreleased

## 0.5.15 - 2026-12-31

- Show the membership tier and credit balance from the official Kling CLI in the signed-in subscription table. Include the source in regular refreshes and health reporting. The balance is displayed once, without inferring a daily grant.

## 0.5.13 - 2026-12-29

- Surface failed and stale sources across all subscription sections on the private dashboard and detail page. Mark retained balances as historical.
- Recognize explicit, project-verified empty OpenAI grant lists from ChatBrowser 0.2.8. Keep missing, malformed and mismatched observations separate from zero.

## 0.5.12 - 2026-12-27

- Refresh named Antigravity accounts with the official CLI in separate private homes. Check the account before and after each usage read. Never launch a sign-in during a scheduled check.
- Keep the primary login unchanged. Suppress unverified, expired and mismatched readings on independent accounts.

## 0.5.11 - 2026-12-27

- Remove automatic and policy-based reset card use. All collectors and refresh jobs are read-only for credits. Only the signed-in, explicitly confirmed force action can spend one card.
- Add `runtime backups rotate` with a seven-day default, preview and opt-in removal of recognized refresh bundles and legacy configuration backups. Preserve manual archives and deployment state.

## 0.5.10 - 2026-12-26

- Read opt-in Gemini web observations for named Google AI accounts. Verify the source and account before showing usage, report automatic checks independently of plan dates, and hide readings when checks fail or windows reset.

## 0.5.9 - 2026-12-26

- Retire the workbench reset calendar and its external feed. Existing layouts retain their other widgets, order and revision. Account reset times and credit settings remain available. Policies requiring a forecast keep blocking automatic and checked redemption without one.
- Describe the hourly AI Studio checks and recovery schedule available with ChatBrowser 0.2.3.

## 0.5.8 - 2026-12-26

- Identify AI Studio redirects to the availability page. Date retained model limits and differentiate them from current usage.

- Keep multiple Google accounts separate by label and URL. Dated Gemini web observations expire per window and never read another account’s Antigravity session.

- Add an opt-in personal Google AI row to signed-in subscriptions. Compare dated Google One plan details with read-only Antigravity usage and reset times. Keep account switching, stale data, developer grants and API quotas separate.

## 0.5.7 - 2026-12-16

- Show the current subscription timestamp after transient job feedback. A saved receipt no longer hides automatic updates.
- Refresh subscription data in place after job completion. Keep searches, filters and expanded rows intact, including when the page was opened during a scheduled run.

## 0.5.6 - 2026-12-16

- Check authenticated subscription snapshots every minute while the page is visible and when returning to it. Preserve filters, searches, disclosures and active controls. Revalidate private data before returning a conditional response.
- Show last successful observations separately from failed attempts, including each account’s reset credits. Mark unavailable sources and explain automatic retries.

- Group workbench subscriptions by developer grants, Codex accounts, model limits and network traffic. Add shareable category links, an account attention filter and a model search that includes collapsed rows. Existing resource links open their category.

- Add an opt-in Google AI Ultra monthly developer grant card to the authenticated main workbench. Validate dated manual or ChatBrowser observations. Keep Cloud credit status separate from Gemini API limits and never infer an available balance.

- Add optional, reviewed repository summaries, purpose groups and tags to the workbench. Search within one or all organizations, filter placeholders, and share a filtered project view. Only explicitly approved annotations on public rows reach guests.

- Display Google AI Studio free-tier rate limits in the signed-in main workbench. Read a daily ChatBrowser observation of peak requests and input tokens per model. Hide cached values if the project or tier changes. No API key is needed in ChatGlance.

## 0.5.5 - 2026-12-15

- Add an opt-in personal workbench for the main runtime. ChatLogin isolates sessions by origin. Guests see public projects and bookmarks. Signed-in users can arrange pages and widgets, save notes and links, view the reset calendar and manage subscription controls.
- Read snapshots directly in the workbench. The existing serve, check, refresh and maintenance commands use the configured runtime. Glance Go and named instances retain their original deployment paths.
- Mount read-only Server resources, tasks and logs through ChatServe 0.2.2 for the same operator. Set `page.publish: false` in the main server inventory to keep collecting JSON and offline history without publishing the Go page or its controls.
- Collect projects from multiple owners with comma-separated `--projects-owner` values. Scope category overrides, links, reports and CLI evidence by full repository name. Limit package execution to the first owner and preserve the previous page on failed or empty multi-owner listings.
- Filter the project table, pushes, triage and categories by organization. Derive guest totals from public rows and place the authenticated refresh control in the multi-owner toolbar. Keep the single-owner layout.
- Allow a remote HTTPS Gatus service for workbench site snapshots. Remove unregistered monitoring links and keep the previous snapshot on collection failure.
- Display dated Azure for Students observations and daily ChatBrowser snapshots for Azure and ChatGPT Pro API credits. Show recent changes, failures and overdue checks while retaining the provider date and last verified balance.
- Add a read-only `chatclash-xmrth` source for the signed-in main workbench. Read the plan, expiry, traffic and daily check-in receipt over SSH. Mark observations older than 90 minutes as stale and leave login and check-in to the remote ChatClash job.
- Exercise the Web and Server extras in CI on Python 3.10–3.12 and verify the packaged workbench assets and integration imports after wheel installation.

## 0.5.4 - 2026-11-23

- Publish the reviewed, data-free native-calendar decorator alongside the page update during account refresh. v0.5.3 restored the calendar markup but the refresh pipeline dropped its document head, leaving date markers inactive; add a regression for the complete published config.

## 0.5.3 - 2026-11-23

- Restore the original authenticated home Glance Calendar in place, including its previous/next month arrows, six-week grid and current-day styling. Overlay confirmed reset dates and visually distinct account-window forecasts on native date cells instead of replacing the calendar with static month tabs. Keep marker data authenticated-only and a narrowly reviewed data-free script shared with guests; no reset-card controls or subscription-page layout change.

## 0.5.2 - 2026-11-23

- Add the optional, runtime-scoped Aliyun shared-traffic resource card, native collector, ChatEnv-backed profile ownership, reusable inventory example and infra instructions; reject incomplete provider data and keep stale/unknown results honest.
- Display one card with independent progress bars for packages with remaining traffic and a separate count for exhausted packages. Accept the provider's exact `0 Byte` remaining amount for a GB pack without permitting nonzero mixed units or merging package balances.
- Keep the original per-account reset-credit disclosure, popover and read-only status refresh unchanged while removing the large official reset-calendar panel from the subscription page. Replace the original authenticated home calendar slot with a reset calendar that distinguishes confirmed official events from projected seven-day account windows; remove the redundant home bookmark. Restart the original controls supervisor after updating the installed Python package so the running process does not retain stale configuration behavior.

## 0.5.1 - 2026-10-25

- Store new instance login passwords as sensitive real ChatEnv values with independent session keys. Pass an escaped YAML scalar through the private Go child environment and let native Go hash the password internally; generated config and CLI output retain references only.
- Migrate an instance's legacy hash login template when `set-login --apply` configures a raw password, with publication/profile rollback on failure. Keep unchanged hash-only and indexed login configurations compatible.
- Remove Python bcrypt from runtime dependencies; retain it only for development fixtures.

## 0.5.0 - 2026-10-25

- Add secret-free, read-only instance manifests with selected projects, servers, sites and account-limits pages. Each instance assembles its own snapshots and Glance YAML through the existing collectors and renderers; the unconfigured main runtime retains its previous behavior.
- Pin instance collection and native Go login to one explicit named ChatGlance profile and a fixed enabled CRS subscription subset. Bind its ChatEnv home and optional shared Go binary path in the manifest. Scheduled refresh remains non-consuming, controls and maintenance are unavailable, and Go startup rejects a config with pages outside the manifest.
- Add plan-first `runtime instance` commands for creation, enabling or disabling selected modules and accounts in the same named profile, inspection, safe bcrypt/session-key provisioning, and review-only macOS launchd template rendering. Preserve native Glance's proxied HTTPS login context and reject altered server/auth definitions before serving. Changed instance pages reload only their verified owned web label; Linux user-systemd legacy behavior remains intact.
- Fail closed if an instance's explicit account registry disappears during collection or its backup directory becomes unsafe. Make `set-login` honor shared interactive controls and require an explicit source before reading piped passwords.

## 0.4.0 - 2026-10-25

- Add explicit per-account subscriptions backed by independent named CRS ChatEnv profiles, with dry-run-first list/add/enable/disable/remove CLI and importable APIs. Keep the legacy shared-profile mapping compatible until the first managed migration.
- Keep an empty registry authoritative, validate the complete batch before I/O, retain removed-label identity fences, and deny stale account controls after tracking stops. Newly added accounts remain automatic-use disabled; tracking never issues or rewrites credentials.
- Serialize all account collection, legacy migration, registry changes and policy/consume controls through a per-ChatArch-home configuration owner, independent of runtime placement while preserving independent provider failures as truthful partial results.

- Preserve an existing, explicitly paired optional-login guest home with the reviewed four-bookmark shape through project refresh, maintenance and candidate rendering. Continue generating the canonical two-bookmark home for first-time conversion and reject unsafe links or extra public content.
- Preserve refresh PID-reuse fencing on macOS with native `libproc` process-birth identity while retaining Linux `/proc` behavior.
- Allow authenticated controls to opt into an explicit RFC1918 IPv4 bind while keeping `127.0.0.1` as the default and retaining the same login, origin and CSRF checks.
- Restart changed Glance services through the canonical `chatarch-glance.service` user LaunchAgent on macOS: validate its native-serve runtime topology, wait boundedly for bootout before bootstrapping that exact job, then require a stable new launchd PID and bounded guest-home readiness before recording success. A failed bootstrap/readiness check attempts bounded recovery of the same verified job while retaining failure reporting. Browser refresh and note save use the same runtime context. Linux continues to use `systemctl --user`.
- Delegate controls login checks to the reviewed literal private IPv4 Go bind, preserving the negative guest probe and positive cookie check without a proxy or redirect.

## 0.3.4 - 2026-10-09

- Make the existing server refresh control visibly labeled and preserve its click target.
- When the same page is already refreshing, attach the click to that exact running page instead of recording a no-op busy attempt; unrelated page locks remain explicit busy results.

## 0.3.3 - 2026-10-07

- Keep the original projects/server manual refresh indicator running until its exact invocation ends, including transient status-read failures and same-tab reloads.
- Show a persistent Refresh completed receipt with that invocation's completion time, separate from data observation and unrelated scheduled runs.

## 0.3.2 - 2026-10-07

- Fix the original account popup's Refresh status action: user-triggered, selected-account non-consuming reads, visible running/success/failure, updated status time and preserved scheduled-check time in a private latest-row cache.
- Remove the added subscription header control. Background scheduled runs no longer animate untouched manual refresh buttons.

## 0.3.1 - 2026-10-07

- Make server-note actions explicit: Save, Cancel and Clear; successful saves/cancellation close the card popover, cancellation discards unsaved input, and Clear remains local until Save.
- Expose visible, run-correlated refresh progress and completed-versus-observed times for project/server/subscription pages; completion reloads the owning page, while contention/failure keeps old data truthful. Subscription refresh is authenticated and never consumes reset credits.

## 0.3.0 - 2026-10-06

- Keep truthful current offline server status while retaining identity-fenced last-good CPU, memory, GPU, disk/device and system facts in the existing native cards, with optional explicit or deterministically derived server IDs, readable separate attempt/success timestamps, and manifest-confirmed bounded legacy bootstrap.
- Journal manual, scheduled and browser refreshes under one allowlisted `run_id` schema, including busy, partial, validation, publication, restart and evidence-based interrupted outcomes without raw exception/config/account data.
- Add typed 30-day/256-MiB history limits plus importable list/show/prune APIs and `runtime history` CLI; pruning previews by default, enforces age and actual aggregate bytes, and protects latest/active/future/last-good/current-rollback runs.

## 0.2.2 - 2026-10-06

- Requires the maintained Go Glance `chatarch-v0.2.1` or newer for native overview header controls.

- Integrate private project/server refresh as one compact icon in the existing overview/header row; edit server notes from each card's name instead of separate control widgets. Public project controls remain absent.

## 0.2.1 - 2026-10-06

- Normalize systemd's omitted empty `EnvironmentFiles` and timer `ExecStart` properties, so real installed CLI adoption/checking works without weakening fragment, drop-in or executable identity checks.
- Verify both service/timer readback and missing-fragment rejection with regression tests.

## 0.2.0 - 2026-10-06
- Managed ownership now checks effective systemd fragments/drop-ins/commands, explicitly retires backed-up overlays, imports selected literal legacy env files into the typed provider, restores partial activation, and verifies binary restart recovery.

- Add dry-run-first CLI-owned installation, adoption, checking, service lifecycle, verified binary updates and private rollback, reusing native shared refresh ownership.
- Package tracked web/refresh/control/optional-maintenance templates and a complete public asset manifest; preserve reviewed unit names, cadence and explicit scheduled policies.
- Migrate multiple Go login users into sensitive typed ChatEnv account fields without changing signing key, bcrypt hashes, pages or snapshots; publish only environment references.
- Remove owner-specific SSH alias/subnet policy and private deployment notes from transferable source; use reviewed runtime `inventory.exclude` / `inventory.excludes` and generic non-connecting examples.
- Package loopback runtime templates, safe empty snapshots, review-only portable service units and thin package-owned lifecycle scripts.
- Add verified local Go-fork archive installation, provenance metadata and process-only typed ChatEnv login bridge; no automatic deployment or account actions.
- Require canonical 64-byte Go login keys, observed maintained-fork binary versions, opt-in provider-backed non-account schedules and own-service conditional restarts; provide bilingual deployment instructions and usable reviewed proxy example.

## 0.1.20 - 2026-10-05

- Derive default SVG destination labels from each service public URL; omit credentials, query strings and fragments.
- Resolve website-service domain/Uptime defaults from runtime inventory or typed ChatEnv, with no production-domain fallback.
- Document portable default inline SVG covers and optional explicit external covers.
- Add authenticated manual refresh controls for the projects and servers pages, with single-flight jobs, observed snapshot time and shared native refresh locking. Completion reloads the owning page's cards. Add revision-checked private server notes that survive collection; saving re-renders the existing snapshot and updates cards without probing hosts.
- Use `/projects` as the canonical slug for “项目” in normal and optional-login layouts. An exact reverse-proxy redirect for `/项目` remains a deployment dependency.

## 0.1.19 - 2026-10-01

- Add an authenticated “强制用一张卡” control with separate confirmation; it skips automatic business thresholds and cooldowns without changing saved settings, while requiring fresh exact-card reads, durable duplicate protection and verified readback. No-JavaScript or cancelled submissions cannot consume.

## 0.1.18 - 2026-09-24

- Add a private single-origin optional-login candidate API/CLI using Glance's session-selected authenticated columns. Preserve auth and routing, keep the existing `/项目` link, reject unsafe shared head/assets, and write explicit candidates atomically at `0600` with redacted failures.
- Keep guest allowlist and authenticated full project columns distinct through project updates, runtime maintenance and native refresh; existing private mode remains unchanged.
- Add an authenticated, CSRF-protected manual check-and-use control with an explicit confirmation dialog, fresh policy/account checks, exact-card selection and the scheduled scanner's shared idempotency ledger. Cancellation and no-JavaScript native submissions cannot consume cards; uncertain results never retry automatically.
- Prepare the first bilingual MkDocs Material site, strict CI docs build, same-repository PR preview at `dev/`, and root deployment workflow with preview preservation. Publishing and live Pages verification remain separate operator gates.

## 0.1.17 - 2026-09-23

- Add a fail-closed public project projector with an explicit nested row allowlist. It retains only literal `private: false` rows, omits source/owner, CLI, Env, package/evidence, visibility, and arbitrary metadata, validates all published external URLs, and recomputes public counts/categories without private totals.
- Add explicit private/public project rendering: the backward-compatible authenticated view labels literal visibility as `Public` or `Private` and malformed/missing values as `Unknown`; the anonymous view reprojects full inventory at its own render boundary and emits no visibility UI.
- Add a minimal anonymous Glance config transformation and `chatglance access render-public` candidate command. Public config never inherits auth, private pages/home widgets, or server values; an optional server mapping requires explicit validated `host` and `port` values. Candidate outputs must share a pre-existing non-symlink directory and are staged/fsynced at mode `0600`, atomically replaced as a rollback-safe pair, and reported through redacted errors.
- Route the anonymous home bookmark to Glance's exact `projects` slug so the public project link does not resolve to a trailing-slash 404.

## 0.1.16 - 2026-09-22

- Add a reviewed, explicit `网页` link column after `文档` on the `项目` page. Links come only from validated runtime project metadata with a declared page kind; they are never inferred from a repository name, documentation URL, CLI, Hub, or service relationship.

## 0.1.15 - 2026-09-22

- Remove the internal snapshot-freshness predicate from the human execution checklist. The planned refresh timestamp remains visible, while the independent business conditions retain their own pass/fail results.
- Add explicit reviewed project Web links to the `项目` table and detail popovers, preserving only allowlisted public HTTPS metadata from runtime inventory overrides without inferring links from other project relationships.

## 0.1.14 - 2026-09-22

- Bind automatic reset evaluation and its at-most-once consume call to the same fresh `--scheduled` account-limits refresh; opening or reloading the control popup never re-evaluates or redeems a card.
- Render each checklist item as the last planned refresh's independent pass/fail result, with a separate `上次计划检查` timestamp instead of turning every item into a generic pending state as data ages.
- Replace user-facing `待核对` wording with explicit failed-data or protected-result messages; internal uncertain receipts remain fail-closed and block duplicate consumption.

## 0.1.13 - 2026-09-21

- Add an opt-in CRS-managed subscription backend with typed CRS profile and account-ID mapping; upstream OAuth remains on the CRS service.
- Keep local Codex mode unchanged when no CRS profile is selected. CRS-mode mapping, dependency or authorization failures never fall back to local OAuth.
- Preserve per-account policies, non-consuming manual refresh, cached-display warnings and uncertain-consumption guards across the remote client path.
- Validate every account mapping before any forecast/account I/O or scheduled action; require ChatCRS 0.3.5 for the managed client.

## 0.1.12 - 2026-09-20

- Extend the package-owned `chatglance refresh` pipeline with explicit scheduled mode and non-secret collector inputs, so installed-package refreshes do not need a source checkout or host-local business scripts.
- Keep manual refresh non-consuming; explicit `--scheduled` follows the existing per-account policies while retaining the shared lock, partial-result handling, validated publication and at most one service restart.
- Request standard profile renewal from ChatCRS 0.3.4 and inherit each profile's backend Base URL for reset queries unless explicitly overridden; do not implement OAuth or activate local proxies in the dashboard.
- Preserve safe credential/error status and successful-observation timestamps; keep stale data display-only.

## 0.1.11 - 2026-09-17

- Show separate five-hour and seven-day usage bars with their own reset times when both windows are provided; do not invent absent windows or change the selected reset-policy window.
- Group reset-card information in a collapsible account-card section and add an authenticated decision popup with one independent automatic-reset switch per account.
- Retire the persistent global execution setting. Legacy configurations fail closed until migrated with their effective per-account states preserved; normal collection follows account switches, while explicit inspection and manual refresh never consume.
- Keep card typography native, center the popup, and highlight rolling-24h forecast probability, source update time and veto/unavailable states without claiming a low probability is safe.
- Parse only the current successful SSR route's snapshot from real inline script nodes; reject history, comments, inert markup and ambiguous data.

- Add optional exact quota-window selection for reset policy and the account card, so a weekly/total allowance never falls back to a five-hour window.
- Add an optional rolling-24h public forecast veto, with strict threshold, source timestamps, a two-hour freshness limit and fail-closed handling; this is an experimental probability, not prediction accuracy.
- Fetch the fresh public forecast before account decisions, keep cached history display-only, and recheck every guard before consumption. Manual refresh remains non-consuming.

## 0.1.10

- 新增安装包自带的 `chatglance refresh [PAGES]...` 与可复用 Python API，支持全部已配置页面或指定页面的只读手动刷新，不兑换重置卡。
- 手动刷新复用现有配置、共享锁、候选校验和备份，保留页面顺序；失败页不覆盖，部分结果明确返回非零，最多重启一次服务。
- 新增可选 `refresh-manual.sh` 薄入口；默认复用相同发行版本的 CLI 树证据，完整发行包探测为显式选项。

- 官方重置日历抓取失败或解析为空时，保留上次成功的完整历史，并显示缓存及最后成功时间；连续失败不会伪造缓存更新时间。
- 官方日历不再混入账号预计重置窗口采样，避免历史月份消失及错误高亮；同一天多次重置按实际事件数统计。
- 缓存仅用于展示，不参与自动重置卡决策；显式停用公共记录采集仍然生效。

## 0.1.9 - 2026-09-09

- Show real banked-reset count/expiry and per-profile policy/action status in subscription cards.
- Add published `account-limits collect` and importable collector using ChatCRS 0.3.3 GET-only reads instead of routine model probes.
- Require enabled policy, explicit execution, usage >=95%, more than 24h until natural reset and available cards >0; reserve account-scoped idempotency state before POST and block ambiguous outcomes.
- Keep the page read-only, configuration backend-owned, and stale/partial data display-only.

- Allow per-profile Codex quota probe models via `CHATGLANCE_ACCOUNT_LIMITS_MODELS`, preserving defaults for profiles without an override.

- Draw a red ring around today's Beijing date in the Codex reset calendar, while preserving the reset-event highlight when today is also a reset day.
- Always show the current month (by Beijing date) first in the Codex reset calendar switcher, so a new month appears automatically as the date advances even before any reset event is confirmed in it.
- Publish account-limits refreshes even when one Codex profile fails, preserving the last successful quota window while marking the current profile status as expired/unavailable.
- Add a top-level account-limits collection status banner and per-profile credential status lines without exposing token values.
- Call ChatCRS' importable Python Codex API from the account-limits collector and run the collector with the ChatArch Python environment, so Python code no longer shells back into the `chatcrs` CLI.
- Call ChatGH's importable Python repo-list API from project inventory refresh, removing `--chatgh-bin` / `CHATGH_BIN` from ChatGlance scripts and the `projects collect` CLI surface.
- Parse the current codexreset.org timeline markup so the official Codex reset calendar shows newly confirmed resets, and make the live refresh wrapper pin the ChatArch Python runtime instead of falling back to system Python.

## 0.1.8 - 2026-08-23

Project refresh timer and PR-issue label patch.

- Run source-based live refreshes with the ChatArch virtualenv Python when available so user-level timers do not import stale system-site ChatStyle packages.
- Rename the `项目` page triage tab and overview label from `待处理 PR / Issue` to `PR-issue`.

## 0.1.7 - 2026-08-22

Project detail CLI comment and switch release.

- Preserve inline `# ...` comments from `--tree-brief` in stored `brief_trees` and project detail code blocks.
- Show CLI and ENV detail modules behind a lightweight clickable switch when a project has ChatEnv/ENV metadata.

## 0.1.6 - 2026-08-22

Project detail brief CLI tree release.

- Prefer `--tree-brief` when collecting actual CLI tree evidence and render the brief CLI tree as a code block in project detail cards.

## 0.1.5 - 2026-08-21

ChatArch CLI runtime and typed environment alignment release.

- Replace the package-local Click tree renderer with ChatStyle `add_tree_option()` and expose registered `--tree` / `--tree-brief` output from the explicit `chatglance` root.
- Add bounded `chatstyle>=0.2.0,<0.3.0` and `chatenv>=0.2.10,<0.3.0` runtimes plus a typed, sensitive ChatGlance token profile at ChatEnv's storage path.
- Document command side effects and secret boundaries, keep checked-in full/brief trees aligned with the real registry, and add installed CLI/build/package checks to the Python 3.10-3.12 CI matrix.

## 0.1.4 - 2026-08-21

Project category count display patch.

- Show repository counts in each `分类` group title and align category ordering with the project table.

## 0.1.3 - 2026-08-21

Project page metadata, authenticated GitHub refresh, and live dashboard detail UX release.

- Reuse ChatGH's ChatEnv `GITHUB_ACCESS_TOKEN` as the final ChatGlance GitHub API token fallback after explicit env vars and repo-local git credentials, keeping project refreshes authenticated even outside the ChatGlance checkout.
- Add native-click `详情` popover cards to the `项目` inventory table with registered ChatEnv ENV keys, descriptions, sensitivity flags, and no values; dependency-only ChatEnv projects stay out of the ENV detail section.
- Sort the `项目` table by category with Python packages first, Node/npm packages next, service/docs/other projects after that, and Python early packages last.
- Add `chatglance servers --inventory-config` support for Infra/server inventory YAML: alias selection, exclusions, labels, collection defaults, and page metadata.
- Add `docs/infra.md`, `examples/server-inventory.example.yml`, and `scripts/refresh-server-status.sh` to document and automate the external static-data refresh path.
- Document which Infra content is source/config versus generated runtime data, including `server-status.json`, `server-page.yml`, and candidate Glance config refreshes.
- Render server collection timestamps, `Last Reboot`, generated snapshot times, and refresh-script backup names in Beijing time (`+08:00`).
- Add `docs/quickstart.md` for new-machine setup where Glance frontend configuration stays primary and the CLI remains a management helper.
- Add `chatglance projects collect` and `scripts/refresh-projects-page.sh` so the `项目` page data can be refreshed from current ChatGH/GitHub metadata before rendering, including private repository manifest reads via token environment variables or repo-local GitHub credentials.
- Add visible `刷新时间` / `generated_at` information to the generated `项目` page overview so PR/Issue data freshness is explicit.
- Normalize early Python package display on the `项目` page to `Python (early)` while deriving Python maturity from latest-PyPI actual CLI tree/help evidence; stale early/template categories are retained only as reviewed audit evidence and cannot demote complex packages such as ChatCRS.
- Keep regenerated `项目` pages immediately after the `ChatArch` home page, before `服务器`, instead of appending them to the end of the navigation.
- Add reviewed `网站服务` page generation with card layout, generated/hosted SVG cover support, public jump links, Uptime detail links, fixed `site-services.yml` inventory, and `scripts/refresh-sites-page.sh` candidate-validation workflow.

## 0.1.2 - 2026-08-09

Disk mountpoint visibility hotfix and deployment-record reframing.

- Fix Glance Disk `n/a` by writing `hide: false` for selected mountpoints when `hide-mountpoints-by-default: true` is enabled.
- Keep `hide-mountpoints-by-default` on local server entries instead of the widget root, matching upstream Glance docs.
- Let `runtime maintain` use meaningful local mountpoints: `/` always, `/home` only when it is an actual separate mountpoint.
- Reframe the repository as Glance website deployment source/records first; `chatglance` CLI remains an auxiliary management helper.

## 0.1.1 - 2026-08-09

User-level systemd service management release.

- Add `runtime install-systemd` to write, verify, daemon-reload, enable, and optionally start user-level Glance service/timer units.
- Add `runtime start` to start the current page through `systemctl --user`.
- Add `runtime status` for safe service/timer readback fields.
- Keep the service topology user-level only: `~/.config/systemd/user`, `systemd-analyze --user verify`, and `systemctl --user`.

## 0.1.0 - 2026-08-09

First workflow-verified ChatArch release target.

- Add reusable Glance `项目` page generation from repository inventory JSON.
- Keep project tabs focused on `最近提交`, `PR-issue`, `分类`, and `一览表`.
- Filter triage to repositories with non-zero PR/Issue counts.
- Patch Glance `server-stats` disk display to root-only with `hide-mountpoints-by-default`.
- Add `runtime maintain` for durable service-home maintenance.
- Add `runtime render-systemd` for direct Glance service plus chatglance maintenance oneshot/timer units.

## 0.0.1 - 2026-08-09

Initial PyPI placeholder/name-claim target for `ChatGlance` / `chatglance`.
