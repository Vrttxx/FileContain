from __future__ import annotations
import ctypes
import hashlib
import hmac
import io
import json
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
import zlib
from array import array
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable
try:
    from PIL import Image, ImageOps
    PIL_OK = True
except ImportError:
    PIL_OK = False
try:
    import pymupdf as fitz
    PDF_OK = PIL_OK
except ImportError:
    try:
        import fitz
        PDF_OK = PIL_OK and hasattr(fitz, 'open')
    except ImportError:
        PDF_OK = False
APP_NAME = 'FileContain'
APP_VERSION = '1.3.0'
APP_BUILD = 'zip-aes-1'
FROZEN = bool(getattr(sys, 'frozen', False))
SELFTEST = '--selftest' in sys.argv
for _stream in ('stdout', 'stderr'):
    if getattr(sys, _stream, None) is None:
        setattr(sys, _stream, open(os.devnull, 'w', encoding='utf-8'))
SHARED_DIR = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'FileContain'
SOURCE_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
if SELFTEST:
    os.environ['FILECONTAIN_DATA'] = tempfile.mkdtemp(prefix='filecontain-selftest-')

def resolve_data_dir() -> tuple[Path, str]:
    override = os.environ.get('FILECONTAIN_DATA')
    if override:
        return (Path(override).expanduser(), 'custom (FILECONTAIN_DATA)')
    if FROZEN:
        return (SHARED_DIR, 'installed app')
    if (SOURCE_DIR / 'PROJECTS').is_dir() or (SOURCE_DIR / 'config.json').exists():
        return (SOURCE_DIR, 'source, local folder')
    return (SHARED_DIR, 'source, shared folder')
BASE_DIR, DATA_MODE = resolve_data_dir()
if BASE_DIR == SHARED_DIR and (not BASE_DIR.exists()) and (SHARED_DIR.parent / 'FileSpace').exists():
    try:
        (SHARED_DIR.parent / 'FileSpace').rename(BASE_DIR)
    except OSError:
        pass
BASE_DIR.mkdir(parents=True, exist_ok=True)
RESOURCE_DIR = Path(getattr(sys, '_MEIPASS', SOURCE_DIR)) if FROZEN else SOURCE_DIR
ICON_FILE = RESOURCE_DIR / 'filecontain.ico'
PROJECTS_DIR = BASE_DIR / 'PROJECTS'
TRASH_DIR = BASE_DIR / 'TRASH'
CONFIG_FILE = BASE_DIR / 'config.json'
MANIFEST_NAME = 'filecontain.json'
LEGACY_MANIFEST_NAME = 'filespace.json'
LOG_FILE = BASE_DIR / 'filecontain.log'

def log(message: str):
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 524288:
            LOG_FILE.replace(LOG_FILE.with_name('filecontain.log.1'))
        with LOG_FILE.open('a', encoding='utf-8') as handle:
            handle.write(f'{datetime.now().isoformat(timespec='seconds')}  {message}\n')
    except OSError:
        pass

def log_exception(context: str, exc: BaseException, tb=None):
    import traceback
    log(f'{context}: ' + ''.join(traceback.format_exception(type(exc), exc, tb or exc.__traceback__)).rstrip())

def _excepthook(exc_type, exc, tb):
    log_exception('Unhandled error', exc, tb)
sys.excepthook = _excepthook
threading.excepthook = lambda args: log_exception(f'Thread {getattr(args.thread, 'name', '?')}', args.exc_value, args.exc_traceback)
if sys.platform.startswith('win'):
    UI_FONT, MONO_FONT = ('Segoe UI', 'Consolas')
elif sys.platform == 'darwin':
    UI_FONT, MONO_FONT = ('Helvetica Neue', 'Menlo')
else:
    UI_FONT, MONO_FONT = ('DejaVu Sans', 'DejaVu Sans Mono')
CATEGORIES = {'Documents': {'.pdf', '.md', '.txt', '.doc', '.docx', '.odt', '.rtf', '.ppt', '.pptx', '.odp', '.html', '.htm', '.epub'}, 'Images': {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff', '.svg', '.heic', '.ico', '.psd'}, 'Videos': {'.mp4', '.mkv', '.mov', '.avi', '.wmv', '.webm', '.m4v', '.mpeg', '.mpg'}, 'Audio': {'.mp3', '.wav', '.flac', '.aac', '.ogg', '.m4a', '.wma'}, 'Spreadsheets': {'.xlsx', '.xls', '.csv', '.ods', '.tsv'}, 'Code': {'.py', '.js', '.ts', '.jsx', '.tsx', '.lua', '.luau', '.c', '.cpp', '.h', '.hpp', '.cs', '.java', '.go', '.rs', '.json', '.xml', '.yml', '.yaml', '.toml', '.css', '.sh', '.bat', '.ps1', '.sql', '.ini', '.cfg', '.ino'}, 'Models': {'.blend', '.fbx', '.obj', '.glb', '.gltf', '.stl', '.3ds', '.dae', '.rbxm', '.rbxl'}, 'Archives': {'.zip', '.rar', '.7z', '.tar', '.gz', '.tgz'}}
CATEGORY_ORDER = ['Documents', 'Images', 'Videos', 'Audio', 'Spreadsheets', 'Code', 'Models', 'Archives', 'Other']
CATEGORY_COLORS = {'Documents': '#6C9BD2', 'Images': '#7DBE8F', 'Videos': '#B38CD8', 'Audio': '#D9A55B', 'Spreadsheets': '#4FB3A5', 'Code': '#D98A8A', 'Models': '#C9B15D', 'Archives': '#9A9AA6', 'Other': '#8B9098'}
PREVIEW_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff', '.ico'}
TEXT_EXTS = {'.txt', '.md', '.csv', '.tsv', '.json', '.log', '.py', '.js', '.ts', '.jsx', '.tsx', '.html', '.htm', '.css', '.xml', '.yml', '.yaml', '.toml', '.ini', '.cfg', '.lua', '.luau', '.c', '.cpp', '.h', '.hpp', '.cs', '.java', '.go', '.rs', '.sh', '.bat', '.ps1', '.sql', '.ino'}
STORED_EXTS = {'.zip', '.7z', '.rar', '.gz', '.tgz', '.jpg', '.jpeg', '.png', '.webp', '.gif', '.mp4', '.mkv', '.mov', '.webm', '.avi', '.mp3', '.aac', '.ogg', '.m4a', '.flac', '.docx', '.xlsx', '.pptx', '.odt', '.ods', '.odp', '.heic', '.epub'}
SORTS = {'Date added': 'date', 'Name': 'name', 'Size': 'size', 'Type': 'type'}
INVALID_CHARS = '<>:"/\\|?*'
RESERVED_NAMES = {'con', 'prn', 'aux', 'nul'} | {f'com{i}' for i in range(1, 10)} | {f'lpt{i}' for i in range(1, 10)}
THEMES = {'dark': {'mode': 'dark', 'bg': '#0F1012', 'side': '#131417', 'panel': '#17181C', 'raised': '#1F2126', 'line': '#26282D', 'text': '#ECEDEF', 'muted': '#8A8F98', 'accent': '#2A4FD6', 'accent_hover': '#3D63EC', 'accent_text': '#FFFFFF', 'accent_soft': '#1B2A5E', 'badge_text': '#9DB2FF', 'hover': '#1B1D22', 'danger': '#E5757B', 'input': '#141519', 'scrim': '#08090A'}, 'light': {'mode': 'light', 'bg': '#F6F6F4', 'side': '#EEEEEB', 'panel': '#FFFFFF', 'raised': '#EFEFEB', 'line': '#E0E0DB', 'text': '#1A1B1D', 'muted': '#76797F', 'accent': '#2A4FD6', 'accent_hover': '#2141B0', 'accent_text': '#FFFFFF', 'accent_soft': '#D9E2FF', 'badge_text': '#2A4FD6', 'hover': '#E8E8E4', 'danger': '#C4474F', 'input': '#FFFFFF', 'scrim': '#1E1F22'}}
RESAMPLE = None
if PIL_OK:
    RESAMPLE = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS')

def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')

def fmt_date(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime('%b %d, %Y').replace(' 0', ' ')
    except (TypeError, ValueError):
        return str(value or '')[:10]

def fmt_datetime(value: str) -> str:
    try:
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is not None:
            moment = moment.astimezone()
        return moment.strftime('%b %d, %Y  ·  %H:%M').replace(' 0', ' ', 1)
    except (TypeError, ValueError):
        return str(value or '')[:16]

def clean_notes(raw: Any, legacy: Any='', author: str='Unknown', date: str='') -> list[dict]:
    notes = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            text = str(item.get('text', '')).strip()
            if not text:
                continue
            notes.append({'id': str(item.get('id') or uuid.uuid4()), 'author': str(item.get('author') or 'Unknown')[:48], 'text': text[:4000], 'created_at': str(item.get('created_at') or date or now_iso())})
    legacy_text = str(legacy or '').strip()
    if legacy_text:
        notes.insert(0, {'id': str(uuid.uuid4()), 'author': str(author or 'Unknown')[:48], 'text': legacy_text[:4000], 'created_at': str(date or now_iso())})
    return notes

def render_pdf_page(path: Path, page_index: int, px_width: int):
    doc = fitz.open(str(path))
    try:
        if doc.needs_pass:
            raise ValueError('This PDF is password protected.')
        count = doc.page_count
        if count == 0:
            raise ValueError('This PDF has no pages.')
        index = max(0, min(page_index, count - 1))
        page = doc[index]
        zoom = min(8.0, max(0.1, px_width / page.rect.width))
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return (count, Image.frombytes('RGB', (pix.width, pix.height), pix.samples), index)
    finally:
        doc.close()

def safe_name(name: str) -> str:
    cleaned = ''.join(('_' if c in INVALID_CHARS or ord(c) < 32 else c for c in str(name)))
    cleaned = cleaned.strip().rstrip('. ')
    if cleaned and cleaned.split('.')[0].lower() in RESERVED_NAMES:
        cleaned = '_' + cleaned
    return cleaned

def human_size(size: float) -> str:
    value = float(size)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if value < 1024 or unit == 'TB':
            return f'{int(value)} B' if unit == 'B' else f'{value:.1f} {unit}'
        value /= 1024
    return f'{value:.1f} TB'

def plural(count: int, word: str) -> str:
    return f'{count} {word}' if count == 1 else f'{count} {word}s'

def ellipsis(text: str, limit: int) -> str:
    text = str(text)
    return text if len(text) <= limit else text[:max(1, limit - 1)].rstrip() + '…'

def category_for(path: Path) -> str:
    ext = path.suffix.lower()
    for category, extensions in CATEGORIES.items():
        if ext in extensions:
            return category
    return 'Other'

def norm_tag(raw: str) -> str:
    tag = ' '.join(str(raw).replace('#', ' ').split()).strip().lower()
    return tag.replace(' ', '-')[:24]

def split_tags(text: str) -> list[str]:
    seen, result = (set(), [])
    for part in re.split('[,#;]+', text):
        tag = norm_tag(part)
        if tag and tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result

def atomic_json_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('w', encoding='utf-8') as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)

def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        with path.open('r', encoding='utf-8') as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else dict(default)
    except (OSError, ValueError):
        backup = path.with_name(path.name + '.corrupt-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
        try:
            shutil.copy2(path, backup)
        except OSError:
            pass
        return dict(default)

def unique_destination(folder: Path, filename: str) -> Path:
    candidate = folder / filename
    if not candidate.exists():
        return candidate
    stem, suffix = (Path(filename).stem, Path(filename).suffix)
    index = 2
    while True:
        candidate = folder / f'{stem} ({index}){suffix}'
        if not candidate.exists():
            return candidate
        index += 1

def unique_folder(base: Path, name: str) -> Path:
    candidate = base / name
    index = 2
    while candidate.exists():
        candidate = base / f'{name} ({index})'
        index += 1
    return candidate

def copy_hashed(source: Path, destination: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with source.open('rb') as reader, destination.open('wb') as writer:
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
    return (digest.hexdigest(), total)

def read_text_preview(path: Path, limit: int=6000) -> str | None:
    try:
        with path.open('rb') as handle:
            data = handle.read(limit * 4)
    except OSError:
        return None
    if b'\x00' in data:
        return None
    return data.decode('utf-8', errors='replace')[:limit]

def ext_badge(rec: dict) -> str:
    return (rec.get('extension') or '').lstrip('.').upper()[:4] or 'FILE'

def can_preview_image(ext: str) -> bool:
    return PIL_OK and (ext in PREVIEW_EXTS or (ext == '.pdf' and PDF_OK))

def render_image(path: Path, box: tuple[int, int], square: bool=False):
    ext = path.suffix.lower()
    if ext == '.pdf':
        doc = fitz.open(str(path))
        try:
            page = doc[0]
            ratios = (box[0] / page.rect.width, box[1] / page.rect.height)
            zoom = min(4.0, max(ratios) if square else min(ratios))
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            img = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        finally:
            doc.close()
    else:
        img = Image.open(path)
        try:
            img.draft('RGB', (box[0] * 2, box[1] * 2))
        except Exception:
            pass
        img = ImageOps.exif_transpose(img)
    img = img.convert('RGBA') if img.mode in ('RGBA', 'LA', 'P') else img.convert('RGB')
    if square:
        return ImageOps.fit(img, box, RESAMPLE)
    img.thumbnail(box, RESAMPLE)
    return img

def new_record(path: Path, category: str, sha: str | None=None, source: str='', original: str | None=None) -> dict:
    return {'id': str(uuid.uuid4()), 'name': path.name, 'original_name': original or path.name, 'category': category, 'relative_path': f'{category}/{path.name}', 'source_path': source, 'extension': path.suffix.lower(), 'size': path.stat().st_size, 'imported_at': now_iso(), 'comment': '', 'notes': [], 'tags': [], 'favorite': False, 'sha256': sha}

def expand_sources(sources: list[Path]) -> list[Path]:
    files: list[Path] = []
    for source in sources:
        if source.is_dir():
            for root, dirs, names in os.walk(source):
                dirs[:] = sorted((d for d in dirs if not d.startswith('.')))
                for name in sorted(names):
                    if name.startswith('.') or name.lower() in {'thumbs.db', 'desktop.ini'}:
                        continue
                    files.append(Path(root) / name)
        elif source.is_file():
            files.append(source)
    return files
try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    AES_OK = True
except ImportError:
    AES_OK = False
AES_EXTRA_ID = 39169
AES_STRENGTHS = {1: (16, 8), 2: (24, 12), 3: (32, 16)}
ZIP64_LIMIT = 4294967295
INTEGRITY_MESSAGE = 'A file failed its integrity check: the ZIP is corrupted or was modified.'

class WrongPassword(Exception):
    pass

class PasswordRequired(Exception):
    pass

def require_aes():
    if not AES_OK:
        raise RuntimeError('Password-protected ZIPs need the cryptography package:  py -m pip install cryptography')

def aes_keys(password: bytes, salt: bytes, key_length: int) -> tuple[bytes, bytes, bytes]:
    material = hashlib.pbkdf2_hmac('sha1', password, salt, 1000, 2 * key_length + 2)
    return (material[:key_length], material[key_length:2 * key_length], material[2 * key_length:])

class CounterStream:

    def __init__(self, key: bytes):
        self.encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
        self.counter = 1
        self.pool = b''

    def keystream(self, size: int) -> bytes:
        missing = size - len(self.pool)
        if missing > 0:
            blocks = (missing + 15) // 16
            counters = bytearray(blocks * 16)
            if sys.byteorder == 'little':
                memoryview(counters).cast('Q')[0::2] = array('Q', range(self.counter, self.counter + blocks))
            else:
                for index in range(blocks):
                    counters[index * 16:index * 16 + 8] = (self.counter + index).to_bytes(8, 'little')
            self.counter += blocks
            self.pool += self.encryptor.update(bytes(counters))
        stream, self.pool = (self.pool[:size], self.pool[size:])
        return stream

    def process(self, data: bytes) -> bytes:
        size = len(data)
        if not size:
            return b''
        return (int.from_bytes(data, 'little') ^ int.from_bytes(self.keystream(size), 'little')).to_bytes(size, 'little')

def dos_datetime(timestamp: float) -> tuple[int, int]:
    moment = time.localtime(timestamp)
    year = min(2107, max(1980, moment.tm_year))
    return (moment.tm_hour << 11 | moment.tm_min << 5 | moment.tm_sec // 2, year - 1980 << 9 | moment.tm_mon << 5 | moment.tm_mday)

def find_aes_extra(extra: bytes) -> tuple[int, int, int] | None:
    position = 0
    while position + 4 <= len(extra):
        ident, length = struct.unpack('<HH', extra[position:position + 4])
        body = extra[position + 4:position + 4 + length]
        if ident == AES_EXTRA_ID and length >= 7:
            version, _vendor, strength, method = struct.unpack('<H2sBH', body[:7])
            return (version, strength, method)
        position += 4 + length
    return None

class AesZipWriter:
    CHUNK = 1 << 18

    def __init__(self, path: Path, password: str, force_zip64: bool=False):
        require_aes()
        self.fp = open(path, 'wb')
        self.password = password.encode('utf-8')
        self.force_zip64 = force_zip64
        self.entries: list[dict] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.close()
        else:
            self.fp.close()
        return False

    def add_file(self, source: Path, arcname: str, stored: bool=False):
        info = source.stat()
        with source.open('rb') as handle:
            self.write_entry(arcname, handle.read, info.st_size, stored or info.st_size == 0, info.st_mtime)

    def add_bytes(self, arcname: str, data: bytes):
        stream = io.BytesIO(data)
        self.write_entry(arcname, stream.read, len(data), len(data) == 0, time.time())

    def write_entry(self, arcname: str, read: Callable[[int], bytes], expected: int, stored: bool, mtime: float):
        name = arcname.replace('\\', '/').encode('utf-8')
        big = self.force_zip64 or expected >= 2147483647
        method = 0 if stored else 8
        dos_time, dos_date = dos_datetime(mtime)
        aes_extra = struct.pack('<HHH2sBH', AES_EXTRA_ID, 7, 2, b'AE', 3, method)
        zip64_extra = struct.pack('<HHQQ', 1, 16, 0, 0) if big else b''
        extra = zip64_extra + aes_extra
        offset = self.fp.tell()
        sizes = ZIP64_LIMIT if big else 0
        self.fp.write(struct.pack('<IHHHHHIIIHH', 67324752, 51, 2049, 99, dos_time, dos_date, 0, sizes, sizes, len(name), len(extra)))
        self.fp.write(name)
        zip64_position = self.fp.tell()
        self.fp.write(extra)
        salt = os.urandom(16)
        aes_key, mac_key, verifier = aes_keys(self.password, salt, 32)
        stream = CounterStream(aes_key)
        mac = hmac.new(mac_key, digestmod='sha1')
        self.fp.write(salt + verifier)
        compressor = zlib.compressobj(6, zlib.DEFLATED, -15) if method == 8 else None
        cipher_total = raw_total = 0
        while True:
            chunk = read(self.CHUNK)
            if not chunk:
                break
            raw_total += len(chunk)
            block = compressor.compress(chunk) if compressor else chunk
            if block:
                encrypted = stream.process(block)
                mac.update(encrypted)
                self.fp.write(encrypted)
                cipher_total += len(encrypted)
        if compressor:
            block = compressor.flush()
            if block:
                encrypted = stream.process(block)
                mac.update(encrypted)
                self.fp.write(encrypted)
                cipher_total += len(encrypted)
        self.fp.write(mac.digest()[:10])
        compressed = 16 + 2 + cipher_total + 10
        end = self.fp.tell()
        if big:
            self.fp.seek(zip64_position + 4)
            self.fp.write(struct.pack('<QQ', raw_total, compressed))
        else:
            if compressed >= ZIP64_LIMIT or raw_total >= ZIP64_LIMIT:
                raise ValueError(f'{arcname} changed size while it was being exported.')
            self.fp.seek(offset + 18)
            self.fp.write(struct.pack('<II', compressed, raw_total))
        self.fp.seek(end)
        self.entries.append({'name': name, 'method': method, 'time': dos_time, 'date': dos_date, 'compressed': compressed, 'size': raw_total, 'offset': offset, 'big': big})

    def close(self):
        start = self.fp.tell()
        wide = self.force_zip64
        for entry in self.entries:
            extra_64 = b''
            sizes_64 = entry['big']
            offset_64 = entry['offset'] >= ZIP64_LIMIT
            values = []
            if sizes_64:
                values += [entry['size'], entry['compressed']]
            if offset_64:
                values.append(entry['offset'])
            if values:
                extra_64 = struct.pack('<HH' + 'Q' * len(values), 1, 8 * len(values), *values)
            extra = extra_64 + struct.pack('<HHH2sBH', AES_EXTRA_ID, 7, 2, b'AE', 3, entry['method'])
            self.fp.write(struct.pack('<IHHHHHHIIIHHHHHII', 33639248, 51, 51, 2049, 99, entry['time'], entry['date'], 0, ZIP64_LIMIT if sizes_64 else entry['compressed'], ZIP64_LIMIT if sizes_64 else entry['size'], len(entry['name']), len(extra), 0, 0, 0, 0, ZIP64_LIMIT if offset_64 else entry['offset']))
            self.fp.write(entry['name'])
            self.fp.write(extra)
        end = self.fp.tell()
        size, count = (end - start, len(self.entries))
        if wide or count >= 65535 or start >= ZIP64_LIMIT or (size >= ZIP64_LIMIT):
            self.fp.write(struct.pack('<IQHHIIQQQQ', 101075792, 44, 51, 51, 0, 0, count, count, size, start))
            self.fp.write(struct.pack('<IIQI', 117853008, 0, end, 1))
            self.fp.write(struct.pack('<IHHHHIIH', 101010256, 0, 0, 65535, 65535, ZIP64_LIMIT, ZIP64_LIMIT, 0))
        else:
            self.fp.write(struct.pack('<IHHHHIIH', 101010256, 0, 0, count, count, size, start, 0))
        self.fp.close()

class PlainZipWriter:

    def __init__(self, path: Path):
        self.archive = zipfile.ZipFile(path, 'w', allowZip64=True)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.archive.close()
        return False

    def add_file(self, source: Path, arcname: str, stored: bool=False):
        method = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
        self.archive.write(source, arcname, compress_type=method)

    def add_bytes(self, arcname: str, data: bytes):
        self.archive.writestr(arcname, data)

class AesReader:
    CHUNK = 1 << 20

    def __init__(self, path: Path, info: zipfile.ZipInfo, password: str, decrypt: bool=True):
        require_aes()
        found = find_aes_extra(info.extra)
        if found is None:
            raise ValueError('This ZIP entry is not AES encrypted.')
        self.version, strength, self.method = found
        if strength not in AES_STRENGTHS or self.method not in (0, 8):
            raise ValueError('This ZIP uses an unsupported encryption or compression setting.')
        key_length, salt_length = AES_STRENGTHS[strength]
        self.info, self.decrypt = (info, decrypt)
        self.raw = open(path, 'rb')
        try:
            self.raw.seek(info.header_offset)
            header = self.raw.read(30)
            if len(header) < 30 or header[:4] != b'PK\x03\x04':
                raise ValueError('The ZIP archive is damaged.')
            name_length, extra_length = struct.unpack('<HH', header[26:30])
            self.raw.seek(info.header_offset + 30 + name_length + extra_length)
            salt = self.raw.read(salt_length)
            verifier = self.raw.read(2)
            aes_key, mac_key, expected = aes_keys(password.encode('utf-8'), salt, key_length)
            if verifier != expected:
                raise WrongPassword('Wrong password.')
            self.cipher_left = info.compress_size - salt_length - 2 - 10
            if self.cipher_left < 0:
                raise ValueError('The ZIP archive is damaged.')
        except BaseException:
            self.raw.close()
            raise
        self.stream = CounterStream(aes_key)
        self.mac = hmac.new(mac_key, digestmod='sha1')
        self.inflater = zlib.decompressobj(-15) if self.method == 8 else None
        self.crc = 0
        self.pending = b''
        self.finished = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def close(self):
        self.raw.close()

    def advance(self):
        if self.cipher_left > 0:
            block = self.raw.read(min(self.CHUNK, self.cipher_left))
            if not block:
                raise ValueError('The ZIP archive is truncated.')
            self.cipher_left -= len(block)
            self.mac.update(block)
            if self.decrypt:
                plain = self.stream.process(block)
                if self.inflater:
                    try:
                        plain = self.inflater.decompress(plain)
                    except zlib.error as exc:
                        raise ValueError(INTEGRITY_MESSAGE) from exc
                self.crc = zlib.crc32(plain, self.crc)
                self.pending += plain
        if self.cipher_left == 0 and (not self.finished):
            if self.decrypt and self.inflater:
                try:
                    tail = self.inflater.flush()
                except zlib.error as exc:
                    raise ValueError(INTEGRITY_MESSAGE) from exc
                self.crc = zlib.crc32(tail, self.crc)
                self.pending += tail
            auth = self.raw.read(10)
            if len(auth) < 10 or not hmac.compare_digest(self.mac.digest()[:10], auth):
                raise ValueError(INTEGRITY_MESSAGE)
            if self.decrypt and self.version == 1 and (self.crc & 4294967295 != self.info.CRC):
                raise ValueError(INTEGRITY_MESSAGE)
            self.finished = True

    def read(self, size: int=-1) -> bytes:
        while not self.finished and (size < 0 or len(self.pending) < size):
            self.advance()
        if size < 0:
            data, self.pending = (self.pending, b'')
        else:
            data, self.pending = (self.pending[:size], self.pending[size:])
        return data

    def drain(self):
        while not self.finished:
            self.advance()

class ZipSource:

    def __init__(self, path: Path, password: str | None=None):
        self.path = Path(path)
        self.password = password
        self.zf = zipfile.ZipFile(self.path)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.zf.close()
        return False

    def infolist(self) -> list[zipfile.ZipInfo]:
        return self.zf.infolist()

    def encrypted_entries(self) -> list[zipfile.ZipInfo]:
        return [i for i in self.zf.infolist() if i.flag_bits & 1 and (not i.is_dir())]

    @property
    def protected(self) -> bool:
        return bool(self.encrypted_entries())

    @staticmethod
    def is_aes(info: zipfile.ZipInfo) -> bool:
        return info.compress_type == 99 and find_aes_extra(info.extra) is not None

    def open(self, info: zipfile.ZipInfo):
        if info.flag_bits & 1:
            if self.password is None:
                raise PasswordRequired('This ZIP is password protected.')
            if self.is_aes(info):
                return AesReader(self.path, info, self.password)
            try:
                return self.zf.open(info, pwd=self.password.encode('utf-8'))
            except RuntimeError as exc:
                raise WrongPassword('Wrong password.') from exc
        return self.zf.open(info)

    def read(self, info: zipfile.ZipInfo) -> bytes:
        with self.open(info) as reader:
            return reader.read()

    def check_password(self):
        encrypted = self.encrypted_entries()
        if not encrypted:
            return
        if self.password is None:
            raise PasswordRequired('This ZIP is password protected.')
        info = encrypted[0]
        if self.is_aes(info):
            AesReader(self.path, info, self.password, decrypt=False).close()
        else:
            with self.open(info) as reader:
                reader.read(1)

def verify_aes_archive(path: Path, password: str, expected_names: list[str]):
    with ZipSource(path, password) as archive:
        found = {i.filename for i in archive.infolist() if not i.is_dir()}
        missing = [n for n in expected_names if n not in found]
        if missing:
            raise ValueError(f'The exported ZIP is missing {len(missing)} file(s).')
        for info in archive.infolist():
            if info.is_dir():
                continue
            with AesReader(path, info, password, decrypt=False) as reader:
                reader.drain()

class Store:

    def __init__(self):
        PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
        TRASH_DIR.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.config = load_json(CONFIG_FILE, {})
        defaults = {'theme': 'dark', 'last_project': None, 'user_name': '', 'onboarded': False, 'sort': 'date', 'sort_desc': True, 'export_manifest': True, 'window': {}}
        for key, value in defaults.items():
            self.config.setdefault(key, value)
        if self.config['theme'] not in THEMES:
            self.config['theme'] = 'dark'
        self.save_config()

    def save_config(self):
        with self.lock:
            atomic_json_write(CONFIG_FILE, self.config)

    def set(self, **values):
        self.config.update(values)
        self.save_config()

    def project_dirs(self) -> list[Path]:
        return sorted((p for p in PROJECTS_DIR.iterdir() if p.is_dir() and (not p.name.startswith('.'))), key=lambda p: p.name.casefold())

    def read_project(self, folder: Path) -> dict:
        path = folder / 'project.json'
        data = load_json(path, {})
        changed = not path.exists()
        if not data.get('id'):
            data['id'] = str(uuid.uuid4())
            changed = True
        if not data.get('name'):
            data['name'] = folder.name
            changed = True
        data.setdefault('description', '')
        data.setdefault('created_at', now_iso())
        data.setdefault('updated_at', data['created_at'])
        clean = []
        for rec in data.get('files') if isinstance(data.get('files'), list) else []:
            if not isinstance(rec, dict) or not rec.get('id') or (not rec.get('relative_path')):
                continue
            rec.setdefault('name', Path(rec['relative_path']).name)
            rec.setdefault('original_name', rec['name'])
            rec.setdefault('category', category_for(Path(rec['name'])))
            rec.setdefault('extension', Path(rec['name']).suffix.lower())
            rec.setdefault('size', 0)
            rec.setdefault('comment', '')
            rec.setdefault('source_path', '')
            rec.setdefault('imported_at', data['created_at'])
            rec.setdefault('sha256', None)
            rec['tags'] = [t for t in rec['tags'] if isinstance(t, str)] if isinstance(rec.get('tags'), list) else []
            rec['favorite'] = bool(rec.get('favorite'))
            notes = clean_notes(rec.get('notes'), rec.get('comment'), self.config.get('user_name') or 'You', rec['imported_at'])
            if rec.get('notes') != notes or rec.get('comment'):
                changed = True
            rec['notes'] = notes
            rec['comment'] = ''
            clean.append(rec)
        data['files'] = clean
        if changed and folder.exists():
            self.write_project(folder, data)
        return data

    def write_project(self, folder: Path, data: dict):
        with self.lock:
            data['updated_at'] = now_iso()
            atomic_json_write(folder / 'project.json', data)

    def project_size(self, meta: dict) -> int:
        return sum((int(r.get('size', 0) or 0) for r in meta['files']))

    def create_project(self, name: str, description: str='') -> Path:
        name = safe_name(name)
        if not name:
            raise ValueError('Enter a project name.')
        folder = PROJECTS_DIR / name
        if folder.exists():
            raise FileExistsError('A project with that name already exists.')
        folder.mkdir(parents=True)
        self.write_project(folder, {'id': str(uuid.uuid4()), 'name': name, 'description': description.strip(), 'created_at': now_iso(), 'updated_at': now_iso(), 'files': []})
        return folder

    def rename_project(self, folder: Path, new_name: str) -> Path:
        new_name = safe_name(new_name)
        if not new_name:
            raise ValueError('Enter a project name.')
        target = PROJECTS_DIR / new_name
        if target.name != folder.name:
            same_place = target.exists() and target.resolve() == folder.resolve()
            if target.exists() and (not same_place):
                raise FileExistsError('Another project already uses that name.')
            with self.lock:
                if same_place:
                    temp = PROJECTS_DIR / f'.rename-{uuid.uuid4().hex[:8]}'
                    folder.rename(temp)
                    temp.rename(target)
                else:
                    folder.rename(target)
        meta = self.read_project(target)
        meta['name'] = new_name
        self.write_project(target, meta)
        return target

    def set_description(self, folder: Path, text: str):
        with self.lock:
            meta = self.read_project(folder)
            meta['description'] = text.strip()
            self.write_project(folder, meta)

    def trash_project(self, folder: Path) -> Path:
        bucket = TRASH_DIR / f'project_{datetime.now().strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:6]}'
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
        meta['name'] = destination.name
        self.write_project(destination, meta)
        return destination

    def locate_record(self, folder: Path, record: dict) -> Path:
        root = folder.resolve()
        candidate = (folder / record.get('relative_path', '')).resolve()
        if candidate != root and root not in candidate.parents:
            raise ValueError('The stored file path is not valid.')
        return candidate

    def get_record(self, folder: Path, record_id: str) -> dict | None:
        return next((r for r in self.read_project(folder)['files'] if r['id'] == record_id), None)

    def all_records(self) -> list[tuple[Path, dict]]:
        rows = []
        for folder in self.project_dirs():
            for record in self.read_project(folder)['files']:
                rows.append((folder, record))
        return rows

    def all_tags(self) -> Counter:
        counter: Counter = Counter()
        for _, record in self.all_records():
            counter.update(record['tags'])
        return counter

    def update_records(self, folder: Path, ids: set, mutate: Callable[[dict], None]):
        with self.lock:
            meta = self.read_project(folder)
            for record in meta['files']:
                if record['id'] in ids:
                    mutate(record)
            self.write_project(folder, meta)

    def add_note(self, folder: Path, record_id: str, author: str, text: str) -> dict:
        text = text.strip()
        if not text:
            raise ValueError('Write something first.')
        note = {'id': str(uuid.uuid4()), 'author': (author.strip() or 'Anonymous')[:48], 'text': text[:4000], 'created_at': now_iso()}
        found = []

        def mutate(record):
            record['notes'].append(note)
            found.append(True)
        self.update_records(folder, {record_id}, mutate)
        if not found:
            raise KeyError('That file no longer exists in this project.')
        return note

    def delete_note(self, folder: Path, record_id: str, note_id: str):
        self.update_records(folder, {record_id}, lambda r: r.__setitem__('notes', [n for n in r['notes'] if n['id'] != note_id]))

    def import_paths(self, folder: Path, sources: list[Path], progress: Callable[[int, int], None] | None=None) -> dict:
        files = expand_sources(sources)
        known = {r['sha256'] for r in self.read_project(folder)['files'] if r.get('sha256')}
        imported, duplicates, errors = ([], [], [])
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
                errors.append(f'{source.name}: {exc}')
            if progress:
                progress(index, len(files))
        with self.lock:
            meta = self.read_project(folder)
            meta['files'].extend(imported)
            self.write_project(folder, meta)
        return {'imported': imported, 'duplicates': duplicates, 'errors': errors}

    def remove_records(self, folder: Path, ids: set) -> list[tuple[dict, Path | None]]:
        removed = []
        with self.lock:
            meta = self.read_project(folder)
            kept = []
            for record in meta['files']:
                if record['id'] not in ids:
                    kept.append(record)
                    continue
                trash_file = None
                path = self.locate_record(folder, record)
                if path.exists():
                    bucket = TRASH_DIR / f'file_{datetime.now().strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:6]}'
                    bucket.mkdir(parents=True)
                    trash_file = bucket / path.name
                    shutil.move(str(path), str(trash_file))
                    atomic_json_write(bucket / 'trash.json', {'kind': 'file', 'project': folder.name, 'record': record})
                removed.append((record, trash_file))
            meta['files'] = kept
            self.write_project(folder, meta)
        return removed

    def restore_records(self, folder: Path, removed: list[tuple[dict, Path | None]]):
        with self.lock:
            meta = self.read_project(folder)
            for record, trash_file in removed:
                if trash_file is not None and trash_file.exists():
                    target_dir = folder / record['category']
                    target_dir.mkdir(parents=True, exist_ok=True)
                    destination = unique_destination(target_dir, trash_file.name)
                    shutil.move(str(trash_file), str(destination))
                    record['name'] = destination.name
                    record['relative_path'] = f'{record['category']}/{destination.name}'
                    for leftover in (trash_file.parent / 'trash.json', trash_file.parent):
                        try:
                            leftover.unlink() if leftover.is_file() else leftover.rmdir()
                        except OSError:
                            pass
                meta['files'].append(record)
            self.write_project(folder, meta)

    def rename_record(self, folder: Path, record_id: str, new_name: str):
        new_name = safe_name(new_name)
        if not new_name:
            raise ValueError('Enter a file name.')
        with self.lock:
            meta = self.read_project(folder)
            record = next((r for r in meta['files'] if r['id'] == record_id), None)
            if not record:
                raise KeyError('That file no longer exists in this project.')
            old_path = self.locate_record(folder, record)
            if Path(new_name).suffix == '':
                new_name += old_path.suffix
            if new_name == old_path.name:
                return
            target = unique_destination(old_path.parent, new_name)
            old_path.rename(target)
            record['name'] = target.name
            record['relative_path'] = f'{record['category']}/{target.name}'
            record['extension'] = target.suffix.lower()
            self.write_project(folder, meta)

    def move_records(self, folder: Path, ids: set, category: str) -> int:
        if category not in CATEGORY_ORDER:
            raise ValueError('Unknown category.')
        moved = 0
        with self.lock:
            meta = self.read_project(folder)
            for record in meta['files']:
                if record['id'] not in ids or record['category'] == category:
                    continue
                old_path = self.locate_record(folder, record)
                target_dir = folder / category
                target_dir.mkdir(parents=True, exist_ok=True)
                target = unique_destination(target_dir, old_path.name)
                shutil.move(str(old_path), str(target))
                record['name'] = target.name
                record['category'] = category
                record['relative_path'] = f'{category}/{target.name}'
                moved += 1
            self.write_project(folder, meta)
        return moved

    def sync_project(self, folder: Path) -> tuple[int, int]:
        with self.lock:
            meta = self.read_project(folder)
            kept, known, removed, added = ([], set(), 0, 0)
            for record in meta['files']:
                try:
                    present = self.locate_record(folder, record).is_file()
                except ValueError:
                    present = False
                if present:
                    kept.append(record)
                    known.add(record['relative_path'])
                else:
                    removed += 1
            for category in CATEGORY_ORDER:
                category_dir = folder / category
                if not category_dir.is_dir():
                    continue
                for path in sorted(category_dir.iterdir()):
                    relative = f'{category}/{path.name}'
                    if path.is_file() and (not path.name.startswith('.')) and (relative not in known):
                        kept.append(new_record(path, category))
                        added += 1
            meta['files'] = kept
            self.write_project(folder, meta)
        return (added, removed)

    def export_zip(self, destination: Path, groups: list[tuple[Path, list[dict]]], include_manifest: bool=True, progress: Callable[[int, int], None] | None=None, password: str | None=None) -> tuple[int, int]:
        destination = Path(destination)
        if password:
            require_aes()
        total = sum((len(records) for _, records in groups))
        done = written = 0
        names: list[str] = []
        partial = destination.with_name(destination.name + '.part')
        try:
            with AesZipWriter(partial, password) if password else PlainZipWriter(partial) as archive:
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
                        arcname = f'{folder.name}/{record['relative_path']}'
                        archive.add_file(path, arcname, path.suffix.lower() in STORED_EXTS)
                        names.append(arcname)
                        written += 1
                        manifest_files.append({'path': record['relative_path'], 'name': record['name'], 'category': record['category'], 'size': record.get('size', 0), 'tags': record['tags'], 'notes': record['notes'], 'imported_at': record.get('imported_at', ''), 'original_name': record.get('original_name', record['name']), 'favorite': record['favorite'], 'sha256': record.get('sha256')})
                    if include_manifest:
                        meta = self.read_project(folder)
                        manifest = {'app': APP_NAME, 'version': APP_VERSION, 'exported_at': now_iso(), 'project': {'name': folder.name, 'description': meta.get('description', ''), 'created_at': meta.get('created_at', '')}, 'files': manifest_files}
                        arcname = f'{folder.name}/{MANIFEST_NAME}'
                        archive.add_bytes(arcname, json.dumps(manifest, indent=2, ensure_ascii=False).encode('utf-8'))
                        names.append(arcname)
            if password:
                verify_aes_archive(partial, password, names)
            partial.replace(destination)
        except Exception:
            try:
                partial.unlink()
            except OSError:
                pass
            raise
        return (written, destination.stat().st_size)

    def zip_is_protected(self, zip_path: Path) -> bool:
        with ZipSource(zip_path) as archive:
            return archive.protected

    def check_zip_password(self, zip_path: Path, password: str):
        with ZipSource(zip_path, password) as archive:
            archive.check_password()

    def import_zip(self, zip_path: Path, progress: Callable[[int, int], None] | None=None, password: str | None=None) -> list[Path]:
        created: list[Path] = []
        current: list[Path] = []
        try:
            with ZipSource(zip_path, password) as archive:
                archive.check_password()
                groups: dict[str, list] = {}
                for info in archive.infolist():
                    if info.is_dir():
                        continue
                    parts = [p for p in info.filename.replace('\\', '/').split('/') if p not in ('', '.')]
                    if not parts or any((p == '..' for p in parts)) or ':' in parts[0]:
                        continue
                    groups.setdefault(parts[0] if len(parts) > 1 else '', []).append((info, parts))
                if not groups:
                    raise ValueError('This ZIP archive has no files.')
                total = sum((len(members) for members in groups.values()))
                done = 0
                for top, members in groups.items():
                    manifest: dict = {}
                    for info, parts in members:
                        if (parts[1:] if top else parts) in ([MANIFEST_NAME], [LEGACY_MANIFEST_NAME]):
                            try:
                                manifest = json.loads(archive.read(info).decode('utf-8'))
                            except (ValueError, UnicodeDecodeError):
                                manifest = {}
                    if not isinstance(manifest, dict):
                        manifest = {}
                    project_info = manifest.get('project') if isinstance(manifest.get('project'), dict) else {}
                    name = safe_name(project_info.get('name') or top or Path(zip_path).stem) or 'Imported project'
                    folder = unique_folder(PROJECTS_DIR, name)
                    folder.mkdir(parents=True)
                    current[:] = [folder]
                    lookup = {f.get('path'): f for f in manifest.get('files', []) if isinstance(f, dict)}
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
                        declared = '/'.join(relative)
                        category = relative[0] if len(relative) == 2 and relative[0] in CATEGORY_ORDER else category_for(Path(filename))
                        target_dir = folder / category
                        target_dir.mkdir(parents=True, exist_ok=True)
                        destination = unique_destination(target_dir, filename)
                        digest = hashlib.sha256()
                        with archive.open(info) as reader, destination.open('wb') as writer:
                            while True:
                                chunk = reader.read(1024 * 1024)
                                if not chunk:
                                    break
                                digest.update(chunk)
                                writer.write(chunk)
                        record = new_record(destination, category, digest.hexdigest(), '', filename)
                        saved = lookup.get(declared, {})
                        record['tags'] = [t for t in (norm_tag(x) for x in saved.get('tags', []) if isinstance(x, str)) if t]
                        record['notes'] = clean_notes(saved.get('notes'), saved.get('comment'), 'Unknown', record['imported_at'])
                        record['favorite'] = bool(saved.get('favorite', False))
                        if saved.get('imported_at'):
                            record['imported_at'] = str(saved['imported_at'])
                        if saved.get('original_name'):
                            record['original_name'] = str(saved['original_name'])
                        records.append(record)
                    self.write_project(folder, {'id': str(uuid.uuid4()), 'name': folder.name, 'description': str(project_info.get('description', '')), 'created_at': str(project_info.get('created_at') or now_iso()), 'updated_at': now_iso(), 'files': records})
                    created.append(folder)
                    current.clear()
        except BaseException:
            for leftover in created + current:
                shutil.rmtree(leftover, ignore_errors=True)
            raise
        return created

    def list_trash(self) -> list[dict]:
        items = []
        for bucket in sorted(TRASH_DIR.iterdir(), key=lambda p: p.name, reverse=True):
            if not bucket.is_dir():
                continue
            children = [c for c in bucket.iterdir() if c.name != 'trash.json']
            if not children:
                shutil.rmtree(bucket, ignore_errors=True)
                continue
            child = children[0]
            try:
                deleted = datetime.strptime(bucket.name.split('_')[1], '%Y%m%d-%H%M%S').astimezone().isoformat(timespec='seconds')
            except (IndexError, ValueError):
                deleted = ''
            item = {'bucket': str(bucket), 'path': str(child), 'label': child.name, 'deleted_at': deleted, 'size': 0, 'count': None, 'project': None, 'record': None, 'kind': 'file'}
            if bucket.name.startswith('project_') and child.is_dir():
                item['kind'] = 'project'
                files = load_json(child / 'project.json', {}).get('files')
                item['count'] = len(files) if isinstance(files, list) else None
            else:
                info = load_json(bucket / 'trash.json', {})
                item['project'] = str(info.get('project') or 'Restored files')
                item['record'] = info.get('record') if isinstance(info.get('record'), dict) else None
                try:
                    item['size'] = child.stat().st_size
                except OSError:
                    pass
            items.append(item)
        return items

    def restore_trash_item(self, item: dict) -> str:
        path = Path(item['path'])
        if not path.exists():
            raise FileNotFoundError('That item is no longer in the trash.')
        if item['kind'] == 'project':
            return self.restore_project(path).name
        name = safe_name(item['project']) or 'Restored files'
        folder = PROJECTS_DIR / name
        if not folder.exists():
            self.create_project(name)
        record = item['record']
        if not isinstance(record, dict) or not record.get('id') or (not record.get('category')):
            category = category_for(path)
            record = {'id': str(uuid.uuid4()), 'name': path.name, 'original_name': path.name, 'category': category, 'relative_path': f'{category}/{path.name}', 'source_path': '', 'extension': path.suffix.lower(), 'size': path.stat().st_size, 'imported_at': now_iso(), 'comment': '', 'notes': [], 'tags': [], 'favorite': False, 'sha256': None}
        self.restore_records(folder, [(record, path)])
        return name

    def delete_trash_item(self, item: dict):
        shutil.rmtree(Path(item['bucket']), ignore_errors=True)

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

def bind_tree(widget, sequence: str, handler):
    widget.bind(sequence, handler, add='+')
    for child in widget.winfo_children():
        bind_tree(child, sequence, handler)

def collect_texts(widget, found: list | None=None) -> list[str]:
    found = [] if found is None else found
    try:
        text = widget.cget('text')
        if isinstance(text, str) and text:
            found.append(text)
    except Exception:
        pass
    try:
        for child in widget.winfo_children():
            collect_texts(child, found)
    except Exception:
        pass
    return found

def settle(app, seconds: float=0.4):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.update()
        time.sleep(0.01)
