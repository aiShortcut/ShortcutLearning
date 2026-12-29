# ShortcutLearningPro 会员体系实现方案 v0.1

> 依据：《会员体系设计方案.md》（等级可配置 + 权益可开关 + 未实现权益仅展示）
> 适用代码：`E:\localproject\ShortcutLearningPro`（FastAPI 单服务 + 原生静态前端 + MySQL 8.0 + Redis）
> 状态：待评审；评审确认后按本文「分阶段实施计划」逐阶段开发、每阶段自检通过再进下一阶段

---

## 1. 背景与目标

在现有「单课购买 + 效率豆解锁 + 技能包」体系上增加三级会员：普通用户（0 元，注册即得）、VIP 会员（299 元/年，可配置）、共创者（1999 元/终身，可配置），并把权益做成**配置驱动**：

- 等级、名称、价格、周期、排序、上下架全部后台可配，不改代码；
- 权益用字典 `code` 管理，每个权益有全局开关 `enabled`；每个等级用 `text_only` 控制「真实鉴权」还是「仅展示（敬请期待）」；
- 后期做完行动营 / 入驻老师 / 邀请奖励 / 分红 / 渠道合伙人等功能时，只需把对应权益从 `text_only=1` 改为 `0` 并打开 `enabled`，不改表结构、不重做会员结构；
- 三条硬规则落地：线下转账人工开通、同一账号同时登录 ≤ 3 终端、课程级「会员免费看课」。

**设计原则**

1. 不破坏现有单课购买、效率豆账本、技能包与试看逻辑，所有改造向后兼容；
2. 金额、权益、等级全部落库，代码只认 `code` 与 `rank`，不硬编码等级名称/价格；
3. 与现有模型冲突处以现有代码为准做收敛（见 §5.4），不重复造账户、不重复定价。

---

## 2. 范围

**本期（MVP，真实鉴权）**

| 能力 | 说明 |
| --- | --- |
| 三级会员 / 可配置卡 | `member_levels` 表维护等级与卡（同 rank 可多张卡），普通用户为 rank=0 基线（不出售） |
| 权益字典 + 开关 + 矩阵 | `member_entitlements` / `level_entitlements`，后台可配，按 rank 继承 |
| 课程级「会员免费看课」 | `courses.member_free` + `courses.member_free_level`（最低会员 rank 门槛），播放 / 学习鉴权 |
| 会员免效率豆下载 | VIP/共创者享有 `free_download`：资源下载不扣豆、写入 0 豆解锁记录（到期后仍保留，见 §4.3） |
| 会员在线下单 | 复用现有下单 / 模拟支付 / 微信支付 v3 / 回调验签 / 幂等履约链路 |
| 线下转账人工开通 | 订单 `source=offline`，写一条 PAID 订单并直接开通（单课或会员），记操作人与备注/凭证 |
| 同时登录 ≤ 3 终端 | `user_sessions` 服务端会话表，超限默认踢最早活跃（可配置为拒绝新登录），后台可查看与强退 |
| 前台 / 后台页面 | `/vip` 会员中心、`/me/membership`、课程/资源/导航增量；后台等级管理、权益矩阵、人工开通、会员订单、在线终端、课程编辑项 |

**本期不做（仅展示，后台可控）**

行动营 5 折 / 全部行动营、每周快捷键前沿、商业版授权、入驻老师、邀请奖励（主动 50%）、被动分红 20%、渠道合伙人；小程序端与小程序虚拟支付（合规：会员属虚拟商品，开通只在 Web 端完成）。

---

## 3. 现有系统基线与差距

| 现有能力（代码位置） | 现状 | 与本需求的差距 |
| --- | --- | --- |
| 用户与登录：`app/routers/auth.py` OIDC 回调、`app/deps.py:_user_from_cookie`、`app/security.py:sign_value` | 无状态 HMAC Cookie `slp_session = uid:exp.sig`，`users.role` 为站点角色（admin/user，与会员无关） | 没有服务端会话，无法统计终端 / 强退；没有会员等级字段 |
| 课程与权限：`app/access.py:access_state / plan_for_chapters`，`routers/learn.py`，`routers/media.py` | 只认「已支付单课订单（`paid_order`）→ 全量；否则试看 / 锁定」 | 无 `member_free`、无会员等级判定 |
| 订单与支付：`app/models.py:Order`、`app/routers/orders.py`、`app/payments.py` | `orders.course_id NOT NULL`，只有单课订单；`mark_paid` 幂等写 `pay_callbacks` + 置 PAID；模拟支付 / 微信 v3 Native 回调 | 无会员订单、无来源/操作人/备注/凭证、无履约动作（会员开通） |
| 效率豆：`users.beans` + `bean_ledger`，`app/beans.py:apply_beans / unlock_resource / unlock_skill` | 已实现幂等账本与对账（`reconciliate`），资源 / 技能包已用豆解锁 | 需要「会员免豆下载」分支；不需要新建 `bean_accounts / bean_logs`（见 §4.5） |
| 资源：`app/routers/catalog.py:resource_has_access`、`app/routers/resources.py:_has_access / unlock_resource / download-url` | 已解锁 / 免费 / 关联已购课程 → 放行；否则扣豆解锁 | 增加 `free_download` 权益免豆分支 |
| 内容管理：`app/routers/admin.py`（课程 / 资源 / 技能 / 订单 / 用户 / 设置 / 审计）、`app/static/admin.js`（hash 路由，目前 10 个页面） | 后台可管课程、订单（关闭 / 退款标记）、用户、效率豆 | 需新增会员等级、权益矩阵、人工开通、在线终端；课程表单加会员免费项 |
| 前端：`app/static/*.html`（15 页）+ `assets/app.js`（导航 / 页脚 / 请求封装）、`assets/app.css`、`assets/admin.js` | 无 `/vip`、无 `/me/membership` 页面 | 新增页面 + 课程/资源/导航角标与入口 |
| 数据表：现有 15 张（users / courses / chapters / orders / pay_callbacks / learn_progress / site_settings / bean_ledger / resources / resource_unlocks / skills / skill_unlocks / projects / blog_posts / audit_log） | `Base.metadata.create_all` 自动建新表，但不会 ALTER 已有表 | 新增 5 张表 + 迁移脚本扩展 `orders` / `courses` |

---

## 4. 核心概念与规则定稿

### 4.1 等级、卡、权益模型

- **等级 rank**：数值越大越高。`0 = 普通用户`（基线，不存在于 `member_levels`，不可购买）；`1 = VIP`；`2 = 共创者`。`member_levels` 一行是一张可购卡（同 `rank` 可有多行，如 VIP 年卡 / VIP 两年卡），前台按 rank 分列展示。
- **有效会员 rank**：`max(user_memberships.rank)`，条件为该行未作废（`revoked_at IS NULL`）且生效（`start_at <= now` 且 `expire_at IS NULL OR expire_at > now`）。无记录则为 0。
- **权益字典 `member_entitlements`**：`code` 为主键，含 `name / description / enabled / sort`。
- **等级权益 `level_entitlements`**：主键 `(rank, code)`，语义为「**rank 及以上的会员享有**」，这样共创者（rank=2）自动继承 VIP（rank=1）的配置，无需逐条复制；`rank=0` 行表示全站基线权益（普通用户）。
- **是否真正鉴权（effective）**：`member_entitlements.enabled = 1` **且** 用户有效 rank 对应存在的 `level_entitlements.rank <= 用户 rank` 行中 `text_only = 0`。任一不满足即「仅展示 / 不生效」——后期点亮功能只需两步：全局 `enabled=1` + 该等级 `text_only=0`。
- **展示文案**：`custom_text` 非空优先于权益字典 `name`；`text_only=1` 或 `enabled=0` 的行前台标「敬请期待」。

**13 个权益 code（与讨论稿一致）**

`signin_beans` 签到得豆、`download_by_beans` 豆换下载、`free_courses` 学免费课、`open_skills` 用开放技能、`member_free_course` 会员免费学全站课、`free_download` 会员免豆下载、`camp_discount` 行动营 5 折、`weekly_briefing` 每周快捷键前沿、`commercial_license` 商业版授权、`become_teacher` 入驻老师、`invite_reward` 主动邀请 50%、`profit_share` 被动分红 20%、`channel_partner` 渠道合伙人。

### 4.2 课程 / 资源 / 技能的鉴权优先级

**课程（视频 + 图文一致）**

1. 有效的已支付单课订单（`orders.order_type=course AND status=PAID`，且在 `courses.valid_days` 有效期内）→ 全量访问；
2. 否则：`courses.member_free = 1` 且 `member_free_course` 权益有效 且 `有效会员 rank >= courses.member_free_level` → 全量访问（`via=member`，仅会员有效期内；到期即失效）；
3. 否则：免费课程（`price_cents = 0`）仍是原逻辑（下单 0 元直接 PAID），其余按试看规则（视频按时长截断 / 图文按 `trial_chapters`）→ 锁定引导「开通会员 / 单课购买」。

**资源下载**

1. 已解锁（`resource_unlocks`，含 0 豆记录）或免费资源（`price_beans = 0`）或关联课程有全量访问 → 放行；
2. 否则 `free_download` 权益有效 → 以 0 豆写一条 `resource_unlocks`（`beans_cost=0`，备注「会员免豆下载」）并放行，**不扣豆**；会员到期后该记录保留（对应「已下载资源都保留」）；
3. 否则按现有流程扣豆解锁（`beans.unlock_resource`），不足报 `beans_insufficient`。

**技能包**：本期保持现有逻辑（免费登录可看、付费豆解锁），`open_skills` 作为 rank 0 基线展示项；是否对会员免豆留给后续版本（届时新增 `skill_free_unlock` code 即可）。

### 4.3 会员订单、续费、过期

| 场景 | 规则 |
| --- | --- |
| 年卡购买 | 生成 `orders(order_type=member, level_id, period_type=yearly, amount_cents, source=online)`；支付成功（模拟 / 微信回调验签）→ **同一事务**内置 PAID + 写 `user_memberships`（`order_id` 唯一约束保证只履约一次） |
| 年卡续费（同 rank 且当前有未到期年卡会员） | 从当前 `expire_at` 末尾顺延叠加：`start_at = 现有 expire_at`，`expire_at = start_at + 1 自然年`（2/29 顺延到 2/28），不覆盖、不缩水 |
| 年卡续费（已过期或首次） | `start_at = now`，`expire_at = now + 1 自然年` |
| 升级购买（高于当前有效 rank） | 立即生效：`start_at = now`，按新卡周期计算；旧卡保留到期 |
| 终身卡 | `start_at = now`，`expire_at = NULL`；**不可续费**：用户已有同级或更高 rank 的终身会员时下单返回 `409 already_lifetime` |
| 降级购买（低于当前有效 rank 且未过期） | 拒绝下单 `409 already_higher_level`（避免误买） |
| 到期 | 学习进度、效率豆余额、已下载/已解锁资源、单课已付订单全部保留；只失去「会员免费看课 / 免豆下载」等会员权益（有效 rank 归 0） |
| 会员订单退款 | 沿用后台退款标记 `POST /api/admin/orders/{order_no}/refund`：置 REFUNDED 的同时把该订单关联的 `user_memberships` 置 `revoked_at = now`（不自动重算其它顺延单，见 §6.5） |
| 线下转账 | 后台人工开通：直接写一条 `status=PAID, source=offline, operator_id, remark, voucher_key` 的订单 + 走同一履约函数；**不产生在线支付流水（不写 pay_callbacks）**，订单仍进「我的订单」与后台订单列表，口径统一 |

**订单号规则**：沿用 `_new_order_no()`（`YYYYMMDDHHMMSS + 6位hex`）；金额以「分」为单位存 `amount_cents`；线下单的 `amount_cents` 由运营按实际到账填写。

### 4.4 同时登录 ≤ 3 终端

- **终端标识 `device_id`**：Web 端用长期 Cookie `slp_did`（1 年，首次访问生成 16 字节随机数）；小程序 / 其它客户端登录时传 `device_id`（登录入口 query `?device_id=` 或回调前写入 `slp_did` 同等值）。同一 `(user_id, device_id)` 只占一个名额，重新登录复用同一行并换新 `sid`。
- **会话表 `user_sessions`**：Cookie `slp_session` 值改为签名后的 `uid:exp:sid`；服务端只存 `sid_hash = sha256(sid)`，不存明文 token。`expire_at = 登录时间 + session_ttl_days(30 天)`（沿用现有配置）。
- **超限策略**（`SL_SESSION_LIMIT_POLICY`）：
  - `kick_oldest`（默认）：新登录成功，把该用户其它未过期会话中 `last_active_at` 最早的一条置 `revoked_at=now, revoked_reason='kicked_limit'`；被踢端下一次请求返回 `401 session_kicked`（「账号已在其他设备登录，请重新登录」），前端清本地态并跳登录页提示；
  - `reject_new`：新登录直接返回 `401 session_limit_exceeded`（提示「最多同时在 3 台设备登录，请先退出其它设备」），不建新会话。
- **活跃度更新**：`last_active_at` 在请求中节流更新（同一会话 5 分钟内只写一次），避免每请求写库。
- **退出 / 强退**：`POST /api/auth/logout` 撤销当前会话行再跳 SSO 登出；后台「在线终端」可对某条或某用户全部会话强退（`revoked_reason='kicked_admin'`），被强退端同样 401 提示。
- **升级兼容**：旧 `uid:exp.sig` 两段式 Cookie 上线后一律视为无效 → 用户首次访问重新走一次 SSO 登录（本地开发站可接受，最安全；不做旧 Cookie 懒迁移）。

### 4.5 与讨论稿的对齐与差异（重要）

| 讨论稿写法 | 本方案落地 | 原因 |
| --- | --- | --- |
| 新增 `bean_accounts` / `bean_logs` | **不新建**，复用现有 `users.beans` + `bean_ledger`（`beans.apply_beans` 已幂等且可对账） | 避免双账户、双流水；术语统一为 `beans`（前台文案继续叫「效率豆」） |
| `level_entitlements(level_id, code, ...)` | 改为 **`level_entitlements(rank, code, text_only, custom_text)`**，按 rank 配置 | 同一 rank 多张卡自动共享配置；共创者按 `rank >=` 自动继承 VIP，不用逐条复制（满足讨论稿「等级继承用 rank 比较」） |
| `courses` 加 `download_bean_cost` | **不加**，沿用 `resources.price_beans` 作为每个下载资源的效率豆定价 | 现状里「可下载物」是挂在课程/技能包上的 `resources`，课程表本身无附件；避免两套定价 |
| `courses.member_free_level`（VIP 起 / 共创者起） | 存整数 **rank 门槛**（默认 1=VIP 起；2=共创者起），与 `member_levels.rank` 对应 | 数值比较简单，新增等级（rank=3）无需改枚举字段 |
| 普通用户「单次购课」列为仅展示 | 普通用户购买单课是**现有已实现能力**，作为 rank=0 真实能力展示（`text_only=0` 或直接作为基线文案，不进鉴权） | 现状已支持单课订单，不应标「敬请期待」 |
| 订单表加 `source/operator_id/remark` | 在此基础上再加 `voucher_key`（凭证图片，复用现有上传接口）与 `order_type / level_id / period_type` | 支撑统一订单表与凭证查看 |

---

## 5. 数据模型设计

### 5.1 新增表（5 张，MySQL 8.0 DDL）

```sql
CREATE TABLE IF NOT EXISTS member_levels (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  name          VARCHAR(60)  NOT NULL,                 -- 展示名：VIP会员 / 共创者
  rank          TINYINT      NOT NULL,                 -- 等级值：1=VIP，2=共创者；同 rank 可多张卡
  subtitle      VARCHAR(120) NOT NULL DEFAULT '',      -- 卡面副标题
  description   VARCHAR(255) NOT NULL DEFAULT '',      -- 卡面说明
  price_cents   INT          NOT NULL DEFAULT 0,       -- 价格（分）
  period_type   VARCHAR(16)  NOT NULL,                 -- yearly | lifetime
  sort          INT          NOT NULL DEFAULT 0,
  status        VARCHAR(16)  NOT NULL DEFAULT 'on',    -- on 上架 / off 下架
  created_at    DATETIME     NOT NULL,
  updated_at    DATETIME     NOT NULL,
  KEY ix_member_levels_rank (rank),
  KEY ix_member_levels_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS member_entitlements (
  code         VARCHAR(40)  PRIMARY KEY,               -- 权益 code（见 §4.1）
  name         VARCHAR(60)  NOT NULL,
  description  VARCHAR(255) NOT NULL DEFAULT '',
  enabled      TINYINT(1)   NOT NULL DEFAULT 0,        -- 全局功能开关：只有 enabled=1 且 text_only=0 才真鉴权
  sort         INT          NOT NULL DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS level_entitlements (
  rank         TINYINT      NOT NULL,                  -- 该 rank 及以上享有
  code         VARCHAR(40)  NOT NULL,
  text_only    TINYINT(1)   NOT NULL DEFAULT 1,        -- 1=仅展示；0=真鉴权（还需 member_entitlements.enabled=1）
  custom_text  VARCHAR(120) NOT NULL DEFAULT '',      -- 非空则覆盖权益字典展示文案
  PRIMARY KEY (rank, code),
  CONSTRAINT fk_le_code FOREIGN KEY (code) REFERENCES member_entitlements(code) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_memberships (
  id           INT AUTO_INCREMENT PRIMARY KEY,
  user_id      INT          NOT NULL,
  level_id     INT          NULL,                       -- 来源卡（卡被下架/删除仍保留快照）
  level_name   VARCHAR(60)  NOT NULL DEFAULT '',       -- 下单时快照
  rank         TINYINT      NOT NULL,                  -- 下单时快照（鉴权只用它，不受改价改名影响）
  period_type  VARCHAR(16)  NOT NULL,                  -- yearly | lifetime
  start_at     DATETIME     NOT NULL,
  expire_at    DATETIME     NULL,                      -- NULL=终身有效
  source       VARCHAR(16)  NOT NULL DEFAULT 'online', -- online | offline
  order_id     INT          NULL,                       -- 关联订单；UNIQUE 保证一单只履约一次
  operator_id  INT          NULL,                       -- 线下开通操作人
  remark       VARCHAR(255) NOT NULL DEFAULT '',
  revoked_at   DATETIME     NULL,                       -- 作废/退款撤销时间
  created_at   DATETIME     NOT NULL,
  KEY ix_um_user (user_id),
  KEY ix_um_user_rank (user_id, rank),
  UNIQUE KEY uq_um_order (order_id),
  CONSTRAINT fk_um_user FOREIGN KEY (user_id) REFERENCES users(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_sessions (
  id             BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id        INT          NOT NULL,
  sid_hash       CHAR(64)     NOT NULL,                -- sha256(sid)
  device_id      VARCHAR(64)  NOT NULL,                -- 终端标识（Web: slp_did Cookie / 其它端传 device_id）
  device_label   VARCHAR(120) NOT NULL DEFAULT '',     -- 如「Chrome · Windows」
  ip             VARCHAR(45)  NOT NULL DEFAULT '',
  user_agent     VARCHAR(255) NOT NULL DEFAULT '',
  created_at     DATETIME     NOT NULL,
  last_active_at DATETIME     NOT NULL,
  expire_at      DATETIME     NOT NULL,
  revoked_at     DATETIME     NULL,
  revoked_reason VARCHAR(32)  NOT NULL DEFAULT '',     -- logout | kicked_limit | kicked_admin
  UNIQUE KEY uq_session_sid (sid_hash),
  UNIQUE KEY uq_session_user_device (user_id, device_id),
  KEY ix_session_user_active (user_id, revoked_at, expire_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

### 5.2 扩展既有表

```sql
ALTER TABLE orders
  MODIFY course_id INT NULL,                                  -- 会员订单无课程
  ADD COLUMN order_type  VARCHAR(16) NOT NULL DEFAULT 'course' AFTER course_id, -- course | member
  ADD COLUMN level_id    INT         NULL AFTER order_type,
  ADD COLUMN period_type VARCHAR(16) NULL AFTER level_id,
  ADD COLUMN source      VARCHAR(16) NOT NULL DEFAULT 'online' AFTER period_type, -- online | offline
  ADD COLUMN operator_id INT         NULL AFTER source,
  ADD COLUMN remark      VARCHAR(255) NOT NULL DEFAULT '' AFTER operator_id,
  ADD COLUMN voucher_key VARCHAR(255) NULL AFTER remark,
  ADD KEY ix_orders_type_status (order_type, status),
  ADD KEY ix_orders_source (source);

ALTER TABLE courses
  ADD COLUMN member_free       TINYINT(1) NOT NULL DEFAULT 0 AFTER price_cents,  -- 是否会员免费看课
  ADD COLUMN member_free_level TINYINT    NOT NULL DEFAULT 1 AFTER member_free;  -- 最低会员 rank：1=VIP起，2=共创者起
```

> 现有行全部取默认值（`order_type='course'`、`source='online'`、`member_free=0`），旧逻辑不受影响；`course_id` 改为可空对旧查询（`WHERE course_id=...`）无影响。

### 5.3 迁移与回退

- 脚本：`backend/scripts/migrate_member_system.py`（幂等）：
  1. `CREATE TABLE IF NOT EXISTS` 五张新表（与 SQLAlchemy 模型一致）；
  2. 查 `information_schema.COLUMNS` 判断后执行 `ALTER TABLE ... ADD COLUMN`（缺哪个补哪个）；
  3. 播种字典 13 条 + 默认等级（`VIP会员` rank=1 yearly 29900、`共创者` rank=2 lifetime 199900，`INSERT` 前按 `rank+period_type` 判重）+ 默认权益矩阵（见 §14）。
- 执行前取证：`mysqldump` 备份 `shortcut_learning_pro` 到 `logs/backup-YYYYMMDD-HHMMSS.sql`。
- **回退**：新列全部有默认值，回退只需回滚代码（旧代码不读新列；`user_sessions` 与新表闲置）；如需彻底回退，再用备份恢复或手工 `DROP COLUMN`。上线前在备份后操作，风险可控。

---

## 6. 后端设计

### 6.1 新增模块与文件改动

| 文件 | 类型 | 内容 |
| --- | --- | --- |
| `app/members.py` | 新增 | 会员领域服务：等级/权益读取、有效 rank、权益校验、计划/矩阵输出、下单校验、履约（含续费顺延）、人工开通、课程/资源会员判定 |
| `app/sessions.py` | 新增 | 终端会话：签发（含超限策略）、校验、节流 touch、撤销、强退、后台列表 |
| `app/routers/member.py` | 新增 | 前台会员接口（计划/矩阵/我的会员/会员下单） |
| `app/routers/admin_members.py` | 新增 | 后台接口（等级、权益矩阵、人工开通、会员记录、在线终端） |
| `app/models.py` | 修改 | 新增 5 个 ORM 模型；`Order` 扩字段 + `course_id` 可空；`Course` 加 `member_free / member_free_level` |
| `app/deps.py` | 修改 | Cookie 校验改为「签验 + 查 `user_sessions`（有效期 / 未撤销）+ 记录被踢原因」；`set_session_cookie` 改为 `sessions.issue` |
| `app/routers/auth.py` | 修改 | OIDC 回调成功后签发服务端会话（读取/生成 `slp_did`，执行终端上限）；logout 撤销当前会话 |
| `app/access.py` | 修改 | `access_state` 增加 `via / member_ok / member_free / member_free_level / member_rank`；`plan_for_chapters` 使用 `purchased`（含会员免费） |
| `app/routers/learn.py` | 修改 | 锁定提示区分 `member_required`（提示升级会员）与 `locked`（购买单课）；`learn_course` 中隐藏资源按全量访问判定 |
| `app/routers/catalog.py` | 修改 | 课程卡片/详情返回 `member_free / member_free_level / access_via`；`resource_has_access` 接入 `free_download` |
| `app/routers/resources.py` | 修改 | `_has_access` / `unlock_resource` / `download-url` 接入 `free_download`（0 豆解锁） |
| `app/beans.py` | 修改 | `unlock_resource(..., free: bool = False)`：`free=True` 时不扣豆、`beans_cost=0`、`biz_type` 仍用 `resource_unlock`（流水 remark 写「会员免豆下载」，`biz_id` 用资源 id，幂等不冲突） |
| `app/routers/orders.py` | 修改 | `order_dict` 扩展会员单字段与展示；`mark_paid` 在 PENDING→PAID 时若 `order_type=member` 调 `members.fulfill_member_order`（同事务）；`create_order` 仅服务单课保持兼容；退款撤销会员记录 |
| `app/config.py` / `.env.example` | 修改 | 新增 `max_user_sessions`、`session_limit_policy`（§6.7） |
| `app/main.py` | 修改 | 注册新路由；页面路由新增 `/vip`、`/me/membership`；静态版本号统一 `?v=` 升级 |
| `app/static/assets/admin.js`、`app.js`、`app.css`、各 HTML | 修改/新增 | 见 §8 |

### 6.2 `members.py` 核心接口（函数级设计）

```python
# 查询
def active_rank(db, user_id: int, now=None) -> int                    # 有效会员最大 rank，0=普通用户
def current_membership(db, user_id: int) -> dict                       # {rank, level_name, period_type, expire_at, is_lifetime, source, level_id}
def has_entitlement(db, user_id: int, code: str) -> bool              # enabled=1 且 存在 rank<=有效rank 且 text_only=0
def effective_entitlements(db, user_id: int) -> list[dict]           # 我的已生效权益清单（供 /me/membership）
def plans_payload(db, user_id: int | None) -> dict                    # /vip 页面：等级卡 + 权益对比矩阵 + 当前会员态
def entitlement_codes_for_level(rank: int, matrix: list[dict]) -> list[dict]

# 课程 / 资源
def course_member_ok(db, user, course) -> tuple[bool, int]           # (是否放行, 用户有效rank)
def resource_free_download(db, user) -> bool                          # free_download 权益

# 下单与履约
def validate_member_order(db, user, level, now=None) -> None          # 下架/终身/降级校验，抛 api_error
def fulfill_member_order(db, order) -> UserMembership                 # 幂等（order_id 唯一）；顺延逻辑在此
def grant_offline(db, admin, payload: dict) -> dict                   # 人工开通（单课 / 会员），写 order + membership + audit

# 工具
def add_years(dt: datetime, years: int = 1) -> datetime               # 2/29 → 2/28 的自然年加法
```

### 6.3 课程与播放鉴权改造点

| 位置 | 改法 |
| --- | --- |
| `access.access_state` | 保留原三键，新增 `via: "order"|"member"|None`、`member_ok`、`member_free: bool`、`member_free_level: int`、`member_rank: int`；`purchased = order_ok or member_ok`（外部调用方继续读 `purchased` 即可获得「全量访问」语义） |
| `access.plan_for_chapters` | `full_all = state["purchased"]`（会员免费即全量，无试看限制）；其余不变 |
| `learn.chapter_play / chapter_content / save_progress` | `mode == locked` 时：若 `course.member_free` 且会员未达等级 → `403 member_required`（`message="开通会员后可免费学习"`, `extra={min_level: course.member_free_level, member_rank}`）；否则原 `locked` |
| `learn.learn_course` | `state["purchased"]` 为真即返回关联资源（会员免费课程同样展示课程资源；资源是否免豆仍按 `free_download` 判断） |
| `catalog.course_detail / list_courses` | 返回 `member_free / member_free_level / access_via`，前端渲染「会员免费」「VIP 起 / 共创者起」角标 |
| `courses.status != ON` 的已购可见逻辑 | 会员免费**不放宽**下架课程可见性（仅已付费单课可看已下架） |

### 6.4 资源免豆下载改造点

| 位置 | 改法 |
| --- | --- |
| `catalog.resource_has_access`、`resources._has_access` | 统一调用 `members.resource_free_download(db, user)`：权益有效即 `True`（不需要先解锁） |
| `resources.unlock_resource` | 分支顺序：① 已有 `resource_unlocks` → 幂等返回；② `free_download` 有效（且尚无解锁记录）→ `beans.unlock_resource(db, user, r, free=True)`，返回 `cost=0, member_free=True`；③ 免费资源或关联课程有全量访问 → 0 豆补写解锁记录（`free=True`）；④ 其余走原扣豆逻辑 |
| `beans.unlock_resource` | 新增 `free=False` 参数；`free=True` 时 `price=0`、不调用 `apply_beans`、写 `ResourceUnlock(beans_cost=0)`；幂等逻辑不变 |
| `resources.download-url` | 不改协议（鉴权走 `_has_access`）；免费用户下载正常计数 |
| `catalog.resource_detail` | 返回 `member_free_download: bool`，前端显示「会员免豆下载」 |

### 6.5 会员下单与支付履约流程

```mermaid
sequenceDiagram
    participant U as 用户(Web)
    participant API as Pro 后端
    participant PAY as 支付(模拟/微信v3)
    U->>API: POST /api/member/orders {level_id}
    API->>API: 校验等级上架 / 终身不可续费 / 降级拒绝 / 关闭该用户旧待付会员单
    API->>PAY: 创建支付单（复用 payments.create_native_code_url）
    API-->>U: {order_no, amount_cents, code_url, order_type:"member", level...}
    U->>PAY: 扫码/模拟支付
    PAY->>API: 回调（/api/pay/wechat/notify 或 /api/pay/mock/{order_no}）
    API->>API: mark_paid：验签/金额校验 + 幂等 PayCallback + PENDING→PAID
    API->>API: fulfill_member_order：写 user_memberships（order_id 唯一，顺延/终身）
    API-->>U: 前端轮询 GET /api/orders/{order_no} 变 PAID → 刷新 /me/membership
```

- **幂等**：已付重复回调 `mark_paid` 返回 `ignored`/`duplicate` 不重复履约；`user_memberships.order_id` 唯一键兜底。
- **续费顺延**：`fulfill_member_order` 查该用户同 rank、`revoked_at IS NULL`、`period_type='yearly'`、`expire_at > now` 的最大 `expire_at` 作为 `base`；`start_at = base or now`，`expire_at = add_years(start_at)`。新记录 `start_at` 在未来也允许存在（有效 rank 计算含 `start_at <= now`，到期自然接续）。
- **退款撤销**：`POST /api/admin/orders/{order_no}/refund`：原单置 `REFUNDED`；若为会员单，把 `user_memberships` 中 `order_id = 本单` 的记录 `revoked_at = now`（不自动重算其它顺延单，由运营决定是否需要再处理，文档写入提示）。
- **paymock.html**：`GET /api/orders/{order_no}`、`POST /api/pay/mock/{order_no}` 无需改协议，`order_dict` 兼容会员单即可复用。

### 6.6 三终端会话控制（`sessions.py` + `deps.py`）

```python
def issue_session(db, request, response, user: User, device_id: str | None = None) -> str
def verify_session(db, token: str, touch: bool = True) -> tuple[User | None, str]   # 返回 (user, err_code)
def revoke_session(db, sid_hash: str, reason: str = "logout") -> None
def revoke_user_sessions(db, user_id: int, reason: str, exclude_sid_hash: str | None = None) -> int
def list_active_sessions(db, user_id: int | None = None) -> list[dict]
```

- **Cookie 编码**：`slp_session = sign("uid:exp:sid32")`（`security.sign_value/unsign_value` 沿用，值段变 3 段）；`deps._user_from_cookie`：`unsign` 失败 / 非 3 段 → 无效；按 `sha256(sid)` 查 `user_sessions`：不存在、`revoked_at` 非空、`expire_at <= now`、`user.status != active` → 拒绝；被撤销时 `request.state.slp_session_error = "session_kicked" | "session_expired" | "session_revoked"`，`get_current_user` 据此返回 401 对应 `code/message`；成功则按 5 分钟节流更新 `last_active_at`。
- **登录签发**（`auth.callback`）：读取 `slp_did` Cookie（无则生成并 `set_cookie(max_age=1年, httponly, samesite=lax)`）；若登录入口带了 `device_id` 参数（小程序等）则用它；统计该用户「未过期且未撤销且 `device_id` 不同」会话数：
  - `< max_user_sessions`：写新会话；
  - `>= max_user_sessions` 且策略 `kick_oldest`：撤销 `last_active_at` 最早的一条（排除当前 device），写原因 `kicked_limit`，再写新会话；
  - `>= max_user_sessions` 且策略 `reject_new`：不写会话，跳 `/login?err=session_limit_exceeded`；
  - 同一 `device_id` 已有会话：更新该行（新 `sid_hash`、新 `expire_at`、清空 `revoked_at/ reason`、刷新 UA/IP），不占新名额。
- **退出**：`POST /api/auth/logout` 先 `revoke_session(current_sid_hash, "logout")` 再返回 `sso_logout_url`；`/api/auth/login` 重新登录也走 `issue_session`。
- **后台强退**：`POST /api/admin/sessions/{session_id}/kick` → `revoke_session(..., "kicked_admin")`；被强退端下次请求 401。

### 6.7 新增配置（`config.py` / `.env.example`）

| 配置 | 默认 | 说明 |
| --- | --- | --- |
| `SL_MAX_USER_SESSIONS` | `3` | 同一账号同时在线终端上限 |
| `SL_SESSION_LIMIT_POLICY` | `kick_oldest` | `kick_oldest`（踢最早活跃，默认）/ `reject_new`（拒绝新登录） |
| （沿用）`SL_SESSION_TTL_DAYS` | `30` | 会话有效期（`user_sessions.expire_at`） |

> 权益、等级、价格、`member_free` 全部落库，不进 env；`site_settings` 不需要新增键（`/vip`、课程等均可从表读取）。

---

## 7. 接口清单

### 7.1 前台 / 用户侧

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/member/plans` | 可选登录 | `/vip` 数据：等级卡列表（按 rank 分组、年/终身）、权益对比矩阵（含仅展示标注）、当前用户会员态（登录时） |
| POST | `/api/member/orders` | 登录 | body `{level_id}` → 创建会员订单（复用 `order_dict` 结构 + `order_type/level/period`），返回 `order_no/code_url/amount_cents` |
| GET | `/api/me/membership` | 登录 | 当前等级、到期时间（终身返回 null）、来源、已生效权益清单、历史会员记录、效率豆余额、签到状态（供 `/me/membership` 与 me 页） |
| GET | `/api/orders/{order_no}` / `POST /api/orders/{order_no}/close` / `POST /api/pay/mock/{order_no}` | 登录 | 现有接口，兼容会员订单 |
| GET | `/api/me/orders` | 登录 | 现有接口，返回里包含会员订单（`order_type=member`、`level`、`period_type`、`source`） |
| GET | `/api/courses`、`/api/courses/{id}`、`/api/learn/courses/{id}`、`/api/learn/chapters/{id}/play|content` | 现有 | 响应新增 `member_free / member_free_level / access.via / access.member_ok / access.member_rank`；`locked` 区分 `member_required` |
| POST | `/api/resources/{id}/unlock`、`/api/resources/{id}/download-url` | 登录 | 兼容会员免豆：返回 `cost:0, member_free:true` |
| GET | `/api/me/overview`、`/api/auth/me` | 登录 | `user` 块新增 `member: {rank, level_name, expire_at}`、`active_sessions`（可选）；401 细分 `session_kicked` |

### 7.2 后台管理侧（`/api/admin`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET / POST | `/api/admin/member/levels` | 等级卡列表（含下架）/ 新建（name, rank, subtitle, description, price_cents, period_type, sort, status） |
| PATCH | `/api/admin/member/levels/{id}` | 修改名称、价格、周期、排序、上下架（不改 `rank` 或改动时仅影响后续新开通，历史快照不变） |
| GET / PUT | `/api/admin/member/entitlements` | 权益字典：GET 返回 13+ 条（含 `enabled`）；PUT 批量更新 `enabled/name/description/sort`（新增 code 目前禁止，需代码支持） |
| GET / PUT | `/api/admin/member/level-entitlements` | 等级权益矩阵：GET 返回 `{ranks:[0,1,2], codes:[...], cells:{"rank:code": {text_only, custom_text}}}`；PUT 批量保存（校验 code 存在、rank 合法） |
| GET | `/api/admin/orders` | 现有接口扩展：筛选 `source`、`order_type`、`q`（订单号/昵称）；返回 `order_type/level_name/period_type/source/operator_id/remark/voucher_key` |
| POST | `/api/admin/orders/manual` | 人工开通（线下转账）：`{user_id, order_type, course_id?, level_id?, amount_cents, remark(必填), voucher_key?, paid_at?}` → 写 PAID offline 订单 + 履约（会员或单课）→ audit `order.manual_grant`；返回订单与会员结果 |
| POST | `/api/admin/orders/{order_no}/refund` | 现有接口扩展：会员单退款时同步撤销对应 `user_memberships` |
| GET | `/api/admin/memberships` | 会员记录查询（user_id / rank / 状态 / 是否终身 / 到期时间，支持筛选） |
| POST | `/api/admin/memberships/{id}/revoke` | （可选）作废一条会员记录（写 `revoked_at` + audit） |
| GET | `/api/admin/sessions` | 在线终端列表（user 筛选、仅未撤销未过期；返回 device_label / ip / user_agent / last_active_at / created_at / expire_at） |
| POST | `/api/admin/sessions/{id}/kick` | 强制下线（`revoked_reason='kicked_admin'`） |
| POST | `/api/admin/sessions/kick-user` | 强制下线某用户全部会话（可选） |
| GET / POST / PATCH | `/api/admin/courses`、`/api/admin/courses/{id}` | 现有接口新增入参/返回：`member_free`（bool）、`member_free_level`（1|2） |
| GET | `/api/admin/users/{id}` | 现有详情扩展：`membership` 当前会员 + `memberships` 历史 + `sessions` 在线终端 |
| POST | `/api/admin/uploads?kind=image` | 现有上传接口，`voucher_key` 复用（凭证图片） |

所有管理写操作统一 `audit(db, admin, action, target, **detail)`：`member.level.*`、`member.entitlement.*`、`order.manual_grant`、`membership.revoke`、`session.kick`。

---

## 8. 前端页面设计

### 8.1 前台（`app/static/`，原生 HTML/JS，沿用 `app.js` 的 `SL.api` / `SL.esc` / 顶栏页脚）

| 页面 | 路由 | 内容 |
| --- | --- | --- |
| 会员中心（新）`vip.html` | `/vip` | 三张等级卡（普通用户 / VIP / 共创者，来自 `/api/member/plans`；按 rank 分组、同 rank 多卡展示切换）；年/终身切换；权益对比矩阵（已启用权益正常展示，仅展示权益打「敬请期待」标签，取 `text_only`/`enabled`）；登录后高亮当前等级与到期日；「立即开通 / 续费」按钮 → 登录检查 → `POST /api/member/orders` → 跳 `/pay/mock?order_no=...` 或微信码页；页底虚拟商品提示与「仅 Web 开通」说明 |
| 我的会员（新）`membership.html` | `/me/membership` | 当前等级 / 到期时间 / 来源；已生效权益清单；会员历史；效率豆余额 + 每日签到入口；快速跳转我的课程、我的资源；无会员时显示「去开通」 |
| 我的（改）`me.html` | `/me` | 顶部卡片显示当前会员徽标（等级名）；下拉/侧栏加「我的会员」入口 |
| 首页 / 导航（改）`assets/app.js` | 全站 | 顶栏导航增加「会员」（`/vip`）；用户悬浮菜单增加「我的会员」；`SL.api` 对 401 `session_kicked` / `session_limit_exceeded` 统一提示并跳 `/login` |
| 课程列表 / 详情（改）`courses.html`、`course.html` | — | `member_free` 课程显示「会员免费」角标 + 等级提示（VIP 起 / 共创者起）；未达等级时购买区显示「开通会员免费学」按钮直达 `/vip` |
| 学习页（改）`learn.html` | `/learn/{id}` | 会员免费全量解锁；未达门槛的锁定章节提示「升级会员解锁」并跳 `/vip`；已购单课仍显示已购 |
| 资源库（改）`resources.html`、`resource.html` | — | 会员权益有效时按钮/文案显示「会员免豆下载」（不展示豆价或显示划线「原价 X 豆 · 会员免豆」） |
| 支付页（改）`paymock.html` | `/pay/mock` | 兼容会员订单（展示「开通 VIP会员」等文案），轮询成功跳 `/me/membership` |
| 登录页（改）`login.html` | `/login` | 支持 `err=session_limit_exceeded / session_expired / session_kicked` 文案 |

*静态资源版本号统一升级（如 `?v=20261228g` → 新版本串），避免浏览器缓存旧 JS。*

### 8.2 后台（`admin.js` hash 路由 + 新菜单项）

| 菜单（新增/修改） | 路由 | 内容 |
| --- | --- | --- |
| 会员等级（新） | `#/member-levels` | 表格列出卡（名称、rank、价格、周期、排序、状态）；新建/编辑弹窗；上下架 |
| 权益配置（新） | `#/member-entitlements` | 左侧/上方权益字典开关（`enabled` 总开关 + 说明）；矩阵表格：行=权益 code，列=普通用户/VIP/共创者，单元格勾选「享有」+「仅展示 / 真鉴权」+ 自定义文案，保存批量提交；提示语说明「点亮功能=启用总开关+取消仅展示」 |
| 订单管理（改） | `#/orders` | 增加「来源（全部/线上/线下）」「类型（全部/单课/会员）」筛选；表格增列：类型、会员等级/周期、来源、操作人、备注/凭证（凭证可点开大图）；顶部「＋ 人工开通」按钮 → 弹窗（选用户 → 选类型：单课/会员 → 选课程或等级 → 金额 → 备注必填 → 凭证上传 → 提交） |
| 用户管理（改） | `#/users`、用户详情弹窗 | 用户列表/详情显示会员等级与到期时间、在线终端数；详情弹窗增加「会员记录」「在线终端（可强退）」区块；人工开通入口也可从用户详情直接带出用户 |
| 在线终端（新） | `#/sessions` | 列出未撤销未过期会话（用户、终端标签、IP、最近活跃、登录时间、到期）；支持单条强退 / 按用户全部强退 |
| 课程编辑（改） | `#/courses` 表单 | 新增「会员免费看课」复选框 + 「最低会员等级」下拉（VIP 起 / 共创者起，勾选后可选）；课程列表显示「会员免费」标签 |
| 站点设置（改） | `#/settings` | 只读展示当前 `max_user_sessions`、`session_limit_policy`（来自环境变量），便于运营知晓 |

---

## 9. 存量兼容与迁移

| 项 | 影响与处理 |
| --- | --- |
| 现有 41 项单测 | `sso_login` 走真实回调路径 → 自动建 `user_sessions`；`conftest` 内存 SQLite `create_all` 自动建新表。受 cookie 改为三段影响需同步更新 `deps`/测试断言（`test_auth_beans` 中 me 返回新增字段不影响原断言）；`test_orders` 断言 `code_url` 等保持不变 |
| 已有数据（Pro 开发库） | `orders` 旧行默认 `order_type='course', source='online'`；`courses` 旧行 `member_free=0`；`users` 无会员即 rank 0；`user_sessions` 为空 |
| 旧登录 Cookie | 上线后旧格式一律失效 → 用户重新走 SSO 登录一次（本地开发库仅 2 个账号，成本可忽略）；e2e_smoke 无需兼容旧格式 |
| 旧 `orders` 查询路径 | `orders.course_id` 改可空后，`/api/orders` 创建仍要求课程；`/api/me/orders` 中会员单 `course=None` 时返回 `level` 信息，前端需兼容 `course` 为空 |
| 依赖与部署 | 不新增第三方依赖（无需 dateutil，自然年加法自实现）；`docker-compose.yml` / `.env` 仅新增 2 个可选配置（有默认值，不配也能跑） |
| 文档与版本 | 本方案文档放 `docs/`；按约定**仅在用户主动提发版时**升版本号/打 tag/更新 CHANGELOG；本轮不升版 |

---

## 10. 测试计划

### 10.1 单元测试（pytest + 内存 SQLite，新增约 25 项）

- `tests/test_membership_entitlements.py`：13 code 种子；`enabled=0` 时 `has_entitlement` 为 False；`text_only=1` 不鉴权；rank=2 自动继承 rank=1；`active_rank` 计算（年卡未到期 / 已到期 / 未开始顺延 / 终身 / revoked）。
- `tests/test_membership_access.py`：未购非会员 → locked/trial；已购单课 → 全量；`member_free=0` 会员 → 不免费；`member_free=1, member_free_level=1` VIP → 全量（视频 `play` 返回 mode=full、图文可读）；VIP 访问 `member_free_level=2` 课程 → `403 member_required`；共创者 → 全量；会员到期 → 回到 locked；下单 0 元免费课逻辑不变。
- `tests/test_member_orders.py`：`POST /api/member/orders` 金额/周期快照；mock 支付 → 写一条 `user_memberships`；重复回调幂等不重复写；年卡续费顺延（`start_at = 原 expire_at`，`expire_at + 1 年`）；终身卡不可续费（409）；降级拒绝（409）；退款后会员撤销；线下人工开通会员与单课（写 PAID offline + operator + remark，不写 pay_callbacks，`我的课程/我的订单` 可见）；`GET /api/member/plans` 矩阵与 text_only 标注；`GET /api/me/membership` 生效权益。
- `tests/test_sessions.py`：登录建会话；同一 device 重复登录不占名额；第 4 个 device 默认踢最早活跃（被踢者 401 `session_kicked`）；`reject_new` 策略拒绝；logout 撤销；后台 kick；过期会话拒绝；旧两段 cookie 无效。
- `tests/test_admin_members.py`：等级 CRUD 校验（非法 rank/period/负价）；权益矩阵保存校验；人工开通权限（user 403）；课程表单 `member_free` 校验；审计记录。

### 10.2 端到端与真机自检

- `backend/scripts/e2e_smoke.py` 扩展：走真实 SSO → 登录 → 开通会员（mock 支付）→ 免费看会员价课程/下载资源不扣豆 → 年卡续费顺延 → 同账号第 4 终端被踢 → 线下人工开通（管理端）。
- 人工浏览器验收（1440×900）：`/vip`、`/me/membership`、课程/资源角标、后台 4 个新页面与课程编辑、人工开通弹窗、终端管理强退。
- 全量回归：`pytest` 原 41 项 + 新增全部通过；`/healthz`、`/api/site` 等旧接口 JSON 兼容。

---

## 11. 分阶段实施计划（每阶段完成→自检→下一阶段）

| 阶段 | 内容 | 交付 / 自检 |
| --- | --- | --- |
| **P1 数据层与会员域** | `models.py` 新增 5 模型 + 扩字段；`migrate_member_system.py`（幂等建表/ALTER/种子数据）；`members.py` 纯查询与权益校验函数 | 迁移脚本在 Pro 开发库执行成功；`pytest` 原 41 项仍通过；新权益单测通过；库表结构与种子数据核对 |
| **P2 课程免费与资源免豆** | `access.py` / `learn.py` / `catalog.py` / `resources.py` / `beans.py` 接入会员判定与 `member_free` 角标数据；`member_required` 错误码 | 新访问控制单测全绿；原 41 项回归通过；带 `member_free` 种子课程的 API 实测 |
| **P3 会员订单与人工开通** | `orders.py` 扩展 + `mark_paid` 履约 + 退款撤销；`routers/member.py`；`orders/manual`；`admin.py` 订单字段扩展；`admin.js` 订单筛选/人工开通弹窗 | 下单→mock 支付→会员生效→续费顺延单测全绿；旧单课下单支付回归；审计记录可见 |
| **P4 三终端会话** | `sessions.py` + `deps.py` cookie 改版 + `auth.py` 签发/退出 + 后台终端接口 | 会话单测（踢旧/拒绝/强退/复用）全绿；原认证相关测试适配通过；实机多浏览器登录验证 |
| **P5 前后台页面** | `/vip`、`/me/membership`、课程/资源/导航/支付/登录页改造；后台 会员等级 / 权益配置 / 在线终端 / 课程编辑 / 用户详情 | 浏览器逐页自检截图；`/api/member/plans` 矩阵展示「敬请期待」与已启用项正确；静态版本号升级 |
| **P6 回归与联调** | `e2e_smoke.py` 扩展；全量 pytest；Pro 8300 真机走查；README 补充会员章节与后台操作说明 | 全部测试通过 + e2e 全绿 + 人工验收清单通过；提交本地 commit（不升版、不打 tag） |

---

## 12. 风险与待确认决策

**建议默认值（写进代码配置/种子数据，若不同意请在开工前指出）**

1. 三终端超限：默认 **踢最早活跃（`kick_oldest`）**，`SL_SESSION_LIMIT_POLICY=reject_new` 可切拒绝新登录；
2. 年卡续费：**从当前 `expire_at` 顺延 + 1 自然年**；终身卡不可续费；已有更高等级有效会员时拒绝降级购买；
3. 课程「会员免费看课」默认门槛 `member_free_level=1`（VIP 起，可选 2=共创者起）；
4. 会员免费覆盖**视频 + 图文**课程；会员到期只收回会员权益（免费看课 / 免豆下载），既得进度、豆、已解锁资源、已购单课保留；
5. `/vip` 同时展示 普通用户 / VIP / 共创者 三列矩阵；普通用户列为 rank 0 基线（不可购买，无「开通」按钮）；
6. 会员开通只在 Web 端（`/vip`），不做小程序虚拟支付；
7. 会员退款采用整单撤销对应 `user_memberships`（不自动退豆/不自动折算剩余天数）。

**风险**

- **会话表带来的写放大**：通过 5 分钟节流 touch 控制；用户量和本地场景下无压力，无需 Redis 缓存。
- **`mark_paid` 与履约事务一致性**：必须同事务 commit；履约抛错则整体回滚保留 PENDING（回调会重试）；`order_id` 唯一键兜底幂等。
- **Cookie 改版导致全站重新登录一次**：预期内，写在变更说明；`slp_did` 长期 Cookie 保证重登后仍算同一终端。
- **等级改价/改名影响历史**：`user_memberships` 冗余 `level_name / rank / period_type` 快照，鉴权不受后台修改影响。
- **会员单在旧前端页面展示**：`order_dict` 对 `course=None` 的兼容需前端判空，P3 与 P5 各测一遍。
- **`orders.course_id` 改可空**：需确认现有 SQL 无 `NOT NULL` 假设（已核对代码：`orders.course_id` 仅用于单课查询/展示，P1 回归覆盖）。

---

## 13. 验收标准

1. 后台可新建/编辑/上下架等级卡，`/vip` 实时反映价格、周期与权益矩阵，仅展示权益带「敬请期待」；
2. 给任意课程勾选「会员免费看课 + 最低等级」后：达到等级的会员（不含过期）能完整看视频/图文（无试看截断），未达等级用户被拦并提示升级，已购单课用户不受影响；
3. VIP/共创者下载资源不扣效率豆且「我的资源」可见（0 豆记录），到期后仍可下载已解锁资源；普通用户仍按豆解锁；
4. 会员在线下单→模拟支付/回调→会员立即生效且只生效一次；年卡续费到期日顺延；终身卡不可续费；后台退款后会员权益同步失效；
5. 后台「人工开通」选用户+类型（单课/会员）+等级+金额+备注（+凭证）后：生成 `source=offline` 已支付订单、对应权限/会员立即生效、「我的订单」与后台订单列表可查，含操作人与备注；
6. Web 端同一账号登录第 4 个终端：默认踢掉最早活跃终端并提示，被踢端下一次操作被登出并提示「账号已在其他设备登录」；切 `reject_new` 时第 4 次登录被拒绝；后台可查看在线终端并强退；
7. 全部原有功能（单课购买、效率豆签到/账本/对账、技能包、试看、学习进度、博客/项目/关于、后台既有模块）回归通过，`pytest` 全绿。

---

## 14. 附：默认种子数据（`migrate_member_system.py` 写入，可在后台改）

**member_levels（默认 2 张卡）**

| name | rank | subtitle | price_cents | period_type | sort | status |
| --- | --- | --- | --- | --- | --- | --- |
| VIP会员 | 1 | 全站课程免费学 · 资源免豆下载 | 29900 | yearly | 10 | on |
| 共创者 | 2 | 一次加入 · 终身有效 · 全部权益 | 199900 | lifetime | 20 | on |

**member_entitlements（13 条）与 level_entitlements 默认矩阵**（✓=text_only 0 真鉴权；◐=text_only 1 仅展示；—=未配置）

| code | 名称 | enabled（种子） | rank 0 普通用户 | rank 1 VIP | rank 2 共创者 |
| --- | --- | --- | --- | --- | --- |
| `signin_beans` | 每日签到得效率豆 | 1 | ✓ | （继承） | （继承） |
| `download_by_beans` | 用效率豆下载资源 | 1 | ✓ | （继承） | （继承） |
| `free_courses` | 学习免费课程 | 1 | ✓ | （继承） | （继承） |
| `open_skills` | 使用社区开放的技能包 | 1 | ✓ | （继承） | （继承） |
| `member_free_course` | 免费学习全站所有课程 | 1 | — | ✓ | （继承） |
| `free_download` | 免效率豆下载资源 | 1 | — | ✓ | （继承） |
| `camp_discount` | 行动营 5 折 | 0 | — | ◐ | （继承） |
| `weekly_briefing` | 《每周快捷键前沿》 | 0 | — | ◐ | （继承） |
| `commercial_license` | 商业版授权 | 0 | — | ◐ | （继承） |
| `become_teacher` | 入驻老师 | 0 | — | — | ◐ |
| `invite_reward` | 主动邀请 50% | 0 | — | — | ◐ |
| `profit_share` | 被动分红 20% | 0 | — | — | ◐ |
| `channel_partner` | 渠道合伙人 | 0 | — | — | ◐ |

> 说明：普通用户列行 `rank=0`；VIP 列继承 rank 0 行（rank<=1）；共创者列继承 rank<=2 所有行。「enabled=0」的 code 即使配置了矩阵也只展示不鉴权（§4.1）；后期点亮某项功能 = 代码接入该 code 校验 + 后台把 `enabled` 开为 1 + 对应等级 `text_only` 改 0（并刷新文案）。