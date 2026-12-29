"""课程 / 章节 / 试看（视频按秒、图文按章）/ 取流字节上限 / 进度。"""
from __future__ import annotations

from helpers import buy_course, create_article_course, create_video_course, make_mp4, sso_login


def test_video_course_trial_and_range_cap(client, monkeypatch):
    sso_login(client, monkeypatch)
    course = create_video_course(client, trial_seconds=30, duration_sec=100, chapter_count=2)
    cid = course["id"]

    # 未购：目录模式 = 第 1 章试看 30s，第 2 章锁定
    learn = client.get(f"/api/learn/courses/{cid}").json()
    modes = [(c["mode"], c["trial_end"]) for c in learn["chapters"]]
    assert modes == [("trial", 30), ("locked", None)], modes
    ch1, ch2 = learn["chapters"][0]["id"], learn["chapters"][1]["id"]

    r = client.get(f"/api/learn/chapters/{ch1}/play")
    assert r.status_code == 200
    play = r.json()
    assert play["mode"] == "trial" and play["trial_end"] == 30 and play["duration_sec"] == 100
    url = play["url"]

    # 试看：从头读 → 206
    r = client.get(url, headers={"Range": "bytes=0-999"})
    assert r.status_code == 206 and len(r.content) == 1000
    cr = r.headers["content-range"]
    total = int(cr.split("/")[1])
    assert total > 50000

    # 读 moov（在文件头）→ 放行
    r = client.get(url, headers={"Range": "bytes=0-99"})
    assert r.status_code == 206

    # 试看：跳到 mdat 中段（30% 以后）→ 416
    # ftyp(20) + mvhd box(120?) 不固定，直接试多个大偏移：mdat 起点约 ~200
    r = client.get(url, headers={"Range": "bytes=30000-30999"})
    assert r.status_code == 416, (r.status_code, r.headers)

    # 第 2 章锁定 → 403 locked
    r = client.get(f"/api/learn/chapters/{ch2}/play")
    assert r.status_code == 403 and r.json()["code"] == "locked"

    # 购买后：全部 full，完整文件 200
    buy_course(client, cid)
    learn = client.get(f"/api/learn/courses/{cid}").json()
    assert [(c["mode"], c["trial_end"]) for c in learn["chapters"]] == [("full", None), ("full", None)]
    play2 = client.get(f"/api/learn/chapters/{ch2}/play").json()
    assert play2["mode"] == "full"
    full = client.get(play2["url"])
    assert full.status_code == 200 and len(full.content) == total


def test_trial_token_rejects_tamper_and_expiry(client, monkeypatch, db):
    sso_login(client, monkeypatch)
    course = create_video_course(client, trial_seconds=30)
    learn = client.get(f"/api/learn/courses/{course['id']}").json()
    ch1 = learn["chapters"][0]["id"]
    url = client.get(f"/api/learn/chapters/{ch1}/play").json()["url"]
    tampered = url[:-3] + ("aaa" if not url.endswith("aaa") else "bbb")
    assert client.get(tampered).status_code == 403
    assert client.get(f"/api/media/video/{ch1}").status_code == 403
    # 过期 token
    from app.security import make_media_token
    old = make_media_token("video", str(ch1), "full:0:1", ttl=-10)
    assert client.get(f"/api/media/video/{ch1}?t={old}").status_code == 403


def test_moov_at_end_still_allowed_in_trial(client, monkeypatch):
    """非 faststart（moov 在文件尾）的 MP4：试看也能读到 moov，但读不到后面的 mdat 正文。"""
    sso_login(client, monkeypatch)
    course = client.post("/api/admin/courses", json={
        "title": "moov 尾部课", "type": "video", "price_cents": 0, "trial_seconds": 30,
        "trial_chapters": 0, "status": "on",
    }).json()
    # 手工上传一个 moov 在尾部的 mp4
    data = make_mp4(duration_sec=100, faststart=False)
    up = client.post("/api/admin/uploads?kind=video", files={"file": ("late.mp4", data, "video/mp4")}).json()
    ch = client.post(f"/api/admin/courses/{course['id']}/chapters", json={"title": "moov 尾部", "video_key": up["video_key"], "sort": 0}).json()
    play = client.get(f"/api/learn/chapters/{ch['id']}/play").json()
    url = play["url"]
    total = len(data)
    from app import media as md
    meta = md.parse_mp4(md.resolve_path(up["video_key"]))
    assert meta["moov_start"] > meta["mdat_start"]  # moov 在 mdat 之后
    # 尾部的 moov 可读
    r = client.get(url, headers={"Range": f"bytes={meta['moov_start']}-{meta['moov_end'] - 1}"})
    assert r.status_code == 206 and r.content[:4] == (meta["moov_end"] - meta["moov_start"]).to_bytes(4, "big")
    # mdat 中段不可读（超过 30% 试看字节上限）
    r = client.get(url, headers={"Range": "bytes=30000-30999"})
    assert r.status_code == 416


def test_article_course_trial_chapters(client, monkeypatch):
    sso_login(client, monkeypatch)
    course = create_article_course(client, trial_chapters=1, chapter_count=3)
    cid = course["id"]
    learn = client.get(f"/api/learn/courses/{cid}").json()
    assert [c["mode"] for c in learn["chapters"]] == ["full", "locked", "locked"]
    ids = [c["id"] for c in learn["chapters"]]
    ok = client.get(f"/api/learn/chapters/{ids[0]}/content")
    assert ok.status_code == 200 and "第 1 节正文" in ok.json()["content_md"]
    locked = client.get(f"/api/learn/chapters/{ids[1]}/content")
    assert locked.status_code == 403 and locked.json()["code"] == "locked"
    # 公开详情不泄漏正文，但需按当前用户下发每章访问模式（详情页据此展示试读标识并允许点击进入试读章节）
    detail = client.get(f"/api/courses/{cid}").json()
    assert "content_md" not in str(detail)
    assert [c["mode"] for c in detail["chapters"]] == ["full", "locked", "locked"]
    assert [c["preview"] for c in detail["chapters"]] == [True, False, False]
    buy_course(client, cid)
    assert client.get(f"/api/learn/chapters/{ids[2]}/content").status_code == 200
    # 进度：完成标记
    r = client.post("/api/learn/progress", json={"chapter_id": ids[0], "completed": True})
    assert r.status_code == 200 and r.json()["completed"] is True
    mc = client.get("/api/me/courses").json()["items"]
    assert mc[0]["id"] == cid and mc[0]["completed_chapters"] == 1 and mc[0]["percent"] == 33


def test_trial_chapter_flag_and_progress_cap(client, monkeypatch):
    sso_login(client, monkeypatch)
    course = create_video_course(client, trial_seconds=0, duration_sec=100, chapter_count=2)
    cid = course["id"]
    learn = client.get(f"/api/learn/courses/{cid}").json()
    assert [c["mode"] for c in learn["chapters"]] == ["locked", "locked"]
    ch2 = learn["chapters"][1]["id"]
    # 把第 2 章设为整章试看
    r = client.patch(f"/api/admin/chapters/{ch2}", json={"is_trial": True})
    assert r.status_code == 200 and r.json()["is_trial"] is True
    learn = client.get(f"/api/learn/courses/{cid}").json()
    assert [c["mode"] for c in learn["chapters"]] == ["locked", "full"]
    # 试看进度被截断到 trial_end（另一门 30s 课程）
    course2 = create_video_course(client, title="试看课", trial_seconds=30, duration_sec=100, chapter_count=1)
    ch = client.get(f"/api/learn/courses/{course2['id']}").json()["chapters"][0]["id"]
    d2 = client.get(f"/api/courses/{course2['id']}").json()
    assert d2["chapters"][0]["mode"] == "trial" and d2["chapters"][0]["preview"] is True and d2["chapters"][0]["trial_end"] == 30
    r = client.post("/api/learn/progress", json={"chapter_id": ch, "max_second": 95})
    assert r.json()["max_second"] == 30


def test_learn_requires_login(client):
    r = client.get("/api/learn/courses/1")
    assert r.status_code == 401 and r.json()["code"] == "not_authenticated"
    r = client.get("/api/learn/chapters/1/play")
    assert r.status_code == 401