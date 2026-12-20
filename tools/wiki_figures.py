import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from tools._lib import read

IMAGES = {".avif", ".bmp", ".gif", ".jpeg", ".jpg", ".png", ".svg", ".webp"}
MANIFEST = "docs/wiki/figures.json"


def local_path(wiki, name):
    if not isinstance(name, str) or not name or ":" in name or "\\" in name or "\0" in name:
        return None
    if any(part in ("", ".", "..") for part in name.split("/")):
        return None
    path = wiki / name
    return path if path.resolve() == path else None


def figure_errors(wiki, texts, local_links):
    manifest = wiki / "figures.json"
    if not manifest.exists() and not manifest.is_symlink():
        return []
    if manifest.resolve() != manifest:
        return [f"{MANIFEST}: use a local file"]
    try:
        config = json.loads(read(manifest))
    except (ValueError, OSError) as error:
        return [f"{MANIFEST}: {error}"]
    if not isinstance(config, dict) or config.keys() - {"directories", "captures"}:
        return [f"{MANIFEST}: expected an object with optional directories and captures. Each capture maps a path from the wiki root to revision, display, prerequisites and cue"]
    directories, captures = config.get("directories", []), config.get("captures", {})
    if not isinstance(directories, list) or not isinstance(captures, dict):
        return [f"{MANIFEST}: directories must be an array and captures an object"]
    linked = set()
    for page, text in texts.items():
        if page == "_sidebar.md":
            continue
        for link, _ in local_links(text):
            path = unquote(urlsplit(link).path)
            if Path(path).suffix.lower() in IMAGES:
                base = wiki if path.startswith("/") else (wiki / page).parent
                linked.add((base / path.lstrip("/")).resolve())
    errors = []
    for name, metadata in captures.items():
        target = local_path(wiki, name)
        if not target or target.suffix.lower() not in IMAGES or not target.is_file():
            errors.append(f"{MANIFEST}: missing capture or invalid image path {name}. Use / separators from the wiki root and an image extension")
        elif target not in linked:
            errors.append(f"{MANIFEST}: no article links to {name}")
        for field in ("revision", "display", "prerequisites", "cue"):
            value = metadata.get(field) if isinstance(metadata, dict) else None
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{MANIFEST}: {name} needs text for {field}")
    unused = set()
    for name in directories:
        folder = local_path(wiki, name)
        if not folder or folder == wiki / "assets" or not folder.is_dir():
            errors.append(f"{MANIFEST}: expected an article image directory below the wiki root, not the viewer folder assets, got {name}")
            continue
        for path in folder.rglob("*"):
            if path.suffix.lower() in IMAGES and path not in linked and path.resolve() == path and path.is_file():
                unused.add(path.relative_to(wiki).as_posix())
    for name in sorted(unused):
        print(f"warning: docs/wiki/{name}: unused figure")
    return errors
