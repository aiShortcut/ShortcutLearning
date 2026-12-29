"""技能包自动识别：从 zip 中读取 SKILL.md / _meta.json / README.md，生成后台表单初始值。"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

import yaml

LIGHT_COLORS = ["#DCEBFF", "#FFF6C9", "#FFE4EA", "#DFF5E1", "#EDE4FF", "#FFE8D6"]
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")
MAX_TEXT_BYTES = 2 * 1024 * 1024
IGNORE_PARTS = {"__MACOSX", ".git", ".svn", "node_modules"}


class SkillPackageError(ValueError):
    """技能包无法识别（仍可作为普通附件上传）。"""


def _color_for(seed: str) -> str:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return LIGHT_COLORS[digest[0] % len(LIGHT_COLORS)]


def _slugify(raw: str) -> str:
    s = (raw or "").strip().lower()
    s = re.sub(r"[\s_]+", "-", s)
    s = re.sub(r"[^a-z0-9-]", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s[:61].rstrip("-") if SLUG_RE.match(s[:61].rstrip("-") or "") else ""


def _clean_text(raw) -> str:
    if raw is None:
        return ""
    text = str(raw).strip()
    text = re.sub(r"\s+", " ", text)
    return text


def _one_line_summary(text: str, limit: int = 120) -> str:
    s = _clean_text(text)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = s.replace("**", "").replace("`", "")
    if len(s) <= limit:
        return s
    cut = s[: limit - 1]
    # 优先在句号 / 分号 / 逗号处收尾
    for sep in ("。", ". ", "; ", "；", "，", ", "):
        idx = cut.rfind(sep)
        if idx >= limit * 0.55:
            return cut[: idx + len(sep)].strip()
    return cut.rstrip() + "…"


def _safe_name(name: str) -> bool:
    norm = name.replace("\\", "/")
    parts = norm.split("/")
    if norm.startswith("/") or any(p in ("..", "") for p in parts[:-1]):
        return False
    return not any(p in IGNORE_PARTS for p in parts)


def _read_text(zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> str:
    if info.file_size > MAX_TEXT_BYTES:
        raise SkillPackageError("SKILL.md 体积过大，无法自动识别")
    data = zf.read(info)
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _split_frontmatter(text: str) -> tuple[dict, str]:
    raw = text.lstrip("\ufeff")
    if not raw.startswith("---"):
        return {}, raw
    lines = raw.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, raw
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            end = i
            break
    if end is None:
        return {}, raw
    yaml_text = "".join(lines[1:end])
    body = "".join(lines[end + 1:]).lstrip("\n")
    try:
        parsed = yaml.safe_load(yaml_text) or {}
    except Exception:
        parsed = {}
    return (parsed if isinstance(parsed, dict) else {}), body


def _readme_summary(zf: zipfile.ZipFile, infos: dict[str, zipfile.ZipInfo], skill_dir: str) -> str:
    candidates = []
    if skill_dir:
        candidates.append(f"{skill_dir}/readme.md")
    candidates.append("readme.md")
    for key in candidates:
        info = infos.get(key.lower())
        if info is None:
            continue
        try:
            text = _read_text(zf, info)
        except SkillPackageError:
            continue
        for block in re.split(r"\n\s*\n", text):
            line = block.strip()
            if not line or line.startswith("#") or line.startswith("```") or line.startswith("!["):
                continue
            if line.startswith("---"):
                continue
            return _one_line_summary(line)
    return ""


def parse_skill_package(path: str | Path, original_name: str = "") -> dict:
    """解析技能包 zip，返回 {name, slug, version, summary, content, color}。"""
    p = Path(path)
    if p.suffix.lower() not in (".zip", ".skill", ".skl"):
        raise SkillPackageError("自动识别仅支持 zip 技能包，请手动填写字段")
    try:
        zf = zipfile.ZipFile(p)
    except zipfile.BadZipFile as exc:
        raise SkillPackageError("压缩包无法解析") from exc
    with zf:
        infos: dict[str, zipfile.ZipInfo] = {}
        for info in zf.infolist():
            if info.is_dir() or not _safe_name(info.filename):
                continue
            infos[info.filename.replace("\\", "/").lower()] = info

        skill_keys = [k for k in infos if k.rsplit("/", 1)[-1] == "skill.md"]
        if not skill_keys:
            raise SkillPackageError("压缩包内未找到 SKILL.md")
        skill_key = sorted(skill_keys, key=lambda k: (k.count("/"), len(k)))[0]
        try:
            raw_skill = _read_text(zf, infos[skill_key])
        except (KeyError, RuntimeError) as exc:
            raise SkillPackageError("读取 SKILL.md 失败") from exc
        fm, body = _split_frontmatter(raw_skill)
        nested = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
        skill_dir = skill_key.rsplit("/", 1)[0] if "/" in skill_key else ""

        meta = {}
        for meta_key in ([f"{skill_dir}/_meta.json", "_meta.json"] if skill_dir else ["_meta.json"]):
            info = infos.get(meta_key.lower())
            if info is None:
                continue
            try:
                meta = json.loads(_read_text(zf, info))
            except Exception:
                meta = {}
            if isinstance(meta, dict):
                break
        if not isinstance(meta, dict):
            meta = {}

        raw_slug = (meta.get("slug") or fm.get("slug") or nested.get("slug") or "").strip()
        if not raw_slug and skill_dir:
            raw_slug = skill_dir.split("/")[-1]
        if not raw_slug and original_name:
            raw_slug = re.sub(r"[-_.]?\d+(\.\d+)*$", "", Path(original_name).stem)
        slug = _slugify(raw_slug)
        if not slug:
            slug = _slugify(str(fm.get("name") or ""))

        name = _clean_text(fm.get("name") or fm.get("displayName") or nested.get("displayName")
                           or meta.get("name") or (skill_dir.split("/")[-1] if skill_dir else "") or slug)
        version = _clean_text(meta.get("version") or fm.get("version") or nested.get("version") or "1.0.0")
        desc = _clean_text(fm.get("summary") or fm.get("description") or nested.get("summary")
                           or nested.get("description") or meta.get("description") or "")
        if desc and len(desc) <= 120:
            summary = desc
        else:
            summary = _readme_summary(zf, infos, skill_dir) or _one_line_summary(desc)

        content = body.strip()
        return {
            "name": name[:100],
            "slug": slug,
            "version": version[:32],
            "summary": summary[:120],
            "content": content,
            "color": _color_for(slug or name or "skill"),
        }