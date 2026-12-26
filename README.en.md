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

[Documentation](https://arch.gh.wzhecnu.cn/ChatGlance/) · [Source docs](docs/site/index.en.md) · [Changelog](CHANGELOG.md)

# ChatGlance

ChatGlance collects project, server, site and subscription snapshots for a personal workbench or a Glance dashboard. Enable the Python workbench on the main site to sign in with ChatLogin and arrange pages and widgets. Guests can see public projects and bookmarks only. Existing Go sites and named instances can keep their deployments.

## Install the personal workbench

Use Python 3.10 or newer in the main site's environment. Choose `ChatGlance[web]` for the workbench alone. The following command also installs ChatServe 0.2.2 or a compatible later 0.2.x release for read-only Server access.

```bash
python -m pip install 'ChatGlance[web,server]==0.5.10'
chatglance --version
chatglance --tree
```

Configure ChatEnv, `config/workbench.json` and allowed origins using the [workbench guide](docs/site/workbench.en.md). Run `chatglance runtime check`, then start the site with `chatglance runtime serve`. The workbench reads snapshots directly and picks up refreshed data without a restart.

- Filter projects by GitHub organization. Configure [repository annotations](docs/site/workbench.en.md) to search summaries, browse by purpose and filter tags or placeholders. Site health can come from remote Gatus. Server reuses the existing server snapshot and provides read-only access to resources, tasks and logs.
- Add a [personal Google AI subscription](docs/site/workbench.en.md#google-ai) above Codex accounts in the signed-in workbench. The main runtime reads Antigravity usage only when configured. Additional accounts can display account-bound Gemini web readings from a browser collector scheduled every 30 minutes.
- Browse grants, Codex accounts, model limits and network traffic in the signed-in subscriptions view. Filter accounts that need attention or search across all free models.
- Check the monthly Gemini Ultra developer grant, expiry and application status separately from the Gemini API limits. The offer does not establish a balance.
- Show per-model Gemini API free-tier peaks and limits over the past day via ChatBrowser. See [workbench setup](docs/site/workbench.en.md). ChatGlance needs no Gemini API key.
- The signed-in main subscriptions page can show Azure for Students and ChatGPT Pro API credits alongside XMRth traffic. The `chatclash-xmrth` source reads a summary and daily check-in receipt over SSH and flags readings older than 90 minutes. Login and check-in stay with the remote ChatClash job. See the [resource example](examples/resource-subscriptions.example.yml).

## Reset decisions and manual controls

Subscription cards collapse reset information by default. The workbench retains account reset times and controls but removes the reset calendar and public feed in 0.5.9. Existing layouts preserve other widgets. Any policy requiring a forecast continues to block automatic and checked credit use without one. Legacy Go sites retain their calendar. Each account has one independent automatic-reset switch, included in the execution checklist and paused/waiting/ready summary. Enabling requires explicit confirmation. The authenticated control popup has separate check-and-use and force-one-card buttons; force requires its own confirmation and does not change automatic policy. See [reset controls](docs/reset-controls.md) for security boundaries.

## Browser credit cards

The signed-in main workbench can display Azure for Students and ChatGPT Pro API
credits together. A daily ChatBrowser collector writes a private snapshot for
each enabled source. Reloading the page shows the latest attempt, provider
date and any error alongside the last verified balance. A configured Pro plan
amount alone leaves the balance unknown. See the [source setup and snapshot
format](docs/infra.md#browser-credit-cards-optional) for details.

## CRS-managed subscriptions (0.1.13)

An explicit CRS profile containing a dedicated management Key and fixed account-ID mapping can route subscription collection entirely through the CRS service, keeping upstream OAuth server-owned. This mode requires the corresponding native CRS API and ChatCRS 0.3.5 or a newer compatible client; missing configuration, capabilities or authorization never fall back to local OAuth. Existing mode is not switched automatically, and manual refresh remains non-consuming. See [Codex reset policy](docs/codex-reset-policy.md) for configuration and migration boundaries.

## Multiple tracked accounts (0.4.0)

ChatEnv can store multiple named CRS profiles. Each tracking record now pins its own `crs_profile + account_id`; adding accounts no longer requires rewriting an existing shared Key. Provision scoped profiles through ChatCRS/CRS administration, then register their references:

```bash
# Mutations preview by default; --execute persists. New automatic use stays off.
chatglance account-limits subscriptions add work --crs-profile reader-work --account-id account-01
chatglance account-limits subscriptions add work --crs-profile reader-work --account-id account-01 --execute
chatglance account-limits subscriptions list --json-output
chatglance account-limits subscriptions disable work --execute
chatglance account-limits subscriptions enable work --execute
chatglance account-limits subscriptions remove work --execute
```

The typed `CHATGLANCE_ACCOUNT_LIMITS_SUBSCRIPTIONS` registry selects explicit accounts; it never scans credentials or adopts all remote accounts. Unset configuration preserves legacy behavior; the first managed write migrates the old records without changing their policies. An explicit `{}` means no tracking, with no snapshot fallback. Removal retains the identity fence, policy and ledger, and never revokes a Key. A label cannot silently change account. `subscriptions --env-profile NAME` edits a named ChatGlance profile without activating it. See [operations](docs/site/operations.en.md#multiple-tracked-accounts).

## Read-only instances with selected pages (0.5.1)

One installed Python implementation and Go Glance binary can serve separate runtimes. First create an explicit named ChatGlance profile in ChatEnv with subscriptions bound to existing per-account CRS profiles. The private instance manifest stores only the profile name, selected pages and labels, listener settings, ChatEnv home, shared binary path and owned service identity. Commands preview by default; `--apply` writes:

```bash
chatglance runtime instance init --runtime-home "$CHATARCH_HOME/glance-reader" --name reader --env-profile reader --page account-limits --account alpha --host 127.0.0.1 --port 11080 --origin https://reader.example.invalid --glance-bin "$HOME/.local/bin/glance"
chatglance runtime instance init --runtime-home "$CHATARCH_HOME/glance-reader" --name reader --env-profile reader --page account-limits --account alpha --host 127.0.0.1 --port 11080 --origin https://reader.example.invalid --glance-bin "$HOME/.local/bin/glance" --apply
chatglance runtime instance set-login --runtime-home "$CHATARCH_HOME/glance-reader" --username reader@example.invalid --password-stdin --apply
chatglance runtime instance show --runtime-home "$CHATARCH_HOME/glance-reader"
chatglance runtime instance render-launchd --runtime-home "$CHATARCH_HOME/glance-reader"
```

The password comes from secure standard input, a named environment variable or a hidden prompt, never a plaintext argument. The real password is stored as sensitive `CHATGLANCE_LOGIN_PASSWORD` with a new independent 64-byte session key in that named ChatEnv profile. Native Go receives it through a YAML scalar reference and hashes it internally; generated YAML contains no password. `runtime instance configure --page ... --account ... --apply` selects the complete page and enabled-account sets within that same named profile, so an operator can disable and later re-enable modules; ordinary `refresh` arguments cannot expand the saved sets. Instances retain native Glance's `server.proxied: true` HTTPS proxy login context. Operators provision the Go binary and launchd templates separately. Instance refresh still uses `chatglance refresh --runtime-home ...` to produce JSON snapshots and Glance YAML for native Go serving. Only allowed pages and accounts are collected; even scheduled calls never consume reset credits. `runtime controls`, `runtime maintain` and extra config pages are rejected. A runtime without an instance manifest keeps legacy behavior. See [deployment](docs/site/deployment.en.md) and [operations](docs/site/operations.en.md).

## Repository contents

- `src/chatglance/`: helper code for project, server, and website-service card page generation, Glance YAML patching, runtime maintenance, and user-level systemd unit rendering/installation.
- `tests/`: regression tests for project pages, Disk mountpoint visibility, runtime/systemd helpers, and release workflow contracts.
- `docs/quickstart.md`: new-machine quick start that keeps Glance frontend config primary and `chatglance` as a management helper.
- `docs/cli-tree.md`: full and brief CLI trees generated from the real Click registry, with tested side-effect boundaries.
- `docs/site-architecture.md`: boundary between ChatGlance as a Python package, the Glance runtime, generated config, and runtime data refresh scripts.
- `docs/projects.md`: project-page display contract, PyPI-only version rule, entrypoint-only display rule, actual CLI-tree classification evidence, and refresh review checklist.
- `docs/infra.md`: configuration mechanism, external data-generation chain, refresh workflow, and cron/timer template for the Infra/`服务器` page.
- `docs/refresh-history.md`: per-server identity fencing, last-good/current timestamp semantics, unified refresh journal schema, rotation, and APIs/CLI.
- `docs/site/deployment.en.md`: public portable deployment guide; machine-specific topology, secrets and live evidence remain outside the repository.
- `examples/server-inventory.example.yml` / `examples/site-services.example.yml`: sanitized inventory config templates. Real inventories belong in the runtime config directory.
- `chatglance refresh [PAGES]...`: installed-package collection, validation and publication without a source checkout or host-local business scripts.
- `chatglance refresh --scheduled`: explicit scheduled execution for the existing timer, preserving per-account policies and the shared lock.
- `README.md` / `README.en.md` / `CHANGELOG.md`: collaboration and package-facing entry points; do not include live auth, tokens, password hashes, proxy credentials, or secret-bearing files.

## Current capabilities

- Refresh repository inventory JSON from current ChatGH/GitHub data and render a Glance `项目` page with a visible `generated_at` refresh timestamp; version display is PyPI-only, the compact table shows package entrypoints only, and Python early/non-early classification is corrected from latest-PyPI actual CLI tree/help evidence while stale baseline categories remain audit evidence only.
- Generate native-click `详情` buttons in the `项目` table; the detail card shows project description, basics, CLI entrypoints, a brief CLI tree code block with preserved `# ...` comments, and registered ChatEnv Env keys, descriptions, sensitivity flags, and default-presence flags. Projects with ENV metadata expose a CLI/ENV click switch, and no values are shown.
- Keep the current tabs limited to `最近提交`, `PR-issue`, `分类`, and `一览表`.
- Support explicit public/private project audiences: the authenticated default keeps the full inventory and labels only literal boolean visibility as `Public`/`Private` (`Unknown` otherwise); the anonymous render boundary projects the full inventory itself and publishes an allowlisted artifact with no private rows, source/CLI/Env/evidence metadata, private-derived counts, or visibility labels.
- Single-origin optional-login candidate: `chatglance access render-single-origin-optional-login --config PRIVATE.yml --inventory FULL.json --output CANDIDATE.yml` uses one Glance instance and the existing `/项目` slug with server-selected guest/authenticated columns. Keep the private candidate off guest assets; see [projects and access](docs/site/projects.en.md).
- Single-origin optional login requires the maintained ChatArch/glance fork; pair ChatGlance 0.2.0 with maintained `chatarch-v0.2.0` or compatible 0.1.0 where no new Go capability is needed. Unmodified Glance v0.8.5 does not support these fields. `runtime install-binary`/`runtime update` require a separately reviewed local archive and explicit SHA256/exact maintained version; never assume a published checksum file or unchecked latest release. Verify configuration and both guest/authenticated routes before activation.
- Generate public YAML/JSON candidates with `chatglance access render-public`. The public config contains only a static public home and project page and never inherits `auth`, the private server, sites, account limits, servers, or runtime widgets from the full home. Repository/docs/Web links must be external HTTPS URLs, and the two mode-`0600` candidates are staged, fsynced, and atomically replaced with pair rollback in one pre-existing non-symlink directory.
- Filter the triage tab to repositories with non-zero PR or Issue counts and sort by `(PR, Issue, recent commit)` descending.
- Replace generated legacy pages: `Projects`, `ChatArch Projects`, and `ChatArch Projects List`.
- Patch Glance `server-stats` to show only selected meaningful disks. The current live policy keeps `/` and adds `/home` only when it is a separate mountpoint; each visible entry is written with `hide: false` so the Disk card does not render `n/a`, while snap/loop/tmp overlays stay hidden.
- Select SSH aliases from an Infra inventory YAML, collect a read-only static `server-status.json`, and render the Glance `服务器`/Infra page from that snapshot.
- Keep collapsed server cards limited to IP/CPU/memory/disk/status while GPU, mountpoints, filtered `lsblk`, safe `getdevices` summaries, and `Last Reboot` stay in expandable details.
- Fence per-server last-good data with an optional explicit inventory `server_id` (otherwise deterministically derived from alias and reviewed target/user/port). Offline stays current while the native card uses readable, wrapping labels for historical hardware, last success, and this attempt; changed targets, new hosts, corrupt cache, and removed members never reuse by alias alone.
- Journal manual, scheduled, and browser refreshes under the private runtime. `runtime history list/show/prune` provides read-only inspection and preview-by-default age/byte rotation without exception text, credentials, or whole account snapshots.
- Generate a reviewed `网站服务` page from `site-services.yml`: one cover image, description, health status, Uptime detail link, and public jump button per service. Local hosts are used only for probing/operator config and are not shown on the human-facing page.
- Maintain a durable runtime with `runtime maintain`: atomic live-config update, backup, and validation; service lifecycle actions stay outside the default docs examples.
- Render and install user-level systemd units: the main service still starts the upstream Glance Go binary directly; maintenance is an independent oneshot/timer, not a Python server wrapper.
- Install, enable, start, and read back the current Glance page user service/timer from the CLI.

## Quick start

### Managed portable runtime (0.2.0 candidate; publication is separate)

Five layers: shareable source, installed ChatGlance wheel, verified ChatArch/glance Go-fork binary, runtime configuration/snapshots under the effective ChatArch home, and optional OS entry units. Optional login belongs to the maintained Go fork, not an arbitrary upstream executable. No checkout dependency, external collection, card redemption, service registration or public exposure occurs during initialization; the default binds loopback only.

```bash
chatglance runtime paths
chatglance runtime init
chatglance runtime install-binary --archive reviewed-glance.tar.gz --sha256 EXPECTED_64_HEX --binary-version chatarch-vX.Y.Z+40_LOWERCASE_HEX
chatglance runtime install --page projects --interval 30min
# Explicit after review: runtime install --page projects --apply
chatglance runtime check
# Explicit start: runtime start --runtime-home "$CHATARCH_HOME/glance" --apply
```

`runtime init --runtime-home DIR` honors `CHATARCH_HOME`, preserves existing files and refuses to silently upgrade an existing unauthenticated config on `--with-auth`. Login requires typed ChatEnv `CHATGLANCE_LOGIN_USER` (email accepted), `CHATGLANCE_LOGIN_SECRET` (**strict base64 decoding to exactly 64 bytes**) and bcrypt `CHATGLANCE_LOGIN_PASSWORD_HASH`. Managed login uses the selected typed EnvStore profile, ignoring inherited login/indexed-auth environment; non-auth process settings override typed defaults. Sensitive values enter only Go child environment, never YAML, scripts, units or argv. `CHATGLANCE_PROJECTS_OWNER`, `CHATGLANCE_REFRESH_PAGES` and `CHATGLANCE_REFRESH_INTERVAL` supply actual owner/page/timer defaults. Non-secret validated history defaults are `CHATGLANCE_REFRESH_HISTORY_RETENTION_DAYS=30` and `CHATGLANCE_REFRESH_HISTORY_MAX_BYTES=268435456`; explicit CLI options override applicable defaults. Controls require reviewed `CHATGLANCE_PUBLIC_ORIGIN`, `CHATGLANCE_CONTROL_HOST=127.0.0.1`, `CHATGLANCE_CONTROL_PORT` and a private `/account-limits` page; a non-loopback bind must be an explicit RFC1918 IPv4 address. CRS and GitHub keep their existing shared resolvers. See the [self-contained deployment guide](docs/site/deployment.en.md) for the full tree, proxy, managed activation, and migration boundaries.

For a new machine that should host a similar but still customizable Glance site, start with the [quickstart](docs/site/quickstart.en.md): `glance.yml` / widgets / HTML/CSS remain the primary frontend configuration surface, while `chatglance` only manages collection, rendering, validation, backup, and replacement.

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

## Manual refresh and CLI tree

For snapshot consumers, set `publish: false` under `page` in the main runtime's `config/server-inventory.yml`. Keep `servers` explicit in scheduled commands. Running `chatglance refresh servers` withdraws the page while preserving JSON collection and last-good history. Publication defaults to enabled. Named instances keep their own page selection.

The private Projects overview header and the Servers summary row each contain one compact refresh icon, without a separate controls widget. Click a server card's name to edit only that server's note; saving updates the Servers page. Public Projects has no controls. Page refresh never redeems reset cards.

The installed package can refresh an existing runtime without a source checkout:

```bash
python -m pip install ChatGlance
chatglance refresh
chatglance refresh account-limits
chatglance refresh projects sites
```

With no page arguments, refresh only generated pages already configured in Glance. Supported keys are `projects`, `servers`, `sites`, and `account-limits`. The default runtime is `glance/` under the effective ChatArch home; override it with `--runtime-home`.

The command reuses reviewed inventories, existing ChatEnv/snapshot account profiles, and existing GitHub credentials. Manual refresh never redeems reset cards or changes their configured policy. It shares the scheduled-refresh lock, validates candidates before publication, preserves page order and unrelated content, backs up changes, and restarts the existing Glance user service at most once.

Failed pages keep their old artifacts while successful pages continue. Partial/cached results exit nonzero. Use `--no-restart` for external lifecycle ownership and `--json-output` for automation with the same `run_id`. Newly offline servers publish truthful current status by default and retain marked last-good hardware only when identity matches; use `--no-allow-offline-regression` for the legacy whole-page gate. Project refresh reuses CLI evidence only for the same released version, package identity, and entrypoints; `--actual-cli-tree` explicitly re-probes published packages.

Both manual and scheduled refreshes call the installed CLI directly. A scheduled `account-limits` run reads usage and credits, then evaluates and may redeem at most one card in that same refresh; there is no separate dynamic redemption timer. The control popup reports that scheduled result and timestamp only—opening or reloading it never reevaluates or redeems. Manual refresh neither changes automatic-reset policies nor consumes cards. CRS-managed mode renews upstream OAuth on the service; legacy local Codex mode retains the standard ChatCRS/ChatEnv token lifecycle.

```bash
chatglance refresh --scheduled --runtime-home "$HOME/.chatarch/glance" --json-output
```

Account requests use the profile's reverse-proxy Base URLs, and ChatCRS ignores local proxies. Do not prepend `proxy_on`. Select non-secret inputs explicitly with `--server-inventory`, `--sites-inventory`, `--gatus-db` and the other collector options. Omit `--scheduled` for non-consuming diagnostics.

Website services use built-in SVG covers when `cover_url` is omitted; destination labels come from the actual `public_url`. Runtime inventory or the existing ChatEnv profile supplies domain/Uptime defaults; see [website-service configuration](docs/site-services.en.md). Refresh through native `chatglance refresh sites`, without checkout scripts or an image host.

Read the installed command surface with `chatglance --tree` / `--tree-brief`; see the [segmented CLI reference](docs/site/cli.en.md) or the [complete registry tree](docs/cli-tree.md).

## CLI examples

Render detached public config/inventory candidates (explicit outputs only; no publication or refresh):

```bash
mkdir -p playground
chatglance access render-public \
  --config /path/to/full-glance.yml \
  --inventory /path/to/full-projects.json \
  --config-output playground/public-glance.yml \
  --inventory-output playground/public-projects.json
```

Refresh current GitHub/ChatGH project data:

```bash
chatglance projects collect \
  --owner ChatArch \
  --output ~/.chatarch/glance/data/chatarch-projects.json
```

For multiple owners, use `chatglance refresh projects --projects-owner ChatArch,OmniCAS --no-restart`. Set `CHATGLANCE_PROJECTS_OWNER=ChatArch,OmniCAS` in the active ChatEnv profile for scheduled runs. The [project guide](docs/site/projects.en.md) describes the filters, visibility rules and first-owner CLI probes.

Render only the project page YAML:

```bash
chatglance projects render-page \
  --data /path/to/chatarch-projects.json \
  --output playground/projects-page.yml
```

Write an updated Glance config copy:

```bash
chatglance projects update-config \
  --data /path/to/chatarch-projects.json \
  --config /path/to/glance.yml \
  --output playground/glance.with-projects.yml
```

Patch Disk display to root-only and write a config copy:

```bash
chatglance disks root-only \
  --config /path/to/glance.yml \
  --output playground/glance.root-disk.yml
```

Inspect the aliases selected by the Infra config:

```bash
chatglance servers candidates \
  --inventory-config ~/.chatarch/glance/config/server-inventory.yml
```

Manually refresh Infra static data and page YAML:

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

Generate website-service data, covers, and page YAML:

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

Maintain a durable Glance runtime (default `~/.chatarch/glance`):

```bash
chatglance runtime maintain \
  --runtime-home ~/.chatarch/glance
```

Render recommended systemd user units:

```bash
chatglance runtime render-systemd \
  --runtime-home ~/.chatarch/glance \
  --chatglance-bin ~/.chatarch/venv/bin/chatglance \
  --output-dir playground/systemd
```

Install and enable user-level systemd units (writes `~/.config/systemd/user`, no sudo):

```bash
chatglance runtime install-systemd \
  --runtime-home ~/.chatarch/glance \
  --chatglance-bin ~/.chatarch/venv/bin/chatglance \
  --start
```

Start/read back the current page user service/timer:

```bash
chatglance runtime start
chatglance runtime status
```

## Runtime boundary

Managed 0.2.0 topology: systemd runs the installed `runtime serve` env bridge, which execs Go; refresh/control/maintenance run installed native APIs. Use `runtime install`, `adopt`, `check`, `update` and `rollback` as documented in the [deployment guide](docs/site/deployment.en.md). The following direct-Go topology is retained as legacy compatibility, not the managed credential bridge.

- Main service: `chatarch-glance.service` executes `~/.chatarch/glance/bin/glance -config ~/.chatarch/glance/config/glance.yml` directly.
- Reusable source, scripts, and docs live inside the ChatArch/ChatGlance repository, for example `src/chatglance/`, `scripts/`, `docs/`, and `examples/`.
- Content data: repository inventory JSON, caches, and generated snapshots live under the ChatArch-owned runtime at `~/.chatarch/glance/data/` or `~/.chatarch/glance/cache/`.
- Infra/site inventory: the real `server-inventory.yml` and `site-services.yml` are runtime config; generated `chatarch-projects.json`, `projects-page.yml`, `server-status.json`, `server-page.yml`, `site-services.json`, and `site-services-page.yml` are runtime static snapshots, not source.
- Private refresh state: `private/server-last-good.json` is outside ordinary rotation; `private/refresh-history/{runs,snapshots}` contains allowlisted run metadata and is bounded by 30 days plus 256 MiB.
- Live config: `~/.chatarch/glance/config/glance.yml`; backups go under `~/.chatarch/glance/config/backups/` before replacement.
- Maintenance: `chatglance runtime maintain` is a oneshot command and can be scheduled by `chatarch-glance-maintenance.timer`.
- Install/start: `chatglance runtime install-systemd --start` and `chatglance runtime start` use only user-level systemd and never write `/etc/systemd`.
- A long-running Python wrapper is intentionally not recommended: it couples server lifecycle to content generation and makes service logs, health checks, and rollback worse.

## Safety boundaries

- Commands write explicit output files by default; they do not overwrite a live `glance.yml` by default.
- Do not store or print Glance auth material, password hashes, GitHub tokens, or proxy credentials.
- Runtime binaries, logs, backups, and full live JSON snapshots are not source artifacts.
- If dynamic tables, search, or bilingual UI switching become requirements, add a small static frontend layer later; the current foundation is a Python CLI.


## Subscription quota probe models

Set `CHATGLANCE_ACCOUNT_LIMITS_MODELS` in the typed ChatGlance provider or process environment to a JSON object mapping profile names to available quota probe models. Managed refresh uses the effective provider home; do not duplicate credentials in EnvironmentFile.

Only the matching profile quota probe is affected; other profiles, usage GET, credentials, and profile selection remain unchanged. Unset or blank mappings and blank model strings preserve the ChatCRS default. Invalid JSON or non-string model values return a collection error. A model 404 does not establish token expiry; check model availability before rotating credentials.


## Banked Codex resets and scanning

Subscription cards show available cards, next expiry and latest actions. The authenticated popup contains one independent automatic-reset switch per account; there is no global gate or immediate-redemption button. Unknown counts are not zero.

All three conditions must hold: main-window **usage >=95%**, **more than24 hours until natural reset**, and **available cards >0**. Primary/secondary are interpreted by actual timing; extra model limits never trigger. Each profile defaults to disabled; enabling it is that account's only durable execution permission.

```bash
chatglance account-limits collect --profiles "work personal" --output account-limits.json --no-execute-resets
chatglance account-limits render-page --data account-limits.json --output account-limits-page.yml
```

Backend settings come from process environment or the typed ChatGlance ChatEnv schema; explicit CLI options win:

```dotenv
CHATGLANCE_ACCOUNT_LIMITS_RESET_POLICIES={"work":{"enabled":false,"threshold_percent":95,"min_remaining_seconds":86400},"personal":{"enabled":false}}
CHATGLANCE_ACCOUNT_LIMITS_RESET_BASE_URL=https://chatgpt.com/backend-api
```

Set an account's `enabled=true` only after reviewing its policy; it can then consume when all conditions hold. `--no-execute-resets` and `chatglance refresh` remain non-consuming inspection paths. Retire legacy global settings using the migration in [reset controls](docs/reset-controls.md). The optional reset base changes reset endpoints only, preserving the Codex profile usage base. Egress/proxy setup is deployment-owned.

Collection uses GETs for inspection and POSTs for eligible enabled-account redemption, never quota model probes or implicit OAuth refreshes. Missing, failed or stale data cannot authorize consumption. Last-known values are display-only. Account aliases share durable de-duplication state under ChatArch home's `chatglance/` directory. Persist a request ID before POST; at most one card per scan; ambiguous outcomes block further automatic retries. Success requires explicit reset plus credit-count and usage GET readback. Redemption changes the natural reset schedule and never purchases Credits.

Python APIs: `chatglance.codex_collector.collect_account_limits`, `chatglance.codex_resets.scan_profile`, `ResetPolicy`. The published package owns collection; the old script is a thin entrypoint.
