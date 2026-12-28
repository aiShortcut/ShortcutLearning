# ShortcutLearning

> AI 快捷键知识社区 —— 快捷键知识付费 + Agent 技能包展示站（FastAPI 单服务：API + 原生静态前端）。

ShortcutLearning 的定位是「成为 AI 生产力落地的实践社区，一个开放、共创的分布式 AI 知识社区」，围绕 **职场提效 · 商业实战 · AI资产配置** 三个板块，提供课程学习、效率豆资源库、Agent 技能包、生态项目与博客内容。

本站**不保存用户密码**：统一接入 [ShortcutSSO](https://kuaijiejian.xyz)（OIDC Authorization Code + PKCE）完成登录 / 注册，首次登录自动注册为学员并赠送效率豆。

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
- **单测**：pytest 38 项（内存 SQLite + 桩 SSO）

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
ShortcutLearning/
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
├── docker-compose.yml         # MySQL 8.0（3308）+ Redis 7（6381）
├── CHANGELOG.md               # 版本更新日志
└── README.md
```

---

## 快速开始

### 1. 前置条件

- Python 3.11+（开发环境为 3.13）
- Docker（用于启动 MySQL 8.0 与 Redis 7）
- 一个可用的 ShortcutSSO 实例（默认 `http://127.0.0.1:8100`），并在其中创建好 OIDC 应用

### 2. 启动 MySQL 与 Redis

```bash
docker compose up -d
```

- MySQL：`127.0.0.1:3308`，库名 `shortcut_learning`，用户 `sl / sl`（数据落命名卷）
- Redis：`127.0.0.1:6381`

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
| `SL_BASE_URL` | 站点外部访问地址 | `http://127.0.0.1:8200` |
| `SL_DATABASE_URL` | MySQL 连接串 | `mysql+pymysql://sl:sl@127.0.0.1:3308/shortcut_learning?charset=utf8mb4` |
| `SL_REDIS_URL` | Redis 连接串 | `redis://127.0.0.1:6381/0` |
| `SL_SECRET_KEY` | 会话 Cookie 签名密钥（生产必须更换） | `dev-secret-change-me` |
| `SL_SSO_ISSUER` | ShortcutSSO 站点地址 | `http://127.0.0.1:8100` |
| `SL_SSO_CLIENT_ID` / `SL_SSO_CLIENT_SECRET` | SSO 应用凭据（由 `provision_sso_app.py` 或 SSO 控制台提供） | 空 |
| `SL_SSO_REDIRECT_URI` | OIDC 回调地址 | `http://127.0.0.1:8200/api/auth/callback` |
| `SL_SSO_SCOPES` | 请求的 scope | `openid profile phone` |
| `SL_PAY_MOCK` | `true` 使用站内模拟支付页，`false` 启用微信支付 v3 | `true` |
| `SL_REGISTER_BONUS_BEANS` | 注册赠送效率豆 | `50` |
| `SL_CHECKIN_BONUS_BEANS` | 每日签到奖励效率豆 | `5` |
| `SL_TRIAL_SECONDS_DEFAULT` | 视频默认试看秒数 | `180` |
| `SL_ORDER_EXPIRE_HOURS` | 未支付订单自动关闭时长（小时） | `48` |
| `SL_MEDIA_DIR` | 媒体存储目录，留空使用 `backend/media` | 空 |

微信支付 v3 相关：`SL_WECHAT_MCHID`、`SL_WECHAT_APPID`、`SL_WECHAT_API_V3_KEY`、`SL_WECHAT_CERT_SERIAL`、`SL_WECHAT_PRIVATE_KEY_PATH`、`SL_WECHAT_PLATFORM_CERT_PATH`、`SL_WECHAT_NOTIFY_URL`（仅 `SL_PAY_MOCK=false` 时生效）。

### 5. 启动服务

```bash
cd backend
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8200
```

启动时会自动建表（`Base.metadata.create_all`），并启动后台任务定时关闭超时未支付订单。

- 站点：<http://127.0.0.1:8200>
- 健康检查：<http://127.0.0.1:8200/healthz>
- 接口文档：<http://127.0.0.1:8200/docs>

### 6. 在 ShortcutSSO 中登记应用

方式一：使用脚本自动创建 / 更新本地 ShortcutSSO 应用，并把凭据写入 `backend/.env`（幂等）：

```bash
E:\localproject\ShortcutSSO\backend\.venv\Scripts\python.exe backend\scripts\provision_sso_app.py
```

方式二：在 ShortcutSSO 控制台手动创建 OIDC 应用，将回调地址设为 `http://127.0.0.1:8200/api/auth/callback`，再把 `client_id` / `client_secret` 填入 `backend/.env` 的 `SL_SSO_CLIENT_ID` / `SL_SSO_CLIENT_SECRET`。

> 第一个通过 SSO 登录本站的账号会自动成为本站管理员。

### 7.（可选）播种演示数据

```bash
backend\.venv\Scripts\python.exe backend\scripts\seed_projects.py   # 生态项目
backend\.venv\Scripts\python.exe backend\scripts\seed_blog.py       # 博客文章
```

两个脚本均按 URL / slug 判重，可重复执行，不覆盖后台已编辑内容。

---

## 运行测试

```bash
cd backend
.venv\Scripts\python -m pytest -q
```

- 当前 38 项全部通过；`tests/conftest.py` 会注入内存 SQLite、临时媒体目录并桩掉 SSO 的换令牌 / userinfo 接口，不依赖 MySQL、Redis 与真实 SSO。
- 端到端冒烟（需真实 SSO 8100 + 本站 8200 + MySQL + Redis 均在运行）：`backend\.venv\Scripts\python.exe backend\scripts\e2e_smoke.py`。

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
| `/me`、`/login`、`/pay/mock` | 个人中心、登录、模拟支付 |
| `/admin` | 管理后台（hash 路由） |

后端接口（`/api` 前缀）：

- `/api/auth/*`：SSO 登录、回调、当前用户、退出
- `/api/courses`、`/api/learn/*`：课程目录与学习（章节播放签名地址、图文内容、学习进度）
- `/api/orders`、`/api/pay/*`：下单、支付、回调、轮询
- `/api/beans`、`/api/checkin`：效率豆与签到
- `/api/resources`、`/api/skills`、`/api/projects`、`/api/blog`、`/api/me/*`
- `/api/media/*`：图片、视频（含试看与时效签名校验）、附件下载、头像代理缓存
- `/api/admin/*`：管理后台全部读写接口

---

## 安全与设计要点

- **认证**：全站接入 ShortcutSSO，本站不存密码；会话为 HMAC 签名 Cookie（`uid:exp:role.sig`），生产环境强制 Secure Cookie
- **支付**：订单开通以服务端支付回调验签 + 幂等置已付为准，绝不以「前端跳转成功页」作为开通依据
- **视频防盗链**：播放地址由后端按「是否已支付 / 试看范围」动态签发带时效的 media token，未购用户拿不到可用地址
- **效率豆**：纯站内积分，账本流水可对账（`reconcile`），不可充值 / 提现 / 转赠
- **媒体与数据**：`backend/media/`、`backend/.env`、`logs/` 均在 `.gitignore` 中，不随仓库分发
- **页脚声明**：页面 footer 中 `Powered by AI快捷键` 标识及隐藏版权声明属于站点固定标识，请勿删除或修改

---

## 版本与更新日志

当前版本见 `backend/app/main.py` 中 FastAPI `version` 字段（`0.3.0`），完整变更记录见 [CHANGELOG.md](./CHANGELOG.md)，版本号遵循语义化版本（`vX.Y.Z`）。