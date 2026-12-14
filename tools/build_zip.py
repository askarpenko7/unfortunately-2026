#!/usr/bin/env python3
"""Build the cross-platform Agent Skill bundle for Gemini, Claude, and ChatGPT.

Packs skills/unfortunately/ (the same folder that skills.sh, Claude Code and Codex install) into:
  - dist/unfortunately/      (unpacked skill directory)
  - dist/unfortunately.zip   (uploadable Agent Skills ZIP archive)
"""
from __future__ import annotations

import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / "skills" / "unfortunately"
DIST = ROOT / "dist"
SKILL_NAME = "unfortunately"
ALLOWED_FRONTMATTER_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
SKIP_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def should_skip(path: Path) -> bool:
    return any(part in SKIP_NAMES for part in path.parts) or path.suffix.lower() in SKIP_SUFFIXES


def copy_clean(src: Path, dst: Path) -> None:
    if src.is_dir():
        dst.mkdir(parents=True, exist_ok=True)
        for item in sorted(src.iterdir()):
            if should_skip(item):
                continue
            copy_clean(item, dst / item.name)
    else:
        if should_skip(src):
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def validate_skill_md(skill_md: Path) -> None:
    text = skill_md.read_text(encoding="utf-8")
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    if not m:
        raise ValueError("SKILL.md is missing valid YAML frontmatter delimited by ---")
    fm = m.group(1)
    top_keys: dict[str, str] = {}
    for line in fm.splitlines():
        if not line.strip() or line.startswith((" ", "\t")):
            continue
        if ":" not in line:
            raise ValueError(f"Malformed frontmatter line: {line!r}")
        key, val = line.split(":", 1)
        key = key.strip()
        if key not in ALLOWED_FRONTMATTER_KEYS:
            raise ValueError(f"Unsupported frontmatter key {key!r}; allowed: {sorted(ALLOWED_FRONTMATTER_KEYS)}")
        top_keys[key] = val.strip()

    name = top_keys.get("name", "")
    if name != SKILL_NAME:
        raise ValueError(f"Frontmatter name {name!r} must match folder name {SKILL_NAME!r}")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
        raise ValueError(f"Invalid skill name: {name!r}")

    desc = top_keys.get("description", "")
    if not desc or len(desc) > 1024:
        raise ValueError(f"Description must be 1..1024 chars (got {len(desc)})")
    if "<" in desc or ">" in desc:
        raise ValueError("Description must not contain < or > characters")

    compat = top_keys.get("compatibility", "")
    if len(compat) > 500:
        raise ValueError(f"Compatibility must be <= 500 chars (got {len(compat)})")


def build() -> tuple[Path, Path]:
    stage = DIST / SKILL_NAME
    zip_path = DIST / f"{SKILL_NAME}.zip"

    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)

    copy_clean(SKILL_DIR, stage)

    validate_skill_md(stage / "SKILL.md")

    # Verify required files exist
    for rel in (
        "SKILL.md",
        "page.html",
        "scripts/wrap.py",
        "references/cards.md",
        "references/export.md",
        "references/gmail.md",
        "references/linkedin.md",
    ):
        if not (stage / rel).is_file():
            raise FileNotFoundError(f"Missing required skill file: {rel}")

    if zip_path.exists():
        zip_path.unlink()

    files = sorted(p for p in stage.rglob("*") if p.is_file())
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for file_path in files:
            arcname = f"{SKILL_NAME}/{file_path.relative_to(stage).as_posix()}"
            zf.write(file_path, arcname)

    gem_doc = ROOT / "gemini" / "GEM_INSTRUCTIONS.md"
    if gem_doc.is_file():
        shutil.copy2(gem_doc, DIST / "GEM_INSTRUCTIONS.md")

    return stage, zip_path


def main() -> None:
    stage, zip_path = build()
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
    print(f"Built skill folder: {stage}")
    print(f"Built skill zip:    {zip_path} ({zip_path.stat().st_size / 1024:.1f} KB, {len(names)} files)")
    for n in names:
        print(f"  {n}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
