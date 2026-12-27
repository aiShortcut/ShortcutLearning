"""幂等播种「博客」演示文章（写入 ShortcutLearning 本地 MySQL 的 blog_posts 表）。

只插入不存在的文章（按 slug 判重），不会覆盖后台已编辑过的记录。

用法：
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\seed_blog.py
"""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import select  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import BlogPost, ContentStatus  # noqa: E402
from app.security import utcnow  # noqa: E402

POSTS = [
    {
        "slug": "why-hotkeys-matter",
        "title": "为什么快捷键是最高性价比的效率投资",
        "summary": "学快捷键不是背键位，而是把重复动作变成肌肉记忆。这篇聊聊我们怎么挑选值得学的快捷键，以及怎样练才真的记住。",
        "emoji": "⌨️",
        "tags": "效率,快捷键,学习方法",
        "author": "ShortcutLearning",
        "featured": True,
        "content_md": """## 快捷键的真正价值：省下的不是 0.5 秒

很多人算过一笔账：按一次快捷键比点三次鼠标快 0.5 秒，一天用 50 次，一年也就省下 2 个多小时。这个算法低估了快捷键的价值。

快捷键省下的是**注意力切换**：手离开键盘去摸鼠标、眼睛在菜单里找那一项、光标再回到原来的位置——每一次切换都是一次微小的分心。把高频动作变成肌肉记忆之后，你的注意力可以一直留在「正在做的事」上。

## 哪些快捷键值得先学

判断标准只有三条：

1. **高频**：每天至少用 10 次（保存、切换标签页、复制/粘贴、搜索、撤销）。
2. **替代长路径**：原本需要 3 步以上的操作（重命名、跳转文件、格式化表格列）。
3. **有明确反馈**：按下去马上能看到结果，练习时容易形成正反馈。

符合这三条的先学，其余的先放一放。

## 怎么练才记得住

- **一次只学 2~3 个**：把它们写在便签上贴在屏幕边，连续用 3 天。
- **强制自己不用鼠标**：给自己设一个 15 分钟的「无鼠标时段」，只做日常任务。
- **用速查表兜底**：记不清就查，不要硬想——查三次自然就记住了。

## 一份可以照着练的清单

- **通用编辑**：保存、撤销 / 重做、行首 / 行尾、按词移动
- **浏览器**：新建 / 切换 / 关闭标签页、地址栏、刷新
- **终端**：历史命令搜索、清屏、光标移动、自动补全
- **表格**：选区扩展、快速填充、绝对引用

把这些练成习惯之后，再去看更细的 IDE、Excel、设计工具快捷键，会轻松很多。

> 我们把这些清单整理成了课程和速查表，可以到「课程」和「资源库」里按需取用。
""",
    },
    {
        "slug": "what-is-agent-skill",
        "title": "Agent 技能包（Skill）到底是什么？一文讲清结构、用法和挑选方法",
        "summary": "Skill 是给 Agent 用的技能包：一份说明 + 若干脚本或模板，让 Agent 在特定任务上做得更稳、更好。本文讲清楚它和提示词、插件的区别。",
        "emoji": "🔌",
        "tags": "Agent,技能包,AI",
        "author": "ShortcutLearning",
        "content_md": """## 一句话解释

**Agent 技能包（Skill）** 是一组打包好的「任务说明书 + 附件」：告诉 Agent 在这类任务上应该怎么拆解问题、按什么格式输出、可以参考哪些模板或脚本。需要时加载，不需要时不占上下文。

## 它和提示词、插件有什么不同

- **提示词**：一次对话里的一段话，用完就散，换个会话要重新写。
- **插件 / 工具**：给 Agent 增加「能做什么」的能力（调接口、读数据库）。
- **技能包**：给 Agent 增加「会怎么做」的经验，可以版本化、可以分享、可以反复复用。

## 一个技能包通常包含什么

```text
excel-hotkey-coach/
├── SKILL.md          # 核心说明：什么时候用、步骤、输出格式
├── templates/        # 输出模板
└── scripts/          # 可选：辅助脚本
```

`SKILL.md` 一般写四块内容：

1. **适用场景**：什么情况下应该加载这个技能包。
2. **操作步骤**：从输入到输出的固定流程。
3. **输出模板**：保证每次输出格式一致。
4. **注意事项**：常见坑和边界情况。

## 怎么挑选适合自己的技能包

- 先想清楚你每天反复让 Agent 做的 3 件事是什么。
- 看技能包的**适用场景**是否和你的任务对得上，而不是看名字多高级。
- 看有没有**可复用的模板 / 附件**：这是技能包比一段提示词更值钱的地方。

> ShortcutLearning 的「技能包」板块里，免费技能包登录即可查看完整介绍与安装方式；付费技能包用效率豆一次解锁，永久可看可下载。
""",
    },
    {
        "slug": "shortcutlearning-launch",
        "title": "ShortcutLearning 上线：一个「学快捷键 + 玩 Agent 技能包」的地方",
        "summary": "我们做了一个小站：视频 / 图文快捷键课程、效率豆签到、资源下载、Agent 技能包展示，账号直接复用 ShortcutSSO。这篇说说它有什么、为什么这样设计。",
        "emoji": "🚀",
        "tags": "产品,公告,ShortcutSSO",
        "author": "ShortcutLearning",
        "content_md": """## 我们为什么做这个站

学快捷键的内容到处都是，但大多散落在文章和视频里；Agent 技能包也越来越多，但缺少一个认真介绍「它是什么、怎么用」的地方。ShortcutLearning 想把这两件事放在同一个站里：

- **课程**：视频课和图文课，支持试看，购买后开始学习并自动记录进度。
- **资源库**：速查表、模板、工具包，用效率豆兑换下载。
- **技能包**：面向会员展示 Agent 技能包，免费的直接看，付费的用效率豆解锁。
- **效率豆**：注册赠送、每日签到再送，用来解锁站内的技能包和资源。

## 几个设计上的取舍

1. **账号交给 ShortcutSSO**：本站不保存密码，登录走标准 OIDC（Authorization Code + PKCE），一个 ShortcutSSO 账号通用生态里所有应用。
2. **效率豆不充值**：站内循环，只用于解锁内容，避免变成复杂的钱包与支付体系。
3. **先做好两条主线**：「课程 → 下单 → 支付 → 播放」和「技能包 → 解锁 → 下载」，会员卡、优惠券、分销这些先不做。
4. **支付以服务端回调为准**：不会用「前端跳回成功页」来判断订单是否已支付。

## 接下来会有什么

- 更多快捷键专题课程（浏览器、Excel、终端、常见设计工具）。
- 更多可以直接装进 Agent 的技能包与配套资源。
- 博客会持续更新效率方法与产品幕后记录。

欢迎从「课程」和「技能包」开始逛，也欢迎在读完博客后留言告诉我们你想学什么。
""",
    },
]


def main() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    now = utcnow()
    try:
        created, skipped = 0, 0
        for i, item in enumerate(POSTS):
            exists = db.scalar(select(BlogPost).where(BlogPost.slug == item["slug"]))
            if exists is not None:
                skipped += 1
                print(f"SKIP  {item['slug']}（已存在 id={exists.id}）")
                continue
            p = BlogPost(
                status=ContentStatus.PUBLISHED,
                published_at=now - timedelta(days=len(POSTS) - i),
                content_md=item["content_md"].strip() + "\n",
                **{k: v for k, v in item.items() if k != "content_md"},
            )
            db.add(p)
            db.commit()
            db.refresh(p)
            created += 1
            print(f"NEW   {p.title} id={p.id} slug={p.slug}")
        print(f"done: created={created} skipped={skipped}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())