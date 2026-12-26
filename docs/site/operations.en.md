# Refresh, runtime, and acceptance

**Keep three boundaries distinct:** generating a local candidate, publishing validated snapshots into an existing runtime, and starting or restarting the actual Glance service. The first two do not prove the external site changed.

## Manual reads versus explicit scheduling

```bash
chatglance refresh projects --no-restart
chatglance refresh sites --no-restart
chatglance refresh --json-output --no-restart
```

The [personal workbench](workbench.en.md) uses `refresh_pages` or explicit page arguments and reads snapshots without Go validation or restarts. Its guide covers account collection and the read-only XMRth source.

On Go deployments, `refresh` collects and publishes only managed pages already present in the Glance config and reports success/partial failure per page. It validates a candidate with the selected Glance binary's `config:validate` before backup and replacement; failed pages keep old files, with a shared nonblocking lock. `--no-restart` leaves the service running as-is. These commands are **illustrative**: missing runtime, credentials, or validator cause failure; they do not set up an environment for you.

Every native, scheduled, or browser attempt has one `run_id`; its safe journal
lives under runtime `private/refresh-history`. Use `chatglance runtime history
list` / `show RUN_ID` read-only. `history prune` previews by default and only
`--apply` removes confirmed-owned, unprotected records. Typed defaults are 30
days and 256 MiB. Records contain no exception text, Token/Cookie values,
configuration, or whole account snapshots.

Current server state is separate from the last successful observation. Offline
stays offline; `server_id` is optional and otherwise derived from alias plus the
reviewed target/user/port. When the complete identity matches,
the native card retains marked historical CPU/memory/GPU/disk/system fields and
shows last success plus this attempt. A new or changed identity says no history.
Last-good and the visible snapshot share one validation/publication transaction;
user notes are overlaid only while rendering.

Both manual and scheduled refreshes are read-only for cards. When refreshing projects in optional-login mode, guest columns are rebuilt from the Public allowlist and authenticated columns retain full rows. A broken layout is rejected rather than overwritten with private guest content.

## Fixed pages and read-only instance boundary

`runtime instance init` stores an explicit named ChatGlance profile, page allowlist and enabled subscription labels in private `private/instance.json`. The owner can change the definition with `runtime instance configure --page ... --account ... --apply`, disabling or re-enabling modules and accounts in that same profile. `refresh --runtime-home <instance root>` resolves native collector settings from that profile, calls only saved selected modules and rebuilds Go YAML from the instance's own snapshots. Execution-time CLI `pages` and `--profiles` cannot add content outside the manifest. Account JSON, resources and the page contain only the selected labels. Empty tracking or disabled labels fail without reviving old cached accounts. `runtime serve` verifies the YAML page, native server and login definitions again.

For a projects page, set its owner in the named profile or pass `--projects-owner`. Its GitHub token must also come from that profile; a missing token fails before ChatGH runs, without borrowing the main active profile, process or local Git credentials. Server and site inventories must belong to the instance runtime, not the main site.

Even `refresh --scheduled` cannot consume cards or write policy/ledger state for an instance. Cards keep the existing quota/calendar presentation but render no control entry. `runtime controls`, legacy `account-limits control-serve` and `runtime maintain` reject the instance. Native Go login reads the sensitive real password and independent 64-byte session key from exactly its named profile. The password travels through a private child-environment YAML scalar reference and Go hashes it internally. Existing hash-only templates remain compatible; missing fields for the selected template fail without active, main or process login fallback. The main runtime without an instance manifest keeps its previous behavior.

## Multiple tracked accounts

Tracking is separate from credentials: named ChatEnv `CRS` profiles own the service Base URL and scoped management Key. ChatGlance's `CHATGLANCE_ACCOUNT_LIMITS_SUBSCRIPTIONS` stores explicit references only:

```json
{"work":{"crs_profile":"reader-work","account_id":"account-01","enabled":true},"personal":{"crs_profile":"reader-personal","account_id":"account-02","enabled":true}}
```

Entries may use different profiles or CRS services; there is no two-account limit or automatic credential/account enumeration. Each Key must grant reads for its exact account. Newly monitored accounts should receive read-only scope, while upstream OAuth stays in CRS. Registering tracking never issues or rewrites a Key.

```bash
chatglance account-limits subscriptions list --json-output
chatglance account-limits subscriptions add work --crs-profile reader-work --account-id account-01 --execute
chatglance account-limits subscriptions disable work --execute
chatglance account-limits subscriptions enable work --execute
chatglance account-limits subscriptions remove work --execute
chatglance refresh account-limits --json-output
```

Omitting `--execute` previews the configuration change. `subscriptions --env-profile dashboard-a` edits that named ChatGlance profile without activation; `--home` selects an explicit ChatArch home. Enabling tracking never grants consumption rights. Removal stops collection and stale-popup access but retains policy, ledger and the identity tombstone, without revoking potentially shared credentials. `list --all` includes removed references; a label cannot silently change account.

Unset registry configuration preserves legacy `PROFILES`, shared `CRS_PROFILE` and `CRS_ACCOUNTS` behavior. The first managed write migrates complete explicit legacy bindings. An explicit `{}`, all-disabled registry or all-removed registry means no active tracking, with no snapshot resurrection. Invalid batch structure fails before account/public-source requests or collector output. Individual provider failures remain truthful partial/error rows without local OAuth fallback or hiding healthy accounts. Collection, first migration, tracking writes and consuming controls share a per-ChatArch-home configuration owner, independent of runtime location; busy operations do not execute. A label with an orphan historical policy cannot bind a new account without a provable identity; choose a fresh label.

## Page action feedback

Projects retain their original icon; servers retain the same original-position, labeled **Refresh** control and show **Refreshing** while work runs. If a click finds an existing run that truly includes that page, the control attaches to and tracks that exact `run_id` until it finishes, then reloads the parent data instead of recording a no-op busy click. A lock for an unrelated page remains an explicit busy result. Transient status-read failures do not falsely finish work or enable duplicates; the same tab resumes its own started or attached run after reload. Success shows Refresh completed with that invocation's real completion time; partial, failure and busy results remain truthful. Opening a page never spins for an unrelated scheduled run, and completion and observation times remain separate.

The account popup can refresh the selected account without spending credits. Readings use the current binding. The newer scheduled snapshot takes precedence once available.

Open a server's name to edit its note. **Save**, **Cancel** and **Clear** are explicit: a successful save or cancellation closes the popover, cancellation discards unsaved input, and Clear empties the input without deleting the persisted note until Save. Conflicts and save failures preserve the editor and input.

## Reset credits

Expand a Codex account and choose **强制用卡…** to see its available cards, expiry and latest observations. **刷新状态** only reads data. To spend one credit, choose **强制用一张卡** and confirm the account. Cancelling, viewing and refreshing leave credits untouched.

The server verifies the signed-in session, origin, single-use operation token, account binding, current usage and exact credit ID. The CRS management key must authorize consumption for that account. Pending and unresolved operations on the current window block duplicate requests. Never retry a timeout blindly.

As of 0.5.11, automated and conditional redemption are retired. Legacy thresholds and enabled flags cannot authorize a charge. Reload previously open pages. Remove `--execute-resets` from scripts. The legacy read-only flag is optional.

## Backup rotation

Automatic backups in `config/backups` preserve the prior pages and snapshots for rollback. Preview first, then schedule the second command. By default a copy expires after seven full days.

```bash
chatglance runtime backups rotate --runtime-home "$HOME/.chatarch/glance"
chatglance runtime backups rotate --runtime-home "$HOME/.chatarch/glance" --retention-days 7 --apply
```

Age comes from the UTC name. Eligible backups include dated `glance.yml.<timestamp>.bak` files and `refresh-<timestamp>` directories with complete manifests containing only routine publication files. Rotation skips manual archives, deployment changes, links and incomplete or unknown groups. It shares the refresh lock. Retry on the next run if busy. Live data, the credit ledger and separate release rollback packages are outside its scope. Use `runtime history prune` for the run journal.

## Service boundary

- `projects update-config` writes an **explicit output path**, not a deployment; a single-origin candidate cannot alias its inputs.
- `runtime maintain` operates on an existing config and can validate, back up, or restart; confirm inputs, permissions, and backups before invoking it on any real runtime.
- `runtime render-systemd` shows templates; `runtime install-systemd` and `runtime start` change user-level service/timer state. This documentation **does not** start them.
- Server collection reads only explicit SSH aliases. Site cards use a reviewed inventory, not automatic domain discovery. `server-stats` shows only meaningful disk mounts.

## Post-deployment functional and security acceptance

1. At the **same URL**, read guest home and `/projects`; inspect navigation, content APIs, HTML/JSON/caches for zero Private identifiers, URLs, counts, or CLI/Env details; verify the exact legacy `/项目` redirect.
2. Sign in with an existing Glance account and inspect all Public/Private/Unknown rows at the same path. Direct visits to private pages and content APIs must be server-protected.
3. Log out, reload, navigate back, and fetch again; private responses must not be recoverable from caches. Test mobile and desktop navigation manually.
4. Identify the actual Glance executable with both `public` and `authenticated-columns`, and retain pre-upgrade config and rollback options. **Do not** mistake a static docs build for this evidence.

Docs deployment uses [GitHub Actions](https://github.com/ChatArch/ChatGlance/actions): PR preview targets `/dev/` and main deploys the root. Both require actual Pages configuration and external readback before anyone can claim publication.
