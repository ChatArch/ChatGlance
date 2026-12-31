# Personal workbench

The optional Python workbench serves the main site from snapshots. Guests can see public projects and bookmarks only. Main sites with the workbench disabled and named instances keep the [Go deployment](deployment.en.md).

## Install and enable

Install the extras in the main site's Python 3.10 or newer environment. This example includes read-only Server access. For a standalone workbench, install `ChatGlance[web]` and remove `server` from `modules`.

```bash
python -m pip install 'ChatGlance[web,server]==0.5.15'
chatglance --version
chatglance --tree
```

The main runtime lives at `$CHATARCH_HOME/glance`, by default `~/.chatarch/glance`. Save the following as `config/workbench.json` under that directory. Adapt the origins, bookmarks and modules. Include only configured collectors in `refresh_pages`.

```json
{
  "enabled": true,
  "host": "127.0.0.1",
  "origins": ["https://glance.example.org"],
  "modules": ["server", "projects", "sites", "account-limits"],
  "refresh_pages": ["servers", "projects", "sites", "account-limits"],
  "uptime_origin": "https://uptime.example.org",
  "public_bookmarks": [{"title": "Public projects", "url": "/projects"}],
  "bookmarks": [{"title": "Docs", "url": "https://docs.example.org/"}]
}
```

1. Configure exactly one administrator with a bcrypt password hash in `CHATGLANCE_LOGIN_ACCOUNTS` in the active ChatGlance profile in ChatEnv. Configure the web port, control listener and public origin there. Keep credentials in ChatEnv.
2. Bind `host` to loopback or private IPv4. Have the reverse proxy set a trusted Host for both services matching an HTTPS entry in `origins`. Route `/_chatglance/reset-policy/` to the root of the separate control service. Each origin has its own host cookie, session scope, Origin and CSRF checks.
3. Run `chatglance runtime check`, then start `chatglance runtime serve` and `chatglance runtime controls` through the existing service entries. Run `chatglance runtime check --live` and verify guest access, login, restricted pages and logout at each origin. Restart both processes after configuration or password changes. A password change invalidates old sessions on restart.

## Pages and snapshots

Sign in and create a page at `/p/<slug>`. Edit the page to arrange widgets, notes and HTTPS links. Hiding a navigation item leaves access unchanged. Reload after a concurrent edit returns HTTP 409. Preserve `glance/private/layouts.sqlite3` on upgrade. The same account shares layouts across origins. ChatLogin keeps sessions in `tokens/ChatGlance/workbench.sqlite3` under the ChatArch home.

`modules` selects workbench pages. With no explicit page arguments, `chatglance refresh` uses `refresh_pages`. Snapshots in `data/` become visible without a restart. Both manual and scheduled refreshes leave credits untouched.

- **Server** requires `ChatServe>=0.2.2,<0.3`, `CHATSERVE_AUTH=glance` and the same operator. ChatServe owns its host registry, SSH material and task records. Use `/server/` and `/server/tasks` to inspect resources, tasks and logs. Writes stay on the standalone site. Both sites share `glance/data/server-status.json` and one collection job. Set `page.publish: false` in `config/server-inventory.yml` to keep snapshots and offline history without publishing the Go page. Keep `servers` in the refresh list.
- **Projects** support `chatglance refresh projects --projects-owner ChatArch,OmniCAS`. Filter by organization in the multi-owner toolbar. Guests see counts from public repositories only. Published package probes run only for the first owner.
- **Sites** optionally use `uptime_origin` for an accessible HTTPS Gatus root. The collector reads names, success flags, times and HTTP status codes for the first 100 default-group monitors. Unregistered sites have unknown status. Collection failures retain the previous snapshot. An explicit database takes precedence.

### Repository annotations

Add an owner-only `config/project-catalog.json` to the main runtime. Key reviewed entries by full repository name. Replace the file atomically and reload the page. Scheduled refreshes preserve this file.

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

A repository must already be visible in the viewer’s snapshot. Review public text before using `public: true`, the only setting that permits guest access to an annotation. Each record requires a category of up to 32 characters. Optional fields include at most eight tags of 24 characters each and a summary of up to 240 characters. Names are case insensitive. Duplicate or invalid entries are ignored. Unreviewed rows appear under 待归类. With no matches, the original repository type groups remain.

Group by main purpose and tag reusable templates with 模板. The 占位 tag is reserved for ChatArch placeholders such as bare scaffolds, plans and minimal examples without useful functionality. Use the 占位 shortcut to show them or select 排除占位 in the tag menu to hide them. Reassess entries after renames, transfers, visibility changes and new implementations. Tags stay in the workbench and never update GitHub.

Open `/projects?org=ChatArch&view=category&tag=占位` for the grouped view. Use the optional `category` parameter to select a purpose. Local search and filters apply across all four views. The PR-issue count includes only repositories with open work. The table retains the original type reported by the collector.

## Subscriptions and browser credits

Enable `azure-student-credit` or `openai-api-credit` under `sources` in the main runtime's `config/resource-subscriptions.yml`. Match each `id` to ChatBrowser. A separately configured daily ChatBrowser job writes `private/<type>/<id>.browser.json`. Azure for Students also accepts a dated manual balance in `private/azure-student-credit/<id>.json`. The workbench preserves the provider's balance date, displays recent changes and collection failures, and flags browser readings older than 36 hours.

## Subscription details

Sign in and open `/account-limits`. The overview groups configured sources by developer grants, Codex accounts, model limits and network traffic. Select a category to focus on it and copy the URL to return to it later.

- The signed-in dashboard and subscriptions view list failed or stale accounts, grants, model quotas and traffic sources with the last successful check. Retained balances are historical. With ChatBrowser 0.2.8, an explicit empty OpenAI grants list for the verified project shows $0.00 and no grant records. This excludes paid credits.
- Expand a grant to see its dates, breakdown and provider links. Existing links such as `#gemini-ultra-credit` open the grant and show its application status.
- Compare usage, reset times in Beijing and reset cards across accounts. Filter to accounts needing attention or expand one to inspect its latest observation, errors and reset settings.
- Model limits show three models by default. Search includes collapsed rows. Clear the search to restore the previous disclosure state. The traffic section shows each provider and package separately.

Switching categories, searching and opening details work locally. They do not trigger collection or consume reset cards.

### Automatic updates and observation times

The page reads the latest results every minute while visible and when you return to it. The server timestamp at the top shows when the server generated its snapshot. Completed refresh notices briefly replace the time, then the current timestamp returns. The page keeps your filters and expanded rows when a job finishes. Open the refresh explanation beside it to see how each source updates. Times use Beijing time. Balance and expiry dates come from the provider.

- The server checks Codex accounts, reset cards, XMRth and Alibaba Cloud traffic on its schedule. Expand an account to compare the latest attempt, last successful reading and reset card check. Each source can update independently. Historical values come from earlier successful checks.
- Chrome must be running, signed in and authorized for each site. ChatBrowser checks grants and free model quotas daily at 09:00 Beijing time. Starting in 0.2.3, it also checks AI Studio free quotas hourly. Earlier extensions keep the daily schedule.
- For temporary failures, ChatBrowser retries 5 and 30 minutes after the first failure. Version 0.2.3 also retries AI Studio availability redirects. If retries fail, it rechecks AI Studio free quotas and Gemini Ultra grants hourly until recovery. Successful grant checks return to the daily schedule. Check the extension for timing. For sign-in, identity or permission errors, verify the account, project and site access.
- The refresh button starts server collection. Browser sources use the results already saved by ChatBrowser. Page updates and manual refreshes never redeem reset cards, apply grants or add prepaid funds.

The workbench omits the reset calendar and public forecasts. Account rows retain reset times and credit details. Only an explicitly confirmed **强制用一张卡** can spend a credit.

## Kling

After signing in, open `/account-limits#kling` for the plan, credit balance and observation time. The [official CLI](https://www.npmjs.com/package/@klingai/cli-cn) reports `availableRemainCredits` without a daily grant breakdown. The workbench shows this balance once. Eligibility to use bonus credits may vary by channel.

1. Install the official mainland CLI on the collector host with an executable at `~/.local/bin/kling` and ensure Node.js is available. Use an already authorized account. The collector runs only `kling account --quiet` without starting a login, opening a browser or generating content.
2. Under the main runtime, create an owner-only `private/kling/account.sha256` file with the lowercase SHA-256 hex digest of `kling-cn/<userId>`. Substitute the decimal ID returned by the CLI and hash without a trailing newline. Credentials stay with the CLI.
3. Append `- {id: kling, type: kling, enabled: true}` to `sources` in `config/resource-subscriptions.yml`. Refresh subscriptions or wait for the scheduled server refresh. Page views only read snapshots. An account mismatch hides the balance. Readings expire after 90 minutes or at midnight in Beijing.

## Google AI

Open `/account-limits#google-ai` after signing in to the main workbench. The first row shows the Gemini group's Antigravity usage over five hours and a week. Expand it for the other model group and the dated Google One plan. The plan and list price are manually verified. Server refreshes update quota readings, marked stale after 90 minutes. Developer grants and free Gemini API limits stay separate.

1. Verify the same account in Google One and `~/.local/bin/agy login --status` as the service user. Check `agy usage --json`.
2. Create an owner-only `private/google-ai/plan.json` under the runtime with `plan` (e.g. `Google AI Pro`), `plan_checked_on` (YYYY-MM-DD) and `account_sha256` (lowercase SHA-256 hex of the casefolded UTF-8 login email). Optional verified fields are `member_since`, integer `storage_tb`, `managed_by` and a two-decimal string `monthly_usd`.
3. Add `{id: google-ai, type: google-ai, enabled: true}` to `sources` in `config/resource-subscriptions.yml` and refresh subscriptions. A different login suppresses prior usage. Page views only read snapshots. No API key or model request is needed. Disabling the source hides the row immediately.

### Independent Antigravity accounts

For each additional account, register a source such as `{id: google-ai-team, type: google-ai, enabled: true, label: Team, usage_source: antigravity-cli}`. Put the matching `id`, dated plan and account digest in `private/google-ai/google-ai-team.json`. The plan cannot specify an executable or login path.

Each account uses a private CLI home at `$CHATARCH_HOME/tokens/Antigravity/<id>` under the default root `~/.chatarch`. Create an owner-only directory (0700). Authorize this account once using the installed official CLI with HOME and USERPROFILE set to that directory and `AGY_CLI_FORCE_FILE_TOKEN_STORAGE=1` for that process only. Before enabling the source, verify that an empty directory does not inherit the primary account and check both sign-ins with `agy login --status`. Leave the source disabled if the installed CLI cannot isolate them.

Scheduled checks verify identity before and after a single `agy usage --json` read. They never launch sign-in or switch the primary account. A missing login, mismatched identity, failed read, elapsed reset or reading older than 90 minutes hides the previous quota. Page views never invoke the CLI.

### Gemini web usage for additional accounts

You can give the original account a short `label`. Add each additional account with a unique entry like `{id: google-ai-team, type: google-ai, enabled: true, label: Team, usage_source: gemini-web}`. Store its matching `id`, plan and verification date in `private/google-ai/<id>.json`. An optional `gemini_usage` object holds a dated [Gemini web reading](https://gemini.google.com/usage) with `observed_at` and two entries, `5h` and `weekly`, each containing `used_percent` and an optional `reset_at`. Include time zones. Web observations never invoke the local CLI. Refresh preserves the observation time and drops old readings at reset.

### Automatic Gemini web usage by account

Keep the `gemini-web` source above. Add `"auto_update": true` and `"account_sha256"` to that account's `private/google-ai/<id>.json` plan file. Use the lowercase, 64-character hexadecimal SHA-256 digest of the trimmed, lowercased login email encoded as UTF-8. Use a separate browser profile signed into that account and schedule the paired collector every 30 minutes.

The collector atomically writes `<id>.browser.json` in the same private directory. Only the following fields are accepted.

- `schema` is the integer 1. Both `id` and `account_sha256` must match the configured account.
- `attempted_at` records the latest check. Use UTC timestamps with second precision such as `2026-12-01T10:00:00Z`.
- For `status` equal to `ok`, `last_success_at` must equal `gemini_usage.observed_at` and be no later than `attempted_at`. The other two fields of `gemini_usage` are `5h` and `weekly`. Each holds a numeric `used_percent` between 0 and 100 and a `reset_at` timestamp or `null` when unknown.
- For `auth_error`, `account_mismatch`, `network_error` or `invalid_data`, set both `last_success_at` and `gemini_usage` to `null`.

The signed-in subscriptions page and home summary read this file directly. Automatic mode ignores manual readings and saved snapshots. A failure hides usage immediately. Observations older than 90 minutes are marked historical and each window disappears at reset. The plan verification date stays separate. The workbench never displays the account digest, launches the browser or switches accounts. Remove `auto_update` or set it to `false` to restore manual readings.

## Gemini API free tier

ChatBrowser 0.2.2 and later report redirects to the AI Studio availability page separately. The workbench dates the last observation and marks current usage as unknown. Once access returns, refresh from the extension or wait for the next scheduled check.

Bind a free project in ChatBrowser on the main workbench host. Allow access to Google AI Studio and sync once. Verify that `private/gemini-api-free/free.browser.json` exists. Append `- {id: free, type: gemini-api-free, enabled: true}` to `sources` in `config/resource-subscriptions.yml`. Omit keys, project IDs and account details. Open the signed-in subscriptions page to read the local observation. Use `enabled: false` to remove the card.

[AI Studio](https://aistudio.google.com/rate-limit?timeRange=last-1-day) reports peaks over the past day against each model’s project-wide limits for requests per minute (RPM), input tokens per minute (TPM) and requests per day (RPD). Daily limits reset at midnight Pacific time. Peaks cannot establish today’s remaining allowance. The card lists models with a free allowance, distinguishes missing and unlimited values, flags readings older than 36 hours and hides old data on a project mismatch or tier change.

## Gemini Ultra developer grant

Append `- {id: ultra, type: gemini-ultra-credit, enabled: true}` to the main runtime’s `sources` list in `config/resource-subscriptions.yml`. This signed-in card shows the monthly offer, expiry, billing account availability and application status from [Developer Program benefits](https://me.developers.google.com/benefits). Check billing for the available balance. Eligible credits take priority, then usage can incur charges or draw on prepaid funds. See [billing rules](https://aistudio.google.com/docs/billing#buy-credits).

Bind an account digest in ChatBrowser and optionally grant access to the benefits site. The collector reads the offer without applying credits or making payments. It writes `private/gemini-ultra-credit/ultra.browser.json`. Before the first sync, an owner-only `ultra.json` in the same folder can carry a manual observation, for example `{"observed_at":"2028-06-15T01:00:00Z","grant":{"month":"2028-06","monthly_usd":40,"expires_on":"2029-06-15","billing_available":false,"applied":false}}`. Omit identifiers, keys and payment details. The browser file takes precedence. Account mismatches hide previous offers. Observations over 36 hours old show a warning, and the new calendar month requires a new observation.

## XMRth daily check-in and traffic

This card appears only on the signed-in main workbench's `account-limits` page. A daily ChatClash job on the remote host handles check-in. ChatGlance reads the plan, expiration, relay and direct traffic, reset date and check-in receipt during refresh. It never logs in, checks in or writes the session.

1. On the host holding the `xmrth` session, install ChatClash 0.1.12 for `~/.chatarch/venvs/chatclash-checkin/bin/python`. Verify the local proxy uses loopback port 7890 and the existing daily job writes `~/.chatarch/chatclash/checkin/xmrth/latest.json`.
2. Install `src/chatglance/xmrth.py` from the matching ChatGlance release unchanged as `~/.chatarch/chatclash/checkin/xmrth/glance.py` on that host. Verify the SSH host key in advance and configure noninteractive access for the system user running the main refresh job. Credentials and subscription links stay on the remote host.
3. Add the source below to the main runtime's `config/resource-subscriptions.yml`. If `sources` already exists, append just the list item. Replace `quota.example` with the verified SSH host or alias.

```yaml
sources:
  - id: xmrth
    type: chatclash-xmrth
    enabled: true
    ssh_host: quota.example
```

Verify with `chatglance refresh account-limits --no-restart` and include `account-limits` in the regular refresh schedule. Both ends of SSH accept only allowlisted fields. Readings older than 90 minutes are marked stale. A failed refresh shows a warning and can reuse the last success for the same source and host only. A missing or invalid receipt leaves check-in unconfirmed. Set `enabled: false` to remove the card.

## Rollback

Keep the original Go templates, binary, service entries, virtual environment and proxy configuration. To roll back, stop the workbench processes, restore the original configuration, entries and proxy routes, then start the old services. Legacy weather, RSS and release widgets require separate setup. Linux `runtime install` still targets Go deployments.
