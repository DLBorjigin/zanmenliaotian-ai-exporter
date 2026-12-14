"""Local, versioned archives. DPAPI protects a random AES key, never a WeChat key."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import uuid

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = b'WXARCH01'
CHUNK = 1024 * 1024


class ArchiveError(RuntimeError):
    pass


def protect(data: bytes, *, decrypt: bool = False) -> bytes:
    if os.name != 'nt':
        raise ArchiveError('Offline archives require Windows user-level encryption.')
    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data), buffer)
    result = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    # UI forbidden; deliberately no LOCAL_MACHINE flag.
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ArchiveError('Cannot unlock archive with this Windows user and computer.')
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(result.data, 0, result.size)
        kernel.LocalFree(result.data)
        ctypes.memset(buffer, 0, len(data))


def _safe(root: Path, name: str) -> Path:
    rel = PurePosixPath(name)
    if not name or rel.is_absolute() or any(x in {'..', '.'} for x in rel.parts) or '\\' in name or ':' in name:
        raise ArchiveError('Invalid archive path.')
    result = root.joinpath(*rel.parts)
    if not result.resolve().is_relative_to(root.resolve()):
        raise ArchiveError('Archive path escapes its directory.')
    return result


def encrypt_file(source: Path, target: Path, key: bytes, aad: str) -> None:
    nonce = os.urandom(12)
    enc = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    enc.authenticate_additional_data(aad.encode('utf-8'))
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open('rb') as src, target.open('xb') as dst:
        dst.write(MAGIC + nonce)
        while block := src.read(CHUNK):
            dst.write(enc.update(block))
        dst.write(enc.finalize())
        dst.write(enc.tag)


def decrypt_file(source: Path, target: Path, key: bytes, aad: str) -> None:
    from cryptography.exceptions import InvalidTag
    target.parent.mkdir(parents=True, exist_ok=True)
    created = False
    try:
        with source.open('rb') as src:
            size = source.stat().st_size
            if size < 36 or src.read(8) != MAGIC:
                raise ArchiveError('Invalid encrypted archive object.')
            nonce = src.read(12)
            src.seek(-16, 2)
            tag = src.read(16)
            src.seek(20)
            dec = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
            dec.authenticate_additional_data(aad.encode('utf-8'))
            remaining = size - 36
            with target.open('xb') as dst:
                created = True
                while remaining:
                    block = src.read(min(CHUNK, remaining))
                    if not block:
                        raise ArchiveError('Truncated archive object.')
                    remaining -= len(block)
                    dst.write(dec.update(block))
                dst.write(dec.finalize())
    except (InvalidTag, OSError, ArchiveError) as exc:
        if created:
            target.unlink(missing_ok=True)
        raise ArchiveError('Archive integrity check failed; no export was produced.') from exc


def _generation(archive: Path, generation: str | None = None) -> Path:
    if generation is None:
        generation = (archive / 'CURRENT').read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[0-9a-f]{32}', generation):
        raise ArchiveError('Invalid archive generation.')
    result = _safe(archive, 'generations/' + generation)
    if result.is_symlink():
        raise ArchiveError('Archive links are not supported.')
    return result


def _metadata(generation: Path, key: bytes) -> dict:
    with tempfile.TemporaryDirectory(prefix='wechat-archive-meta-') as temp:
        target = Path(temp) / 'manifest.json'
        decrypt_file(generation / 'manifest.enc', target, key, 'manifest')
        manifest = json.loads(target.read_text(encoding='utf-8'))
    if manifest.get('schema') != 1:
        raise ArchiveError('Unsupported archive format.')
    return manifest


def info(archive: Path, generation: str | None = None) -> dict:
    gen = _generation(archive, generation)
    key = bytearray(protect((gen / 'key.dpapi').read_bytes(), decrypt=True))
    try:
        data = _metadata(gen, key)
        return {k: data[k] for k in ('label', 'created_utc', 'account_binding', 'assets_included', 'file_count', 'database_roles')} | {'generation': gen.name}
    finally:
        key[:] = b'\0' * len(key)


def _regular_files(root: Path):
    if root.is_symlink() or (hasattr(root, 'is_junction') and root.is_junction()):
        raise ArchiveError('Attachment root cannot be a directory link.')
    def failed(error):
        raise ArchiveError('Attachment directory could not be read completely.') from error
    for base, dirs, names in os.walk(root, followlinks=False, onerror=failed):
        for name in dirs + names:
            path = Path(base) / name
            if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
                raise ArchiveError('Attachment links are unsupported; archive was not updated.')
        for name in names:
            yield Path(base) / name


def _save(archive: Path, label: str, binding: str, databases: dict[str, Path], *,
         account_root: Path | None = None, image_key: bytes | None = None,
         image_xor_key: int | None = None, update: bool = False) -> dict:
    archive = archive.resolve()
    if (archive / 'CURRENT').exists():
        if not update:
            raise ArchiveError('Archive exists; use archive-update.')
        if info(archive)['account_binding'] != binding:
            raise ArchiveError('This account differs from the archive account; update refused.')
    elif update:
        raise ArchiveError('No existing archive to update.')
    elif archive.exists() and any(p.name != '.archive-lock' for p in archive.iterdir()):
        raise ArchiveError('Choose a new empty archive directory.')
    if account_root and (archive.is_relative_to(account_root.resolve()) or account_root.resolve().is_relative_to(archive)):
        raise ArchiveError('Archive and WeChat data directories must be separate.')
    archive.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    staging = archive / ('staging-' + token)
    staging.mkdir()
    key = bytearray(os.urandom(32))
    entries = []
    try:
        (staging / 'key.dpapi').write_bytes(protect(bytes(key)))
        def add(source, name):
            _safe(Path('check'), name)
            obj = 'objects/' + uuid.uuid4().hex
            before = source.stat()
            encrypt_file(source, staging / obj, key, name)
            after = source.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise ArchiveError('A source attachment changed; retry archive creation.')
            entries.append({'path': name, 'object': obj})
        for role, source in databases.items():
            if not re.fullmatch(r'(message(?:-[0-9]+)?|session|contact|media(?:-[0-9]+)?)', role):
                raise ArchiveError('Unknown database role.')
            add(source, 'databases/' + role + '.db')
        if account_root:
            for subtree in ('msg', 'business/emoticon'):
                folder = account_root / subtree
                if folder.exists():
                    for source in _regular_files(folder):
                        add(source, 'account/' + source.relative_to(account_root).as_posix())
        manifest = {'schema': 1, 'label': label, 'created_utc': datetime.now(timezone.utc).isoformat(),
                    'account_binding': binding, 'assets_included': account_root is not None,
                    'database_roles': list(databases), 'file_count': len(entries), 'entries': entries,
                    'image_key': bytes(image_key).hex() if image_key else None, 'image_xor_key': image_xor_key}
        with tempfile.TemporaryDirectory(prefix='wechat-archive-save-') as temp:
            plain = Path(temp) / 'manifest.json'
            plain.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
            encrypt_file(plain, staging / 'manifest.enc', key, 'manifest')
        destination = archive / 'generations' / token
        destination.parent.mkdir(exist_ok=True)
        staging.rename(destination)
        pointer = archive / ('CURRENT-' + token)
        pointer.write_text(token, encoding='ascii')
        os.replace(pointer, archive / 'CURRENT')
        return info(archive)
    finally:
        key[:] = b'\0' * len(key)
        if staging.exists():
            shutil.rmtree(staging)


def save(archive: Path, label: str, binding: str, databases: dict[str, Path], **kwargs):
    archive = archive.resolve()
    archive.mkdir(parents=True, exist_ok=True)
    lock = archive / '.archive-lock'
    try:
        handle = lock.open('x')
    except FileExistsError as exc:
        raise ArchiveError('Archive is being updated, or a previous update was interrupted. Check the local task before removing its lock.') from exc
    try:
        with handle:
            handle.write(str(os.getpid()))
        return _save(archive, label, binding, databases, **kwargs)
    finally:
        lock.unlink(missing_ok=True)


@contextmanager
def opened(archive: Path, generation: str | None = None, *, include_assets: bool = True):
    gen = _generation(archive, generation)
    key = bytearray(protect((gen / 'key.dpapi').read_bytes(), decrypt=True))
    try:
        metadata = _metadata(gen, key)
        with tempfile.TemporaryDirectory(prefix='wechat-offline-open-') as temp:
            root = Path(temp)
            for entry in metadata['entries']:
                if not include_assets and (entry['path'].startswith('account/') or entry['path'].startswith('databases/media')):
                    continue
                decrypt_file(_safe(gen, entry['object']), _safe(root, entry['path']), key, entry['path'])
            yield root, metadata
    finally:
        key[:] = b'\0' * len(key)


def remove(archive: Path) -> Path:
    # Rename only a validated archive; preserve recovery and never recursively delete.
    archive = archive.resolve(strict=True)
    if (archive / '.archive-lock').exists():
        raise ArchiveError('Archive is being updated; removal refused.')
    info(archive)
    target = archive.with_name(archive.name + '.removed-' + uuid.uuid4().hex[:8])
    archive.rename(target)
    return target
