# ShortcutLearningPro 会员体系交付备忘



* 交付日期：2026-12-28

* 依据文档：`docs/ShortcutLearningPro-会员体系实现方案-v0.1.md`

* 范围：P1–P6（数据层、课程 / 资源会员权益、会员订单与人工开通、3 终端会话控制、前后台页面、回归联调）

* 版本策略：本次**未升版本号、未改 CHANGELOG、未打 tag**（等待你主动提出发版）；仅做本地 git 提交，未配置 / 推送任何远程。



***

## 一、交付结果



| 模块    | 落地内容                                                                                                                                                                                                                                                                                                                                                                            |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 数据层   | 新增 `member_levels` / `member_entitlements` / `level_entitlements` / `user_memberships` / `user_sessions` 5 张表；`orders` 扩展 `order_type` / `level_id` / `period_type` / `source` / `operator_id` / `remark` / `voucher_key`；`courses` 扩展 `member_free` / `member_free_level`；幂等迁移脚本 `backend/scripts/migrate_member_system.py`，已对 Pro 库执行，迁移前备份 `logs/backup-20261228-214303.sql` |
| 会员域   | 默认 2 个等级（VIP 会员年卡 ¥299、共创者终身 ¥1999）、13 项权益字典与权益矩阵；高等级自动继承；年卡续费顺延 1 年；终身不可续费 / 不可降级；会员订单退款同步撤销对应会员记录；线下人工开通记录来源 / 操作人 / 备注 / 凭证                                                                                                                                                                                                                                                  |
| 课程与资源 | 课程支持「会员免费学 + 最低会员等级」，视频 / 图文章节与播放 / 正文全链路鉴权；资源支持会员免豆领取与下载（`cost=0`、余额不变、账本不扣豆）；鉴权优先级：已购 / 已解锁 > 会员权益 > 试看 / 试读 > 锁定 / 扣豆                                                                                                                                                                                                                                                        |
| 三终端会话 | `user_sessions` 服务端会话，每用户每设备一行、仅存会话 ID 哈希；默认 3 个活跃终端、`kick_oldest` 踢最早活跃；支持 `reject_new`；后台可单条 / 整用户强退；失效返回 `401 session_kicked` / `session_expired` / `not_authenticated`；旧设备已撤销后重新登录同样受 3 终端上限约束                                                                                                                                                                              |
| 前台页面  | 新增 `/vip`（三列权益对比矩阵 + 等级卡购买 / 续费 / 升级 + 会员说明）、`/me/membership`（当前会员卡 + 生效权益 + 会员记录）；导航 / 用户下拉 / 课程详情 / 学习页 / 资源页 / 登录页 / 模拟支付页 / 个人中心全面适配会员标签、锁定提示与 `401` 跳转；静态资源版本串统一 `?v=20261228h`                                                                                                                                                                                            |
| 后台页面  | `admin.js` 新增 / 改造：会员等级、权益配置（字典 + 矩阵可视化配置 + 前台预览）、会员记录、在线终端、订单管理（筛选 + 退款撤销会员提示 + 人工开通弹窗）、用户详情会员区块与在线终端区块、课程弹窗会员免费配置                                                                                                                                                                                                                                                             |
| 文档    | 方案文档 v0.1 已入库（commit `75d5967`）；README 已补会员体系、后台操作步骤、迁移脚本、环境变量、新页面与接口说明                                                                                                                                                                                                                                                                                                         |

### 关键新增接口



* 用户侧：`GET /api/member/plans`、`POST /api/member/orders`、`GET /api/me/membership`

* 管理侧：`/api/admin/member/levels`、`/api/admin/member/entitlements`、`/api/admin/member/level-entitlements`、`/api/admin/orders/manual`、`/api/admin/memberships`、`/api/admin/memberships/{id}/revoke`、`/api/admin/sessions`、`/api/admin/sessions/{id}/kick`、`/api/admin/sessions/kick-user`

* 课程 / 资源 / 设置接口扩展会员字段：`/api/learn/courses/{id}` 返回 `member_free*`；`/api/admin/settings` 返回 `max_user_sessions` / `session_limit_policy`；`/api/admin/users/{id}` 返回 `membership` / `memberships` / `sessions`

### 验证结果



* 单元测试：`cd backend; .\.venv\Scripts\python.exe -m pytest -q --disable-warnings` → **67 项全部通过**（原 41 项 + 新增会员 / 会话 / 前端页面测试 26 项）

* E2E 冒烟：`backend\.venv\Scripts\python.exe backend\scripts\e2e_smoke.py` → **87/87 通过**（含会员全链路、续费顺延、第 4 终端被踢 `401 session_kicked`、人工开通、管理端配置 / 终端接口、效率豆全站对账一致）

* Pro 本地服务：`http://127.0.0.1:8300` 已用最新代码重启，`/healthz` 返回 `{"ok":true,"app":"ShortcutLearningPro","env":"dev"}`；`/vip`、`/me/membership` HTTP 200

* 前端脚本：修改过的 HTML 内联脚本均经 `node --check` 语法校验通过



***

## 二、过程中的自主决策



1. **迁移脚本幂等化**：新表用 `create_all` 建表，扩列先查 `information_schema` 再 `ALTER TABLE`，默认种子按唯一键（等级 `rank`、权益 `code`、矩阵 `(rank, code)`）判重写入，可重复执行不覆盖已修改配置。

2. **会员展示到期日**：年卡续费会写入一条 `start_at=旧到期日` 的待生效记录；`active_memberships` 仍按 `start_at<=now` 判定当前有效权益，但 `current_membership` 返回的 `expire_at` 取同等级有效年卡的最晚到期日，保证前台续费后立即显示顺延后的有效期。

3. **人工开通幂等与留痕**：每次人工开通生成新的已付订单（`source=offline`）并在 `orders` 记录 `operator_id` / `remark` / `voucher_key`，备注必填；金额留空时后端按等级或课程标价落单。

4. **会员订单退款**：沿用现有订单「退款标记」流程；若为会员订单，事务内同步撤销该订单关联的 `user_memberships` 并返回撤销条数，前台弹窗提示权限立即收回。当前不自动调用微信退款接口（与原系统一致，需线下退款）。

5. **终端上限语义**：同一终端当前活跃时重登不占新名额（仅轮换会话 ID）；已退出 / 被踢 / 过期的历史设备重新登录视为新终端，受 3 终端上限约束（避免通过退出后重登绕过上限）。

6. **E2E 可重复运行策略**：真实库存在历史管理员消费 / 已购状态，脚本对「付费技能包 / 资源已解锁」「管理员已购演示视频课」走幂等 NOTE 分支并继续校验已购权限；测试专用用户 `e2e-member-smoke` 每次重置会员 / 会话 / 资源解锁 / 豆流水与余额时同步清理 `bean_ledger`，保持全站效率豆对账一致。

7. **E2E 管理员登录兜底**：SSO `sl_admin` 口令当前失效（401 `invalid_credentials`），脚本在 SSO 引导登录失败时打印 NOTE 并回退本地管理员会话注入，用于本地功能自检；**该兜底不代表真实 SSO 登录验证通过**。



***

## 三、遇到的问题与修复记录



| # | 问题                                                                  | 根因                                                                                          | 处理                                                                                                                |
| - | ------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| 1 | 模拟支付成功后瞬间，会员仍被判普通用户、课程 403 `member_required`、资源被误扣 30 豆             | MySQL `DATETIME(0)` 对小数秒四舍五入，`user_memberships.start_at` 可能落到未来 <1 秒，`start_at <= now` 判定失败 | `members.fulfill_member_order` 中 `now = utcnow().replace(microsecond=0)` 截断到整秒，重启 8300 后单测与 E2E 均通过               |
| 2 | 年卡续费后 `/api/me/membership` 的 `current.expire_at` 仍显示旧到期日（E2E 显示 0d） | 续费记录 `start_at` 在未来（按规则顺延），`active_memberships` 过滤掉它，当前会员取的是首张卡                             | `current_membership` 对当前有效年卡取同等级未撤销年卡的最晚 `expire_at`；同步更新单测断言                                                     |
| 3 | 旧设备退出后重新登录，活跃终端数可能变成 4 绕过上限                                         | `issue_session` 复用历史 `(user_id, device_id)` 行时只判断「是否已有行」，未判断该行是否仍活跃                         | 增加 `same_active` 判定：历史已撤销 / 过期行重登同样走名额检查；新增单测 `test_relogin_revoked_device_still_respects_limit`                  |
| 4 | E2E 全站效率豆对账失败 `user_id:3, beans:20, ledger_sum:-30`                 | 旧 E2E 清理只重置 `users.beans` 并删除 `ResourceUnlock`，未同步 `bean_ledger`，导致测试用户账实不符                 | 测试用户重置时同步清空其 `bean_ledger` 并将余额归 0（账实都为 0），对账恢复一致                                                                 |
| 5 | 被踢终端断言 `401 session_kicked` 失败，`/api/auth/me` 返回 200 `user:null`    | `/api/auth/me` 是可选登录态接口，会话失效按设计返回 200 + `user:null`                                         | 断言改打受保护接口 `/api/me/membership`，校验 401 + `code=session_kicked`；同时测试后切换仍活跃的 `e2e-t2` 会话继续校验人工开通，避免测试本身被踢导致 KeyError |
| 6 | E2E 基线断言在真实库重复运行失败（管理员豆余额 25、演示视频课已购）                               | 真实管理员账号历史消费 / 已购订单；E2E 旧假设为「全新管理员」                                                          | 调整断言：管理员只校验账号信息可读与余额为整数；演示视频课已购时跳过试看 / 下单步骤并 NOTE，继续校验已购学习权限；付费技能包 / 资源已解锁继续走 NOTE 幂等分支                           |
| 7 | 会员 / 终端 E2E 修改过程中一度出现会话重复签发冲突、进度被踢等测试脚本问题                           | E2E 直接插 `user_sessions` 未复用 `(user_id, device_id)` 唯一键；终端测试踢掉后续继续使用的 `mclient` 会话           | `_new_session_client` 改为查已有行并更新；终端上限测试后改用仍活跃的 `e2e-t2` Cookie 继续后续断言                                              |



***

## 四、遗留事项与需要你决定 / 知晓的点



1. **SSO&#x20;**`sl_admin`**&#x20;口令失效**：E2E 中 SSO 引导管理员登录返回 401 `invalid_credentials`（多次错误会触发 15 分钟 429 锁定），未擅自修改 SSO 密码或更新 `docs/.sso_bootstrap_admin.txt`。如需真实 SSO 端到端验收，请提供 / 重置 `sl_admin` 口令（或在 SSO 控制台确认账号状态）。

2. **E2E 已写入本地 Pro 库的测试数据**：`E2E 会员测试` 用户（`sso_sub=e2e-member-smoke`）及其会员订单、终身会员记录、测试会话；演示课程「会员免费・快捷键进阶实战」、会员免豆资源「会员免豆・快捷键模板包」；`ShortcutSSO` 演示项目等。按你的运维铁律，未删除任何非本次任务自建数据结构外的数据；如需清理这些测试数据，请明确逐项确认后我再操作。

3. **人工浏览器视觉验收未执行**：已自动化验证页面 HTTP 200、JS 语法与接口全链路；`/vip`、`/me/membership`、后台 4 个会员新页面与人工开通弹窗在 1440×900 的最终人工视觉走查建议你在浏览器过一遍（特别是权益矩阵预览、后台表格列宽、人工开通弹窗凭证上传）。

4. **微信真实支付未接入回归**：当前 `SL_PAY_MOCK=true`，会员订单的微信支付 v3 真实回调未用真商户号验证；会员订单复用普通订单支付回调与幂等置已付逻辑，建议生产接入时按普通课程订单同流程联调。

5. **数据库迁移备份**：迁移前备份在 `logs/backup-20261228-214303.sql`（已在 `.gitignore` 内，不随仓库提交）；如需回退可用该备份或回滚代码（新列默认值兼容旧代码）。

6. **git 状态**：本次仅本地 commit，未升版本号、未改 `CHANGELOG.md`、未打 tag、未推送远程（Pro 仓库无远程）。需要发版时请明确告知，我再按约定升版、更新 CHANGELOG 并打本地 tag。