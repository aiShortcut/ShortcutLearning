"""ShortcutLearning 端到端冒烟自检（打真实服务：ShortcutSSO 8100 + ShortcutLearning 8200 + MySQL 3308 + Redis 6381）。

做的事：
  1) 用 ShortcutSSO 管理员账号走真实 OIDC（Authorization Code + PKCE）登录 ShortcutLearning，校验首个用户自动成为管理员；
  2) 通过管理端 API 幂等播种演示内容（2 个 Agent 技能包：1 免费 1 付费；1 门视频课；1 门图文课；1 份效率豆资源）；
  3) 以学员身份（同一账号）走「试看 → 下单 → 模拟支付 → 解锁学习」「签到领豆 → 解锁付费技能包 → 下载附件」「解锁资源 → 下载」全链路；
  4) 未登录访问鉴权接口 / 拿不到视频地址 / 拿不到付费技能包正文等安全边界检查。

用法（先确保 8200 服务已启动）：
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\e2e_smoke.py
可重复运行：演示内容按 slug / 标题幂等复用；已解锁的技能包 / 资源不会重复扣豆。
"""
from __future__ import annotations

import io
import re
import struct
import sys
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
CRED_PATH = ROOT / "docs" / ".sso_bootstrap_admin.txt"
SL = "http://127.0.0.1:8200"
SSO = "http://127.0.0.1:8100"

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82"
)

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, extra: str = "") -> bool:
    RESULTS.append((name, bool(cond), extra))
    print(("PASS  " if cond else "FAIL  ") + name + (f"   -> {extra}" if (extra and not cond) else ""))
    return bool(cond)


# --------------------------------------------------------------------------- 工具

def _box(btype: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", 8 + len(payload)) + btype + payload


def make_mp4(duration_sec: int = 600, timescale: int = 1000, mdat_size: int = 60000) -> bytes:
    """最小可解析 MP4（ftyp + moov(mvhd) + mdat）：服务端可解析时长并做试看字节截断；非真实可解码视频流。"""
    ftyp = _box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41")
    mvhd = (
        struct.pack(">I", 0) + struct.pack(">I", 0) + struct.pack(">I", 0)
        + struct.pack(">I", timescale) + struct.pack(">I", duration_sec * timescale)
        + struct.pack(">I", 0x00010000) + struct.pack(">H", 0x0100) + b"\x00" * 10 + b"\x00" * 36 + b"\x00" * 24
        + struct.pack(">I", 2)
    )
    return ftyp + _box(b"moov", _box(b"mvhd", mvhd)) + _box(b"mdat", b"\x11" * mdat_size)


def make_zip(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in entries.items():
            zf.writestr(name, text)
    return buf.getvalue()


def read_creds() -> tuple[str, str]:
    text = CRED_PATH.read_text(encoding="utf-8-sig")
    return re.search(r"username:\s*(\S+)", text).group(1), re.search(r"password:\s*(\S+)", text).group(1)


def sso_login(client: httpx.Client) -> None:
    """真实 OIDC 授权码 + PKCE：SSO 登录取会话 → 8200 /api/auth/login → authorize → callback → 拿 sl_session。"""
    acc, pw = read_creds()
    r = client.post(f"{SSO}/api/auth/signin", json={"account": acc, "password": pw})
    assert r.status_code == 200, f"SSO signin failed: {r.status_code} {r.text[:200]}"
    r = client.get(f"{SL}/api/auth/login?next=/admin")
    assert r.status_code == 302, r.text
    loc = r.headers["location"]
    for _ in range(8):
        r = client.get(loc)
        if r.status_code in (301, 302, 303, 307, 308):
            loc = r.headers["location"]
            if loc.startswith("/"):
                loc = SL + loc
            continue
        break
    assert "sl_session" in [c.name for c in client.cookies.jar], "OIDC 回调后没有拿到 sl_session"


def upload(client: httpx.Client, kind: str, name: str, data: bytes, mime: str = "application/octet-stream") -> dict:
    r = client.post(f"{SL}/api/admin/uploads?kind={kind}", files={"file": (name, data, mime)})
    assert r.status_code == 200, f"upload {kind} failed: {r.text[:300]}"
    return r.json()


# --------------------------------------------------------------------------- 演示内容

SKILL_FREE_SLUG = "hotkey-flashcards"
SKILL_PAID_SLUG = "excel-hotkey-coach"
VIDEO_COURSE_TITLE = "VS Code 快捷键速成班"
ARTICLE_COURSE_TITLE = "终端命令行快捷键 10 讲"
RESOURCE_TITLE = "VS Code 快捷键速查表（Markdown 版）"
RESOURCE_PRICE_BEANS = 10
SKILL_PAID_PRICE_BEANS = 20
VIDEO_COURSE_PRICE_CENTS = 990
VIDEO_TRIAL_SECONDS = 180
VIDEO_DURATION_SEC = 600


def seed(client: httpx.Client) -> dict:
    """幂等创建演示数据，返回各对象 id / 明细。"""
    out: dict = {}
    skills = {s["slug"]: s for s in client.get(f"{SL}/api/admin/skills").json()["items"]}
    courses = {c["title"]: c for c in client.get(f"{SL}/api/admin/courses").json()["items"]}

    # ---- 技能包 1：免费
    s = skills.get(SKILL_FREE_SLUG)
    if s is None:
        zip_bytes = make_zip({"hotkey-flashcards/SKILL.md": (
            "---\nname: hotkey-flashcards\ndescription: 把快捷键清单变成问答记忆卡片与 7 天复习计划\n---\n\n"
            "# 快捷键记忆卡片生成器\n\n用户提供软件名或快捷键清单时，输出：\n1. 按高频 / 进阶 / 冷门分三档；\n2. 20 张问答式卡片；\n3. 7 天复习计划。\n"
        )})
        f = upload(client, "skill", "hotkey-flashcards.zip", zip_bytes, "application/zip")
        r = client.post(f"{SL}/api/admin/skills", json={
            "name": "快捷键记忆卡片生成器", "slug": SKILL_FREE_SLUG, "color": "#FFF6C9", "version": "1.0.0",
            "summary": "把任意软件的快捷键清单交给 Agent，自动生成问答式记忆卡片和 7 天复习计划。",
            "tags": ["快捷键", "记忆", "Agent"], "price_beans": 0, "featured": True, "sort": 1, "status": "published",
            "description_md": (
                "## 这个技能包能做什么\n\n把一份软件快捷键清单交给 Agent，它会：\n\n"
                "- 按「高频 / 进阶 / 冷门」三档整理快捷键\n- 生成问答式记忆卡片（正面：使用场景，背面：快捷键）\n- 按遗忘曲线排出 7 天复习计划\n\n"
                "## 输出示例\n\n- 场景：在当前文件里快速搜索符号 → 快捷键：`Ctrl + Shift + O`\n- 场景：把整个编辑器切到 Zen 模式 → 快捷键：`Ctrl + K Z`\n\n"
                "> 配合「VS Code 快捷键速成班」视频课一起用效果更好。"
            ),
            "use_cases": "学完视频课后做自测\n给团队新人做快捷键培训\n考前突击复习",
            "install_guide": (
                "## 获取方式\n\n1. 点击本页「下载附件」拿到 `hotkey-flashcards.zip` 并解压\n"
                "2. 把 `hotkey-flashcards/` 目录放进你的 Agent 技能包目录（例如 `.agent/skills/`）\n"
                "3. 对 Agent 说：**用快捷键记忆卡片生成器帮我出 20 张 VS Code 卡片**\n"
            ),
            **f,
        })
        assert r.status_code == 200, f"create free skill failed: {r.text[:300]}"
        s = r.json()
    out["skill_free"] = s

    # ---- 技能包 2：付费（效率豆）
    s = skills.get(SKILL_PAID_SLUG)
    if s is None:
        zip_bytes = make_zip({"excel-hotkey-coach/SKILL.md": (
            "---\nname: excel-hotkey-coach\ndescription: 把 Excel 场景映射到最短快捷键路径\n---\n\n"
            "# Excel 快捷键教练\n\n给定一个表格任务，给出最短快捷键路径，并指出常见低效操作。\n"
        )})
        f = upload(client, "skill", "excel-hotkey-coach.zip", zip_bytes, "application/zip")
        r = client.post(f"{SL}/api/admin/skills", json={
            "name": "Excel 快捷键教练", "slug": SKILL_PAID_SLUG, "color": "#DCEBFF", "version": "1.2.0",
            "summary": "定位表格任务场景，给出最顺手的 Excel 快捷键组合，并纠正低效的鼠标操作习惯。",
            "tags": ["Excel", "快捷键", "办公效率"], "price_beans": SKILL_PAID_PRICE_BEANS, "featured": True, "sort": 2,
            "status": "published",
            "description_md": (
                "## 为什么需要它\n\nExcel 里大量时间浪费在鼠标来回切换。这个技能包把常见任务映射到最短快捷键路径：\n\n"
                "- **数据整理**：筛选、去重、分列、快速填充\n- **公式与引用**：绝对引用切换、批量填充公式、追踪引用单元格\n- **格式与排版**：一键美化、条件格式、冻结窗格\n\n"
                "> 适合每天和表格打交道的运营、财务、行政同学。"
            ),
            "use_cases": "把一段重复的表格操作拆成快捷键步骤\n排查自己惯用的低效操作并给出替代键位\n新人 Excel 上岗培训出题",
            "install_guide": (
                "## 安装步骤\n\n1. 下载并解压附件 `excel-hotkey-coach.zip`\n2. 把整个 `excel-hotkey-coach/` 目录放进 Agent 的 skills 目录\n"
                "3. 在对话里说：**Excel 快捷键教练，把「筛选后复制可见单元格」拆成快捷键步骤**\n\n"
                "## 示例对话\n\n```\n用户：筛选出华东区后，只想复制可见单元格，怎么最快？\nAgent：Alt+; 选中可见单元格 → Ctrl+C ...\n```\n"
            ),
            **f,
        })
        assert r.status_code == 200, f"create paid skill failed: {r.text[:300]}"
        s = r.json()
    out["skill_paid"] = s

    # ---- 视频课程（关联免费技能包）
    c = courses.get(VIDEO_COURSE_TITLE)
    if c is None:
        r = client.post(f"{SL}/api/admin/courses", json={
            "title": VIDEO_COURSE_TITLE, "type": "video", "price_cents": VIDEO_COURSE_PRICE_CENTS, "valid_days": 0,
            "trial_seconds": VIDEO_TRIAL_SECONDS, "trial_chapters": 0, "skill_id": out["skill_free"]["id"], "sort": 1,
            "status": "on",
            "intro": (
                "把编辑器里最高频的快捷键练成肌肉记忆：\n\n- 文件 / 符号 / 行号三级跳转\n- 多光标批量编辑与行操作\n- 重构、折叠与分屏\n\n"
                "前 3 分钟可免费试看，购买后永久有效。"
            ),
        })
        assert r.status_code == 200, f"create video course failed: {r.text[:300]}"
        c = r.json()
        for i, (title, dur) in enumerate([("01 编辑器导航：文件与符号跳转", VIDEO_DURATION_SEC), ("02 多光标与代码重构", VIDEO_DURATION_SEC)]):
            v = upload(client, "video", f"demo-ch{i + 1}.mp4", make_mp4(duration_sec=dur), "video/mp4")
            rr = client.post(f"{SL}/api/admin/courses/{c['id']}/chapters", json={
                "title": title, "video_key": v["video_key"], "is_trial": False, "sort": i,
            })
            assert rr.status_code == 200, f"create chapter failed: {rr.text[:300]}"
    out["course_video"] = c

    # ---- 图文课程
    c = courses.get(ARTICLE_COURSE_TITLE)
    if c is None:
        r = client.post(f"{SL}/api/admin/courses", json={
            "title": ARTICLE_COURSE_TITLE, "type": "article", "price_cents": 500, "valid_days": 365,
            "trial_seconds": 0, "trial_chapters": 1, "sort": 2, "status": "on",
            "intro": "10 个最值钱的终端快捷键：\n\n- 行内移动与删除：`Ctrl + A / E / U / K / W`\n- 历史命令搜索：`Ctrl + R`\n- 参数复用：`Alt + .`\n\n第 1 节免费试读。",
        })
        assert r.status_code == 200, f"create article course failed: {r.text[:300]}"
        c = r.json()
        chapters = [
            ("第 1 节 行内移动与删除（试读）", "## 光标移动\n\n- `Ctrl + A` 跳到行首\n- `Ctrl + E` 跳到行尾\n- `Ctrl + U` 删除到行首\n- `Ctrl + K` 删除到行尾\n- `Ctrl + W` 删除前一个单词\n\n> 这一节免费试读。"),
            ("第 2 节 历史命令搜索", "## 反向搜索\n\n按 `Ctrl + R` 进入反向搜索，连续按可切换更早的匹配项，按 `Ctrl + G` 退出。"),
            ("第 3 节 参数复用与目录跳转", "## 复用上一条命令的参数\n\n- `Alt + .` 逐个取出上一条命令的最后一个参数\n- `cd -` 回到上一个目录\n- `Ctrl + L` 清屏"),
        ]
        for i, (title, md) in enumerate(chapters):
            rr = client.post(f"{SL}/api/admin/courses/{c['id']}/chapters", json={"title": title, "content_md": md, "is_trial": False, "sort": i})
            assert rr.status_code == 200, f"create article chapter failed: {rr.text[:300]}"
    out["course_article"] = c

    # ---- 资源（效率豆解锁，关联免费技能包，不挂课程 → 走效率豆扣减）
    resources = {x["title"]: x for x in client.get(f"{SL}/api/admin/resources").json()["items"]}
    r_obj = resources.get(RESOURCE_TITLE)
    if r_obj is None:
        content = (
            "# VS Code 快捷键速查表\n\n## 导航\n\n- `Ctrl + P` 快速打开文件\n- `Ctrl + Shift + P` 命令面板\n- `Ctrl + Shift + O` 跳转到符号\n"
            "- `Ctrl + G` 跳转到行\n- `Alt + ← / →` 前进后退\n\n## 编辑\n\n- `Alt + ↑ / ↓` 上下移动行\n- `Shift + Alt + ↓` 向下复制行\n- `Ctrl + /` 切换行注释\n"
            "- `Ctrl + D` 选中下一个相同词\n- `Ctrl + Shift + L` 为所有匹配添加光标\n- `F2` 重命名符号\n"
        ).encode("utf-8")
        f = upload(client, "resource", "vscode-shortcuts-cheatsheet.md", content, "text/markdown")
        r = client.post(f"{SL}/api/admin/resources", json={
            "title": RESOURCE_TITLE, "description": "把速查表打印出来贴在显示器旁边，配合视频课练习效果最好。\n\n包含导航 / 编辑 / 多光标 / 重构四类高频快捷键。",
            "price_beans": RESOURCE_PRICE_BEANS, "skill_id": out["skill_free"]["id"], "status": "on", "sort": 1, **f,
        })
        assert r.status_code == 200, f"create resource failed: {r.text[:300]}"
        r_obj = r.json()
    out["resource"] = r_obj
    return out


# --------------------------------------------------------------------------- 主流程

def main() -> int:
    anon = httpx.Client(timeout=20.0, follow_redirects=False)
    client = httpx.Client(timeout=30.0, follow_redirects=False)

    # ---------- 0. 基础可达性
    r = anon.get(f"{SL}/healthz")
    check("服务存活 /healthz", r.status_code == 200 and r.json().get("ok") is True, r.text[:120])
    r = anon.get(f"{SSO}/healthz")
    check("ShortcutSSO 存活 /healthz", r.status_code == 200, r.text[:120])

    # ---------- 1. 未登录边界
    r = anon.get(f"{SL}/api/learn/courses/1")
    check("未登录访问学习接口返回 401", r.status_code == 401, f"{r.status_code} {r.text[:120]}")
    r = anon.get(f"{SL}/api/admin/overview")
    check("未登录访问管理接口返回 401", r.status_code == 401, f"{r.status_code}")
    r = anon.get(f"{SL}/api/media/video/1")
    check("无签名 token 取视频被拒（403）", r.status_code == 403, f"{r.status_code}")
    r = anon.get(f"{SL}/api/media/file/resource/1?t=bad")
    check("伪造 token 下载文件被拒（403）", r.status_code == 403, f"{r.status_code}")

    # ---------- 2. 真实 SSO 登录
    sso_login(client)
    me = client.get(f"{SL}/api/auth/me").json()
    check("OIDC 登录成功并建立本地会话", bool(me.get("user")), str(me)[:160])
    check("首个登录账号自动成为管理员", me["user"]["role"] == "admin", str(me["user"]))
    check("注册赠送效率豆已到账（≥50）", me["user"]["beans"] >= 50, f"beans={me['user']['beans']}")
    admin_id = me["user"]["id"]

    r = client.get(f"{SL}/api/admin/overview")
    ov = r.json() if r.status_code == 200 else {}
    check("管理员访问概览 /api/admin/overview", r.status_code == 200 and "revenue_7d" in ov, r.text[:160])

    st = client.get(f"{SL}/api/admin/settings").json()
    r = client.put(f"{SL}/api/admin/settings", json={
        "site_name": st["site_name"], "site_tagline": st["site_tagline"],
        "trial_seconds_default": st["trial_seconds_default"], "order_expire_hours": st["order_expire_hours"],
    })
    check("管理员保存站点设置（幂等回写）", r.status_code == 200 and r.json()["trial_seconds_default"] == st["trial_seconds_default"], r.text[:160])

    # ---------- 3. 播种演示内容（走管理端真实接口：上传 + 建课 + 建章 + 建技能包 + 建资源）
    d = seed(client)
    vid, art, res_id = d["course_video"]["id"], d["course_article"]["id"], d["resource"]["id"]
    skill_free_id, skill_paid_id = d["skill_free"]["id"], d["skill_paid"]["id"]
    check("演示内容就绪：2 技能包 / 2 课程 / 1 资源", all([skill_free_id, skill_paid_id, vid, art, res_id]), str({k: v.get("id") for k, v in d.items()}))
    chapters = client.get(f"{SL}/api/admin/courses/{vid}/chapters").json()["items"]
    check("视频课程章节已创建（2 节，含时长）", len(chapters) == 2 and all(c["duration_sec"] == VIDEO_DURATION_SEC for c in chapters), str([(c["title"], c["duration_sec"]) for c in chapters]))
    art_chapters = client.get(f"{SL}/api/admin/courses/{art}/chapters").json()["items"]
    check("图文课程章节已创建（3 节）", len(art_chapters) == 3, str(len(art_chapters)))
    # 章节排序接口幂等自检（保持原顺序）
    r = client.post(f"{SL}/api/admin/courses/{vid}/chapters/reorder", json={"ids": [c["id"] for c in chapters]})
    check("章节排序接口可用", r.status_code == 200, r.text[:120])

    # ---------- 4. 未登录看技能包 / 页面路由
    r = anon.get(f"{SL}/api/skills/{SKILL_PAID_SLUG}")
    sd = r.json() if r.status_code == 200 else {}
    check("未登录可看付费技能包简介，但拿不到正文与安装指南", r.status_code == 200 and sd.get("description_md") is None and sd.get("install_guide") is None and sd.get("unlocked") is False, str(sd)[:200])
    for path in ["/", "/courses", f"/course/{vid}", f"/learn/{vid}", "/resources", f"/resource/{res_id}", "/skills", f"/skill/{SKILL_FREE_SLUG}", "/projects", "/blog", "/about", "/me", "/login", "/admin", "/pay/mock"]:
        rr = anon.get(f"{SL}{path}")
        if not check(f"前台页面 {path} 可访问", rr.status_code == 200 and "text/html" in rr.headers.get("content-type", ""), f"{rr.status_code}"):
            break
    # 项目生态：公开列表可访问，且至少播种 1 个项目；未登录不能写管理接口
    pj = anon.get(f"{SL}/api/projects")
    pjd = pj.json() if pj.status_code == 200 else {}
    check("项目生态公开列表可访问（含 ShortcutSSO 生态项目）", pj.status_code == 200 and pjd.get("total", 0) >= 1 and all(str(p.get("url", "")).startswith("http") for p in pjd.get("items", [])), str(pjd)[:160])
    check("未登录不能管理项目", anon.get(f"{SL}/api/admin/projects").status_code == 401 and anon.post(f"{SL}/api/admin/projects", json={"name": "x", "url": "https://x.example.com"}).status_code == 401)

    # ---------- 5. 签到
    before = client.get(f"{SL}/api/auth/me").json()["user"]["beans"]
    ck = client.post(f"{SL}/api/checkin").json()
    check("签到接口返回成功", ck.get("ok") is True, str(ck))
    ck2 = client.post(f"{SL}/api/checkin").json()
    check("重复签到幂等（already=true，不重复发豆）", ck2.get("already") is True and ck2.get("gained") == 0, str(ck2))
    after = client.get(f"{SL}/api/auth/me").json()["user"]["beans"]
    check("签到后余额与发放一致", after == before + ck.get("gained", 0), f"{before} + {ck.get('gained')} -> {after}")

    # ---------- 6. 视频课：试看 → 购买 → 解锁
    lc = client.get(f"{SL}/api/learn/courses/{vid}").json()
    check("未购买时学习目录：第 1 章试看 / 第 2 章锁定", lc["access"]["purchased"] is False and lc["chapters"][0]["mode"] == "trial" and lc["chapters"][0]["trial_end"] == VIDEO_TRIAL_SECONDS and lc["chapters"][1]["mode"] == "locked", str([(c["mode"], c["trial_end"]) for c in lc["chapters"]]))
    p1 = client.get(f"{SL}/api/learn/chapters/{lc['chapters'][0]['id']}/play")
    pj = p1.json() if p1.status_code == 200 else {}
    check("试看章节可拿到播放地址（mode=trial）", p1.status_code == 200 and pj.get("mode") == "trial" and pj.get("trial_end") == VIDEO_TRIAL_SECONDS and pj.get("url", "").startswith("/api/media/video/"), str(pj)[:200])
    if pj.get("url"):
        vr = client.get(f"{SL}{pj['url']}")
        check("试看视频只下发截断字节（206，小于完整文件）", vr.status_code == 206 and "Content-Range" in vr.headers, f"{vr.status_code} range={vr.headers.get('content-range')}")
    p2 = client.get(f"{SL}/api/learn/chapters/{lc['chapters'][1]['id']}/play")
    check("未购买时第 2 章取流被拒（403 locked）", p2.status_code == 403 and p2.json().get("code") == "locked", f"{p2.status_code} {p2.text[:120]}")
    pr = client.post(f"{SL}/api/learn/progress", json={"chapter_id": lc["chapters"][1]["id"], "max_second": 10})
    check("未购买时第 2 章上报进度被拒（403）", pr.status_code == 403, f"{pr.status_code}")
    pr = client.post(f"{SL}/api/learn/progress", json={"chapter_id": lc["chapters"][0]["id"], "max_second": 590})
    check("试看章节进度被限制在试看边界内", pr.status_code == 200 and pr.json()["max_second"] <= VIDEO_TRIAL_SECONDS, str(pr.json() if pr.status_code == 200 else pr.text[:120]))

    o = client.post(f"{SL}/api/orders", json={"course_id": vid})
    oj = o.json() if o.status_code == 200 else {}
    check("下单成功（待支付，金额=课程价）", o.status_code == 200 and oj.get("status") == 0 and oj.get("amount_cents") == VIDEO_COURSE_PRICE_CENTS, f"{o.status_code} {o.text[:200]}")
    if oj.get("order_no"):
        r1 = client.post(f"{SL}/api/pay/mock/{oj['order_no']}")
        check("模拟支付回调成功置已付", r1.status_code == 200 and r1.json().get("status") == 1 and r1.json().get("already") is False, r1.text[:160])
        r2 = client.post(f"{SL}/api/pay/mock/{oj['order_no']}")
        check("重复支付回调幂等（already=true）", r2.status_code == 200 and r2.json().get("already") is True, r2.text[:160])
        check("订单详情状态为已支付", client.get(f"{SL}/api/orders/{oj['order_no']}").json().get("status") == 1)
    check("已购后重复下单被拒（409 already_purchased）", client.post(f"{SL}/api/orders", json={"course_id": vid}).status_code == 409)

    lc2 = client.get(f"{SL}/api/learn/courses/{vid}").json()
    check("已购后学习目录：全部章节可看（mode=full）", lc2["access"]["purchased"] is True and all(c["mode"] == "full" for c in lc2["chapters"]), str([(c["mode"]) for c in lc2["chapters"]]))
    p3 = client.get(f"{SL}/api/learn/chapters/{lc2['chapters'][1]['id']}/play")
    pj3 = p3.json() if p3.status_code == 200 else {}
    check("已购后第 2 章可拿到完整播放地址（mode=full）", p3.status_code == 200 and pj3.get("mode") == "full", str(pj3)[:160])
    if pj3.get("url"):
        vr = client.get(f"{SL}{pj3['url']}", headers={"Range": "bytes=0-1023"})
        check("完整视频支持 Range（206，1024 字节）", vr.status_code == 206 and len(vr.content) == 1024, f"{vr.status_code} len={len(vr.content)}")
    pr2 = client.post(f"{SL}/api/learn/progress", json={"chapter_id": lc2["chapters"][1]["id"], "max_second": 300})
    check("已购后第 2 章可保存进度", pr2.status_code == 200 and pr2.json().get("max_second") == 300, pr2.text[:160] if pr2.status_code == 200 else pr2.text[:160])
    mine = client.get(f"{SL}/api/me/courses").json()["items"]
    check("我的课程包含已购课程（按课程去重）", sum(1 for x in mine if x["id"] == vid) == 1, str([x["id"] for x in mine]))
    orders = client.get(f"{SL}/api/me/orders").json()["items"]
    check("我的订单包含该已支付订单", any(x["course_id"] == vid and x["status"] == 1 for x in orders), str(len(orders)))

    # ---------- 7. 图文课：试读第 1 章，第 2 章锁定
    la = client.get(f"{SL}/api/learn/courses/{art}").json()
    check("未购图文课：前 1 章可读 / 第 2 章锁定", la["chapters"][0]["mode"] != "locked" and la["chapters"][1]["mode"] == "locked", str([c["mode"] for c in la["chapters"]]))
    ct = client.get(f"{SL}/api/learn/chapters/{la['chapters'][0]['id']}/content")
    check("图文试读章节返回正文", ct.status_code == 200 and "Ctrl + A" in ct.json().get("content_md", ""), f"{ct.status_code} {ct.text[:120]}")
    ct2 = client.get(f"{SL}/api/learn/chapters/{la['chapters'][1]['id']}/content")
    check("未购图文第 2 章正文被拒（403 locked）", ct2.status_code == 403, f"{ct2.status_code}")

    # ---------- 8. 技能包：免费直接可用；付费用效率豆解锁
    f_detail = client.get(f"{SL}/api/skills/{SKILL_FREE_SLUG}").json()
    check("免费技能包：登录即可看全部（简介 / 安装指南 / 附件）", f_detail["unlocked"] is True and bool(f_detail["install_guide"]) and f_detail["file"] is not None and bool(f_detail["description_md"]), str({k: f_detail.get(k) for k in ("unlocked", "has_guide", "file")})[:160])
    dl = client.post(f"{SL}/api/skills/{skill_free_id}/download-url")
    check("免费技能包可下载附件（zip）", dl.status_code == 200 and "url" in dl.json(), dl.text[:160])
    if dl.status_code == 200:
        fr = client.get(f"{SL}{dl.json()['url']}")
        check("技能包附件下载内容为有效 zip", fr.status_code == 200 and fr.content[:2] == b"PK", f"{fr.status_code} len={len(fr.content)}")

    paid_before = client.get(f"{SL}/api/skills/{SKILL_PAID_SLUG}").json()
    if paid_before["unlocked"]:
        print("NOTE  付费技能包此前已解锁，本轮跳过扣豆校验（幂等）")
    else:
        check("付费技能包未解锁：可见介绍，看不到安装指南与附件", paid_before["unlocked"] is False and paid_before["install_guide"] is None and paid_before["file"] is None and bool(paid_before["description_md"]), str({k: paid_before.get(k) for k in ("unlocked", "price_beans")}))
        dl0 = client.post(f"{SL}/api/skills/{skill_paid_id}/download-url")
        check("未解锁时下载付费技能包附件被拒（403）", dl0.status_code == 403, f"{dl0.status_code}")
        bal0 = client.get(f"{SL}/api/auth/me").json()["user"]["beans"]
        un = client.post(f"{SL}/api/skills/{skill_paid_id}/unlock")
        uj = un.json() if un.status_code == 200 else {}
        check("用效率豆解锁付费技能包成功并扣豆", un.status_code == 200 and uj.get("newly") is True and uj.get("cost") == SKILL_PAID_PRICE_BEANS and uj.get("beans") == bal0 - SKILL_PAID_PRICE_BEANS, f"{un.status_code} {un.text[:200]}")
        un2 = client.post(f"{SL}/api/skills/{skill_paid_id}/unlock")
        check("重复解锁幂等（不重复扣豆）", un2.status_code == 200 and un2.json().get("newly") is False and un2.json().get("cost") == 0, un2.text[:160])
    paid_after = client.get(f"{SL}/api/skills/{SKILL_PAID_SLUG}").json()
    check("解锁后可看安装指南并拿到附件信息", paid_after["unlocked"] is True and bool(paid_after["install_guide"]) and paid_after["file"] is not None, str({k: paid_after.get(k) for k in ("unlocked", "has_guide")})[:200])
    dl1 = client.post(f"{SL}/api/skills/{skill_paid_id}/download-url")
    if check("已解锁技能包可获取下载地址", dl1.status_code == 200 and "url" in dl1.json(), dl1.text[:160]):
        fr = client.get(f"{SL}{dl1.json()['url']}")
        check("付费技能包附件下载成功", fr.status_code == 200 and fr.content[:2] == b"PK", f"{fr.status_code} len={len(fr.content)}")
    ms = client.get(f"{SL}/api/me/overview").json()
    check("我的概览包含已解锁技能包", any(x["id"] == skill_paid_id for x in ms["skills"]), str([x["id"] for x in ms["skills"]]))

    # ---------- 9. 资源：效率豆解锁 + 下载
    rd = client.get(f"{SL}/api/resources/{res_id}").json()
    if rd["unlocked"]:
        print("NOTE  资源此前已解锁，本轮跳过扣豆校验（幂等）")
    else:
        bal1 = client.get(f"{SL}/api/auth/me").json()["user"]["beans"]
        ru = client.post(f"{SL}/api/resources/{res_id}/unlock")
        ruj = ru.json() if ru.status_code == 200 else {}
        check("用效率豆解锁资源成功并扣豆", ru.status_code == 200 and ruj.get("newly") is True and ruj.get("cost") == RESOURCE_PRICE_BEANS and ruj.get("beans") == bal1 - RESOURCE_PRICE_BEANS, f"{ru.status_code} {ru.text[:200]}")
        ru2 = client.post(f"{SL}/api/resources/{res_id}/unlock")
        check("资源重复解锁幂等（不重复扣豆）", ru2.status_code == 200 and ru2.json().get("newly") is False, ru2.text[:160])
    rd2 = client.get(f"{SL}/api/resources/{res_id}").json()
    check("资源详情显示已解锁", rd2["unlocked"] is True, str(rd2.get("unlocked")))
    rdl = client.post(f"{SL}/api/resources/{res_id}/download-url")
    if check("已解锁资源可获取下载地址", rdl.status_code == 200 and "url" in rdl.json(), rdl.text[:160]):
        fr = client.get(f"{SL}{rdl.json()['url']}")
        check("资源文件下载成功（Markdown 速查表）", fr.status_code == 200 and "快捷键速查表" in fr.content.decode("utf-8", "ignore"), f"{fr.status_code} len={len(fr.content)}")
    mr = client.get(f"{SL}/api/me/resources").json()["items"]
    check("我的资源包含已解锁资源", any(x["id"] == res_id for x in mr), str([x["id"] for x in mr]))

    # ---------- 10. 效率豆账本与对账
    led = client.get(f"{SL}/api/me/beans").json()
    types = {x["biz_type"] for x in led["items"]}
    check("效率豆流水记录了注册 / 签到 / 解锁", {"register", "checkin", "skill_unlock", "resource_unlock"} <= types, str(types))
    rec = client.get(f"{SL}/api/admin/beans/reconcile").json()
    check("全站效率豆对账一致", rec.get("ok") is True, str(rec)[:160])
    ov2 = client.get(f"{SL}/api/admin/overview").json()
    check("概览统计已反映演示数据", ov2["skills_published"] >= 2 and ov2["courses_on"] >= 2 and ov2["paid_orders"] >= 1, str({k: ov2[k] for k in ("skills_published", "courses_on", "paid_orders", "today_revenue_cents")}))

    # ---------- 11. 图片上传 + 公开访问
    img = upload(client, "image", "cover.png", PNG_1X1, "image/png")
    ir = anon.get(f"{SL}{img['url']}")
    check("图片上传后可公开访问", ir.status_code == 200 and ir.headers.get("content-type", "").startswith("image/png"), f"{ir.status_code}")

    # ---------- 汇总
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = [r for r in RESULTS if not r[1]]
    print("\n" + "=" * 60)
    print(f"E2E 结果：{passed}/{len(RESULTS)} 通过" + ("" if not failed else f"，{len(failed)} 条失败："))
    for name, _, extra in failed:
        print(f"  - {name} {extra}")
    print("演示数据：技能包 2（免费 hotkey-flashcards / 20 豆 excel-hotkey-coach）、视频课 1（¥9.9，试看 180s）、图文课 1（¥5，试读 1 章）、资源 1（10 豆）")
    print(f"当前管理员账号 id={admin_id}，效率豆余额={client.get(f'{SL}/api/auth/me').json()['user']['beans']}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())