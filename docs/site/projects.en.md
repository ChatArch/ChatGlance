# Projects and single-origin optional login

The full project inventory is **private server-side input**. Only source rows whose `private` field is literally boolean `false` may appear to guests. `true`, absent, and malformed flags must not. Public row URLs still pass an explicit field allowlist and external HTTPS checks. Never rely on CSS/JS to hide private rows.

## Multiple GitHub organizations

Use a comma-separated list of GitHub logins. The first login keeps existing CLI probes. Additional organizations only contribute metadata. Each request uses the existing GitHub credential and applies the repository limit independently to each owner.

```bash
chatglance projects collect --owner ChatArch,OmniCAS --output ~/.chatarch/glance/staging/projects.json
chatglance refresh projects --projects-owner ChatArch,OmniCAS --no-restart
```

| Input | Behavior |
| --- | --- |
| `--owner` for collect, `--projects-owner` for refresh | Override `CHATGLANCE_PROJECTS_OWNER` in the process and then the typed profile. Duplicate logins are folded case-insensitively in first-seen order. |
| Scheduled refresh | Configure the same profile field. With no override, refresh reuses the snapshot's `source.owner`. Main-site defaults fall back to ChatArch. The Python API accepts `RefreshOptions(owner="ChatArch,OmniCAS")`. |
| `--limit` for collect | Defaults to 500 per owner. If any multi-owner GitHub listing fails or returns no rows, the project refresh keeps the previous snapshot. |
| `--actual-cli-tree` | On by default for scheduled refresh. Only the first owner's released CLI packages run through uvx. Use `--no-actual-cli-tree` for metadata only. |

Select **全部**, **ChatArch** or **OmniCAS** above the views. Recent pushes, open PRs and issues, categories, table and totals follow the selection. The server derives choices and counts separately for each audience. A single visible owner keeps the original layout. The table and details identify each repository as `owner/name`. Use `full_name` alongside `name` for reviewed category and Web overrides. Legacy unqualified rows use the original snapshot owner, defaulting to ChatArch. Only ChatArch receives automatic documentation candidates.

## Two server-side layouts at the same path

The maintained ChatArch/glance 0.2.0 binary (compatible maintained 0.1.0 without new Go features) supplies `public: true` and `authenticated-columns`: with a valid session, Glance **replaces** ordinary `columns` server-side. Guests read only ordinary columns; other pages remain auth-required by default. Official Glance v0.8.5 lacks this capability. Require a reviewed local archive, explicit SHA256 and exact maintained `--version`; upgrading only Python is insufficient.

| Same `/projects` page | Guest `columns` | Valid session `authenticated-columns` |
|---|---|---|
| Rows | Only literal `private: false` | All rows labeled Public/Private/Unknown |
| Details | Allowlisted fields with recomputed counts/categories; no private CLI, Env, or totals | Full details, CLI/Env **structural** descriptions, and visibility labels |
| Route | Existing `项目` name, canonical `/projects` slug | Identical slug; exact proxy redirect for legacy `/项目` |

Home similarly uses restricted guest bookmarks and the original private home in authenticated columns. First-time conversion still generates two fixed public bookmarks; subsequent project refresh and maintenance preserve the existing paired optional-login home when it has the reviewed four-safe-bookmark structure. Extra links require public HTTPS domain destinations without credentials, ports or query parameters; private literals, other widgets and additional public pages remain rejected. Server, sites, and account pages do not become public merely because home is. Guest navigation excludes them, and Glance must check sessions for direct requests and content APIs. Existing `auth` and trusted `server` routing remain; unsafe shared `document.head`, `head-widgets`, and private assets are not silently copied into the guest shell: candidate generation rejects them. At deployment, verify `no-store` / `Vary: Cookie` caching and logout behavior.

## Candidate and subsequent refresh

```bash
chatglance access render-single-origin-optional-login \
  --config private.yml --inventory inventory.json --output candidate.yml
glance -config candidate.yml config:validate
```

Run this with synthetic data in an isolated directory, using a verified Glance binary with both capabilities. The private candidate is written at `0600`, does not print `auth`, and does not switch services. `projects update-config`, `runtime maintain`, and `refresh projects` use the **trusted** paired page fields to regenerate guest and signed-in columns; they never trust an inventory audience marker. Partial modes fail closed. Existing ordinary private configs retain their default rendering.

Legacy `access render-public` remains an **offline** separate-candidate review tool, not a same-URL optional-login deployment step. Project tables also show recent changes, PR/Issue triage, and category; Python package maturity uses the actual CLI tree of a published version, not entrypoint count alone. Candidate links and ChatEnv field descriptions must never carry credentials. See [operational checks](operations.md).
