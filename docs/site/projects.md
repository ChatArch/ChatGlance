# 项目页与同址可选登录

项目页的全量 inventory 是**服务端私有输入**。只有源行的 `private` 值是字面布尔 `false` 才能投影为访客项目；`true` 和缺失/畸形都不能进入访客视图。公开仓库的 URL 也要经过允许字段和外部 HTTPS 校验，不能仅按 CSS/JS 隐藏私有行。

## 多个 GitHub 组织

组织名用英文逗号分隔。保留原组织在首位，后续组织只采集元数据。各组织复用现有 GitHub 凭据，分别计算仓库数量上限。

```bash
chatglance projects collect --owner ChatArch,OmniCAS --output ~/.chatarch/glance/staging/projects.json
chatglance refresh projects --projects-owner ChatArch,OmniCAS --no-restart
```

| 输入 | 行为 |
| --- | --- |
| 采集用 `--owner`，刷新用 `--projects-owner` | 优先使用显式参数，其次是进程及 ChatEnv 配置的 `CHATGLANCE_PROJECTS_OWNER`。忽略大小写去重，保留首次出现的顺序。 |
| 定时刷新 | 在当前配置中填写同一字段。未指定组织时，刷新沿用上次快照的 `source.owner`，主站最终回退到 ChatArch。Python 可用 `RefreshOptions(owner="ChatArch,OmniCAS")`。 |
| 采集用 `--limit` | 每个组织默认最多 500 个仓库。多组织采集时，任一组织列表失败或为空会保留上一次项目快照。 |
| `--actual-cli-tree` | 定时刷新默认启用。只通过 uvx 探测首个组织已发布的 CLI。仅采集元数据可指定 `--no-actual-cli-tree`。 |

在视图上方选择**全部**、**ChatArch** 或 **OmniCAS**，最近提交、PR 和 Issue、分类、一览表及汇总会同步切换。服务端分别计算访客和登录用户的组织选项及数量。只有一个可见组织时保留原布局。仓库及详情显示 `组织/仓库`。指定分类和网页链接时请同时填写 `name` 和 `full_name`。旧的裸名记录归原快照的组织，缺省为 ChatArch。只有 ChatArch 仓库自动生成候选文档链接。

## 同一页面的两个服务端布局

维护版 ChatArch/glance 0.2.0（不依赖新 Go 特性时兼容维护版 0.1.0）提供 `public: true` 与 `authenticated-columns`：有效会话时服务端以认证列**替换**普通 `columns`。访客只读普通列；其它页面默认仍需认证。官方 Glance v0.8.5 无此能力；必须使用审查过的本地归档、显式 SHA256 与精确维护版 `--version` 校验，不能只升级 Python 包。

| 同一 `/projects` 页面 | 访客 `columns` | 有效会话 `authenticated-columns` |
|---|---|---|
| 仓库 | 仅 literal `private: false` | 全部 Public/Private/Unknown |
| 信息 | 从 allowlist 重新计算统计/分类，无私有 CLI、Env 或计数 | 全量细节、CLI/Env 的**结构描述**及可见性标记 |
| 路由 | 保留 `项目` 名称，规范 slug 为 `/projects` | 同一 slug；旧 `/项目` 由代理精确重定向 |

首页同样有访客的受限书签列和原有私有首页的认证列；首次转换仍生成固定的两条公开书签，现有成对可选登录首页若符合已审查的四条安全书签结构，后续项目刷新和维护则保留其访客列及认证列。额外链接只接受无凭据、无端口或查询参数的公开 HTTPS 域名，不接受私网地址、其它 widget 或新增公开页面。服务器、网站服务、订阅等页面不能因为入口公开而放宽。访客导航不包含这些页面，直访和内容接口要由 Glance 验证会话。`auth` 与受信的 `server` 路由不变；共享 `document.head`、`head-widgets` 和可访问的私有资产不被悄悄复制：不安全时直接拒绝候选。读者需在实际部署时核验缓存的 `no-store` / `Vary: Cookie` 及注销后的行为。

## 候选与后续刷新

```bash
chatglance access render-single-origin-optional-login \
  --config private.yml --inventory inventory.json --output candidate.yml
glance -config candidate.yml config:validate
```

以上需在隔离目录对合成数据运行，且 `glance` 应是具备上述能力的已核对二进制。候选私有文件以 `0600` 写入，不输出 `auth`；不触发服务切换。`projects update-config`、`runtime maintain`、`refresh projects` 根据配置中**受信**的成对页面字段重新生成访客与认证列，不能将清单中不可信的 audience 标志当权限开关；不完整模式拒绝。旧普通私有配置仍按原默认逻辑渲染。

历史 `access render-public` 仍可用于**离线**审查独立候选，不能将其当作同一网址可选登录的部署步骤。项目表还按最近提交、PR/Issue、分类展示；Python 包成熟度基于已发布版本的实际 CLI 树，而非仅根据 entrypoint 数量；候选链接、ChatEnv 字段说明都不能成为公布凭据的途径。进一步的行为验证见 [运行验收](operations.md)。
