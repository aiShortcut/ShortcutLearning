# ShortcutLearning

> AI 快捷键知识社区 —— 快捷键知识付费 + Agent 技能包展示站（FastAPI 单服务：API + 原生静态前端）。

本项目以 **Apache License 2.0** 协议开源。当前版本 `v0.5.1`。

ShortcutLearning 的定位是「成为 AI 生产力落地的实践社区，一个开放、共创的分布式 AI 知识社区」，围绕 **职场提效 · 商业实战 · AI资产配置** 三个板块，提供课程学习、效率豆资源库、Agent 技能包、生态项目与博客内容。

本站**不保存用户密码**：统一接入 [ShortcutSSO](https://kuaijiejian.xyz)（OIDC Authorization Code + PKCE）完成登录 / 注册，首次登录自动注册为学员并赠送效率豆。

域名在备案中，交流请加微信号：axin6ai，clone的请给点个星星。

---

## 功能特性

- **课程**：视频 / 图文两种形态；支持试看分钟数（默认 3 分钟）、章节、学习进度记录
- **订单与支付**：下单 → 二维码 → 异步回调验签 → 幂等置已付 → 前端轮询订单状态；本地开发支持模拟支付（`SL_PAY_MOCK=true`），生产可接微信支付 v3
- **视频防盗链**：播放地址由后端按权限动态下发带时效签名 URL，未购用户无法拿到播放地址；试看按 MP4 `mdat` 字节截断并放行 `moov`，单次试看封顶 128MB
- **效率豆**：注册赠送、每日签到（支持连签阶梯奖励）；仅用于站内解锁资源 / 付费 Skills，不可充值、提现、转赠
- **资源库 & Skills**：资源附件下载需消耗效率豆；Skills 为 Agent 技能包，仅向会员展示介绍，支持免费 / 效率豆解锁，附件走签名 URL
- **内容板块**：生态项目 `/projects`、博客 `/blog`、关于 `/about`
- **用户中心**：我的课程 / 订单 / 资源 / 技能包 / 效率豆明细；登录后头像 / 用户名悬浮展开账号菜单
- **管理后台** `/admin`：概览、课程管理（章节与视频上传）、资源管理、技能包、博客文章、项目生态、订单管理、用户管理、效率豆（发放/调账/对账）、站点设置
- **头像同步**：SSO 登录 / 注册时同步 SSO 头像到本站用户，经同源代理 `/api/media/avatar/{id}` 本地缓存后下发，加载失败回退昵称首字
- **管理员角色同步（长效机制）**：ShortcutSSO 在 `id_token` / `userinfo` 下发非标准声明 `sso_role`（`admin` / `developer` / `user`）；登录回调读取它，SSO 系统管理员（`sso_role=admin`）自动成为本站管理员，不再是系统管理员则降回普通用户（最后一名本站管理员不会被降级）。后台「用户管理」也可手动设 / 取消管理员
- **会员体系**：普通用户 / VIP 会员 / 共创者三级会员；权益字典 + 等级权益矩阵（高等级自动继承低等级）；支持会员免费课程、会员免豆下载资源；会员订单支持模拟支付 / 微信支付与续费顺延，支持后台线下人工开通（凭证 + 备注 + 操作人留痕）；年卡续费从原到期日顺延 1 年；终身卡不可续费 / 降级
- **同时登录 ≤ 3 终端**：按账号限制 3 个活跃终端（默认踢最早活跃终端，可配置为拒绝新登录）；后台可查看在线终端并单条 / 按用户强退，被踢终端访问受保护接口返回 `401 session_kicked`
- **单测**：pytest 67 项（内存 SQLite + 桩 SSO）

---

## 产品截图

> 以下截图均在 1440×900 桌面视口下从本地运行实例截取，演示数据为本地开发数据。

### 前台页面

| 首页 | 课程列表 |
| --- | --- |
| ![首页](./docs/screenshots/home.png) | ![课程列表](./docs/screenshots/courses.png) |

| Skills 技能包 | 生态项目 |
| --- | --- |
| ![Skills 技能包](./docs/screenshots/skills.png) | ![生态项目](./docs/screenshots/projects.png) |

![关于页面](./docs/screenshots/about.png)

### 管理后台

| 概览 | 课程管理 |
| --- | --- |
| ![后台概览](./docs/screenshots/admin-overview.png) | ![课程管理](./docs/screenshots/admin-courses.png) |

---

## 技术栈

| 层 | 选型 |
| --- | --- |
| 后端 | Python 3.13、FastAPI、Uvicorn、SQLAlchemy 2.0 |
| 数据库 | MySQL 8.0（PyMySQL），测试使用内存 SQLite |
| 缓存 / 辅助 | Redis 7 |
| 认证 | ShortcutSSO（OIDC Authorization Code + PKCE）；本站会话为签名 Cookie |
| 前端 | 原生 HTML / CSS / JS（无构建依赖），静态文件由 FastAPI 直接托管 |
| 媒体 | 私有媒体目录（默认 `backend/media`），支持 HTTP Range 流式下发 |
| 测试 | pytest + FastAPI TestClient |

---

## 目录结构

```text
ShortcutLearningPro/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI 入口：路由挂载、静态页面、定时关闭过期订单
│   │   ├── config.py          # 配置（SL_* 环境变量 / backend/.env）
│   │   ├── db.py              # SQLAlchemy engine / Session
│   │   ├── models.py          # ORM 模型
│   │   ├── deps.py            # 依赖注入（当前用户、管理员校验等）
│   │   ├── security.py        # 签名 Cookie、媒体签名、手机号脱敏等
│   │   ├── sso.py             # ShortcutSSO OIDC 客户端（authorize / token / userinfo）
│   │   ├── beans.py           # 效率豆账本、签到
│   │   ├── payments.py        # 支付（模拟支付 / 微信支付 v3）
│   │   ├── media.py           # 媒体存储、MP4 解析、Range 下发
│   │   ├── settings_store.py  # 站点设置（site_settings 表）
│   │   ├── routers/           # auth / catalog / learn / orders / beans / resources / skills / projects / blog / me / media / admin
│   │   └── static/            # 前台 + 后台静态页面与资源（assets/app.css、app.js、admin.js、img/ai-logo.png）
│   ├── tests/                 # pytest 单测（conftest 使用内存 SQLite）
│   ├── scripts/               # 运维 / 播种脚本
│   ├── requirements.txt
│   ├── pytest.ini
│   └── .env.example
├── docs/                      # 需求设计文档、README 产品截图（docs/screenshots/）
├── docker-compose.yml         # MySQL 8.0（3309）+ Redis 7（6382）
├── CHANGELOG.md               # 版本更新日志
└── README.md
```

---

## 快速开始

### 1. 前置条件

- Python 3.11+（开发环境为 3.13）
- Docker（用于启动 MySQL 8.0 与 Redis 7）
- 一个可用的 ShortcutSSO 实例（默认 `http://127.0.0.1:8000`），并在其中创建好 OIDC 应用

### 2. 启动 MySQL 与 Redis

```bash
docker compose up -d
```

- MySQL：`127.0.0.1:3309`，库名 `shortcut_learning_pro`，用户 `sl / sl`（数据落命名卷）
- Redis：`127.0.0.1:6382`

### 3. 安装后端依赖

```bash
cd backend
python -m venv .venv
# Windows
.venv\Scripts\python -m pip install -r requirements.txt
# macOS / Linux
# .venv/bin/pip install -r requirements.txt
```

### 4. 配置环境变量

复制 `backend/.env.example` 为 `backend/.env` 并按需修改（`.env` 已被 gitignore，不会入库）：

```bash
cp backend/.env.example backend/.env
```

关键配置项：

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `SL_ENV` | 运行环境 `dev` / `prod`（非 dev 时强制 Secure Cookie） | `dev` |
| `SL_BASE_URL` | 站点外部访问地址 | `http://127.0.0.1:8300` |
| `SL_DATABASE_URL` | MySQL 连接串 | `mysql+pymysql://sl:sl@127.0.0.1:3309/shortcut_learning_pro?charset=utf8mb4` |
| `SL_REDIS_URL` | Redis 连接串 | `redis://127.0.0.1:6382/0` |
| `SL_SECRET_KEY` | 会话 Cookie 签名密钥（生产必须更换） | `dev-secret-change-me` |
| `SL_SSO_ISSUER` | ShortcutSSO 站点地址 | `http://127.0.0.1:8000` |
| `SL_SSO_CLIENT_ID` / `SL_SSO_CLIENT_SECRET` | SSO 应用凭据（由 `provision_sso_app.py` 或 SSO 控制台提供） | 空 |
| `SL_SSO_REDIRECT_URI` | OIDC 回调地址 | `http://127.0.0.1:8300/api/auth/callback` |
| `SL_SSO_SCOPES` | 请求的 scope | `openid profile phone` |
| `SL_PAY_MOCK` | `true` 使用站内模拟支付页，`false` 启用微信支付 v3 | `true` |
| `SL_REGISTER_BONUS_BEANS` | 注册赠送效率豆 | `50` |
| `SL_CHECKIN_BONUS_BEANS` | 每日签到奖励效率豆 | `5` |
| `SL_TRIAL_SECONDS_DEFAULT` | 视频默认试看秒数 | `180` |
| `SL_ORDER_EXPIRE_HOURS` | 未支付订单自动关闭时长（小时） | `48` |
| `SL_MAX_USER_SESSIONS` | 同账号最大同时在线终端数（`0` 表示不限制） | `3` |
| `SL_SESSION_LIMIT_POLICY` | 超限策略：`kick_oldest` 踢最早活跃 / `reject_new` 拒绝新登录 | `kick_oldest` |
| `SL_MEDIA_DIR` | 媒体存储目录，留空使用 `backend/media` | 空 |

微信支付 v3 相关：`SL_WECHAT_MCHID`、`SL_WECHAT_APPID`、`SL_WECHAT_API_V3_KEY`、`SL_WECHAT_CERT_SERIAL`、`SL_WECHAT_PRIVATE_KEY_PATH`、`SL_WECHAT_PLATFORM_CERT_PATH`、`SL_WECHAT_NOTIFY_URL`（仅 `SL_PAY_MOCK=false` 时生效）。

### 5. 启动服务

```bash
cd backend
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8300
```

启动时会自动建表（`Base.metadata.create_all`），并启动后台任务定时关闭超时未支付订单。

- 站点：<http://127.0.0.1:8300>
- 健康检查：<http://127.0.0.1:8300/healthz>
- 接口文档：<http://127.0.0.1:8300/docs>

### 6. 在 ShortcutSSO 中登记应用

方式一：使用脚本自动创建 / 更新本地 ShortcutSSO 应用（只操作名为 `ShortcutLearningPro` 的应用，不动 `ShortcutLearning`），并把凭据写入 `backend/.env`（幂等）：

```bash
E:\localproject\ShortcutLearningPro\backend\.venv\Scripts\python.exe backend\scripts\provision_sso_app.py
```

方式二：在 ShortcutSSO 控制台手动创建 OIDC 应用，将回调地址设为 `http://127.0.0.1:8300/api/auth/callback`，再把 `client_id` / `client_secret` 填入 `backend/.env` 的 `SL_SSO_CLIENT_ID` / `SL_SSO_CLIENT_SECRET`。

> 管理员规则：ShortcutSSO 系统管理员（`sso_role=admin`）每次通过 SSO 登录本站都会自动同步为本站管理员；尚未有管理员时，首个登录用户也会成为管理员。SSO 里被撤掉系统管理员的人再登录会降回普通用户（若他是本站最后一名管理员则保留）。

### 7.（可选）播种演示数据

```bash
backend\.venv\Scripts\python.exe backend\scripts\seed_projects.py   # 生态项目
backend\.venv\Scripts\python.exe backend\scripts\seed_blog.py       # 博客文章
```

两个脚本均按 URL / slug 判重，可重复执行，不覆盖后台已编辑内容。

### 8. 会员体系迁移（老库升级时执行一次）

```bash
backend\.venv\Scripts\python.exe backend\scripts\migrate_member_system.py
```

脚本幂等：创建会员体系 5 张新表（`member_levels` / `member_entitlements` / `level_entitlements` / `user_memberships` / `user_sessions`）、为 `orders` / `courses` 补充会员相关列，并写入默认等级（VIP 年卡 ¥299、共创者终身 ¥1999）与 13 项权益矩阵。新库启动时 `create_all` 会建表，执行本脚本可补列与默认种子数据。迁移前建议先备份数据库（本地已保留迁移前备份 `logs/backup-20261228-214303.sql`）。

---

## 运行测试

```bash
cd backend
.venv\Scripts\python -m pytest -q
```

- 当前 67 项全部通过；`tests/conftest.py` 会注入内存 SQLite、临时媒体目录并桩掉 SSO 的换令牌 / userinfo 接口，不依赖 MySQL、Redis 与真实 SSO。
- 端到端冒烟（需真实 SSO 8000 + 本站 8300 + MySQL + Redis 均在运行）：`backend\.venv\Scripts\python.exe backend\scripts\e2e_smoke.py`。脚本包含会员体系全链路（会员方案/权益矩阵、模拟支付开通、会员免费课程、会员免豆资源、续费顺延、第 4 终端踢最早、线下人工开通、管理端会员与终端接口），并支持本地管理员会话兜底（SSO 密码失效时打印 NOTE 并使用本地管理员会话，仅限本地自检）。

---

## 页面与接口概览

前台页面（均为静态 HTML，由 FastAPI 直接返回）：

| 路径 | 页面 |
| --- | --- |
| `/` | 首页 |
| `/courses`、`/course/{id}`、`/learn/{id}` | 课程列表、课程详情、学习页 |
| `/resources`、`/resource/{id}` | 效率豆资源库 |
| `/skills`、`/skill/{slug}` | Agent 技能包 |
| `/projects`、`/blog`、`/blog/{slug}`、`/about` | 生态项目、博客、关于 |
| `/me`、`/me/membership`、`/vip`、`/login`、`/pay/mock` | 个人中心、我的会员、会员权益与开通、登录、模拟支付 |
| `/admin` | 管理后台（hash 路由） |

后端接口（`/api` 前缀）：

- `/api/auth/*`：SSO 登录、回调、当前用户、退出
- `/api/courses`、`/api/learn/*`：课程目录与学习（章节播放签名地址、图文内容、学习进度、会员免费课程鉴权）
- `/api/orders`、`/api/pay/*`：下单、支付、回调、轮询
- `/api/member/*`：会员方案与权益矩阵、会员下单、我的会员（`/api/me/membership`）
- `/api/beans`、`/api/checkin`：效率豆与签到
- `/api/resources`、`/api/skills`、`/api/projects`、`/api/blog`、`/api/me/*`
- `/api/media/*`：图片、视频（含试看与时效签名校验）、附件下载、头像代理缓存
- `/api/admin/*`：管理后台全部读写接口（含会员等级 / 权益 / 矩阵、人工开通、会员记录、在线终端管理）

---

## 会员体系与后台操作

### 等级与权益

- 等级用 `rank` 比较：`0` 普通用户（基线，不可购买）→ `1` VIP 会员 → `2` 共创者（更高等级可继续新增）；等级配置存 `member_levels`，支持 `yearly` 年卡与 `lifetime` 终身卡。
- 权益字典存 `member_entitlements`（默认 13 项）；等级权益矩阵存 `level_entitlements`，语义为「该等级及以上享有」，高等级自动继承低等级。仅 `enabled=1` 且非纯展示项（`text_only=0`）的权益参与后端真实鉴权（如 `member_free_course`、`free_download`）。
- 课程可设置「会员免费学」与「最低会员等级」；资源可设为会员免豆下载。鉴权优先级保持：已购 / 已解锁 > 会员权益 > 试看 / 试读 > 锁定 / 扣豆。
- 会员订单与普通课程订单共用 `orders` 表，以 `order_type=member` 区分，记录 `level_id` / `period_type` / `source`（online / offline）/ `operator_id` / `remark` / `voucher_key`。
- 年卡续费按「同用户同等级年卡当前最晚到期日」顺延 1 年；终身卡不可续费，已有更高等级时禁止降级购买；会员订单退款会同步撤销该订单对应的会员记录。
- 同账号默认最多 3 个活跃终端（`SL_MAX_USER_SESSIONS=3`，`kick_oldest` 踢最早活跃；可改为 `reject_new` 拒绝新登录）；被踢终端访问受保护接口返回 `401 session_kicked`，登录页给出对应提示。

### 前台入口

- `/vip`：三列会员权益对比矩阵 + 等级卡购买 / 续费 / 升级 + 会员说明。
- `/me/membership`：当前会员卡（等级、有效期、生效权益）+ 会员记录历史。
- 导航与用户下拉增加「会员」「我的会员」「会员权益」入口；课程 / 学习页 / 资源页显示会员免费角标、会员权益状态与锁定提示。

### 后台操作（`/admin`）

1. **会员等级**（`会员等级` 菜单）：新建 / 编辑等级名称、`rank`、周期类型、价格、状态；`rank` 不可与已有等级重复，普通用户 `rank=0` 为基线。
2. **权益配置**（`权益配置` 菜单）：维护权益字典（编码、名称、说明、是否启用、是否仅展示）；下方矩阵按等级勾选权益，保存为全量替换并实时预览前台矩阵。
3. **课程设置会员免费**：课程编辑弹窗勾选「会员免费看课」并选择「最低会员等级」；图文 / 视频课程均生效。
4. **人工开通（线下）**：`订单管理` 右上角「+ 人工开通（线下）」，或在 `用户管理` 用户详情 / `会员记录` 中操作；填写用户（选择或手填 ID）、类型（会员 / 课程）、等级或课程、金额（留空按标价）、支付时间、备注（必填）、凭证图片（走 `/api/admin/uploads?kind=image` 保存 key）；提交后直接生成已付订单 + 对应会员记录，来源记为 `offline`，记录操作人。
5. **会员记录**（`会员记录` 菜单）：按状态 / 等级 / 来源 / 关键词筛选，查看订单号、来源、备注、操作人、凭证；生效中的记录可撤销（立即收回权益）。
6. **订单退款**：普通订单与会员订单均可标记退款；会员订单退款会提示并同步撤销关联会员记录（当前仅做退款标记，不自动调用微信退款）。
7. **在线终端**（`在线终端` 菜单 / 用户详情）：按用户筛选活跃终端，支持单条下线与整用户全部下线；用户详情同时展示当前会员、会员记录、人工开通与在线终端。
8. **站点设置**：只读展示当前最大终端数与超限策略（由环境变量控制）。

> 老库升级：执行 `backend\scripts\migrate_member_system.py`（幂等，含默认种子数据）；迁移前先备份数据库。回退只需回滚代码（新列均有默认值），彻底回退用备份恢复。

---

## 安全与设计要点

- **认证**：全站接入 ShortcutSSO，本站不存密码；会话为 HMAC 签名 Cookie（`uid:exp:role.sig`，Cookie 名 `slp_session`，与 ShortcutLearning 的 `sl_session` 区分），生产环境强制 Secure Cookie；管理员角色以 SSO 下发的 `sso_role` 声明为准同步（生态应用统一约定）
- **支付与会员**：订单开通以服务端支付回调验签 + 幂等置已付为准，绝不以「前端跳转成功页」作为开通依据；会员履约与普通课程共享支付回调幂等保障；会员到期 / 撤销即时失效
- **终端会话**：服务端记录 `user_sessions`（每用户每设备一行，仅存会话 ID 哈希），默认最多 3 个活跃终端；退出、被踢、后台强退均立即失效并返回明确错误码
- **视频防盗链**：播放地址由后端按「是否已支付 / 试看范围」动态签发带时效的 media token，未购用户拿不到可用地址
- **效率豆**：纯站内积分，账本流水可对账（`reconcile`），不可充值 / 提现 / 转赠
- **媒体与数据**：`backend/media/`、`backend/.env`、`logs/` 均在 `.gitignore` 中，不随仓库分发
- **页脚声明**：页面 footer 中 `Powered by AI快捷键` 标识及隐藏版权声明属于站点固定标识，请勿删除或修改

---

## 部署统计说明

ShortcutLearning 默认开启**部署实例心跳**，用于让项目维护者了解开源项目的部署使用情况。该上报只针对**部署实例**，不采集任何终端用户或业务数据。

- 上报地址：`https://telemetry.kuaijiejian.xyz`
- 上报时机：服务启动成功后上报一次 `startup`，之后每 7 天上报一次 `heartbeat`
- 上报字段：稳定随机实例 ID、站点名称、部署域名（取 `SL_BASE_URL`）、版本号、首次部署时间、事件时间
- 服务器 IP：由接收端根据请求来源 IP 记录，不依赖客户端自报
- 不采集：用户账号、手机号 / 邮箱、订单、课程、Cookie、数据库内容、环境变量等任何业务数据
- 失败处理：上报失败静默忽略，不阻塞、不影响服务启动和业务功能
- 查看权限：接收服务与统计后台由项目维护者私有部署，只有维护者可查看汇总列表；各部署实例之间互相不可见
- 该机制默认开启，无关闭开关；如你二次开发或私有部署且不能接受上述部署信息上报，请自行移除 `backend/app/telemetry.py` 及 `backend/app/main.py` 中的启动调用

---

## 版本与更新日志

当前版本见 `backend/app/main.py` 中 FastAPI `version` 字段（`0.5.1`），完整变更记录见 [CHANGELOG.md](./CHANGELOG.md)，版本号遵循语义化版本（`vX.Y.Z`）。

## 许可证

本项目采用 [Apache License 2.0](./LICENSE) 开源协议。
