from __future__ import annotations

import ctypes
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import uuid
import zipfile
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from tkinter import filedialog
from typing import Any, Callable

try:
    import customtkinter as ctk
except ImportError:
    raise SystemExit(
        "FileContain needs CustomTkinter.\n\nInstall it with:\n"
        "    py -m pip install customtkinter pillow"
    )

try:
    from PIL import Image, ImageOps, ImageTk
    PIL_OK = True
except ImportError:
    PIL_OK = False

try:
    import pymupdf as fitz
    PDF_OK = PIL_OK
except ImportError:
    try:
        import fitz
        PDF_OK = PIL_OK and hasattr(fitz, "open")
    except ImportError:
        PDF_OK = False


APP_NAME = "FileContain"
APP_VERSION = "1.1.0"
if getattr(sys, "frozen", False):
    DATA_ROOT = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    BASE_DIR = DATA_ROOT / "FileContain"
    if not BASE_DIR.exists() and (DATA_ROOT / "FileSpace").exists():
        try:
            (DATA_ROOT / "FileSpace").rename(BASE_DIR)
        except OSError:
            pass
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    BASE_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = BASE_DIR
ICON_FILE = RESOURCE_DIR / "filecontain.ico"
PROJECTS_DIR = BASE_DIR / "PROJECTS"
TRASH_DIR = BASE_DIR / "TRASH"
CONFIG_FILE = BASE_DIR / "config.json"
MANIFEST_NAME = "filecontain.json"
LEGACY_MANIFEST_NAME = "filespace.json"

if sys.platform.startswith("win"):
    UI_FONT, MONO_FONT = "Segoe UI", "Consolas"
elif sys.platform == "darwin":
    UI_FONT, MONO_FONT = "Helvetica Neue", "Menlo"
else:
    UI_FONT, MONO_FONT = "DejaVu Sans", "DejaVu Sans Mono"

CATEGORIES = {
    "Documents": {
        ".pdf", ".md", ".txt", ".doc", ".docx", ".odt", ".rtf",
        ".ppt", ".pptx", ".odp", ".html", ".htm", ".epub",
    },
    "Images": {
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif",
        ".tiff", ".svg", ".heic", ".ico", ".psd",
    },
    "Videos": {
        ".mp4", ".mkv", ".mov", ".avi", ".wmv", ".webm", ".m4v",
        ".mpeg", ".mpg",
    },
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"},
    "Spreadsheets": {".xlsx", ".xls", ".csv", ".ods", ".tsv"},
    "Code": {
        ".py", ".js", ".ts", ".jsx", ".tsx", ".lua", ".luau", ".c", ".cpp",
        ".h", ".hpp", ".cs", ".java", ".go", ".rs", ".json", ".xml", ".yml",
        ".yaml", ".toml", ".css", ".sh", ".bat", ".ps1", ".sql", ".ini",
        ".cfg", ".ino",
    },
    "Models": {
        ".blend", ".fbx", ".obj", ".glb", ".gltf", ".stl", ".3ds", ".dae",
        ".rbxm", ".rbxl",
    },
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz"},
}
CATEGORY_ORDER = [
    "Documents", "Images", "Videos", "Audio", "Spreadsheets",
    "Code", "Models", "Archives", "Other",
]
CATEGORY_COLORS = {
    "Documents": "#6C9BD2",
    "Images": "#7DBE8F",
    "Videos": "#B38CD8",
    "Audio": "#D9A55B",
    "Spreadsheets": "#4FB3A5",
    "Code": "#D98A8A",
    "Models": "#C9B15D",
    "Archives": "#9A9AA6",
    "Other": "#8B9098",
}
PREVIEW_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".ico"}
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".log", ".py", ".js", ".ts",
    ".jsx", ".tsx", ".html", ".htm", ".css", ".xml", ".yml", ".yaml",
    ".toml", ".ini", ".cfg", ".lua", ".luau", ".c", ".cpp", ".h", ".hpp",
    ".cs", ".java", ".go", ".rs", ".sh", ".bat", ".ps1", ".sql", ".ino",
}
STORED_EXTS = {
    ".zip", ".7z", ".rar", ".gz", ".tgz", ".jpg", ".jpeg", ".png", ".webp",
    ".gif", ".mp4", ".mkv", ".mov", ".webm", ".avi", ".mp3", ".aac", ".ogg",
    ".m4a", ".flac", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp",
    ".heic", ".epub",
}
SORTS = {"Date added": "date", "Name": "name", "Size": "size", "Type": "type"}
INVALID_CHARS = '<>:"/\\|?*'
RESERVED_NAMES = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}

THEMES = {
    "dark": {
        "mode": "dark",
        "bg": "#0F1012",
        "side": "#131417",
        "panel": "#17181C",
        "raised": "#1F2126",
        "line": "#26282D",
        "text": "#ECEDEF",
        "muted": "#8A8F98",
        "accent": "#2A4FD6",
        "accent_hover": "#3D63EC",
        "accent_text": "#FFFFFF",
        "accent_soft": "#1B2A5E",
        "badge_text": "#9DB2FF",
        "hover": "#1B1D22",
        "danger": "#E5757B",
        "input": "#141519",
        "scrim": "#08090A",
    },
    "light": {
        "mode": "light",
        "bg": "#F6F6F4",
        "side": "#EEEEEB",
        "panel": "#FFFFFF",
        "raised": "#EFEFEB",
        "line": "#E0E0DB",
        "text": "#1A1B1D",
        "muted": "#76797F",
        "accent": "#2A4FD6",
        "accent_hover": "#2141B0",
        "accent_text": "#FFFFFF",
        "accent_soft": "#D9E2FF",
        "badge_text": "#2A4FD6",
        "hover": "#E8E8E4",
        "danger": "#C4474F",
        "input": "#FFFFFF",
        "scrim": "#1E1F22",
    },
}

RESAMPLE = None
if PIL_OK:
    RESAMPLE = getattr(getattr(Image, "Resampling", Image), "LANCZOS")


@lru_cache(maxsize=None)
def font(size: int, weight: str = "normal", mono: bool = False):
    return ctk.CTkFont(family=MONO_FONT if mono else UI_FONT, size=size, weight=weight)


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fmt_date(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%b %d, %Y").replace(" 0", " ")
    except (TypeError, ValueError):
        return str(value or "")[:10]


def fmt_datetime(value: str) -> str:
    try:
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is not None:
            moment = moment.astimezone()
        return moment.strftime("%b %d, %Y  ·  %H:%M").replace(" 0", " ", 1)
    except (TypeError, ValueError):
        return str(value or "")[:16]


def clean_notes(raw: Any, legacy: Any = "", author: str = "Unknown", date: str = "") -> list[dict]:
    notes = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text", "")).strip()
            if not text:
                continue
            notes.append({
                "id": str(item.get("id") or uuid.uuid4()),
                "author": str(item.get("author") or "Unknown")[:48],
                "text": text[:4000],
                "created_at": str(item.get("created_at") or date or now_iso()),
            })
    legacy_text = str(legacy or "").strip()
    if legacy_text:
        notes.insert(0, {
            "id": str(uuid.uuid4()),
            "author": str(author or "Unknown")[:48],
            "text": legacy_text[:4000],
            "created_at": str(date or now_iso()),
        })
    return notes


def render_pdf_page(path: Path, page_index: int, px_width: int):
    doc = fitz.open(str(path))
    try:
        if doc.needs_pass:
            raise ValueError("This PDF is password protected.")
        count = doc.page_count
        if count == 0:
            raise ValueError("This PDF has no pages.")
        index = max(0, min(page_index, count - 1))
        page = doc[index]
        zoom = min(8.0, max(0.1, px_width / page.rect.width))
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return count, Image.frombytes("RGB", (pix.width, pix.height), pix.samples), index
    finally:
        doc.close()


def safe_name(name: str) -> str:
    cleaned = "".join("_" if c in INVALID_CHARS or ord(c) < 32 else c for c in str(name))
    cleaned = cleaned.strip().rstrip(". ")
    if cleaned and cleaned.split(".")[0].lower() in RESERVED_NAMES:
        cleaned = "_" + cleaned
    return cleaned


def human_size(size: float) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{int(value)} B" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def ellipsis(text: str, limit: int) -> str:
    text = str(text)
    return text if len(text) <= limit else text[: max(1, limit - 1)].rstrip() + "…"


def category_for(path: Path) -> str:
    ext = path.suffix.lower()
    for category, extensions in CATEGORIES.items():
        if ext in extensions:
            return category
    return "Other"


def norm_tag(raw: str) -> str:
    tag = " ".join(str(raw).replace("#", " ").split()).strip().lower()
    return tag.replace(" ", "-")[:24]


def split_tags(text: str) -> list[str]:
    seen, result = set(), []
    for part in re.split(r"[,#;]+", text):
        tag = norm_tag(part)
        if tag and tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result


def atomic_json_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else dict(default)
    except (OSError, ValueError):
        backup = path.with_name(path.name + ".corrupt-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        try:
            shutil.copy2(path, backup)
        except OSError:
            pass
        return dict(default)


def unique_destination(folder: Path, filename: str) -> Path:
    candidate = folder / filename
    if not candidate.exists():
        return candidate
    stem, suffix = Path(filename).stem, Path(filename).suffix
    index = 2
    while True:
        candidate = folder / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def unique_folder(base: Path, name: str) -> Path:
    candidate = base / name
    index = 2
    while candidate.exists():
        candidate = base / f"{name} ({index})"
        index += 1
    return candidate


def copy_hashed(source: Path, destination: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with source.open("rb") as reader, destination.open("wb") as writer:
        while True:
            chunk = reader.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            writer.write(chunk)
            total += len(chunk)
    try:
        shutil.copystat(source, destination)
    except OSError:
        pass
    return digest.hexdigest(), total


def read_text_preview(path: Path, limit: int = 6000) -> str | None:
    try:
        with path.open("rb") as handle:
            data = handle.read(limit * 4)
    except OSError:
        return None
    if b"\x00" in data:
        return None
    return data.decode("utf-8", errors="replace")[:limit]


def ext_badge(rec: dict) -> str:
    return (rec.get("extension") or "").lstrip(".").upper()[:4] or "FILE"


def can_preview_image(ext: str) -> bool:
    return PIL_OK and (ext in PREVIEW_EXTS or (ext == ".pdf" and PDF_OK))


def render_image(path: Path, box: tuple[int, int], square: bool = False):
    ext = path.suffix.lower()
    if ext == ".pdf":
        doc = fitz.open(str(path))
        try:
            page = doc[0]
            ratios = (box[0] / page.rect.width, box[1] / page.rect.height)
            zoom = min(4.0, max(ratios) if square else min(ratios))
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        finally:
            doc.close()
    else:
        img = Image.open(path)
        try:
            img.draft("RGB", (box[0] * 2, box[1] * 2))
        except Exception:
            pass
        img = ImageOps.exif_transpose(img)
    img = img.convert("RGBA") if img.mode in ("RGBA", "LA", "P") else img.convert("RGB")
    if square:
        return ImageOps.fit(img, box, RESAMPLE)
    img.thumbnail(box, RESAMPLE)
    return img


def new_record(path: Path, category: str, sha: str | None = None, source: str = "", original: str | None = None) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "name": path.name,
        "original_name": original or path.name,
        "category": category,
        "relative_path": f"{category}/{path.name}",
        "source_path": source,
        "extension": path.suffix.lower(),
        "size": path.stat().st_size,
        "imported_at": now_iso(),
        "comment": "",
        "notes": [],
        "tags": [],
        "favorite": False,
        "sha256": sha,
    }


def expand_sources(sources: list[Path]) -> list[Path]:
    files: list[Path] = []
    for source in sources:
        if source.is_dir():
            for root, dirs, names in os.walk(source):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                for name in sorted(names):
                    if name.startswith(".") or name.lower() in {"thumbs.db", "desktop.ini"}:
                        continue
                    files.append(Path(root) / name)
        elif source.is_file():
            files.append(source)
    return files


class Store:
    def __init__(self):
        PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
        TRASH_DIR.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.config = load_json(CONFIG_FILE, {})
        defaults = {
            "theme": "dark",
            "last_project": None,
            "user_name": "",
            "onboarded": False,
            "layout": "list",
            "sort": "date",
            "sort_desc": True,
            "export_manifest": True,
            "window": {},
        }
        for key, value in defaults.items():
            self.config.setdefault(key, value)
        if self.config["theme"] not in THEMES:
            self.config["theme"] = "dark"
        self.save_config()

    def save_config(self):
        with self.lock:
            atomic_json_write(CONFIG_FILE, self.config)

    def set(self, **values):
        self.config.update(values)
        self.save_config()

    def project_dirs(self) -> list[Path]:
        return sorted(
            (p for p in PROJECTS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")),
            key=lambda p: p.name.casefold(),
        )

    def read_project(self, folder: Path) -> dict:
        path = folder / "project.json"
        data = load_json(path, {})
        changed = not path.exists()
        if not data.get("id"):
            data["id"] = str(uuid.uuid4())
            changed = True
        if not data.get("name"):
            data["name"] = folder.name
            changed = True
        data.setdefault("description", "")
        data.setdefault("created_at", now_iso())
        data.setdefault("updated_at", data["created_at"])
        clean = []
        for rec in data.get("files") if isinstance(data.get("files"), list) else []:
            if not isinstance(rec, dict) or not rec.get("id") or not rec.get("relative_path"):
                continue
            rec.setdefault("name", Path(rec["relative_path"]).name)
            rec.setdefault("original_name", rec["name"])
            rec.setdefault("category", category_for(Path(rec["name"])))
            rec.setdefault("extension", Path(rec["name"]).suffix.lower())
            rec.setdefault("size", 0)
            rec.setdefault("comment", "")
            rec.setdefault("source_path", "")
            rec.setdefault("imported_at", data["created_at"])
            rec.setdefault("sha256", None)
            rec["tags"] = [t for t in rec["tags"] if isinstance(t, str)] if isinstance(rec.get("tags"), list) else []
            rec["favorite"] = bool(rec.get("favorite"))
            notes = clean_notes(rec.get("notes"), rec.get("comment"), self.config.get("user_name") or "You", rec["imported_at"])
            if rec.get("notes") != notes or rec.get("comment"):
                changed = True
            rec["notes"] = notes
            rec["comment"] = ""
            clean.append(rec)
        data["files"] = clean
        if changed and folder.exists():
            self.write_project(folder, data)
        return data

    def write_project(self, folder: Path, data: dict):
        with self.lock:
            data["updated_at"] = now_iso()
            atomic_json_write(folder / "project.json", data)

    def project_size(self, meta: dict) -> int:
        return sum(int(r.get("size", 0) or 0) for r in meta["files"])

    def create_project(self, name: str, description: str = "") -> Path:
        name = safe_name(name)
        if not name:
            raise ValueError("Enter a project name.")
        folder = PROJECTS_DIR / name
        if folder.exists():
            raise FileExistsError("A project with that name already exists.")
        folder.mkdir(parents=True)
        self.write_project(folder, {
            "id": str(uuid.uuid4()),
            "name": name,
            "description": description.strip(),
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "files": [],
        })
        return folder

    def rename_project(self, folder: Path, new_name: str) -> Path:
        new_name = safe_name(new_name)
        if not new_name:
            raise ValueError("Enter a project name.")
        target = PROJECTS_DIR / new_name
        if target.name != folder.name:
            same_place = target.exists() and target.resolve() == folder.resolve()
            if target.exists() and not same_place:
                raise FileExistsError("Another project already uses that name.")
            with self.lock:
                if same_place:
                    temp = PROJECTS_DIR / f".rename-{uuid.uuid4().hex[:8]}"
                    folder.rename(temp)
                    temp.rename(target)
                else:
                    folder.rename(target)
        meta = self.read_project(target)
        meta["name"] = new_name
        self.write_project(target, meta)
        return target

    def set_description(self, folder: Path, text: str):
        with self.lock:
            meta = self.read_project(folder)
            meta["description"] = text.strip()
            self.write_project(folder, meta)

    def trash_project(self, folder: Path) -> Path:
        bucket = TRASH_DIR / f"project_{datetime.now().strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:6]}"
        bucket.mkdir(parents=True)
        target = bucket / folder.name
        shutil.move(str(folder), str(target))
        return target

    def restore_project(self, trashed: Path) -> Path:
        destination = unique_folder(PROJECTS_DIR, trashed.name)
        shutil.move(str(trashed), str(destination))
        try:
            trashed.parent.rmdir()
        except OSError:
            pass
        meta = self.read_project(destination)
        meta["name"] = destination.name
        self.write_project(destination, meta)
        return destination

    def locate_record(self, folder: Path, record: dict) -> Path:
        root = folder.resolve()
        candidate = (folder / record.get("relative_path", "")).resolve()
        if candidate != root and root not in candidate.parents:
            raise ValueError("The stored file path is not valid.")
        return candidate

    def get_record(self, folder: Path, record_id: str) -> dict | None:
        return next((r for r in self.read_project(folder)["files"] if r["id"] == record_id), None)

    def all_records(self) -> list[tuple[Path, dict]]:
        rows = []
        for folder in self.project_dirs():
            for record in self.read_project(folder)["files"]:
                rows.append((folder, record))
        return rows

    def all_tags(self) -> Counter:
        counter: Counter = Counter()
        for _, record in self.all_records():
            counter.update(record["tags"])
        return counter

    def update_records(self, folder: Path, ids: set, mutate: Callable[[dict], None]):
        with self.lock:
            meta = self.read_project(folder)
            for record in meta["files"]:
                if record["id"] in ids:
                    mutate(record)
            self.write_project(folder, meta)

    def add_note(self, folder: Path, record_id: str, author: str, text: str) -> dict:
        text = text.strip()
        if not text:
            raise ValueError("Write something first.")
        note = {
            "id": str(uuid.uuid4()),
            "author": (author.strip() or "Anonymous")[:48],
            "text": text[:4000],
            "created_at": now_iso(),
        }
        found = []

        def mutate(record):
            record["notes"].append(note)
            found.append(True)

        self.update_records(folder, {record_id}, mutate)
        if not found:
            raise KeyError("That file no longer exists in this project.")
        return note

    def delete_note(self, folder: Path, record_id: str, note_id: str):
        self.update_records(folder, {record_id}, lambda r: r.__setitem__("notes", [n for n in r["notes"] if n["id"] != note_id]))

    def import_paths(self, folder: Path, sources: list[Path], progress: Callable[[int, int], None] | None = None) -> dict:
        files = expand_sources(sources)
        known = {r["sha256"] for r in self.read_project(folder)["files"] if r.get("sha256")}
        imported, duplicates, errors = [], [], []
        for index, source in enumerate(files, 1):
            try:
                category = category_for(source)
                target_dir = folder / category
                target_dir.mkdir(parents=True, exist_ok=True)
                destination = unique_destination(target_dir, source.name)
                sha, _ = copy_hashed(source, destination)
                if sha in known:
                    destination.unlink()
                    duplicates.append(source.name)
                else:
                    known.add(sha)
                    imported.append(new_record(destination, category, sha, str(source), source.name))
            except (OSError, shutil.Error) as exc:
                errors.append(f"{source.name}: {exc}")
            if progress:
                progress(index, len(files))
        with self.lock:
            meta = self.read_project(folder)
            meta["files"].extend(imported)
            self.write_project(folder, meta)
        return {"imported": imported, "duplicates": duplicates, "errors": errors}

    def remove_records(self, folder: Path, ids: set) -> list[tuple[dict, Path | None]]:
        removed = []
        with self.lock:
            meta = self.read_project(folder)
            kept = []
            for record in meta["files"]:
                if record["id"] not in ids:
                    kept.append(record)
                    continue
                trash_file = None
                path = self.locate_record(folder, record)
                if path.exists():
                    bucket = TRASH_DIR / f"file_{datetime.now().strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:6]}"
                    bucket.mkdir(parents=True)
                    trash_file = bucket / path.name
                    shutil.move(str(path), str(trash_file))
                    atomic_json_write(bucket / "trash.json", {"kind": "file", "project": folder.name, "record": record})
                removed.append((record, trash_file))
            meta["files"] = kept
            self.write_project(folder, meta)
        return removed

    def restore_records(self, folder: Path, removed: list[tuple[dict, Path | None]]):
        with self.lock:
            meta = self.read_project(folder)
            for record, trash_file in removed:
                if trash_file is not None and trash_file.exists():
                    target_dir = folder / record["category"]
                    target_dir.mkdir(parents=True, exist_ok=True)
                    destination = unique_destination(target_dir, trash_file.name)
                    shutil.move(str(trash_file), str(destination))
                    record["name"] = destination.name
                    record["relative_path"] = f"{record['category']}/{destination.name}"
                    for leftover in (trash_file.parent / "trash.json", trash_file.parent):
                        try:
                            leftover.unlink() if leftover.is_file() else leftover.rmdir()
                        except OSError:
                            pass
                meta["files"].append(record)
            self.write_project(folder, meta)

    def rename_record(self, folder: Path, record_id: str, new_name: str):
        new_name = safe_name(new_name)
        if not new_name:
            raise ValueError("Enter a file name.")
        with self.lock:
            meta = self.read_project(folder)
            record = next((r for r in meta["files"] if r["id"] == record_id), None)
            if not record:
                raise KeyError("That file no longer exists in this project.")
            old_path = self.locate_record(folder, record)
            if Path(new_name).suffix == "":
                new_name += old_path.suffix
            if new_name == old_path.name:
                return
            target = unique_destination(old_path.parent, new_name)
            old_path.rename(target)
            record["name"] = target.name
            record["relative_path"] = f"{record['category']}/{target.name}"
            record["extension"] = target.suffix.lower()
            self.write_project(folder, meta)

    def move_records(self, folder: Path, ids: set, category: str) -> int:
        if category not in CATEGORY_ORDER:
            raise ValueError("Unknown category.")
        moved = 0
        with self.lock:
            meta = self.read_project(folder)
            for record in meta["files"]:
                if record["id"] not in ids or record["category"] == category:
                    continue
                old_path = self.locate_record(folder, record)
                target_dir = folder / category
                target_dir.mkdir(parents=True, exist_ok=True)
                target = unique_destination(target_dir, old_path.name)
                shutil.move(str(old_path), str(target))
                record["name"] = target.name
                record["category"] = category
                record["relative_path"] = f"{category}/{target.name}"
                moved += 1
            self.write_project(folder, meta)
        return moved

    def sync_project(self, folder: Path) -> tuple[int, int]:
        with self.lock:
            meta = self.read_project(folder)
            kept, known, removed, added = [], set(), 0, 0
            for record in meta["files"]:
                try:
                    present = self.locate_record(folder, record).is_file()
                except ValueError:
                    present = False
                if present:
                    kept.append(record)
                    known.add(record["relative_path"])
                else:
                    removed += 1
            for category in CATEGORY_ORDER:
                category_dir = folder / category
                if not category_dir.is_dir():
                    continue
                for path in sorted(category_dir.iterdir()):
                    relative = f"{category}/{path.name}"
                    if path.is_file() and not path.name.startswith(".") and relative not in known:
                        kept.append(new_record(path, category))
                        added += 1
            meta["files"] = kept
            self.write_project(folder, meta)
        return added, removed

    def export_zip(self, destination: Path, groups: list[tuple[Path, list[dict]]], include_manifest: bool = True,
                   progress: Callable[[int, int], None] | None = None) -> tuple[int, int]:
        destination = Path(destination)
        total = sum(len(records) for _, records in groups)
        done = written = 0
        partial = destination.with_name(destination.name + ".part")
        try:
            with zipfile.ZipFile(partial, "w", allowZip64=True) as archive:
                for folder, records in groups:
                    manifest_files = []
                    for record in records:
                        done += 1
                        if progress:
                            progress(done, total)
                        try:
                            path = self.locate_record(folder, record)
                        except ValueError:
                            continue
                        if not path.is_file():
                            continue
                        method = zipfile.ZIP_STORED if path.suffix.lower() in STORED_EXTS else zipfile.ZIP_DEFLATED
                        archive.write(path, f"{folder.name}/{record['relative_path']}", compress_type=method)
                        written += 1
                        manifest_files.append({
                            "path": record["relative_path"],
                            "name": record["name"],
                            "category": record["category"],
                            "size": record.get("size", 0),
                            "tags": record["tags"],
                            "notes": record["notes"],
                            "imported_at": record.get("imported_at", ""),
                            "original_name": record.get("original_name", record["name"]),
                            "favorite": record["favorite"],
                            "sha256": record.get("sha256"),
                        })
                    if include_manifest:
                        meta = self.read_project(folder)
                        manifest = {
                            "app": APP_NAME,
                            "version": APP_VERSION,
                            "exported_at": now_iso(),
                            "project": {"name": folder.name, "description": meta.get("description", ""), "created_at": meta.get("created_at", "")},
                            "files": manifest_files,
                        }
                        archive.writestr(f"{folder.name}/{MANIFEST_NAME}", json.dumps(manifest, indent=2, ensure_ascii=False))
            partial.replace(destination)
        except Exception:
            try:
                partial.unlink()
            except OSError:
                pass
            raise
        return written, destination.stat().st_size

    def import_zip(self, zip_path: Path, progress: Callable[[int, int], None] | None = None) -> list[Path]:
        created: list[Path] = []
        with zipfile.ZipFile(zip_path) as archive:
            groups: dict[str, list] = {}
            for info in archive.infolist():
                if info.is_dir():
                    continue
                parts = [p for p in info.filename.replace("\\", "/").split("/") if p not in ("", ".")]
                if not parts or any(p == ".." for p in parts) or ":" in parts[0]:
                    continue
                groups.setdefault(parts[0] if len(parts) > 1 else "", []).append((info, parts))
            if not groups:
                raise ValueError("This ZIP archive has no files.")
            total = sum(len(members) for members in groups.values())
            done = 0
            for top, members in groups.items():
                manifest: dict = {}
                for info, parts in members:
                    if (parts[1:] if top else parts) in ([MANIFEST_NAME], [LEGACY_MANIFEST_NAME]):
                        try:
                            manifest = json.loads(archive.read(info).decode("utf-8"))
                        except (ValueError, UnicodeDecodeError):
                            manifest = {}
                if not isinstance(manifest, dict):
                    manifest = {}
                project_info = manifest.get("project") if isinstance(manifest.get("project"), dict) else {}
                name = safe_name(project_info.get("name") or top or Path(zip_path).stem) or "Imported project"
                folder = unique_folder(PROJECTS_DIR, name)
                folder.mkdir(parents=True)
                lookup = {f.get("path"): f for f in manifest.get("files", []) if isinstance(f, dict)}
                records = []
                for info, parts in members:
                    done += 1
                    if progress:
                        progress(done, total)
                    relative = parts[1:] if top else parts
                    if not relative or relative in ([MANIFEST_NAME], [LEGACY_MANIFEST_NAME]):
                        continue
                    filename = safe_name(relative[-1])
                    if not filename:
                        continue
                    declared = "/".join(relative)
                    category = relative[0] if len(relative) == 2 and relative[0] in CATEGORY_ORDER else category_for(Path(filename))
                    target_dir = folder / category
                    target_dir.mkdir(parents=True, exist_ok=True)
                    destination = unique_destination(target_dir, filename)
                    digest = hashlib.sha256()
                    with archive.open(info) as reader, destination.open("wb") as writer:
                        while True:
                            chunk = reader.read(1024 * 1024)
                            if not chunk:
                                break
                            digest.update(chunk)
                            writer.write(chunk)
                    record = new_record(destination, category, digest.hexdigest(), "", filename)
                    saved = lookup.get(declared, {})
                    record["tags"] = [t for t in (norm_tag(x) for x in saved.get("tags", []) if isinstance(x, str)) if t]
                    record["notes"] = clean_notes(saved.get("notes"), saved.get("comment"), "Unknown", record["imported_at"])
                    record["favorite"] = bool(saved.get("favorite", False))
                    if saved.get("imported_at"):
                        record["imported_at"] = str(saved["imported_at"])
                    if saved.get("original_name"):
                        record["original_name"] = str(saved["original_name"])
                    records.append(record)
                self.write_project(folder, {
                    "id": str(uuid.uuid4()),
                    "name": folder.name,
                    "description": str(project_info.get("description", "")),
                    "created_at": str(project_info.get("created_at") or now_iso()),
                    "updated_at": now_iso(),
                    "files": records,
                })
                created.append(folder)
        return created

    def list_trash(self) -> list[dict]:
        items = []
        for bucket in sorted(TRASH_DIR.iterdir(), key=lambda p: p.name, reverse=True):
            if not bucket.is_dir():
                continue
            children = [c for c in bucket.iterdir() if c.name != "trash.json"]
            if not children:
                shutil.rmtree(bucket, ignore_errors=True)
                continue
            child = children[0]
            try:
                deleted = datetime.strptime(bucket.name.split("_")[1], "%Y%m%d-%H%M%S").astimezone().isoformat(timespec="seconds")
            except (IndexError, ValueError):
                deleted = ""
            item = {"bucket": str(bucket), "path": str(child), "label": child.name, "deleted_at": deleted,
                    "size": 0, "count": None, "project": None, "record": None, "kind": "file"}
            if bucket.name.startswith("project_") and child.is_dir():
                item["kind"] = "project"
                files = load_json(child / "project.json", {}).get("files")
                item["count"] = len(files) if isinstance(files, list) else None
            else:
                info = load_json(bucket / "trash.json", {})
                item["project"] = str(info.get("project") or "Restored files")
                item["record"] = info.get("record") if isinstance(info.get("record"), dict) else None
                try:
                    item["size"] = child.stat().st_size
                except OSError:
                    pass
            items.append(item)
        return items

    def restore_trash_item(self, item: dict) -> str:
        path = Path(item["path"])
        if not path.exists():
            raise FileNotFoundError("That item is no longer in the trash.")
        if item["kind"] == "project":
            return self.restore_project(path).name
        name = safe_name(item["project"]) or "Restored files"
        folder = PROJECTS_DIR / name
        if not folder.exists():
            self.create_project(name)
        record = item["record"]
        if not isinstance(record, dict) or not record.get("id") or not record.get("category"):
            category = category_for(path)
            record = {
                "id": str(uuid.uuid4()), "name": path.name, "original_name": path.name, "category": category,
                "relative_path": f"{category}/{path.name}", "source_path": "", "extension": path.suffix.lower(),
                "size": path.stat().st_size, "imported_at": now_iso(), "comment": "", "notes": [],
                "tags": [], "favorite": False, "sha256": None,
            }
        self.restore_records(folder, [(record, path)])
        return name

    def delete_trash_item(self, item: dict):
        shutil.rmtree(Path(item["bucket"]), ignore_errors=True)

    def trash_size(self) -> int:
        total = 0
        for root, _, names in os.walk(TRASH_DIR):
            for name in names:
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    pass
        return total

    def empty_trash(self):
        for child in TRASH_DIR.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                try:
                    child.unlink()
                except OSError:
                    pass


class Previews:
    def __init__(self, app):
        self.app = app
        self.cache: OrderedDict = OrderedDict()
        self.pending: dict = {}
        self.limit = 300

    def request(self, path: Path, box: tuple[int, int], square: bool, target, fail_text: str | None = None):
        scale = self.app.img_scale
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            self.fail(target, fail_text)
            return
        key = (str(path), stamp, box, square, scale)
        hit = self.cache.get(key)
        if hit is False:
            self.fail(target, fail_text)
            return
        if hit is not None:
            self.cache.move_to_end(key)
            self.show(target, hit)
            return
        if key in self.pending:
            self.pending[key].append((target, fail_text))
            return
        self.pending[key] = [(target, fail_text)]
        pixels = (max(1, int(box[0] * scale)), max(1, int(box[1] * scale)))

        def work():
            return render_image(path, pixels, square)

        def done(img, err):
            targets = self.pending.pop(key, [])
            if err or img is None:
                self.cache[key] = False
                for item, text in targets:
                    self.fail(item, text)
                return
            size = (max(1, round(img.width / scale)), max(1, round(img.height / scale)))
            image = ctk.CTkImage(light_image=img, dark_image=img, size=size)
            self.cache[key] = image
            while len(self.cache) > self.limit:
                self.cache.popitem(last=False)
            for item, _ in targets:
                self.show(item, image)

        self.app.run_bg(work, done)

    def show(self, target, image):
        try:
            if target.winfo_exists():
                target.configure(image=image, text="")
        except Exception:
            pass

    def fail(self, target, text):
        if not text:
            return
        try:
            if target.winfo_exists():
                target.configure(text=text)
        except Exception:
            pass


def bind_tree(widget, sequence: str, handler):
    widget.bind(sequence, handler, add="+")
    for child in widget.winfo_children():
        bind_tree(child, sequence, handler)


class FileContain(ctk.CTk):
    EDGE = 6

    def __init__(self):
        self.store = Store()
        theme = self.store.config.get("theme", "dark")
        self.theme_name = theme if theme in THEMES else "dark"
        self.pal = THEMES[self.theme_name]
        ctk.set_appearance_mode(self.pal["mode"])
        ctk.set_default_color_theme("blue")
        ctk.CTk._deactivate_windows_window_header_manipulation = True
        if sys.platform.startswith("win"):
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FileContain.App")
            except Exception:
                pass
        super().__init__()
        self.withdraw()
        self.title(APP_NAME)
        self.overrideredirect(True)
        try:
            self.dpi = float(self._get_window_scaling())
        except Exception:
            self.dpi = 1.0
        self.img_scale = max(1.5, self.dpi)

        self.ui_queue: queue.Queue = queue.Queue()
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.previews = Previews(self)
        self.closing = False
        self.busy = False

        self.maximized = False
        self.normal_geometry = None
        self.drag = None
        self.resizing = None
        self.edge_cursor = ""
        self.resize_job = None

        self.view = "home"
        self.view_arg = None
        self.category_filter = "All"
        self.tag_filter = None
        self.selection: list = []
        self.anchor = None
        self.items_by_key: dict = {}
        self.flat_keys: list = []
        self.row_refs: dict = {}
        self.collection_items: list = []
        self.filtered_items: list = []
        self.collection_active = False
        self.collection_empty = None
        self.show_project_names = False
        self.shown = 0
        self.page_size = 30
        self.grid_cols = 3
        self.nav_buttons: dict = {}
        self.project_buttons: dict = {}
        self.search_entry = None
        self.search_job = None
        self.pending_name = ""
        self.toast_frame = None
        self.toast_label = None
        self.toast_job = None
        self.toast_sticky = False
        self.bulk_bar = None
        self.prompt_box = None
        self.ql_frame = None
        self.ql_key = None
        self.comment_box = None
        self.comment_original = ""
        self.inspector_key = None
        self.focus_tag_entry = False
        self.focus_notes = False
        self.composer_key = None
        self.thread_state: dict = {}
        self.note_drafts: dict = {}
        self.pdf_frame = None
        self.pdf: dict = {}
        self.pdf_photo = None
        self.pdf_canvas = None
        self.pdf_hint_shown = False
        self.inspector_notes = None
        self.build_token = 0
        self.last_resize = 0.0
        self.resize_target = None
        self.win_rect = (0, 0, 1, 1)

        self.init_geometry()
        self.build_ui()
        self.bind_shortcuts()
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.deiconify()
        if (self.store.config.get("window") or {}).get("max"):
            self.after(80, self.toggle_maximize)
        self.after(40, self.pump)
        self.after(300, self.fix_taskbar)
        self.after(500, self.apply_icon)
        self.after(1600, self.apply_icon)
        self.after(1200, lambda: self.fix_taskbar(redraw=False))
        self.after(450, self.focus_force)

    def raw_geometry(self, w: int, h: int, x: int, y: int):
        tk.Tk.geometry(self, f"{int(w)}x{int(h)}{int(x):+d}{int(y):+d}")

    def init_geometry(self):
        saved = self.store.config.get("window") or {}
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.min_w, self.min_h = int(980 * self.dpi), int(640 * self.dpi)
        w = int(saved.get("w") or 1240 * self.dpi)
        h = int(saved.get("h") or 780 * self.dpi)
        w = max(self.min_w, min(w, sw))
        h = max(self.min_h, min(h, sh))
        x, y = saved.get("x"), saved.get("y")
        if not isinstance(x, int) or not isinstance(y, int) or x < -w + 120 or y < 0 or x > sw - 120 or y > sh - 80:
            x, y = (sw - w) // 2, max(0, (sh - h) // 2 - 20)
        self.raw_geometry(w, h, x, y)
        tk.Tk.minsize(self, self.min_w, self.min_h)

    def run_bg(self, work: Callable[[], Any], done: Callable[[Any, Exception | None], None] | None = None):
        future = self.pool.submit(work)

        def finished(fut):
            if done is None:
                return
            error = fut.exception()
            result = None if error else fut.result()
            self.ui_queue.put(lambda: done(result, error))

        future.add_done_callback(finished)

    def ui_call(self, function: Callable[[], None]):
        self.ui_queue.put(function)

    def pump(self):
        try:
            while True:
                function = self.ui_queue.get_nowait()
                try:
                    function()
                except Exception:
                    pass
        except queue.Empty:
            pass
        if not self.closing:
            self.after(40, self.pump)

    def quit_app(self):
        self.flush_comment()
        self.closing = True
        try:
            if self.maximized and self.normal_geometry:
                w, h, x, y = self.normal_geometry
            else:
                w, h, x, y = self.winfo_width(), self.winfo_height(), self.winfo_x(), self.winfo_y()
            self.store.set(window={"w": w, "h": h, "x": x, "y": y, "max": self.maximized})
        except Exception:
            pass
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.destroy()

    def apply_icon(self):
        if sys.platform.startswith("win") and ICON_FILE.exists():
            try:
                self.iconbitmap(str(ICON_FILE))
            except Exception:
                pass

    def win_hwnd(self) -> int:
        user32 = ctypes.windll.user32
        return user32.GetParent(self.winfo_id()) or self.winfo_id()

    def fix_taskbar(self, redraw: bool = True):
        if not sys.platform.startswith("win"):
            return
        try:
            user32 = ctypes.windll.user32
            hwnd = self.win_hwnd()
            style = user32.GetWindowLongW(hwnd, -20)
            user32.SetWindowLongW(hwnd, -20, (style & ~0x00000080) | 0x00040000)
            if redraw:
                self.withdraw()
                self.after(15, self.deiconify)
        except Exception:
            pass

    def work_area(self) -> tuple[int, int, int, int]:
        if sys.platform.startswith("win"):
            try:
                class RECT(ctypes.Structure):
                    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

                class MONITORINFO(ctypes.Structure):
                    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT),
                                ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

                user32 = ctypes.windll.user32
                user32.MonitorFromWindow.restype = ctypes.c_void_p
                user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
                hwnd = user32.GetParent(self.winfo_id())
                monitor = user32.MonitorFromWindow(hwnd, 2)
                info = MONITORINFO()
                info.cbSize = ctypes.sizeof(info)
                if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                    work = info.rcWork
                    return work.left, work.top, work.right - work.left, work.bottom - work.top
            except Exception:
                pass
        return 0, 0, self.winfo_screenwidth(), self.winfo_screenheight()

    def toggle_maximize(self):
        if self.maximized:
            if self.normal_geometry:
                self.raw_geometry(*self.normal_geometry)
            self.maximized = False
        else:
            self.normal_geometry = (self.winfo_width(), self.winfo_height(), self.winfo_x(), self.winfo_y())
            x, y, w, h = self.work_area()
            self.raw_geometry(w, h, x, y)
            self.maximized = True
        try:
            self.btn_max.configure(text="❐" if self.maximized else "□")
        except Exception:
            pass

    def minimize(self):
        if sys.platform.startswith("win"):
            try:
                self.fix_taskbar(redraw=False)
                ctypes.windll.user32.ShowWindow(self.win_hwnd(), 6)
                return
            except Exception:
                pass
        self.update_idletasks()
        self.overrideredirect(False)
        self.update()
        self.iconify()
        self.bind("<Map>", self.on_restore)

    def on_restore(self, event):
        if event.widget is not self:
            return
        self.unbind("<Map>")
        self.after(30, self.restore_borderless)

    def restore_borderless(self):
        self.overrideredirect(True)
        self.fix_taskbar(redraw=False)
        self.focus_force()

    def on_root_configure(self, event):
        if event.widget is self:
            self.win_rect = (self.winfo_rootx(), self.winfo_rooty(), event.width, event.height)

    def edge_at(self, event) -> str:
        if self.maximized:
            return ""
        rx, ry, w, h = self.win_rect
        x = event.x_root - rx
        y = event.y_root - ry
        edge = ""
        if y < self.EDGE:
            edge += "n"
        elif y > h - self.EDGE:
            edge += "s"
        if x < self.EDGE:
            edge += "w"
        elif x > w - self.EDGE:
            edge += "e"
        return edge

    def cursor_for(self, edge: str) -> str:
        if not edge:
            return ""
        if edge in ("n", "s"):
            return "sb_v_double_arrow"
        if edge in ("e", "w"):
            return "sb_h_double_arrow"
        if sys.platform.startswith("win"):
            return "size_nw_se" if edge in ("nw", "se") else "size_ne_sw"
        return {"nw": "top_left_corner", "ne": "top_right_corner",
                "sw": "bottom_left_corner", "se": "bottom_right_corner"}[edge]

    def on_motion(self, event):
        if self.resizing:
            return
        edge = self.edge_at(event)
        if edge != self.edge_cursor:
            self.edge_cursor = edge
            try:
                self.configure(cursor=self.cursor_for(edge))
            except tk.TclError:
                self.configure(cursor="")

    def on_press(self, event):
        edge = self.edge_at(event)
        if edge:
            self.resizing = (edge, event.x_root, event.y_root, self.winfo_x(), self.winfo_y(),
                             self.winfo_width(), self.winfo_height())

    def on_drag_resize(self, event):
        if not self.resizing:
            return
        edge, sx, sy, wx, wy, ww, wh = self.resizing
        dx, dy = event.x_root - sx, event.y_root - sy
        x, y, w, h = wx, wy, ww, wh
        if "e" in edge:
            w = max(self.min_w, ww + dx)
        if "s" in edge:
            h = max(self.min_h, wh + dy)
        if "w" in edge:
            w = max(self.min_w, ww - dx)
            x = wx + (ww - w)
        if "n" in edge:
            h = max(self.min_h, wh - dy)
            y = wy + (wh - h)
        self.resize_target = (w, h, x, y)
        now = time.monotonic()
        if now - self.last_resize >= 0.04:
            self.last_resize = now
            self.raw_geometry(w, h, x, y)
            self.resize_target = None

    def on_release(self, _event):
        if self.resizing and self.resize_target:
            self.raw_geometry(*self.resize_target)
        self.resize_target = None
        self.resizing = None

    def drag_start(self, event):
        if self.edge_at(event):
            self.drag = None
            return
        self.drag = (event.x_root, event.y_root, self.winfo_x(), self.winfo_y())

    def drag_move(self, event):
        if not self.drag or self.resizing:
            return
        sx, sy, wx, wy = self.drag
        if self.maximized:
            if abs(event.x_root - sx) + abs(event.y_root - sy) < 6:
                return
            ratio = (sx - wx) / max(1, self.winfo_width())
            width, height = (self.normal_geometry or (1240, 780, 0, 0))[:2]
            wx = int(event.x_root - ratio * width)
            wy = max(0, event.y_root - 22)
            self.raw_geometry(width, height, wx, wy)
            self.maximized = False
            self.btn_max.configure(text="□")
            self.drag = (event.x_root, event.y_root, wx, wy)
            return
        tk.Tk.geometry(self, f"{wx + event.x_root - sx:+d}{wy + event.y_root - sy:+d}")

    def p(self, key: str) -> str:
        return self.pal[key]

    def build_ui(self):
        for child in self.winfo_children():
            child.destroy()
        self.configure(fg_color=self.p("line"))
        self.shell = ctk.CTkFrame(self, fg_color=self.p("bg"), corner_radius=0)
        self.shell.pack(fill="both", expand=True, padx=1, pady=1)
        self.shell.grid_rowconfigure(1, weight=1)
        self.shell.grid_columnconfigure(0, weight=1)
        self.toast_frame = self.bulk_bar = self.prompt_box = self.ql_frame = self.pdf_frame = None
        self.build_titlebar()
        self.body = ctk.CTkFrame(self.shell, fg_color=self.p("bg"), corner_radius=0)
        self.body.grid(row=1, column=0, sticky="nsew")
        if self.store.config.get("onboarded"):
            self.build_workspace()
            self.render()
        else:
            self.show_welcome()

    def build_titlebar(self):
        pal = self.pal
        bar = ctk.CTkFrame(self.shell, height=48, corner_radius=0, fg_color=pal["bg"])
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_rowconfigure(0, weight=1)
        bar.grid_columnconfigure(1, weight=1)
        brand = ctk.CTkFrame(bar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w", padx=(18, 0))
        title = ctk.CTkLabel(brand, text=APP_NAME, font=font(14, "bold"), text_color=pal["text"])
        title.pack(side="left")
        self.search_entry = ctk.CTkEntry(
            bar, width=400, height=32, corner_radius=9, border_width=1,
            border_color=pal["line"], fg_color=pal["input"], text_color=pal["text"],
            placeholder_text="Search files, tags and projects", placeholder_text_color=pal["muted"],
            font=font(12),
        )
        self.search_entry.grid(row=0, column=1)
        self.search_entry.bind("<KeyRelease>", self.on_search_key)
        controls = ctk.CTkFrame(bar, fg_color="transparent")
        controls.grid(row=0, column=2, sticky="e", padx=(0, 6))
        self.win_button(controls, "–", self.minimize, pal["hover"])
        self.btn_max = self.win_button(controls, "❐" if self.maximized else "□", self.toggle_maximize, pal["hover"])
        self.win_button(controls, "×", self.quit_app, pal["danger"])
        for widget in (bar, brand, title):
            widget.bind("<ButtonPress-1>", self.drag_start, add="+")
            widget.bind("<B1-Motion>", self.drag_move, add="+")
            widget.bind("<Double-Button-1>", lambda _e: self.toggle_maximize(), add="+")

    def win_button(self, parent, text, command, hover):
        button = ctk.CTkButton(
            parent, text=text, command=command, width=40, height=30, corner_radius=7,
            fg_color="transparent", hover_color=hover, text_color=self.p("muted"), font=font(15),
        )
        button.pack(side="left", padx=1)
        return button

    def bind_shortcuts(self):
        self.bind("<Configure>", self.on_root_configure, add="+")
        self.bind("<Motion>", self.on_motion, add="+")
        self.bind("<ButtonPress-1>", self.on_press, add="+")
        self.bind("<B1-Motion>", self.on_drag_resize, add="+")
        self.bind("<ButtonRelease-1>", self.on_release, add="+")
        self.bind_all("<Control-f>", lambda _e: self.focus_search())
        self.bind_all("<Control-n>", lambda _e: self.prompt_new_project())
        self.bind_all("<Control-i>", lambda _e: self.open_import_bar())
        self.bind_all("<Escape>", self.on_escape)
        self.bind_all("<space>", self.on_space)
        self.bind_all("<Left>", lambda e: self.on_arrow(-1))
        self.bind_all("<Right>", lambda e: self.on_arrow(1))
        for sequence, factor in (("<plus>", 1.25), ("<equal>", 1.25), ("<KP_Add>", 1.25),
                                 ("<minus>", 0.8), ("<KP_Subtract>", 0.8)):
            self.bind_all(sequence, lambda e, f=factor: self.on_zoom_key(f))

    def typing_in_field(self) -> bool:
        try:
            return isinstance(self.focus_get(), (tk.Entry, tk.Text))
        except Exception:
            return False

    def focus_search(self):
        if self.search_entry is not None:
            self.search_entry.focus_set()

    def on_escape(self, _event=None):
        if self.pdf_frame is not None:
            self.close_pdf()
        elif self.ql_frame is not None:
            self.close_quicklook()
        elif self.prompt_box is not None:
            self.clear_prompt()
        elif self.composer_key is not None:
            self.toggle_composer(self.composer_key)
        elif self.search_text():
            self.search_entry.delete(0, "end")
            self.render()
            self.focus_set()
        elif self.selection:
            self.set_selection([])
        else:
            self.focus_set()

    def on_space(self, _event=None):
        if self.typing_in_field() or self.pdf_frame is not None:
            return
        if self.ql_frame is not None:
            self.close_quicklook()
        elif len(self.selection) == 1:
            self.open_quicklook(self.selection[0])

    def on_arrow(self, delta: int):
        if self.typing_in_field():
            return
        if self.pdf_frame is not None:
            self.step_pdf(delta)
        elif self.ql_frame is not None:
            self.step_quicklook(delta)

    def on_zoom_key(self, factor: float):
        if self.pdf_frame is not None and not self.typing_in_field():
            self.zoom_pdf(factor)

    def on_search_key(self, event):
        if event.keysym in ("Escape", "Return", "Tab", "Shift_L", "Shift_R", "Control_L", "Control_R"):
            return
        if self.search_job:
            self.after_cancel(self.search_job)
        self.search_job = self.after(230, self.run_search)

    def run_search(self):
        self.search_job = None
        self.set_selection([], refresh=False)
        self.render()

    def search_text(self) -> str:
        try:
            return self.search_entry.get().strip() if self.search_entry is not None else ""
        except Exception:
            return ""

    def button(self, parent, text, command, kind="soft", width=None, height=34, size=12, **extra):
        pal = self.pal
        styles = {
            "primary": dict(fg_color=pal["accent"], hover_color=pal["accent_hover"], text_color=pal["accent_text"]),
            "soft": dict(fg_color=pal["raised"], hover_color=pal["hover"], text_color=pal["text"]),
            "ghost": dict(fg_color="transparent", hover_color=pal["hover"], text_color=pal["muted"]),
            "danger": dict(fg_color=pal["danger"], hover_color=pal["danger"], text_color="#FFFFFF"),
            "quiet_danger": dict(fg_color="transparent", hover_color=pal["hover"], text_color=pal["danger"]),
        }
        if width is None:
            width = max(58, int(len(text) * 7.4) + 30)
        return ctk.CTkButton(
            parent, text=text, command=command, width=width, height=height, corner_radius=8,
            font=font(size, "bold" if kind == "primary" else "normal"), **styles[kind], **extra,
        )

    def chip(self, parent, text, active, command, height=28):
        pal = self.pal
        return ctk.CTkButton(
            parent, text=text, command=command, height=height, width=max(42, int(len(text) * 7.1) + 26),
            corner_radius=height // 2, border_width=1,
            border_color=pal["accent"] if active else pal["line"],
            fg_color=pal["accent_soft"] if active else "transparent",
            hover_color=pal["hover"], text_color=pal["text"] if active else pal["muted"], font=font(12),
        )

    def label(self, parent, text, size=12, weight="normal", color="muted", **extra):
        return ctk.CTkLabel(parent, text=text, font=font(size, weight), text_color=self.p(color), anchor="w", **extra)

    def section(self, parent, text, pady=(20, 8)):
        self.label(parent, text.upper(), 10, "bold").pack(anchor="w", pady=pady)

    def panel(self, parent, **extra):
        return ctk.CTkFrame(parent, fg_color=self.p("panel"), corner_radius=12, **extra)

    def entry(self, parent, placeholder="", height=36, **extra):
        return ctk.CTkEntry(
            parent, height=height, corner_radius=8, border_width=1, border_color=self.p("line"),
            fg_color=self.p("input"), text_color=self.p("text"), placeholder_text=placeholder,
            placeholder_text_color=self.p("muted"), font=font(13), **extra,
        )

    def option_menu(self, parent, values, command=None, width=150, variable=None):
        pal = self.pal
        return ctk.CTkOptionMenu(
            parent, values=values, command=command, variable=variable, width=width, height=30, corner_radius=8,
            fg_color=pal["raised"], button_color=pal["raised"], button_hover_color=pal["hover"],
            text_color=pal["text"], dropdown_fg_color=pal["panel"], dropdown_text_color=pal["text"],
            dropdown_hover_color=pal["hover"], font=font(12), dropdown_font=font(12), dynamic_resizing=False,
        )

    def segmented(self, parent, values, command, current, width):
        pal = self.pal
        control = ctk.CTkSegmentedButton(
            parent, values=values, command=command, width=width, height=30, corner_radius=8,
            selected_color=pal["accent_soft"], selected_hover_color=pal["accent_soft"],
            unselected_color=pal["raised"], unselected_hover_color=pal["hover"],
            text_color=pal["text"], fg_color=pal["raised"], font=font(12),
        )
        control.set(current)
        return control

    def pointer_inside(self, widget) -> bool:
        try:
            x, y = widget.winfo_pointerxy()
            under = widget.winfo_containing(x, y)
        except Exception:
            return False
        while under is not None:
            if under is widget:
                return True
            under = getattr(under, "master", None)
        return False

    def hover_frame(self, frame, normal: Callable[[], str], hover: Callable[[], str]):
        def enter(_e):
            try:
                frame.configure(fg_color=hover())
            except Exception:
                pass

        def leave(_e):
            try:
                if not self.pointer_inside(frame):
                    frame.configure(fg_color=normal())
            except Exception:
                pass

        bind_tree(frame, "<Enter>", enter)
        bind_tree(frame, "<Leave>", leave)

    def flow(self, parent, labels: list[str], factory: Callable[[Any, str], Any], max_width: int):
        row, used = None, 0
        for text in labels:
            estimate = int(len(text) * 7.4) + 44
            if row is None or used + estimate > max_width:
                row = ctk.CTkFrame(parent, fg_color="transparent")
                row.pack(fill="x", pady=2)
                used = 0
            factory(row, text).pack(side="left", padx=(0, 6))
            used += estimate

    def empty_state(self, parent, title, subtitle, action=None):
        frame = self.panel(parent)
        frame.pack(fill="x", pady=14)
        self.label(frame, title, 17, "bold", "text").pack(pady=(34, 4))
        ctk.CTkLabel(frame, text=subtitle, font=font(12), text_color=self.p("muted"), wraplength=520,
                     justify="center").pack(pady=(0, 18 if action else 34), padx=24)
        if action:
            self.button(frame, action[0], action[1], "primary", height=36).pack(pady=(0, 30))

    def toast(self, text: str, action=None, duration: int = 5000, sticky: bool = False):
        self.hide_toast()
        pal = self.pal
        frame = ctk.CTkFrame(self.shell, fg_color=pal["raised"], corner_radius=12, border_width=1,
                             border_color=pal["line"])
        label = ctk.CTkLabel(frame, text=ellipsis(text, 130), font=font(12), text_color=pal["text"])
        label.pack(side="left", padx=(16, 6 if action else 16), pady=11)
        if action:
            name, callback = action
            ctk.CTkButton(
                frame, text=name, width=max(48, len(name) * 8 + 20), height=28, corner_radius=7,
                fg_color="transparent", hover_color=pal["hover"], text_color=pal["accent"],
                font=font(12, "bold"), command=lambda: (self.hide_toast(), callback()),
            ).pack(side="left", padx=(0, 8))
        frame.place(relx=0.5, rely=1.0, y=-(84 if self.bulk_bar is not None else 24), anchor="s")
        frame.lift()
        self.toast_frame, self.toast_label, self.toast_sticky = frame, label, sticky
        if duration and not sticky:
            self.toast_job = self.after(duration, self.hide_toast)

    def progress_toast(self, text: str):
        if self.toast_frame is not None and self.toast_sticky and self.toast_label is not None:
            try:
                self.toast_label.configure(text=text)
                return
            except Exception:
                pass
        self.toast(text, duration=0, sticky=True)

    def hide_toast(self):
        if self.toast_job:
            try:
                self.after_cancel(self.toast_job)
            except Exception:
                pass
            self.toast_job = None
        if self.toast_frame is not None:
            try:
                self.toast_frame.destroy()
            except Exception:
                pass
        self.toast_frame = self.toast_label = None
        self.toast_sticky = False

    def clear_prompt(self):
        if self.prompt_box is not None:
            try:
                self.prompt_box.destroy()
            except Exception:
                pass
            self.prompt_box = None
        try:
            self.prompt_host.grid_remove()
        except Exception:
            pass

    def open_prompt(self):
        self.clear_prompt()
        self.prompt_host.grid()
        box = ctk.CTkFrame(self.prompt_host, fg_color=self.p("panel"), corner_radius=12)
        box.pack(fill="x")
        self.prompt_box = box
        return box

    def show_prompt(self, title: str, fields: list[tuple[str, str]], submit_text: str, on_submit: Callable[[list[str]], Any]):
        box = self.open_prompt()
        self.label(box, title, 13, "bold", "text").pack(anchor="w", padx=18, pady=(14, 0))
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(8, 14))
        entries = []
        for initial, placeholder in fields:
            field = self.entry(row, placeholder)
            field.pack(side="left", fill="x", expand=True, padx=4)
            if initial:
                field.insert(0, initial)
            entries.append(field)
        error = ctk.CTkLabel(box, text="", font=font(11), text_color=self.p("danger"), anchor="w")

        def submit(_event=None):
            try:
                on_submit([field.get() for field in entries])
                self.clear_prompt()
            except Exception as exc:
                error.configure(text=str(exc))
                error.pack(anchor="w", padx=18, pady=(0, 12), before=row)

        self.button(row, submit_text, submit, "primary").pack(side="left", padx=(8, 2))
        self.button(row, "Cancel", self.clear_prompt, "ghost").pack(side="left", padx=2)
        for field in entries:
            field.bind("<Return>", submit)
        entries[0].focus_set()

    def show_confirm(self, message: str, confirm_text: str, on_confirm: Callable[[], None], danger: bool = True):
        box = self.open_prompt()
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=14)
        ctk.CTkLabel(row, text=message, font=font(13), text_color=self.p("text"), anchor="w",
                     justify="left", wraplength=520).pack(side="left", fill="x", expand=True)

        def confirm():
            self.clear_prompt()
            on_confirm()

        self.button(row, "Cancel", self.clear_prompt, "ghost").pack(side="right", padx=(6, 0))
        self.button(row, confirm_text, confirm, "danger" if danger else "primary").pack(side="right")

    def open_import_bar(self, default: Path | None = None):
        if self.busy:
            self.toast("Another task is still running.")
            return
        projects = self.store.project_dirs()
        if not projects:
            self.toast("Create a project first, then import files into it.")
            self.prompt_new_project()
            return
        names = [p.name for p in projects]
        choice = names[0]
        last = self.store.config.get("last_project")
        if last in names:
            choice = last
        if default is not None and default.name in names:
            choice = default.name
        elif self.view == "project" and self.view_arg is not None and self.view_arg.name in names:
            choice = self.view_arg.name
        box = self.open_prompt()
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=14)
        self.label(row, "Import into", 13, "bold", "text").pack(side="left", padx=(0, 10))
        variable = tk.StringVar(master=self, value=choice)
        self.option_menu(row, names, width=230, variable=variable).pack(side="left")

        def pick_files():
            target = PROJECTS_DIR / variable.get()
            self.clear_prompt()
            self.import_files_dialog(target)

        def pick_folder():
            target = PROJECTS_DIR / variable.get()
            self.clear_prompt()
            self.import_folder_dialog(target)

        self.button(row, "Cancel", self.clear_prompt, "ghost").pack(side="right")
        self.button(row, "Folder…", pick_folder, "soft").pack(side="right", padx=6)
        self.button(row, "Files…", pick_files, "primary").pack(side="right")

    def show_welcome(self):
        pal = self.pal
        for child in self.body.winfo_children():
            child.destroy()
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_rowconfigure(0, weight=1)
        wrap = ctk.CTkFrame(self.body, fg_color="transparent")
        wrap.grid(row=0, column=0)
        ctk.CTkLabel(wrap, text="Welcome to FileContain", font=font(36, "bold"), text_color=pal["text"]).pack()
        ctk.CTkLabel(
            wrap, text="A calm home for your project files.\nTwo quick questions and you're in.",
            font=font(14), text_color=pal["muted"], justify="center",
        ).pack(pady=(10, 36))
        self.label(wrap, "WHAT SHOULD WE CALL YOU?", 10, "bold").pack(anchor="w")
        name = self.entry(wrap, "Your name", height=44, width=380)
        name.configure(font=font(15))
        name.pack(pady=(8, 20))
        if self.pending_name:
            name.insert(0, self.pending_name)
        self.label(wrap, "THEME", 10, "bold").pack(anchor="w")

        def change_theme(choice):
            self.pending_name = name.get()
            self.apply_theme(choice.lower())

        theme = self.segmented(wrap, ["Dark", "Light"], change_theme, self.theme_name.capitalize(), 380)
        theme.pack(pady=(8, 26))
        theme.configure(height=36)

        def finish(_event=None):
            value = name.get().strip()
            if not value:
                name.configure(border_color=pal["danger"])
                name.focus_set()
                return
            self.pending_name = ""
            self.store.set(user_name=value[:32], onboarded=True)
            self.build_workspace()
            self.navigate("home")

        self.button(wrap, "Continue", finish, "primary", width=380, height=44, size=14).pack()
        name.bind("<Return>", finish)
        name.focus_set()

    def apply_theme(self, name: str):
        if name not in THEMES or name == self.theme_name:
            return
        self.theme_name = name
        self.pal = THEMES[name]
        self.store.set(theme=name)
        ctk.set_appearance_mode(self.pal["mode"])
        self.build_ui()

    def build_workspace(self):
        pal = self.pal
        for child in self.body.winfo_children():
            child.destroy()
        self.body.grid_columnconfigure(0, weight=0)
        self.body.grid_columnconfigure(1, weight=1)
        self.body.grid_columnconfigure(2, weight=0)
        self.body.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self.body, width=236, corner_radius=0, fg_color=pal["side"])
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.pack_propagate(False)
        top = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(18, 10))
        self.button(top, "New project", self.prompt_new_project, "primary", height=38, size=13).pack(fill="x")
        self.nav_buttons = {}
        nav = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav.pack(fill="x", padx=10)
        for key, text in (("home", "Home"), ("projects", "Projects"), ("library", "Library"),
                          ("starred", "Starred"), ("tags", "Tags"), ("trash", "Trash")):
            self.nav_buttons[key] = self.nav_button(nav, text, lambda k=key: self.navigate(k))
        self.label(self.sidebar, "PROJECTS", 10, "bold").pack(anchor="w", padx=24, pady=(20, 6))

        bottom = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", padx=10, pady=(4, 14))
        self.nav_buttons["settings"] = self.nav_button(bottom, "Settings", lambda: self.navigate("settings"))
        name = self.store.config.get("user_name", "").strip()
        self.label(bottom, f"{name}  ·  v{APP_VERSION}" if name else f"v{APP_VERSION}", 11).pack(anchor="w", padx=16, pady=(8, 0))

        self.project_list = ctk.CTkScrollableFrame(
            self.sidebar, fg_color="transparent", corner_radius=0,
            scrollbar_button_color=pal["line"], scrollbar_button_hover_color=pal["muted"],
        )
        self.project_list.pack(fill="both", expand=True, padx=(10, 4))

        self.main = ctk.CTkFrame(self.body, fg_color=pal["bg"], corner_radius=0)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(2, weight=1)
        self.main.grid_columnconfigure(0, weight=1)
        self.header = ctk.CTkFrame(self.main, fg_color="transparent")
        self.header.grid(row=0, column=0, sticky="ew", padx=32, pady=(22, 8))
        self.prompt_host = ctk.CTkFrame(self.main, fg_color="transparent")
        self.prompt_host.grid(row=1, column=0, sticky="ew", padx=32, pady=(4, 8))
        self.prompt_host.grid_remove()
        self.content = ctk.CTkScrollableFrame(
            self.main, fg_color="transparent", corner_radius=0,
            scrollbar_button_color=pal["line"], scrollbar_button_hover_color=pal["muted"],
        )
        self.content.grid(row=2, column=0, sticky="nsew", padx=(32, 18), pady=(0, 8))
        self.main.bind("<Configure>", self.on_main_configure)

        self.inspector = ctk.CTkFrame(self.body, width=344, corner_radius=0, fg_color=pal["side"])
        self.inspector.grid(row=0, column=2, sticky="nsew")
        self.inspector.pack_propagate(False)
        head = ctk.CTkFrame(self.inspector, fg_color="transparent")
        head.pack(fill="x", padx=(20, 10), pady=(16, 0))
        self.label(head, "DETAILS", 10, "bold").pack(side="left")
        self.button(head, "×", lambda: self.set_selection([]), "ghost", width=30, height=28, size=15).pack(side="right")
        self.inspector_scroll = ctk.CTkScrollableFrame(
            self.inspector, fg_color="transparent", corner_radius=0,
            scrollbar_button_color=pal["line"], scrollbar_button_hover_color=pal["muted"],
        )
        self.inspector_scroll.pack(fill="both", expand=True, padx=(12, 10), pady=(6, 10))
        self.inspector.grid_remove()
        self.inspector_key = None
        self.comment_box = None
        self.refresh_sidebar()

    def nav_button(self, parent, text, command):
        button = ctk.CTkButton(
            parent, text=text, command=command, anchor="w", height=34, corner_radius=8, border_spacing=14,
            fg_color="transparent", hover_color=self.p("hover"), text_color=self.p("muted"), font=font(13),
        )
        button.pack(fill="x", padx=4, pady=1)
        return button

    def refresh_sidebar(self):
        for child in self.project_list.winfo_children():
            child.destroy()
        self.project_buttons = {}
        projects = self.store.project_dirs()
        if not projects:
            self.label(self.project_list, "No projects yet", 11).pack(anchor="w", padx=14, pady=4)
        for folder in projects:
            button = ctk.CTkButton(
                self.project_list, text=ellipsis(folder.name, 24), anchor="w", height=30, corner_radius=8,
                border_spacing=14, fg_color="transparent", hover_color=self.p("hover"),
                text_color=self.p("muted"), font=font(12), command=lambda f=folder: self.open_project(f),
            )
            button.pack(fill="x", padx=2, pady=1)
            self.project_buttons[folder.name] = button
        self.highlight_nav()

    def highlight_nav(self):
        active = "tags" if self.view == "tag" else self.view
        for key, button in self.nav_buttons.items():
            on = key == active and not self.search_text()
            button.configure(fg_color=self.p("raised") if on else "transparent",
                             text_color=self.p("text") if on else self.p("muted"))
        current = self.view_arg.name if self.view == "project" and self.view_arg is not None else None
        for name, button in self.project_buttons.items():
            on = name == current and not self.search_text()
            button.configure(fg_color=self.p("raised") if on else "transparent",
                             text_color=self.p("text") if on else self.p("muted"))

    def set_header(self, title: str, subtitle: str = "", actions: list | None = None):
        for child in self.header.winfo_children():
            child.destroy()
        left = ctk.CTkFrame(self.header, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True)
        self.label(left, ellipsis(title, 46), 26, "bold", "text").pack(anchor="w")
        if subtitle:
            self.label(left, ellipsis(subtitle, 110), 12).pack(anchor="w", pady=(3, 0))
        right = ctk.CTkFrame(self.header, fg_color="transparent", width=1, height=1)
        right.pack(side="right", anchor="n", pady=(4, 0))
        for text, command, kind in actions or []:
            self.button(right, text, command, kind).pack(side="left", padx=(8, 0))

    def clear_content(self):
        for child in self.content.winfo_children():
            child.destroy()
        try:
            self.content._parent_canvas.yview_moveto(0)
        except Exception:
            pass

    def on_main_configure(self, _event):
        if self.resize_job:
            try:
                self.after_cancel(self.resize_job)
            except Exception:
                pass
        self.resize_job = self.after(200, self.after_resize)

    def after_resize(self):
        self.resize_job = None
        if self.collection_active and self.store.config.get("layout") == "grid":
            if self.compute_cols() != self.grid_cols:
                self.draw_collection()

    def compute_cols(self) -> int:
        width = self.main.winfo_width()
        if width < 300:
            width = 900
        return max(2, (width - 60) // 200)

    def navigate(self, view: str, arg=None):
        self.flush_comment()
        if (view, arg) != (self.view, self.view_arg):
            self.category_filter = "All"
            self.tag_filter = None
        self.view, self.view_arg = view, arg
        self.composer_key = None
        if self.search_entry is not None:
            self.search_entry.delete(0, "end")
        self.set_selection([], refresh=False)
        self.close_inspector()
        self.hide_bulk()
        self.render()

    def open_project(self, folder: Path):
        self.store.set(last_project=folder.name)
        self.navigate("project", folder)

    def render(self):
        self.flush_comment()
        self.clear_prompt()
        self.collection_active = False
        self.collection_projects = []
        self.items_by_key = {}
        self.flat_keys = []
        self.row_refs = {}
        query = self.search_text()
        view = self.view
        if view == "project" and (self.view_arg is None or not Path(self.view_arg).exists()):
            self.view, self.view_arg, view = "projects", None, "projects"
        if query:
            self.show_results(query)
        elif view == "home":
            self.show_home()
        elif view == "projects":
            self.show_projects()
        elif view == "project":
            self.show_project(self.view_arg)
        elif view == "library":
            self.show_library()
        elif view == "starred":
            self.show_starred()
        elif view == "tags":
            self.show_tags()
        elif view == "tag":
            self.show_tag(self.view_arg)
        elif view == "trash":
            self.show_trash()
        elif view == "settings":
            self.show_settings()
        self.highlight_nav()
        self.sync_selection()

    def sync_selection(self):
        valid = [k for k in self.selection if k in self.items_by_key]
        if valid != self.selection:
            self.selection = valid
            self.refresh_selection_ui()

    def show_home(self):
        projects = self.store.project_dirs()
        records = self.store.all_records()
        total = sum(int(r.get("size", 0) or 0) for _, r in records)
        name = self.store.config.get("user_name", "").strip()
        title = f"Welcome back, {name}" if name else "Welcome back"
        subtitle = f"{plural(len(projects), 'project')}  ·  {plural(len(records), 'file')}  ·  {human_size(total)}"
        self.set_header(title, subtitle, [("New project", self.prompt_new_project, "primary")])
        self.clear_content()
        if not projects:
            self.empty_state(
                self.content, "Start your first project",
                "Projects keep related files together. Import, tag, preview and export them as a ZIP.",
                ("Create project", self.prompt_new_project),
            )
            return
        self.section(self.content, "Projects", pady=(8, 6))
        width = self.main.winfo_width()
        cols = 3 if width < 300 or width >= 980 else 2
        grid = ctk.CTkFrame(self.content, fg_color="transparent")
        grid.pack(fill="x")
        metas = {f: self.store.read_project(f) for f in projects}
        recent = sorted(projects, key=lambda f: metas[f]["updated_at"], reverse=True)[:6]
        for index, folder in enumerate(recent):
            self.project_card(grid, folder, metas[folder], index, cols)
        if len(projects) > len(recent):
            self.button(self.content, f"View all {len(projects)} projects", lambda: self.navigate("projects"), "ghost").pack(anchor="w", pady=(6, 0))
        recents = sorted(records, key=lambda x: x[1].get("imported_at", ""), reverse=True)[:8]
        if recents:
            self.section(self.content, "Recently added")
            self.show_project_names = True
            self.items_by_key = {(f.name, r["id"]): (f, r) for f, r in recents}
            self.flat_keys = list(self.items_by_key)
            holder = ctk.CTkFrame(self.content, fg_color="transparent")
            holder.pack(fill="x")
            for folder, record in recents:
                self.build_row(holder, folder, record)
        ctk.CTkFrame(self.content, height=70, fg_color="transparent").pack()

    def project_card(self, parent, folder: Path, meta: dict, index: int, cols: int):
        card = ctk.CTkFrame(parent, fg_color=self.p("panel"), corner_radius=12)
        card.grid(row=index // cols, column=index % cols, sticky="nsew", padx=5, pady=5)
        parent.grid_columnconfigure(index % cols, weight=1, uniform="cards")
        self.label(card, ellipsis(folder.name, 30), 15, "bold", "text").pack(anchor="w", padx=18, pady=(16, 0))
        self.label(card, ellipsis(meta.get("description") or "No description", 52), 12).pack(anchor="w", padx=18, pady=(4, 0))
        stats = f"{plural(len(meta['files']), 'file')}  ·  {human_size(self.store.project_size(meta))}"
        self.label(card, stats, 11).pack(anchor="w", padx=18, pady=(12, 16))
        bind_tree(card, "<Button-1>", lambda _e, f=folder: self.open_project(f))
        self.hover_frame(card, lambda: self.p("panel"), lambda: self.p("raised"))

    def show_projects(self):
        projects = self.store.project_dirs()
        self.set_header("Projects", plural(len(projects), "project"),
                        [("Import ZIP", self.import_zip_dialog, "soft"),
                         ("New project", self.prompt_new_project, "primary")])
        self.clear_content()
        if not projects:
            self.empty_state(self.content, "No projects yet",
                             "Create one, or import a ZIP that someone sent you from FileContain.",
                             ("Create project", self.prompt_new_project))
            return
        for folder in projects:
            self.project_row(folder)

    def project_row(self, folder: Path):
        meta = self.store.read_project(folder)
        card = self.panel(self.content)
        card.pack(fill="x", pady=4)
        card.grid_columnconfigure(0, weight=1)
        info = ctk.CTkFrame(card, fg_color="transparent")
        info.grid(row=0, column=0, sticky="w", padx=18, pady=14)
        self.label(info, ellipsis(folder.name, 44), 15, "bold", "text").pack(anchor="w")
        self.label(info, ellipsis(meta.get("description") or "No description", 90), 12).pack(anchor="w", pady=(3, 4))
        stats = f"{plural(len(meta['files']), 'file')}  ·  {human_size(self.store.project_size(meta))}  ·  Created {fmt_date(meta['created_at'])}"
        self.label(info, stats, 11).pack(anchor="w")
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=0, column=1, padx=12)
        self.button(actions, "Open", lambda f=folder: self.open_project(f), "soft", width=70).pack(side="left", padx=3)
        self.button(actions, "Export ZIP", lambda f=folder: self.export_project(f), "soft", width=96).pack(side="left", padx=3)
        self.button(actions, "•••", lambda f=folder: self.project_menu(f), "ghost", width=40).pack(side="left", padx=3)
        bind_tree(info, "<Button-1>", lambda _e, f=folder: self.open_project(f))

    def show_project(self, folder: Path):
        meta = self.store.read_project(folder)
        items = [(folder, r) for r in meta["files"]]
        subtitle = f"{plural(len(items), 'file')}  ·  {human_size(self.store.project_size(meta))}"
        if meta.get("description"):
            subtitle = f"{meta['description']}  ·  {subtitle}"
        self.show_project_names = False
        self.show_collection(
            folder.name, subtitle, items,
            [("•••", lambda: self.project_menu(folder), "ghost"),
             ("Export ZIP", lambda: self.export_project(folder), "soft"),
             ("Import", lambda: self.import_files_dialog(folder), "primary")],
            ("This project is empty", "Import files or a whole folder. Your originals are never touched.",
             ("Import files", lambda: self.import_files_dialog(folder))),
        )

    def show_library(self):
        items = self.store.all_records()
        self.show_project_names = True
        self.show_collection(
            "Library", f"{plural(len(items), 'file')} across all projects", items,
            [],
            ("Your library is empty", "Create a project and import some files to see them here.",
             ("New project", self.prompt_new_project)),
        )

    def show_starred(self):
        items = [(f, r) for f, r in self.store.all_records() if r["favorite"]]
        self.show_project_names = True
        self.show_collection(
            "Starred", plural(len(items), "starred file"), items, [],
            ("Nothing starred yet", "Click the star on any file to keep it close.", None),
        )

    def show_tag(self, tag: str):
        items = [(f, r) for f, r in self.store.all_records() if tag in r["tags"]]
        self.show_project_names = True
        self.show_collection(
            f"#{tag}", plural(len(items), "file"), items,
            [("All tags", lambda: self.navigate("tags"), "soft")],
            ("No files with this tag", "Tag a file from the details panel.", None),
        )

    def show_tags(self):
        counts = self.store.all_tags()
        self.set_header("Tags", plural(len(counts), "tag"))
        self.clear_content()
        if not counts:
            self.empty_state(self.content, "No tags yet",
                             "Select any file and add tags in the details panel. Search them with #tag.")
            return
        width = max(400, self.main.winfo_width() - 90)
        labels = [f"#{tag}  {count}" for tag, count in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]
        tags = [tag for tag, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]
        lookup = dict(zip(labels, tags))
        self.flow(self.content, labels,
                  lambda parent, text: self.chip(parent, text, False, lambda t=lookup[text]: self.navigate("tag", t), height=34),
                  width)

    def show_results(self, query: str):
        tokens = query.casefold().split()
        wanted_tags, words = [], []
        for token in tokens:
            if token.startswith("tag:") and len(token) > 4:
                wanted_tags.append(norm_tag(token[4:]))
            elif token.startswith("#") and len(token) > 1:
                wanted_tags.append(norm_tag(token[1:]))
            else:
                words.append(token)
        items = []
        for folder, rec in self.store.all_records():
            haystack = " ".join([folder.name, rec["name"], rec.get("original_name", ""), rec["category"],
                                 " ".join(n["text"] for n in rec.get("notes", [])), " ".join(rec["tags"])]).casefold()
            if all(w in haystack for w in words) and all(t in rec["tags"] for t in wanted_tags):
                items.append((folder, rec))
        matches = []
        if words and not wanted_tags:
            matches = [f for f in self.store.project_dirs() if all(w in f.name.casefold() for w in words)]
        self.show_project_names = True
        self.collection_projects = matches
        self.show_collection(
            "Search", f"{plural(len(items), 'file')} for “{ellipsis(query, 40)}”", items, [],
            ("No matches", "Try a filename, a project, a note, or #tag.", None),
        )

    def show_settings(self):
        self.set_header("Settings", "Everything is saved locally next to the app.")
        self.clear_content()
        config = self.store.config

        def card(title):
            self.section(self.content, title, pady=(14, 6))
            frame = self.panel(self.content)
            frame.pack(fill="x")
            return frame

        def row(frame, title, description=""):
            line = ctk.CTkFrame(frame, fg_color="transparent")
            line.pack(fill="x", padx=18, pady=12)
            left = ctk.CTkFrame(line, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True)
            self.label(left, title, 13, "bold", "text").pack(anchor="w")
            if description:
                self.label(left, description, 11).pack(anchor="w", pady=(2, 0))
            right = ctk.CTkFrame(line, fg_color="transparent", width=1, height=1)
            right.pack(side="right")
            return right

        profile = card("Profile")
        right = row(profile, "Your name", "Used for the greeting on the home screen.")
        name_entry = self.entry(right, "Your name", width=200)
        name_entry.insert(0, config.get("user_name", ""))
        name_entry.pack(side="left", padx=(0, 8))

        def save_name(_event=None):
            value = name_entry.get().strip()
            if not value:
                self.toast("Enter a name first.")
                return
            self.store.set(user_name=value[:32])
            self.build_workspace()
            self.render()
            self.toast("Name updated.")

        self.button(right, "Save", save_name, "primary", width=70).pack(side="left")
        name_entry.bind("<Return>", save_name)

        look = card("Appearance")
        right = row(look, "Theme", "Applies instantly.")
        self.segmented(right, ["Dark", "Light"], lambda v: self.apply_theme(v.lower()),
                       self.theme_name.capitalize(), 170).pack()

        exports = card("Exports")
        right = row(exports, "Include tags and notes", "Keeps tags, notes and dates inside the ZIP so nothing is lost on another PC. Leave on.")
        switch = ctk.CTkSwitch(right, text="", width=44, progress_color=self.p("accent"),
                               button_color=self.p("text"), button_hover_color=self.p("text"),
                               fg_color=self.p("raised"),
                               command=lambda: self.store.set(export_manifest=bool(switch.get())))
        switch.pack()
        if config.get("export_manifest", True):
            switch.select()

        storage = card("Storage")
        right = row(storage, "Data folder", ellipsis(str(BASE_DIR), 70))
        self.button(right, "Open", lambda: self.open_path(BASE_DIR), "soft", width=70).pack()
        right = row(storage, "Back up everything", "Exports every project into a single ZIP.")
        self.button(right, "Export all", self.export_all, "soft", width=90).pack()
        right = row(storage, "Trash", f"{human_size(self.store.trash_size())} in deleted files and projects.")
        self.button(right, "Empty trash", self.confirm_empty_trash, "quiet_danger", width=100).pack()

        about = card("About")
        right = row(about, f"{APP_NAME} {APP_VERSION}", "Ctrl+F search  ·  Ctrl+N new project  ·  Ctrl+I import  ·  Space quick look  ·  Esc close")
        row(about, "PDF viewer", "Ready." if PDF_OK else "Needs PyMuPDF:  py -m pip install pymupdf  (then rebuild with build.bat)")
        ctk.CTkFrame(self.content, height=40, fg_color="transparent").pack()

    def show_collection(self, title: str, subtitle: str, items: list, actions: list, empty: tuple):
        self.set_header(title, subtitle, actions)
        self.collection_items = items
        self.collection_empty = empty
        self.draw_collection()

    def sort_items(self, items: list) -> list:
        key = self.store.config.get("sort", "date")
        reverse = bool(self.store.config.get("sort_desc", True))
        if key == "name":
            function = lambda it: it[1]["name"].casefold()
        elif key == "size":
            function = lambda it: int(it[1].get("size", 0) or 0)
        elif key == "type":
            function = lambda it: (it[1]["category"], it[1]["name"].casefold())
        else:
            function = lambda it: it[1].get("imported_at", "")
        return sorted(items, key=function, reverse=reverse)

    def draw_collection(self):
        self.clear_content()
        self.collection_active = True
        self.row_refs = {}
        items = self.collection_items
        self.items_by_key = {(f.name, r["id"]): (f, r) for f, r in items}
        self.flat_keys = []
        if getattr(self, "collection_projects", None):
            line = ctk.CTkFrame(self.content, fg_color="transparent")
            line.pack(fill="x", pady=(0, 8))
            self.label(line, "Projects", 11).pack(side="left", padx=(2, 8))
            for folder in self.collection_projects[:6]:
                self.chip(line, folder.name, False, lambda f=folder: self.open_project(f)).pack(side="left", padx=(0, 5))
        if not items:
            title, sub, action = self.collection_empty
            self.empty_state(self.content, title, sub, action)
            return
        present = [c for c in CATEGORY_ORDER if any(r["category"] == c for _, r in items)]
        if self.category_filter != "All" and self.category_filter not in present:
            self.category_filter = "All"
        tags = Counter(t for _, r in items for t in r["tags"])
        if self.tag_filter and self.tag_filter not in tags:
            self.tag_filter = None

        bar = ctk.CTkFrame(self.content, fg_color="transparent")
        bar.pack(fill="x", pady=(2, 8))
        left = ctk.CTkFrame(bar, fg_color="transparent", width=1, height=1)
        left.pack(side="left")
        if len(present) > 1:
            for name in ["All"] + present:
                self.chip(left, name, self.category_filter == name,
                          lambda n=name: self.set_category(n)).pack(side="left", padx=(0, 5))
        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.pack(side="right")
        current_sort = next((label for label, value in SORTS.items() if value == self.store.config.get("sort", "date")), "Date added")
        menu = self.option_menu(right, list(SORTS), self.set_sort, 118)
        menu.set(current_sort)
        menu.pack(side="left", padx=(0, 5))
        self.button(right, "↓" if self.store.config.get("sort_desc", True) else "↑", self.toggle_sort_direction,
                    "soft", width=34, height=30, size=13).pack(side="left", padx=(0, 8))
        layout = self.store.config.get("layout", "list")
        self.segmented(right, ["List", "Grid"], self.set_layout, "Grid" if layout == "grid" else "List", 112).pack(side="left")

        if tags and self.view != "tag":
            tag_row = ctk.CTkFrame(self.content, fg_color="transparent")
            tag_row.pack(fill="x", pady=(0, 8))
            self.label(tag_row, "Tags", 11).pack(side="left", padx=(2, 8))
            for tag, count in tags.most_common(8):
                self.chip(tag_row, f"#{tag}  {count}", self.tag_filter == tag,
                          lambda t=tag: self.set_tag_filter(t)).pack(side="left", padx=(0, 5))

        filtered = [
            (f, r) for f, r in items
            if (self.category_filter == "All" or r["category"] == self.category_filter)
            and (not self.tag_filter or self.tag_filter in r["tags"])
        ]
        filtered = self.sort_items(filtered)
        self.filtered_items = filtered
        self.flat_keys = [(f.name, r["id"]) for f, r in filtered]
        if not filtered:
            self.label(self.content, "No files match these filters.", 13).pack(anchor="w", pady=(18, 6))
            self.button(self.content, "Clear filters", self.clear_filters, "soft").pack(anchor="w")
            return
        self.list_container = ctk.CTkFrame(self.content, fg_color="transparent")
        self.list_container.pack(fill="x")
        self.more_holder = ctk.CTkFrame(self.content, fg_color="transparent", height=1)
        self.more_holder.pack(fill="x", pady=(8, 0))
        ctk.CTkFrame(self.content, height=80, fg_color="transparent").pack()
        self.grid_cols = self.compute_cols()
        self.shown = 0
        self.append_items()

    def append_items(self):
        self.build_token += 1
        start = self.shown
        end = min(len(self.filtered_items), start + self.page_size)
        self.shown = end
        for child in self.more_holder.winfo_children():
            child.destroy()
        self.build_chunk(self.build_token, start, end)

    def build_chunk(self, token: int, index: int, end: int):
        if token != self.build_token or not self.collection_active:
            return
        items = self.filtered_items
        grid = self.store.config.get("layout", "list") == "grid"
        stop = min(end, index + 6)
        try:
            for position in range(index, stop):
                folder, record = items[position]
                if grid:
                    self.build_card(self.list_container, folder, record, position)
                else:
                    self.build_row(self.list_container, folder, record)
        except Exception:
            return
        if stop < end:
            self.after(6, lambda: self.build_chunk(token, stop, end))
        elif end < len(items):
            self.button(self.more_holder, f"Show more  ({len(items) - end} left)", self.append_items, "soft").pack(anchor="w")

    def set_category(self, name: str):
        self.category_filter = name
        self.draw_collection()

    def set_tag_filter(self, tag: str):
        self.tag_filter = None if self.tag_filter == tag else tag
        self.draw_collection()

    def clear_filters(self):
        self.category_filter, self.tag_filter = "All", None
        self.draw_collection()

    def set_sort(self, label: str):
        self.store.set(sort=SORTS.get(label, "date"))
        self.draw_collection()

    def toggle_sort_direction(self):
        self.store.set(sort_desc=not self.store.config.get("sort_desc", True))
        self.draw_collection()

    def set_layout(self, value: str):
        self.store.set(layout=value.lower())
        self.draw_collection()

    def meta_text(self, folder: Path, rec: dict, with_project: bool) -> str:
        bits = []
        if with_project:
            bits.append(folder.name)
        bits += [rec["category"], human_size(rec.get("size", 0))]
        tags = rec["tags"]
        if tags:
            bits.append(" ".join("#" + t for t in tags[:3]) + (f" +{len(tags) - 3}" if len(tags) > 3 else ""))
        if not (folder / rec["relative_path"]).exists():
            bits.append("Missing")
        return ellipsis("  ·  ".join(bits), 120)

    def item_color(self, key) -> str:
        if key in self.selection:
            return self.p("accent_soft")
        ref = self.row_refs.get(key)
        return self.p("panel") if ref and ref["kind"] == "card" else "transparent"

    def item_hover_color(self, key) -> str:
        if key in self.selection:
            return self.p("accent_soft")
        ref = self.row_refs.get(key)
        return self.p("raised") if ref and ref["kind"] == "card" else self.p("hover")

    def thumb_label(self, parent, folder: Path, rec: dict, size: tuple[int, int], radius: int = 9):
        label = ctk.CTkLabel(
            parent, text=ext_badge(rec), width=size[0], height=size[1], corner_radius=radius,
            fg_color=self.p("raised"), text_color=CATEGORY_COLORS.get(rec["category"], self.p("muted")),
            font=font(10, "bold"),
        )
        if can_preview_image(rec.get("extension", "")) and rec.get("extension") != ".pdf":
            self.previews.request(folder / rec["relative_path"], size, True, label)
        return label

    def build_row(self, parent, folder: Path, rec: dict):
        key = (folder.name, rec["id"])
        row = ctk.CTkFrame(parent, fg_color="transparent", corner_radius=10)
        row.pack(fill="x", pady=1)
        row.grid_columnconfigure(1, weight=1)
        thumb = self.thumb_label(row, folder, rec, (44, 44))
        thumb.grid(row=0, column=0, rowspan=2, padx=(10, 12), pady=8)
        name = ctk.CTkLabel(row, text=ellipsis(rec["name"], 70), font=font(13, "bold"), text_color=self.p("text"), anchor="w")
        name.grid(row=0, column=1, sticky="sw", pady=(8, 0))
        meta = ctk.CTkLabel(row, text=self.meta_text(folder, rec, self.show_project_names), font=font(11),
                            text_color=self.p("muted"), anchor="w")
        meta.grid(row=1, column=1, sticky="nw", pady=(0, 8))
        date = ctk.CTkLabel(row, text=fmt_date(rec.get("imported_at", "")), font=font(11), text_color=self.p("muted"))
        date.grid(row=0, column=3, rowspan=2, padx=(10, 6))
        star = ctk.CTkLabel(row, text="★" if rec["favorite"] else "☆", width=30, font=font(16),
                            text_color=self.p("accent") if rec["favorite"] else self.p("muted"))
        star.grid(row=0, column=4, rowspan=2, padx=(0, 2))
        plus = ctk.CTkLabel(row, text="+", width=26, font=font(18), text_color=self.p("muted"))
        plus.grid(row=0, column=5, rowspan=2, padx=(0, 2))
        dots = ctk.CTkLabel(row, text="⋯", width=26, font=font(18), text_color=self.p("muted"))
        dots.grid(row=0, column=6, rowspan=2, padx=(0, 2))
        remove = ctk.CTkLabel(row, text="×", width=26, font=font(17), text_color=self.p("muted"))
        remove.grid(row=0, column=7, rowspan=2, padx=(0, 10))
        self.row_refs[key] = {"kind": "row", "frame": row, "name": name, "meta": meta, "star": star, "thread": None, "badge": None}
        row.configure(fg_color=self.item_color(key))
        self.wire_item(key, row, [row, thumb, name, meta, date], star, plus, dots, remove)
        self.refresh_thread(key, rec)
        self.refresh_badge(key, rec)

    def build_card(self, parent, folder: Path, rec: dict, index: int):
        key = (folder.name, rec["id"])
        cols = self.grid_cols
        card = ctk.CTkFrame(parent, fg_color=self.p("panel"), corner_radius=12)
        card.grid(row=index // cols, column=index % cols, sticky="nsew", padx=5, pady=5)
        parent.grid_columnconfigure(index % cols, weight=1, uniform="grid")
        thumb = self.thumb_label(card, folder, rec, (176, 116), 8)
        thumb.pack(fill="x", padx=8, pady=(8, 6))
        title = ("★ " if rec["favorite"] else "") + ellipsis(rec["name"], 24)
        name = ctk.CTkLabel(card, text=title, font=font(12, "bold"), text_color=self.p("text"), anchor="w")
        name.pack(fill="x", padx=12)
        bottom = ctk.CTkFrame(card, fg_color="transparent")
        bottom.pack(fill="x", padx=(12, 8), pady=(0, 8))
        meta = ctk.CTkLabel(bottom, text=f"{rec['category']}  ·  {human_size(rec.get('size', 0))}", font=font(11),
                            text_color=self.p("muted"), anchor="w")
        meta.pack(side="left")
        remove = ctk.CTkLabel(bottom, text="×", width=24, font=font(17), text_color=self.p("muted"))
        remove.pack(side="right")
        dots = ctk.CTkLabel(bottom, text="⋯", width=24, font=font(18), text_color=self.p("muted"))
        dots.pack(side="right")
        plus = ctk.CTkLabel(bottom, text="+", width=24, font=font(18), text_color=self.p("muted"))
        plus.pack(side="right")
        self.row_refs[key] = {"kind": "card", "frame": card, "name": name, "meta": meta, "star": None, "thread": None, "badge": None, "bottom": bottom}
        card.configure(fg_color=self.item_color(key))
        self.wire_item(key, card, [card, thumb, name, meta, bottom], None, plus, dots, remove)
        self.refresh_thread(key, rec)
        self.refresh_badge(key, rec)

    def wire_item(self, key, frame, widgets: list, star, plus=None, dots=None, remove=None):
        for widget in widgets:
            widget.bind("<Button-1>", lambda e, k=key: self.on_item_click(e, k), add="+")
            widget.bind("<Double-Button-1>", lambda e, k=key: self.open_item(k), add="+")
        if star is not None:
            star.bind("<Button-1>", lambda e, k=key: self.toggle_star(k), add="+")
        for button, action, hot in ((plus, lambda e, k=key: self.toggle_composer(k), "accent"),
                                    (dots, lambda e, k=key: self.open_details(k), "text")):
            if button is None:
                continue
            button.bind("<Button-1>", action, add="+")
            button.bind("<Enter>", lambda e, b=button, c=hot: b.configure(text_color=self.p(c)), add="+")
            button.bind("<Leave>", lambda e, b=button: b.configure(text_color=self.p("muted")), add="+")
        if remove is not None:
            self.arm_delete(remove, lambda k=key: self.delete_items([k]))
            remove.bind("<Enter>", lambda e, b=remove: b.configure(text_color=self.p("danger")), add="+")
            remove.bind("<Leave>", lambda e, b=remove: b.configure(
                text_color=self.p("muted") if b.cget("text") == "×" else self.p("danger")), add="+")

    def update_row(self, key):
        ref = self.row_refs.get(key)
        entry = self.items_by_key.get(key)
        if not ref or not entry:
            return
        folder = entry[0]
        rec = self.store.get_record(folder, key[1])
        if rec is None:
            return
        self.items_by_key[key] = (folder, rec)
        self.refresh_badge(key, rec)
        try:
            if ref["kind"] == "row":
                ref["name"].configure(text=ellipsis(rec["name"], 70))
                ref["meta"].configure(text=self.meta_text(folder, rec, self.show_project_names))
                ref["star"].configure(text="★" if rec["favorite"] else "☆",
                                      text_color=self.p("accent") if rec["favorite"] else self.p("muted"))
            else:
                ref["name"].configure(text=("★ " if rec["favorite"] else "") + ellipsis(rec["name"], 24))
        except Exception:
            pass

    def on_item_click(self, event, key):
        ctrl = bool(event.state & 0x4)
        shift = bool(event.state & 0x1)
        if shift and self.anchor in self.flat_keys and key in self.flat_keys:
            a, b = self.flat_keys.index(self.anchor), self.flat_keys.index(key)
            low, high = sorted((a, b))
            self.set_selection(self.flat_keys[low:high + 1])
        elif ctrl:
            selected = list(self.selection)
            if key in selected:
                selected.remove(key)
            else:
                selected.append(key)
            self.anchor = key
            self.set_selection(selected)
        else:
            self.anchor = key
            if self.selection != [key]:
                self.set_selection([key])

    def set_selection(self, keys: list, refresh: bool = True):
        self.flush_comment()
        old, new = set(self.selection), set(keys)
        self.selection = list(keys)
        for key in old ^ new:
            ref = self.row_refs.get(key)
            if ref:
                try:
                    ref["frame"].configure(fg_color=self.item_color(key))
                except Exception:
                    pass
        if refresh:
            self.refresh_selection_ui()

    def refresh_selection_ui(self):
        count = len(self.selection)
        if count == 1:
            self.hide_bulk()
            self.open_inspector(self.selection[0])
        elif count > 1:
            self.close_inspector()
            self.show_bulk()
        else:
            self.close_inspector()
            self.hide_bulk()

    def flush_comment(self):
        box, key = self.comment_box, self.inspector_key
        if box is None or key is None:
            return
        try:
            text = box.get("1.0", "end-1c")
        except Exception:
            self.comment_box = None
            return
        if text.strip():
            self.note_drafts[key] = text
        else:
            self.note_drafts.pop(key, None)

    def close_inspector(self):
        self.flush_comment()
        self.inspector_key = None
        self.comment_box = None
        try:
            self.inspector.grid_remove()
        except Exception:
            pass

    def two_step(self, parent, text: str, confirm_text: str, action: Callable[[], None], width=None, height=34):
        state = {"armed": False, "job": None}
        button = self.button(parent, text, None, "quiet_danger", width=width, height=height)

        def reset():
            state["armed"], state["job"] = False, None
            try:
                button.configure(text=text, fg_color="transparent", text_color=self.p("danger"),
                                 hover_color=self.p("hover"))
            except Exception:
                pass

        def click():
            if state["armed"]:
                if state["job"]:
                    self.after_cancel(state["job"])
                reset()
                action()
                return
            state["armed"] = True
            button.configure(text=confirm_text, fg_color=self.p("danger"), text_color="#FFFFFF",
                             hover_color=self.p("danger"))
            state["job"] = self.after(3500, reset)

        button.configure(command=click)
        return button

    def group_keys(self, keys: list) -> list[tuple[Path, list[str]]]:
        groups: dict = {}
        for key in keys:
            entry = self.items_by_key.get(key)
            if entry:
                groups.setdefault(entry[0], []).append(key[1])
        return list(groups.items())

    def open_inspector(self, key):
        entry = self.items_by_key.get(key)
        if not entry:
            self.close_inspector()
            return
        folder = entry[0]
        rec = self.store.get_record(folder, key[1])
        if rec is None:
            self.close_inspector()
            return
        self.flush_comment()
        self.items_by_key[key] = (folder, rec)
        self.inspector_key = key
        self.inspector.grid()
        pal = self.pal
        parent = self.inspector_scroll
        for child in parent.winfo_children():
            child.destroy()
        self.comment_box = None
        path = folder / rec["relative_path"]
        exists = path.is_file()
        ext = rec.get("extension", "")
        box = (292, 184)

        holder = ctk.CTkFrame(parent, fg_color=pal["raised"], corner_radius=12, height=box[1])
        holder.pack(fill="x", pady=(4, 12))
        holder.pack_propagate(False)
        preview_text = None
        if exists and ext in TEXT_EXTS and int(rec.get("size", 0) or 0) < 5_000_000:
            preview_text = read_text_preview(path)
        if preview_text is not None:
            viewer = ctk.CTkTextbox(holder, fg_color="transparent", text_color=pal["muted"],
                                    font=font(11, mono=True), wrap="none", border_width=0)
            viewer.pack(fill="both", expand=True, padx=6, pady=6)
            viewer.insert("1.0", preview_text)
            viewer.configure(state="disabled")
            viewer.bind("<Double-Button-1>", lambda _e: self.open_quicklook(key), add="+")
        else:
            preview = ctk.CTkLabel(holder, text=ext_badge(rec), font=font(22, "bold"),
                                   text_color=CATEGORY_COLORS.get(rec["category"], pal["muted"]))
            preview.pack(fill="both", expand=True)
            if exists and can_preview_image(ext):
                self.previews.request(path, box, False, preview, "No preview")
                preview.bind("<Button-1>", lambda _e: self.open_quicklook(key), add="+")
        if not exists:
            self.label(parent, "The stored copy is missing. Use Rescan on the project to clean up.", 11,
                       color="danger", wraplength=290, justify="left").pack(anchor="w", pady=(0, 8))

        ctk.CTkLabel(parent, text=rec["name"], font=font(15, "bold"), text_color=pal["text"], anchor="w",
                     justify="left", wraplength=290).pack(fill="x")
        self.label(parent, f"{folder.name}  ·  {rec['category']}", 11).pack(anchor="w", pady=(2, 10))

        actions = ctk.CTkFrame(parent, fg_color="transparent")
        actions.pack(fill="x")
        self.button(actions, "Open", lambda: self.open_item(key), "primary", width=76).pack(side="left")
        self.button(actions, "Quick Look", lambda: self.open_quicklook(key), "soft", width=104).pack(side="left", padx=6)
        self.button(actions, "★ Starred" if rec["favorite"] else "☆ Star", lambda: self.toggle_star(key),
                    "ghost", width=88).pack(side="left")

        self.section(parent, "Details", pady=(16, 4))
        details = [("Size", human_size(rec.get("size", 0))), ("Added", fmt_date(rec.get("imported_at", ""))),
                   ("Original", ellipsis(rec.get("original_name", rec["name"]), 34))]
        if rec.get("source_path"):
            details.append(("Source", ellipsis(rec["source_path"], 34)))
        if rec.get("sha256"):
            details.append(("SHA-256", rec["sha256"][:16] + "…"))
        for name, value in details:
            line = ctk.CTkFrame(parent, fg_color="transparent")
            line.pack(fill="x", pady=2)
            self.label(line, name, 11, width=70).pack(side="left")
            self.label(line, value, 12, color="text").pack(side="left")

        self.section(parent, "Tags", pady=(16, 6))
        if rec["tags"]:
            tag_area = ctk.CTkFrame(parent, fg_color="transparent", height=1)
            tag_area.pack(fill="x")
            self.flow(
                tag_area, rec["tags"],
                lambda p, t: ctk.CTkButton(
                    p, text=f"{t}  ×", height=26, width=int(len(t) * 7 + 38), corner_radius=13,
                    fg_color=pal["raised"], hover_color=pal["hover"], text_color=pal["text"], font=font(11),
                    command=lambda tag=t: self.remove_tag(key, tag)),
                290,
            )
        tag_entry = self.entry(parent, "Add a tag, press Enter", height=34)
        tag_entry.pack(fill="x", pady=(8, 4))
        tag_entry.bind("<Return>", lambda _e: self.add_tags([key], tag_entry.get()))
        known = Counter(t for _, r in self.items_by_key.values() for t in r["tags"])
        suggestions = [t for t, _ in known.most_common(12) if t not in rec["tags"]][:6]
        if suggestions:
            self.flow(
                parent, suggestions,
                lambda p, t: self.chip(p, f"+ {t}", False, lambda tag=t: self.add_tags([key], tag), height=24),
                290,
            )

        self.section(parent, "Notes", pady=(16, 6))
        self.inspector_notes = ctk.CTkFrame(parent, fg_color="transparent", height=1)
        self.inspector_notes.pack(fill="x")
        self.fill_notes_area(key)

        self.section(parent, "Manage", pady=(16, 6))
        rename_row = ctk.CTkFrame(parent, fg_color="transparent")
        rename_row.pack(fill="x", pady=(0, 6))
        rename_entry = self.entry(rename_row, "File name", height=34)
        rename_entry.insert(0, rec["name"])
        rename_entry.pack(side="left", fill="x", expand=True)
        rename_entry.bind("<Return>", lambda _e: self.rename_item(key, rename_entry.get()))
        self.button(rename_row, "Rename", lambda: self.rename_item(key, rename_entry.get()), "soft", width=76, height=34).pack(side="left", padx=(6, 0))
        move_row = ctk.CTkFrame(parent, fg_color="transparent")
        move_row.pack(fill="x", pady=(0, 6))
        self.label(move_row, "Category", 12).pack(side="left", padx=(0, 10))
        move_menu = self.option_menu(move_row, CATEGORY_ORDER, lambda value: self.move_items([key], value), 170)
        move_menu.set(rec["category"])
        move_menu.pack(side="left")
        self.button(parent, "Save a copy…", lambda: self.save_copy(key), "soft").pack(fill="x", pady=2)
        self.button(parent, "Show in folder", lambda: self.reveal(path), "soft").pack(fill="x", pady=2)
        self.two_step(parent, "Delete", "Click again to delete", lambda: self.delete_items([key])).pack(fill="x", pady=(8, 12))
        if self.focus_tag_entry:
            self.focus_tag_entry = False
            tag_entry.focus_set()
        if self.focus_notes:
            self.focus_notes = False
            self.after(90, self.focus_notes_box)

    def add_tags(self, keys: list, text: str):
        tags = split_tags(text)
        if not tags:
            return

        def mutate(record):
            for tag in tags:
                if tag not in record["tags"]:
                    record["tags"].append(tag)

        try:
            for folder, ids in self.group_keys(keys):
                self.store.update_records(folder, set(ids), mutate)
        except Exception as exc:
            self.toast(f"Could not save tags: {exc}")
            return
        for key in keys:
            self.update_row(key)
        if len(keys) == 1:
            self.focus_tag_entry = True
            self.open_inspector(keys[0])
        else:
            self.toast(f"Tagged {plural(len(keys), 'file')} with {', '.join('#' + t for t in tags)}")

    def remove_tag(self, key, tag: str):
        folder = self.items_by_key[key][0]
        self.store.update_records(folder, {key[1]}, lambda r: r.__setitem__("tags", [t for t in r["tags"] if t != tag]))
        self.update_row(key)
        self.open_inspector(key)

    def toggle_star(self, key):
        entry = self.items_by_key.get(key)
        if not entry:
            return
        folder = entry[0]
        rec = self.store.get_record(folder, key[1])
        if rec is None:
            return
        new_value = not rec["favorite"]
        self.store.update_records(folder, {key[1]}, lambda r: r.update(favorite=new_value))
        if self.view == "starred" and not new_value and not self.search_text():
            self.render()
        else:
            self.update_row(key)
        if self.inspector_key == key:
            self.open_inspector(key)

    def rename_item(self, key, text: str):
        folder = self.items_by_key[key][0]
        try:
            self.store.rename_record(folder, key[1], text)
        except Exception as exc:
            self.toast(f"Could not rename: {exc}")
            return
        self.render()
        if key in self.items_by_key:
            self.open_inspector(key)
        self.toast("Renamed.")

    def move_items(self, keys: list, category: str):
        moved = 0
        try:
            for folder, ids in self.group_keys(keys):
                moved += self.store.move_records(folder, set(ids), category)
        except Exception as exc:
            self.toast(f"Could not move: {exc}")
            return
        self.render()
        self.toast(f"Moved {plural(moved, 'file')} to {category}." if moved else f"Already in {category}.")

    def delete_items(self, keys: list):
        removed_all = []
        try:
            for folder, ids in self.group_keys(keys):
                removed_all.append((folder, self.store.remove_records(folder, set(ids))))
        except Exception as exc:
            self.toast(f"Could not delete: {exc}")
            return
        count = sum(len(removed) for _, removed in removed_all)
        self.selection = [k for k in self.selection if k not in keys]
        self.refresh_selection_ui()
        self.render()
        self.toast(f"Deleted {plural(count, 'file')}.", action=("Undo", lambda: self.undo_delete(removed_all)), duration=9000)

    def undo_delete(self, removed_all: list):
        try:
            for folder, removed in removed_all:
                self.store.restore_records(folder, removed)
        except Exception as exc:
            self.toast(f"Could not restore: {exc}")
            return
        self.render()
        self.toast("Files restored.")

    def save_copy(self, key):
        entry = self.items_by_key.get(key)
        if not entry:
            return
        folder = entry[0]
        rec = self.store.get_record(folder, key[1])
        if rec is None:
            return
        source = self.store.locate_record(folder, rec)
        if not source.is_file():
            self.toast("The stored copy is missing.")
            return
        destination = filedialog.asksaveasfilename(parent=self, title="Save a copy", initialfile=source.name,
                                                   defaultextension=source.suffix)
        if not destination:
            return
        try:
            shutil.copy2(source, destination)
        except OSError as exc:
            self.toast(f"Could not save a copy: {exc}")
            return
        self.toast("Copy saved.", action=("Show", lambda: self.reveal(Path(destination))))

    def open_item(self, key):
        entry = self.items_by_key.get(key)
        if not entry:
            return
        folder = entry[0]
        rec = self.store.get_record(folder, key[1])
        if rec is None:
            return
        try:
            path = self.store.locate_record(folder, rec)
        except ValueError as exc:
            self.toast(str(exc))
            return
        if not path.exists():
            self.toast("The stored copy is missing.")
            return
        if rec.get("extension") == ".pdf":
            if PDF_OK:
                self.open_pdf(key, path)
                return
            if not self.pdf_hint_shown:
                self.pdf_hint_shown = True
                self.toast("The built-in PDF viewer needs PyMuPDF:  py -m pip install pymupdf", duration=8000)
        self.open_path(path)

    def open_path(self, path: Path):
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(path))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            self.toast(f"Could not open: {exc}")

    def reveal(self, path: Path):
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen(["explorer", "/select,", str(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path.parent)])
        except Exception as exc:
            self.toast(f"Could not open the folder: {exc}")

    def show_bulk(self):
        self.hide_bulk()
        pal = self.pal
        bar = ctk.CTkFrame(self.shell, fg_color=pal["raised"], corner_radius=14, border_width=1,
                           border_color=pal["line"])
        self.label(bar, f"{len(self.selection)} selected", 12, "bold", "text").pack(side="left", padx=(16, 10), pady=10)
        tag_entry = self.entry(bar, "Add tags…", height=32, width=140)
        tag_entry.pack(side="left")

        def apply_tags(_event=None):
            text = tag_entry.get()
            if split_tags(text):
                self.add_tags(list(self.selection), text)
                tag_entry.delete(0, "end")

        tag_entry.bind("<Return>", apply_tags)
        self.button(bar, "Tag", apply_tags, "soft", width=52, height=32).pack(side="left", padx=(6, 10))
        placeholder = "Move to…"
        menu = self.option_menu(bar, [placeholder] + CATEGORY_ORDER, None, 124)

        def moved(value):
            menu.set(placeholder)
            if value != placeholder:
                self.move_items(list(self.selection), value)

        menu.configure(command=moved)
        menu.set(placeholder)
        menu.pack(side="left", padx=(0, 8))
        self.button(bar, "Export ZIP", self.export_selection, "soft", height=32).pack(side="left", padx=(0, 4))
        self.two_step(bar, "Delete", "Confirm delete", lambda: self.delete_items(list(self.selection)), height=32).pack(side="left", padx=(0, 4))
        self.button(bar, "×", lambda: self.set_selection([]), "ghost", width=30, height=32, size=15).pack(side="left", padx=(0, 8))
        bar.place(relx=0.5, rely=1.0, y=-22, anchor="s")
        bar.lift()
        self.bulk_bar = bar

    def hide_bulk(self):
        if self.bulk_bar is not None:
            try:
                self.bulk_bar.destroy()
            except Exception:
                pass
            self.bulk_bar = None

    def open_quicklook(self, key=None):
        if key is None and len(self.selection) == 1:
            key = self.selection[0]
        if key is None or key not in self.items_by_key:
            return
        self.close_quicklook()
        frame = ctk.CTkFrame(self.body, fg_color=self.p("scrim"), corner_radius=0)
        frame.place(x=0, y=0, relwidth=1, relheight=1)
        frame.lift()
        self.ql_frame, self.ql_key = frame, key
        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.pack(fill="x", padx=30, pady=(20, 0))
        self.ql_title = ctk.CTkLabel(top, text="", font=font(15, "bold"), text_color="#F1F2F4", anchor="w")
        self.ql_title.pack(side="left")
        ctk.CTkButton(top, text="Close", width=70, height=32, corner_radius=8, fg_color="#2A2C31",
                      hover_color="#34373D", text_color="#ECEDEF", font=font(12),
                      command=self.close_quicklook).pack(side="right")
        ctk.CTkButton(top, text="Open", width=70, height=32, corner_radius=8, fg_color=self.p("accent"),
                      hover_color=self.p("accent_hover"), text_color=self.p("accent_text"), font=font(12, "bold"),
                      command=lambda: self.open_item(self.ql_key)).pack(side="right", padx=(0, 8))
        self.ql_stage = ctk.CTkFrame(frame, fg_color="transparent")
        self.ql_stage.pack(fill="both", expand=True, padx=30, pady=14)
        self.ql_hint = ctk.CTkLabel(frame, text="", font=font(11), text_color="#9A9FA8")
        self.ql_hint.pack(pady=(0, 16))
        self.fill_quicklook()

    def fill_quicklook(self):
        key = self.ql_key
        entry = self.items_by_key.get(key)
        if not entry:
            self.close_quicklook()
            return
        folder = entry[0]
        rec = self.store.get_record(folder, key[1])
        if rec is None:
            self.close_quicklook()
            return
        for child in self.ql_stage.winfo_children():
            child.destroy()
        position = self.flat_keys.index(key) + 1 if key in self.flat_keys else 1
        self.ql_title.configure(text=ellipsis(rec["name"], 60))
        self.ql_hint.configure(text=f"{position} / {max(1, len(self.flat_keys))}     ←  →  browse     Space or Esc to close")
        path = folder / rec["relative_path"]
        ext = rec.get("extension", "")
        exists = path.is_file()
        width = max(300, self.body.winfo_width() - 60)
        height = max(240, self.body.winfo_height() - 150)
        text = None
        if exists and ext in TEXT_EXTS and int(rec.get("size", 0) or 0) < 10_000_000:
            text = read_text_preview(path, 40000)
        if text is not None:
            viewer = ctk.CTkTextbox(self.ql_stage, fg_color="#14151A", text_color="#D5D8DE",
                                    font=font(12, mono=True), wrap="none", corner_radius=12)
            viewer.pack(fill="both", expand=True)
            viewer.insert("1.0", text)
            viewer.configure(state="disabled")
            return
        previewable = exists and can_preview_image(ext)
        if previewable:
            message = "Loading preview…"
        elif ext == ".pdf" and not PDF_OK:
            message = ("PDF preview needs PyMuPDF.\n\nInstall it with:  py -m pip install pymupdf\n"
                       "then rebuild with build.bat.\n\nPress Open to use your default PDF app.")
        else:
            message = f"{ext_badge(rec)}\n\nNo preview for this file type.\nPress Open to view it in its default app."
        label = ctk.CTkLabel(self.ql_stage, text=message, font=font(14), text_color="#9A9FA8", justify="center")
        label.pack(expand=True)
        if previewable:
            self.previews.request(path, (width, height), False, label, "No preview available")

    def step_quicklook(self, delta: int):
        if not self.flat_keys or self.ql_key not in self.flat_keys:
            return
        index = (self.flat_keys.index(self.ql_key) + delta) % len(self.flat_keys)
        self.ql_key = self.flat_keys[index]
        self.anchor = self.ql_key
        self.set_selection([self.ql_key])
        self.fill_quicklook()

    def close_quicklook(self):
        if self.ql_frame is not None:
            try:
                self.ql_frame.destroy()
            except Exception:
                pass
        self.ql_frame = None
        self.ql_key = None

    def note_wrap(self, mode: str) -> int:
        if mode == "row":
            return max(260, self.main.winfo_width() - 170)
        if mode == "card":
            return max(140, (self.main.winfo_width() - 60) // max(1, self.grid_cols) - 70)
        return 262

    def note_pad(self, mode: str) -> tuple[int, int]:
        return {"row": (66, 8), "card": (8, 8)}.get(mode, (0, 0))

    def arm_delete(self, label, action: Callable[[], None]):
        state = {"armed": False, "job": None}

        def reset():
            state["armed"], state["job"] = False, None
            try:
                label.configure(text="×", text_color=self.p("muted"), width=24)
            except Exception:
                pass

        def click(_event):
            if state["armed"]:
                if state["job"]:
                    self.after_cancel(state["job"])
                reset()
                action()
                return
            state["armed"] = True
            label.configure(text="Delete?", text_color=self.p("danger"), width=54)
            state["job"] = self.after(3000, reset)

        label.bind("<Button-1>", click, add="+")

    def note_card(self, parent, key, note: dict, mode: str):
        pal = self.pal
        card = ctk.CTkFrame(parent, fg_color=pal["panel"] if mode == "row" else pal["raised"], corner_radius=8)
        card.pack(fill="x", padx=self.note_pad(mode), pady=2)
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(card, text=f"{note['author']}  ·  {fmt_datetime(note['created_at'])}", font=font(11, "bold"),
                     text_color=pal["muted"], anchor="w").grid(row=0, column=0, sticky="w", padx=(12, 4), pady=(8, 0))
        remove = ctk.CTkLabel(card, text="×", width=24, font=font(15), text_color=pal["muted"])
        remove.grid(row=0, column=1, padx=(0, 8), pady=(6, 0))
        ctk.CTkLabel(card, text=note["text"], font=font(12), text_color=pal["text"], anchor="w", justify="left",
                     wraplength=self.note_wrap(mode)).grid(row=1, column=0, columnspan=2, sticky="w", padx=12, pady=(2, 10))
        self.arm_delete(remove, lambda: self.delete_note(key, note["id"]))

    def note_composer(self, parent, key, mode: str):
        pal = self.pal
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.pack(fill="x", padx=self.note_pad(mode), pady=(4, 6))
        editor = ctk.CTkTextbox(box, height=64, fg_color=pal["input"], border_width=1, border_color=pal["line"],
                                text_color=pal["text"], corner_radius=8, font=font(12), wrap="word")
        editor.pack(fill="x")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", pady=(6, 0))

        def post(_event=None):
            self.post_note(key, editor.get("1.0", "end-1c"))
            return "break"

        self.button(row, "Post", post, "primary", width=64, height=30).pack(side="right")
        if mode != "inspector":
            self.button(row, "Cancel", lambda: self.toggle_composer(key), "ghost", width=70, height=30).pack(side="right", padx=(0, 6))
        if mode != "card":
            self.label(row, "Ctrl+Enter to post", 10).pack(side="left")
        editor.bind("<Control-Return>", post)
        if mode != "inspector":
            self.after(60, lambda: editor.focus_set() if editor.winfo_exists() else None)
        else:
            draft = self.note_drafts.get(key)
            if draft:
                editor.insert("1.0", draft)
            self.comment_box = editor

    def fill_thread(self, parent, key, rec: dict, mode: str):
        notes = rec.get("notes", [])
        inline = mode != "inspector"
        collapsed = inline and self.is_collapsed(key)
        if inline and len(notes) > 1 and not collapsed:
            head = ctk.CTkFrame(parent, fg_color="transparent")
            head.pack(fill="x", padx=(max(0, self.note_pad(mode)[0] - 4), 8), pady=(2, 0))
            ctk.CTkButton(
                head, text="▸" if collapsed else "▾", width=28, height=24, corner_radius=6, fg_color="transparent",
                hover_color=self.p("hover"), text_color=self.p("muted"), font=font(13),
                command=lambda: self.toggle_thread(key),
            ).pack(side="left")
            self.label(head, plural(len(notes), "note"), 11).pack(side="left")
        if not collapsed:
            for note in notes:
                self.note_card(parent, key, note, mode)
        if not inline or key == self.composer_key:
            self.note_composer(parent, key, mode)

    def refresh_thread(self, key, rec: dict | None = None):
        ref = self.row_refs.get(key)
        if not ref:
            return
        if rec is None:
            entry = self.items_by_key.get(key)
            if not entry:
                return
            rec = self.store.get_record(entry[0], key[1])
            if rec is None:
                return
        holder = ref.get("thread")
        if holder is not None:
            try:
                holder.destroy()
            except Exception:
                pass
            ref["thread"] = None
        notes = rec.get("notes", [])
        if not (key == self.composer_key or (notes and not self.is_collapsed(key))):
            return
        if ref["kind"] == "card":
            holder = ctk.CTkFrame(ref["frame"], fg_color="transparent", height=1)
            holder.pack(fill="x", pady=(0, 6))
        else:
            holder = ctk.CTkFrame(ref["frame"].master, fg_color="transparent", height=1)
            holder.pack(fill="x", after=ref["frame"])
        ref["thread"] = holder
        self.fill_thread(holder, key, rec, ref["kind"])

    def fill_notes_area(self, key):
        area = self.inspector_notes
        entry = self.items_by_key.get(key)
        if area is None or not entry:
            return
        rec = self.store.get_record(entry[0], key[1])
        if rec is None:
            return
        try:
            for child in area.winfo_children():
                child.destroy()
        except Exception:
            return
        self.comment_box = None
        self.fill_thread(area, key, rec, "inspector")

    def focus_notes_box(self):
        try:
            self.inspector_scroll._parent_canvas.yview_moveto(1.0)
            if self.comment_box is not None:
                self.comment_box.focus_set()
        except Exception:
            pass

    def is_collapsed(self, key) -> bool:
        state = self.thread_state.get(key)
        return False if state is None else not state

    def toggle_thread(self, key):
        self.thread_state[key] = self.is_collapsed(key)
        self.refresh_thread(key)
        self.refresh_badge(key)

    def refresh_badge(self, key, rec: dict | None = None):
        ref = self.row_refs.get(key)
        if not ref:
            return
        if rec is None:
            entry = self.items_by_key.get(key)
            if not entry:
                return
            rec = self.store.get_record(entry[0], key[1])
            if rec is None:
                return
        badge = ref.get("badge")
        try:
            if badge is not None and not badge.winfo_exists():
                badge = None
        except Exception:
            badge = None
        count = len(rec.get("notes", []))
        if not count:
            if badge is not None:
                badge.destroy()
            ref["badge"] = None
            return
        text = f"{plural(count, 'note')}  {'▸' if self.is_collapsed(key) else '▾'}"
        if badge is None:
            pal = self.pal
            parent = ref["frame"] if ref["kind"] == "row" else ref["bottom"]
            badge = ctk.CTkLabel(parent, text=text, height=22, corner_radius=11, fg_color=pal["raised"],
                                 text_color=pal["badge_text"], font=font(11, "bold"))
            if ref["kind"] == "row":
                badge.grid(row=0, column=2, rowspan=2, padx=(6, 4))
            else:
                badge.pack(side="right", padx=(0, 6))
            badge.bind("<Button-1>", lambda e, k=key: self.toggle_thread(k), add="+")
            ref["badge"] = badge
        badge.configure(text=text, width=max(62, len(text) * 7 + 10))

    def toggle_composer(self, key):
        ref = self.row_refs.get(key)
        if ref is None:
            self.open_details(key, focus_notes=True)
            return
        previous = self.composer_key
        self.composer_key = None if previous == key else key
        if previous and previous != key:
            self.refresh_thread(previous)
        self.refresh_thread(key)

    def open_details(self, key, focus_notes: bool = False):
        self.anchor = key
        self.focus_notes = focus_notes
        if self.selection == [key]:
            self.open_inspector(key)
        else:
            self.set_selection([key])

    def post_note(self, key, text: str):
        text = text.strip()
        entry = self.items_by_key.get(key)
        if not text or not entry:
            return
        author = self.store.config.get("user_name", "").strip() or "Anonymous"
        try:
            self.store.add_note(entry[0], key[1], author, text)
        except Exception as exc:
            self.toast(f"Could not save the note: {exc}")
            return
        self.note_drafts.pop(key, None)
        if self.composer_key == key:
            self.composer_key = None
        self.refresh_thread(key)
        self.update_row(key)
        if self.inspector_key == key:
            self.fill_notes_area(key)

    def delete_note(self, key, note_id: str):
        entry = self.items_by_key.get(key)
        if not entry:
            return
        try:
            self.store.delete_note(entry[0], key[1], note_id)
        except Exception as exc:
            self.toast(f"Could not delete the note: {exc}")
            return
        self.refresh_thread(key)
        self.update_row(key)
        if self.inspector_key == key:
            self.fill_notes_area(key)

    def open_pdf(self, key, path: Path):
        self.close_quicklook()
        self.close_pdf()
        frame = ctk.CTkFrame(self.body, fg_color=self.p("scrim"), corner_radius=0)
        frame.place(x=0, y=0, relwidth=1, relheight=1)
        frame.lift()
        self.pdf_frame = frame
        self.pdf = {"path": path, "page": 0, "pages": 0, "percent": 1.0, "token": 0, "key": key}
        dark = dict(fg_color="#2A2C31", hover_color="#34373D", text_color="#ECEDEF", corner_radius=8, height=32,
                    font=font(13))
        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.pack(fill="x", padx=30, pady=(18, 0))
        ctk.CTkLabel(top, text=ellipsis(path.name, 60), font=font(15, "bold"), text_color="#F1F2F4",
                     anchor="w").pack(side="left")
        ctk.CTkButton(top, text="Close", width=70, command=self.close_pdf, **dark).pack(side="right")
        ctk.CTkButton(top, text="Open in app", width=104, command=lambda: self.open_path(path), **dark).pack(side="right", padx=(0, 8))
        bar = ctk.CTkFrame(frame, fg_color="transparent")
        bar.pack(pady=(12, 0))
        ctk.CTkButton(bar, text="‹", width=36, command=lambda: self.step_pdf(-1), **dark).pack(side="left")
        self.pdf_page_label = ctk.CTkLabel(bar, text="Page …", width=120, font=font(12), text_color="#D5D8DE")
        self.pdf_page_label.pack(side="left", padx=4)
        ctk.CTkButton(bar, text="›", width=36, command=lambda: self.step_pdf(1), **dark).pack(side="left")
        ctk.CTkFrame(bar, width=28, height=1, fg_color="transparent").pack(side="left")
        ctk.CTkButton(bar, text="−", width=36, command=lambda: self.zoom_pdf(0.8), **dark).pack(side="left")
        self.pdf_zoom_label = ctk.CTkLabel(bar, text="100%", width=68, font=font(12), text_color="#D5D8DE")
        self.pdf_zoom_label.pack(side="left", padx=4)
        ctk.CTkButton(bar, text="+", width=36, command=lambda: self.zoom_pdf(1.25), **dark).pack(side="left")
        holder = ctk.CTkFrame(frame, fg_color="#14151A", corner_radius=12)
        holder.pack(fill="both", expand=True, padx=30, pady=(12, 20))
        holder.grid_rowconfigure(0, weight=1)
        holder.grid_columnconfigure(0, weight=1)
        canvas = tk.Canvas(holder, bg="#14151A", highlightthickness=0, bd=0, yscrollincrement=60, xscrollincrement=60)
        canvas.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=(8, 0))
        vbar = ctk.CTkScrollbar(holder, orientation="vertical", command=canvas.yview, button_color="#2A2C31",
                                button_hover_color="#3A3D44")
        vbar.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=8)
        hbar = ctk.CTkScrollbar(holder, orientation="horizontal", command=canvas.xview, button_color="#2A2C31",
                                button_hover_color="#3A3D44")
        hbar.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 4))
        canvas.configure(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
        canvas.create_text(24, 24, anchor="nw", text="Loading…", fill="#9A9FA8", font=(UI_FONT, 12))
        canvas.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        canvas.bind("<Shift-MouseWheel>", lambda e: canvas.xview_scroll(-1 if e.delta > 0 else 1, "units"))
        canvas.bind("<Control-MouseWheel>", lambda e: (self.zoom_pdf(1.25 if e.delta > 0 else 0.8), "break")[1])
        canvas.bind("<Button-4>", lambda e: canvas.yview_scroll(-1, "units"))
        canvas.bind("<Button-5>", lambda e: canvas.yview_scroll(1, "units"))
        self.pdf_canvas = canvas
        self.render_pdf()

    def render_pdf(self):
        state = self.pdf
        if self.pdf_frame is None or not state:
            return
        state["token"] += 1
        token = state["token"]
        path, page = state["path"], state["page"]
        stage = max(320, self.body.winfo_width() - 110)
        pixel_width = max(200, min(int(stage * state["percent"]), 4000))
        self.pdf_zoom_label.configure(text=f"{round(state['percent'] * 100)}%")

        def work():
            return render_pdf_page(path, page, pixel_width)

        def done(result, error):
            if self.pdf_frame is None or state is not self.pdf or token != state["token"] or self.pdf_canvas is None:
                return
            canvas = self.pdf_canvas
            canvas.delete("all")
            if error or result is None:
                canvas.create_text(24, 24, anchor="nw", text=f"Could not open this PDF.\n{error or ''}",
                                   fill="#E5757B", font=(UI_FONT, 12))
                return
            pages, image, index = result
            state["pages"], state["page"] = pages, index
            self.pdf_photo = ImageTk.PhotoImage(image)
            width = max(canvas.winfo_width(), 1)
            canvas.create_image(max(0, (width - image.width) // 2), 0, image=self.pdf_photo, anchor="nw")
            canvas.configure(scrollregion=(0, 0, max(width, image.width), image.height))
            canvas.xview_moveto(0)
            canvas.yview_moveto(0)
            self.pdf_page_label.configure(text=f"Page {index + 1} / {pages}")

        self.run_bg(work, done)

    def step_pdf(self, delta: int):
        state = self.pdf
        if not state or not state.get("pages"):
            return
        target = state["page"] + delta
        if 0 <= target < state["pages"]:
            state["page"] = target
            self.render_pdf()

    def zoom_pdf(self, factor: float):
        state = self.pdf
        if not state:
            return
        state["percent"] = max(0.5, min(4.0, state["percent"] * factor))
        self.render_pdf()

    def close_pdf(self):
        if self.pdf_frame is not None:
            try:
                self.pdf_frame.destroy()
            except Exception:
                pass
        self.pdf_frame = None
        self.pdf_canvas = None
        self.pdf_photo = None
        self.pdf = {}

    def show_trash(self):
        items = self.store.list_trash()
        actions = []
        if items:
            actions = [("Restore all", self.restore_all_trash, "soft"),
                       ("Empty trash", self.confirm_empty_trash, "quiet_danger")]
        self.set_header("Trash", plural(len(items), "item") if items else "Nothing here", actions)
        self.clear_content()
        if not items:
            self.empty_state(self.content, "The trash is empty",
                             "Deleted files and projects wait here until you restore them or empty the trash.")
            return
        for item in items[:50]:
            self.trash_row(item)
        if len(items) > 50:
            self.label(self.content, f"and {len(items) - 50} more", 11).pack(anchor="w", pady=4)
        ctk.CTkFrame(self.content, height=40, fg_color="transparent").pack()

    def trash_row(self, item: dict):
        row = self.panel(self.content)
        row.pack(fill="x", pady=2)
        row.grid_columnconfigure(0, weight=1)
        info = ctk.CTkFrame(row, fg_color="transparent")
        info.grid(row=0, column=0, sticky="w", padx=16, pady=10)
        self.label(info, ellipsis(item["label"], 56), 12, "bold", "text").pack(anchor="w")
        if item["kind"] == "project":
            detail = "Project" + (f"  ·  {plural(item['count'], 'file')}" if item["count"] is not None else "")
        else:
            detail = f"From {item['project']}  ·  {human_size(item['size'])}"
        if item["deleted_at"]:
            detail += f"  ·  Deleted {fmt_date(item['deleted_at'])}"
        self.label(info, ellipsis(detail, 100), 11).pack(anchor="w", pady=(2, 0))
        actions = ctk.CTkFrame(row, fg_color="transparent")
        actions.grid(row=0, column=1, padx=(0, 12))
        self.button(actions, "Restore", lambda i=item: self.restore_trash(i), "soft", width=76, height=28).pack(side="left", padx=3)
        self.two_step(actions, "Delete", "Sure?", lambda i=item: self.delete_trash(i), width=70, height=28).pack(side="left", padx=3)

    def restore_trash(self, item: dict):
        try:
            self.store.restore_trash_item(item)
        except Exception as exc:
            self.toast(f"Could not restore: {exc}")
            return
        self.refresh_sidebar()
        self.render()
        self.toast(f"Restored “{ellipsis(item['label'], 40)}”.")

    def restore_all_trash(self):
        restored = failed = 0
        for item in self.store.list_trash():
            try:
                self.store.restore_trash_item(item)
                restored += 1
            except Exception:
                failed += 1
        self.refresh_sidebar()
        self.render()
        self.toast(f"Restored {plural(restored, 'item')}" + (f", {failed} failed." if failed else "."))

    def delete_trash(self, item: dict):
        try:
            self.store.delete_trash_item(item)
        except Exception as exc:
            self.toast(f"Could not delete: {exc}")
            return
        self.render()
        self.toast("Deleted permanently.")

    def ready(self) -> bool:
        return bool(self.store.config.get("onboarded")) and hasattr(self, "prompt_host")

    def prompt_new_project(self):
        if not self.ready():
            return

        def submit(values):
            folder = self.store.create_project(values[0], values[1])
            self.refresh_sidebar()
            self.open_project(folder)
            self.toast(f"Created “{folder.name}”. Drop in some files with Import.")

        self.show_prompt("New project", [("", "Project name"), ("", "Short description (optional)")], "Create", submit)

    def prompt_rename_project(self, folder: Path):
        def submit(values):
            renamed = self.store.rename_project(folder, values[0])
            self.store.set(last_project=renamed.name)
            if self.view == "project" and self.view_arg == folder:
                self.view_arg = renamed
            self.refresh_sidebar()
            self.render()

        self.show_prompt("Rename project", [(folder.name, "Project name")], "Rename", submit)

    def prompt_description(self, folder: Path):
        current = self.store.read_project(folder).get("description", "")

        def submit(values):
            self.store.set_description(folder, values[0])
            self.render()

        self.show_prompt("Project description", [(current, "Short description")], "Save", submit)

    def confirm_delete_project(self, folder: Path):
        count = len(self.store.read_project(folder)["files"])

        def go():
            try:
                trashed = self.store.trash_project(folder)
            except Exception as exc:
                self.toast(f"Could not delete: {exc}")
                return
            if self.view == "project" and self.view_arg == folder:
                self.view, self.view_arg = "projects", None
            self.set_selection([], refresh=False)
            self.close_inspector()
            self.refresh_sidebar()
            self.render()
            self.toast(f"Deleted “{folder.name}”.", action=("Undo", lambda: self.undo_project(trashed)), duration=9000)

        self.show_confirm(f"Delete “{folder.name}” and its {plural(count, 'file')}? You can undo right after.", "Delete project", go)

    def undo_project(self, trashed: Path):
        try:
            restored = self.store.restore_project(trashed)
        except Exception as exc:
            self.toast(f"Could not restore: {exc}")
            return
        self.refresh_sidebar()
        self.open_project(restored)
        self.toast(f"Restored “{restored.name}”.")

    def rescan_project(self, folder: Path):
        try:
            added, removed = self.store.sync_project(folder)
        except Exception as exc:
            self.toast(f"Rescan failed: {exc}")
            return
        self.render()
        self.toast(f"Rescan done: {added} added, {removed} removed." if added or removed else "Rescan done: everything is in sync.")

    def confirm_empty_trash(self):
        def go():
            self.store.empty_trash()
            self.render()
            self.toast("Trash emptied.")

        self.show_confirm("Permanently delete everything in the trash? This cannot be undone.", "Empty trash", go)

    def project_menu(self, folder: Path):
        pal = self.pal
        menu = tk.Menu(self, tearoff=0, bg=pal["panel"], fg=pal["text"], activebackground=pal["accent_soft"],
                       activeforeground=pal["text"], bd=0, relief="flat")
        menu.add_command(label="Rename…", command=lambda: self.prompt_rename_project(folder))
        menu.add_command(label="Edit description…", command=lambda: self.prompt_description(folder))
        menu.add_separator()
        menu.add_command(label="Import files…", command=lambda: self.import_files_dialog(folder))
        menu.add_command(label="Import folder…", command=lambda: self.import_folder_dialog(folder))
        menu.add_command(label="Export as ZIP…", command=lambda: self.export_project(folder))
        menu.add_separator()
        menu.add_command(label="Rescan folder", command=lambda: self.rescan_project(folder))
        menu.add_command(label="Show in file manager", command=lambda: self.open_path(folder))
        menu.add_separator()
        menu.add_command(label="Delete project…", command=lambda: self.confirm_delete_project(folder))
        try:
            menu.tk_popup(*self.winfo_pointerxy())
        finally:
            menu.grab_release()

    def import_files_dialog(self, folder: Path):
        paths = filedialog.askopenfilenames(parent=self, title=f"Import files into {folder.name}")
        if paths:
            self.start_import(folder, [Path(p) for p in paths])

    def import_folder_dialog(self, folder: Path):
        path = filedialog.askdirectory(parent=self, title=f"Import a folder into {folder.name}")
        if path:
            self.start_import(folder, [Path(path)])

    def start_import(self, folder: Path, sources: list[Path]):
        if self.busy:
            self.toast("Another task is still running.")
            return
        self.busy = True
        self.progress_toast("Importing…")

        def work():
            return self.store.import_paths(
                folder, sources,
                lambda i, n: self.ui_call(lambda: self.progress_toast(f"Importing {i} of {n}…")),
            )

        def done(result, error):
            self.busy = False
            if error:
                self.toast(f"Import failed: {error}")
                return
            self.store.set(last_project=folder.name)
            self.refresh_sidebar()
            self.render()
            parts = [f"Imported {plural(len(result['imported']), 'file')}"]
            if result["duplicates"]:
                parts.append(f"skipped {plural(len(result['duplicates']), 'duplicate')}")
            if result["errors"]:
                parts.append(f"{len(result['errors'])} failed")
            message = "  ·  ".join(parts)
            if result["errors"]:
                message += f"  ({result['errors'][0]})"
            self.toast(message, duration=7000)

        self.run_bg(work, done)

    def import_zip_dialog(self):
        path = filedialog.askopenfilename(parent=self, title="Import a FileContain ZIP",
                                          filetypes=[("ZIP archive", "*.zip"), ("All files", "*.*")])
        if not path:
            return
        if self.busy:
            self.toast("Another task is still running.")
            return
        self.busy = True
        self.progress_toast("Reading ZIP…")

        def work():
            return self.store.import_zip(
                Path(path),
                lambda i, n: self.ui_call(lambda: self.progress_toast(f"Importing {i} of {n}…")),
            )

        def done(folders, error):
            self.busy = False
            if error:
                self.toast(f"Could not import this ZIP: {error}")
                return
            self.refresh_sidebar()
            if len(folders) == 1:
                self.open_project(folders[0])
            else:
                self.navigate("projects")
            self.toast(f"Imported {plural(len(folders), 'project')} from ZIP.")

        self.run_bg(work, done)

    def ask_zip_destination(self, default_name: str, title: str) -> str:
        return filedialog.asksaveasfilename(
            parent=self, title=title, defaultextension=".zip", initialfile=default_name,
            filetypes=[("ZIP archive", "*.zip")],
        )

    def export_project(self, folder: Path):
        destination = self.ask_zip_destination(f"{folder.name}.zip", "Export project as ZIP")
        if destination:
            self.run_export(destination, [(folder, self.store.read_project(folder)["files"])])

    def export_selection(self):
        groups = []
        for folder, ids in self.group_keys(self.selection):
            wanted = set(ids)
            groups.append((folder, [r for r in self.store.read_project(folder)["files"] if r["id"] in wanted]))
        if not groups:
            return
        name = f"{groups[0][0].name} (selection).zip" if len(groups) == 1 else "FileContain selection.zip"
        destination = self.ask_zip_destination(name, "Export selected files as ZIP")
        if destination:
            self.run_export(destination, groups)

    def export_all(self):
        groups = [(f, self.store.read_project(f)["files"]) for f in self.store.project_dirs()]
        if not groups:
            self.toast("There are no projects to export yet.")
            return
        destination = self.ask_zip_destination("FileContain backup.zip", "Export everything as ZIP")
        if destination:
            self.run_export(destination, groups)

    def run_export(self, destination: str, groups: list):
        if self.busy:
            self.toast("Another task is still running.")
            return
        self.busy = True
        include = bool(self.store.config.get("export_manifest", True))
        self.progress_toast("Exporting…")

        def work():
            return self.store.export_zip(
                Path(destination), groups, include,
                lambda i, n: self.ui_call(lambda: self.progress_toast(f"Exporting {i} of {n}…")),
            )

        def done(result, error):
            self.busy = False
            if error:
                self.toast(f"Export failed: {error}")
                return
            count, size = result
            self.toast(f"Exported {plural(count, 'file')}  ·  {human_size(size)}",
                       action=("Show", lambda: self.reveal(Path(destination))), duration=9000)

        self.run_bg(work, done)

    def report_callback_exception(self, exc, val, tb):
        import traceback
        traceback.print_exception(exc, val, tb)
        try:
            self.toast(f"Something went wrong: {val}")
        except Exception:
            pass


def main():
    app = FileContain()
    app.mainloop()


if __name__ == "__main__":
    main()
