# Architecture and capability boundaries

The main runtime selects its web host through `config/workbench.json`. The [personal workbench](workbench.en.md) uses ChatLogin and serves snapshots by access level in Python. The diagram below covers Go Glance deployments, where the Go service reads YAML and handles authentication, pages and APIs.

```text
Reviewed inventory / runtime snapshots
        │  explicit ChatGlance collection, projection, rendering
        ▼
Candidate glance.yml / page fragments ── Glance config:validate ──► operator publication
                                              │
                        Glance's existing auth, routing, cache, server-side columns
```

## Capability map

| Area | ChatGlance owns | Glance / operators own |
|---|---|---|
| Projects | GitHub metadata, public allowlist, category/version, structural CLI/Env descriptions | Session decisions, authenticated columns at the same `/projects` path, private API isolation |
| Servers | Read-only snapshots for explicit aliases, `server-stats` disks | SSH credentials, permissions, deployment and uptime |
| Websites | Reviewed list, SVG covers, optional monitoring status | URL availability, assets and external network access |
| Accounts | Redacted quotas, reset times and credits, manual toggles and scheduled decisions | Existing authentication, per-account policies and authorized consumption |

## The single-origin dependency is essential

Official Glance v0.8.5 **does not provide** paired `public: true` and `authenticated-columns`. Maintained ChatArch/glance 0.2.0 includes both capabilities; compatible maintained 0.1.0 remains usable without new Go features. Require an explicitly reviewed archive SHA256 and exact version, run `config:validate`, and check browser/API behavior in both identities before deployment. The Python package and Go binary have separate installation and acceptance boundaries; do not assume a checksums file exists.

Private Glance YAML can contain `auth`; the full inventory can contain Private repositories. They belong to server-side runtime input, never source, docs, public assets, errors, or guest responses. Shared head, branding, and assets need separate review. A detached public offline candidate command still exists but cannot substitute same-origin session selection. See [Projects and access](projects.md).

## Docs and releases have separate pipelines

Source tests, installed-wheel CLI checks, strict MkDocs builds, PR `/dev/` previews, and main-root deploys are different evidence. The docs site receives no credentials or personal runtime details. Pages branch configuration, the repository About link, preview comment URL, and external domain reachability must still be checked after publication. Package tagging/PyPI and the Glance binary switch belong to a separate operator process.
