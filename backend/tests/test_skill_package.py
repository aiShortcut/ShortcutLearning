import io
import zipfile

from helpers import sso_login


def _as_admin(client, monkeypatch):
    sso_login(client, monkeypatch, sub="admin-1", phone="13900000001", name="管理员")


def _zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_upload_skill_zip_auto_detects(client, monkeypatch):
    _as_admin(client, monkeypatch)
    skill_md = """---
name: self-improvement
description: "Captures learnings, errors, and corrections..."
metadata:
  slug: self-improving-agent
  version: 3.0.24
  displayName: self-improvement
---

# Self-Improvement Skill

Body content here.
"""
    data = _zip_bytes({
        "SKILL.md": skill_md,
        "_meta.json": '{"slug":"meta-slug","version":"9.9.9"}',
        "README.md": "# self-improvement\n\nCaptures learnings and errors for continuous improvement.\n",
        "assets/ERRORS.md": "# Errors",
    })
    r = client.post("/api/admin/uploads?kind=skill", files={"file": ("self-improving-agent-3.0.24.zip", data, "application/zip")})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["detect_error"] is None
    det = d["detected"]
    assert det["name"] == "self-improvement"
    assert det["slug"] == "meta-slug"
    assert det["version"] == "9.9.9"
    assert "Captures learnings" in det["summary"] and len(det["summary"]) <= 120
    assert det["content"].startswith("# Self-Improvement Skill")
    assert "---" not in det["content"]
    assert det["color"].startswith("#") and len(det["color"]) == 7


def test_upload_skill_zip_without_skill_md(client, monkeypatch):
    _as_admin(client, monkeypatch)
    data = _zip_bytes({"README.md": "hello"})
    r = client.post("/api/admin/uploads?kind=skill", files={"file": ("empty.zip", data, "application/zip")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["detected"] is None and "SKILL.md" in body["detect_error"]


def test_skill_zip_ignores_unsafe_paths(client, monkeypatch):
    _as_admin(client, monkeypatch)
    data = _zip_bytes({"../SKILL.md": "---\nname: evil\n---\nbody", "README.md": "x"})
    r = client.post("/api/admin/uploads?kind=skill", files={"file": ("evil.zip", data, "application/zip")})
    assert r.status_code == 200, r.text
    assert r.json()["detected"] is None


def test_skill_parser_falls_back_to_frontmatter_and_dir():
    from app.skill_package import parse_skill_package
    import tempfile, pathlib

    data = _zip_bytes({
        "my-skill/SKILL.md": '---\nname: 中文技能\nslug: my-skill\nversion: 1.2.3\nsummary: 一句话介绍\n---\n正文\n',
    })
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "x.zip"
        p.write_bytes(data)
        d = parse_skill_package(p, "x.zip")
    assert d["name"] == "中文技能"
    assert d["slug"] == "my-skill"
    assert d["version"] == "1.2.3"
    assert d["summary"] == "一句话介绍"
    assert d["content"] == "正文"