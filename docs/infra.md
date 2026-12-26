# Server inventory and native refresh

ChatGlance owns collection, rendering, candidate validation, backups and publication in the installed package. The server page is generated from a reviewed inventory and read-only SSH probes; it does not require a source checkout or a machine-local business script.

## Native home calendar markers

Authenticated home keeps Glance's original `calendar` widget, month arrows, grid and current-day style. ChatGlance places hidden date markers immediately after that widget in authenticated columns only; the shared `document.head` contains only the package's exact, data-free marker script, allowlisted by optional-login validation. Guest columns contain no account markers. Solid outlines indicate confirmed public reset events; dashed outlines and tooltips identify account-window forecasts as non-official. Generate this through the installed `refresh account-limits` pipeline, not by copying static month HTML back into the dashboard.

## Inventory

Keep the real inventory beside the runtime configuration, outside Git and distribution artifacts. For example:

```yaml
page:
  name: "服务器"
  slug: "servers"
  widget_title: "服务器状态"
inventory:
  default_candidates: false
  hosts:
    - alias: "infra-primary"
      server_id: "datacenter-primary-01"
      hostname: "192.0.2.10"
      port: 22
      user: "service-user"
      label: "primary"
      group: "infra"
      connection_kind: "内网连接"
collection:
  timeout: 18
  workers: 4
```

`alias` selects existing SSH configuration and keys. `server_id` is optional;
when absent, last-good derives a stable SHA-256 ID from alias plus the reviewed
`hostname`, `port`, and `user` connection fence (explicit values override the
SSH selection). An explicit ID remains fenced by all connection fields. Review
membership explicitly; do not include every historical SSH alias automatically.
An unresolvable identity is collected without last-good reuse. The template
`examples/server-inventory.example.yml` documents the same structure.

## Refresh through the installed CLI

```bash
chatglance refresh servers \
  --runtime-home "$HOME/.chatarch/glance" \
  --server-inventory "$HOME/.chatarch/glance/config/server-inventory.yml" \
  --json-output
```

The command shares the runtime lock, collects a candidate snapshot, renders the page, validates the complete candidate with the configured Glance binary, backs up replaced artifacts and publishes transactionally. It restarts the configured Glance service at most once if content changed. Use `--no-restart` when a supervisor owns the separate apply step.

Manual and scheduled refreshes publish the truthful current offline status by
default. If the identity fence matches, the same native card retains the last
successful CPU, memory, GPU, disk/device and system facts, labels them as
historical, and shows both last success and this attempt. A new or changed
identity says that no historical data is available. Use
`--no-allow-offline-regression` only when an operator intentionally wants the
legacy gate that keeps the whole prior server artifact. A removed inventory
member is a membership change and is not re-added from cache.

## Account-level shared traffic (optional)

Install `ChatGlance[aliyun]` into the same Python environment that runs the
main Glance service. The extra provides the Aliyun OpenAPI client and ChatTool's
registered `Aliyun` ChatEnv schema. Keep the AccessKey only in that host's
`~/.chatarch/envs/Aliyun/<profile>.env`, created/maintained through ChatEnv;
never put it in a command, inventory, log, Git checkout or another host. Place a
reviewed copy of `examples/resource-subscriptions.example.yml` at the main
runtime's `config/resource-subscriptions.yml`, replacing only its nonsecret
profile label. Independent instances do not inherit this source.

```bash
chatglance refresh account-limits --runtime-home "$HOME/.chatarch/glance" --no-public-reset --no-restart --json-output
```

This native installed CLI is the reusable collector, renderer, validator and
publisher; a task-local probe is not a deployment script. Both manual and scheduled refreshes
only read the status of reset credits. The existing web service
reloads the changed Glance YAML; check the refresh journal's `published`
field and `data/account-limits.json` resource status/`last_successful_at`, not
just CLI exit zero. A partial exit can reflect a separate account failure even
when the cloud card is fresh; when `permission_denied` or `invalid_data` is
reported, do not manufacture zero traffic. The resource card displays one
progress bar per pack with remaining balance and notes exhausted packs
separately. For the official resource-package API, a nonzero unit mismatch is
rejected; `0 Byte` for an exhausted GB pack is an exact zero and safe to show
as exhausted. The BSS read permission is `bss:DescribeInstances` on `*`.

## XMRth traffic and check-in receipts (optional)

See the [workbench deployment guide](site/workbench.en.md) for the remote
ChatClash 0.1.12 helper, SSH requirements and `chatclash-xmrth` configuration.
Only the main workbench reads this source. Daily check-in stays on the session host.

## Browser credit cards (optional)

On the login-protected main workbench, enable `azure-student-credit` or
`openai-api-credit` in [`config/resource-subscriptions.yml`](../examples/resource-subscriptions.example.yml).
One source of each type can coexist with Aliyun. Give each a unique, stable
`id` matching the ChatBrowser collector. The optional OpenAI `monthly_usd`
is a positive decimal **string** for the expected Pro grant. The card leaves
the balance unknown until a successful collection.

Configure ChatBrowser separately to check the provider daily. Its native host
atomically replaces `private/<type>/<id>.browser.json` under the main runtime.
Keep directories private (0700) and files owner-only (0600). For example,
`private/azure-student-credit/students.browser.json` may contain

```json
{
  "schema": 1,
  "status": "ok",
  "attempted_at": "2026-03-06T04:00:00Z",
  "last_success_at": "2026-03-06T04:00:00Z",
  "balance": {"total_usd":"80.00","remaining_usd":"64.20","observed_on":"2026-03-05","expires_on":"2026-09-30"},
  "history": [
    {"total_usd":"80.00","remaining_usd":"64.20","observed_on":"2026-03-05","expires_on":"2026-09-30"}
  ]
}
```

Store UTC timestamps with `Z`, USD strings with at most two decimal places and
the provider's usage-through date in `observed_on`. History holds at most 90
observations in ascending date order, one per date, including the latest.
Keep login details, page content, raw errors and account identifiers out of
these files. On failure set `status` to `auth_required`, `account_mismatch`,
`invalid_data`, `network_error`, `timeout` or `browser_error`. Advance only
`attempted_at` and preserve the last successful observation. Before the first
success use JSON null for both `last_success_at` and `balance` and an empty list
for `history`.

The signed-in subscriptions page reads the local files on each load. Scheduled
refreshes and `chatglance refresh account-limits` read them too. ChatGlance
never signs into the providers. The card flags failures and a missed check
after 36 hours. It shows balance changes over at most seven days, stopping at
a change in grant total or expiry or an upward adjustment. Named instances
omit the cards.

## Azure for Students credit (optional)

An existing `private/azure-student-credit/<id>.json` can supply a manually
verified balance before the first successful browser check. Its complete
contents are the four fields of the `balance` object above. Read the selected
subscription's [Microsoft Balance](https://www.microsoftazuresponsorships.com/Balance)
page for total and remaining USD, the usage-through date and offer expiry.
The [Usage](https://www.microsoftazuresponsorships.com/Usage) report can span
several grants. Replace the file atomically. The card computes expiry in
Beijing time and flags provider dates seven days old for review.

## Scheduled execution

Point the existing user timer at the installed command, not `scripts/refresh-server-status.sh` or a source checkout:

```ini
[Service]
Type=oneshot
ExecStart=%h/.chatarch/venv/bin/chatglance refresh servers --scheduled --runtime-home %h/.chatarch/glance --json-output
```

Preserve the established timer cadence. For a complete site use `chatglance refresh --scheduled`; without page arguments it selects configured generated pages. Retire old wrapper references after verifying the installed command and service.

## Runtime artifacts and acceptance

Runtime files include `data/server-status.json`, the rendered page YAML,
`private/server-last-good.json`, `private/refresh-history/`,
`config/glance.yml`, staging candidates and backups. They are data, not another
implementation of the refresh pipeline. Credentials and private deployment
values stay outside the repository. The complete identity, legacy-bootstrap,
timestamp, journal and rotation schemas are in
[Refresh history and server last-good state](refresh-history.md).

Verify the CLI exit status and each page's result, not only systemd `active` or exit zero from an older wrapper. Re-read snapshot timestamps, changed/partial status and the real authenticated page. A failed page retains prior display values and must not be described as freshly collected.

The lower-level `servers collect`, `validate-refresh`, `render-page` and `update-config` commands remain available for explicit staged workflows. They are not prerequisites for writing a new orchestration shell script.
