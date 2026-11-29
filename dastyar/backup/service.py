"""
پشتیبان‌گیری، راستی‌آزمایی و بازیابی (معماری فصل ۱۲؛ چک‌لیست ۶۰ و ۱۲۱.۱۰). همه محلی؛ هیچ اتصال خارجی.

- پشتیبان پایگاه داده: pg_dump (قالب custom).  پشتیبان کامل: tar.gz شامل همان dump، همه فایل‌های مخزن مدارک و MANIFEST.
- MANIFEST شمار ردیف هر جدول اپ و sha256 هر فایل را نگه می‌دارد تا بازیابی آزمایشی بتواند با آن تطبیق دهد.
- نتیجه هر تلاش (حتی شکست) در BackupRecord ثبت می‌شود. رمز پایگاه داده هرگز در پیام یا فایل نمی‌آید.
- این پشتیبان همه دفترها را شامل است؛ پس فقط از خط فرمان توسط مدیر سامانه اجرا و نگهداری می‌شود، نه از رابط دفترها.
"""

import datetime
import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.utils import timezone

from .models import BackupRecord

DB_NAME_IN_ARCHIVE = "database.dump"
MANIFEST_NAME = "MANIFEST.json"


class BackupError(Exception):
    pass


def _db():
    return settings.DATABASES["default"]


def _pg_env():
    db = _db()
    env = dict(os.environ)
    if db.get("PASSWORD"):
        env["PGPASSWORD"] = db["PASSWORD"]
    return env


def _pg_args(dbname=None):
    db = _db()
    return ["-h", str(db.get("HOST") or "localhost"), "-p", str(db.get("PORT") or "5432"), "-U", db["USER"],
            "-d", dbname or db["NAME"]]


def _clean(text):
    """پیام خطا بدون رمز و کوتاه‌شده."""
    pw = _db().get("PASSWORD") or ""
    text = (text or "").replace(pw, "***") if pw else (text or "")
    return text.strip().replace("\n", " ")[:300]


def _run(cmd, **kw):
    result = subprocess.run(cmd, env=_pg_env(), capture_output=True, text=True, timeout=3600, **kw)
    if result.returncode != 0:
        raise BackupError(_clean(result.stderr) or f"{cmd[0]} ناموفق بود.")
    return result


def sha256_file(path, chunk=1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def table_counts():
    """شمار ردیف هر جدول اپ (نه جدول‌های ابزار جنگو مثل نشست)."""
    counts = {}
    for model in apps.get_models():
        if model._meta.app_label in ("sessions", "contenttypes") or model._meta.proxy:
            continue
        counts[model._meta.db_table] = model.objects.count()
    return counts


def _stamp():
    return timezone.localtime().strftime("%Y%m%d-%H%M%S")


def backup_dir():
    path = Path(settings.BACKUP_ROOT)
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _dump(target):
    _run(["pg_dump", "-Fc", "--no-owner", "-f", str(target)] + _pg_args())


def _media_files():
    root = Path(settings.PRIVATE_MEDIA_ROOT)
    if not root.exists():
        return []
    return sorted(p for p in root.rglob("*") if p.is_file())


def create_backup(kind=BackupRecord.KIND_DB, copy_to=None):
    """پشتیبان می‌سازد، راستی‌آزمایی می‌کند و رکورد را ثبت می‌کند. شکست هم ثبت می‌شود و استثنا برمی‌گردد."""
    counts = table_counts()
    stamp = _stamp()
    directory = backup_dir()
    try:
        if kind == BackupRecord.KIND_DB:
            target = directory / f"dastyar-db-{stamp}.dump"
            _dump(target)
            manifest = {"kind": kind, "created": timezone.now().isoformat(), "counts": counts}
        else:
            target = directory / f"dastyar-full-{stamp}.tar.gz"
            with tempfile.TemporaryDirectory(prefix="dastyar-backup-") as tmp:
                dump = Path(tmp) / DB_NAME_IN_ARCHIVE
                _dump(dump)
                files = _media_files()
                root = Path(settings.PRIVATE_MEDIA_ROOT)
                manifest = {"kind": kind, "created": timezone.now().isoformat(), "counts": counts,
                            "media": {str(p.relative_to(root)): sha256_file(p) for p in files},
                            "database_sha256": sha256_file(dump)}
                data = json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8")
                with tarfile.open(target, "w:gz") as tar:
                    info = tarfile.TarInfo(MANIFEST_NAME)
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
                    tar.add(dump, arcname=DB_NAME_IN_ARCHIVE)
                    for p in files:
                        tar.add(p, arcname="media/" + str(p.relative_to(root)))
        os.chmod(target, 0o600)
        digest = sha256_file(target)
        verify(target)
        if copy_to:
            copy_separately(target, copy_to, digest)
        record = BackupRecord.objects.create(kind=kind, ok=True, path=str(target), size=target.stat().st_size,
                                             sha256=digest, manifest=manifest, verified_at=timezone.now())
        if kind == BackupRecord.KIND_DB:
            prune(directory, settings.BACKUP_KEEP_DAILY)
        return record
    except (BackupError, OSError, subprocess.SubprocessError) as exc:
        BackupRecord.objects.create(kind=kind, ok=False, error=_clean(str(exc)) or "پشتیبان‌گیری ناموفق بود.")
        raise BackupError(_clean(str(exc))) from exc


def copy_separately(source, dest_dir, expected_sha):
    """نگهداری نسخه جداگانه: کپی در مسیر دیگر و تطبیق sha256 (چک‌لیست ۶۰)."""
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / Path(source).name
    shutil.copy2(source, target)
    if sha256_file(target) != expected_sha:
        target.unlink(missing_ok=True)
        raise BackupError("نسخه جداگانه با اصل یکی نیست.")
    return target


def prune(directory, keep):
    """فقط پشتیبان‌های پایگاه داده روزانه قدیمی‌تر از تعداد نگه‌داری حذف می‌شوند؛ پشتیبان کامل دست‌نخورده می‌ماند."""
    dumps = sorted(Path(directory).glob("dastyar-db-*.dump"))
    for old in dumps[: max(0, len(dumps) - keep)]:
        old.unlink(missing_ok=True)


def _members(path):
    with tarfile.open(path, "r:gz") as tar:
        return {m.name for m in tar.getmembers()}


def verify(path, expected_sha=None):
    """فایل سالم است: sha256 (اگر داده شود) و خواندن فهرست pg_restore یا محتویات tar."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise BackupError("فایل پشتیبان وجود ندارد یا خالی است.")
    if expected_sha and sha256_file(path) != expected_sha:
        raise BackupError("sha256 فایل پشتیبان با ثبت‌شده یکی نیست؛ فایل خراب یا دست‌خورده است.")
    if path.name.endswith(".tar.gz"):
        try:
            members = _members(path)
        except (tarfile.TarError, OSError) as exc:
            raise BackupError(f"آرشیو پشتیبان خوانده نشد: {_clean(str(exc))}")
        if MANIFEST_NAME not in members or DB_NAME_IN_ARCHIVE not in members:
            raise BackupError("آرشیو پشتیبان ناقص است.")
        return True
    _run(["pg_restore", "--list", str(path)])
    return True


def _load_manifest_and_dump(path, tmp):
    """مسیر dump و manifest را برمی‌گرداند؛ از tar فقط همین دو فایل بیرون می‌آید."""
    path = Path(path)
    if path.name.endswith(".tar.gz"):
        with tarfile.open(path, "r:gz") as tar:
            manifest = json.loads(tar.extractfile(MANIFEST_NAME).read().decode("utf-8"))
            dump = Path(tmp) / DB_NAME_IN_ARCHIVE
            with open(dump, "wb") as out:
                shutil.copyfileobj(tar.extractfile(DB_NAME_IN_ARCHIVE), out)
        return dump, manifest
    return path, None


def restore_check(path, record=None):
    """
    بازیابی آزمایشی در یک پایگاه داده موقت و جدا (هرگز پایگاه داده اصلی را لمس نمی‌کند): شمار ردیف هر جدول با
    manifest تطبیق داده می‌شود و پایگاه موقت حذف می‌شود. خروجی: (ok، فهرست اختلاف‌ها).
    """
    import psycopg

    verify(path)
    temp_name = f"dastyar_restorecheck_{_stamp().replace('-', '_')}_{os.getpid()}"
    db = _db()
    problems = []
    with tempfile.TemporaryDirectory(prefix="dastyar-restore-") as tmp:
        dump, manifest = _load_manifest_and_dump(path, tmp)
        if manifest is None and record is not None:
            manifest = record.manifest
        _run(["psql", "-q"] + _pg_args("postgres") + ["-c", f'CREATE DATABASE "{temp_name}"'])
        try:
            _run(["pg_restore", "--no-owner", "-d", temp_name, "-h", str(db.get("HOST") or "localhost"),
                  "-p", str(db.get("PORT") or "5432"), "-U", db["USER"], str(dump)])
            conn = psycopg.connect(dbname=temp_name, host=db.get("HOST") or "localhost", port=db.get("PORT") or "5432",
                                   user=db["USER"], password=db.get("PASSWORD") or None)
            try:
                with conn.cursor() as cur:
                    for table, expected in (manifest or {}).get("counts", {}).items():
                        cur.execute(f'SELECT count(*) FROM "{table}"')
                        got = cur.fetchone()[0]
                        if got != expected:
                            problems.append(f"{table}: انتظار {expected}، بازیابی‌شده {got}")
            finally:
                conn.close()
        finally:
            _run(["psql", "-q"] + _pg_args("postgres") + ["-c", f'DROP DATABASE IF EXISTS "{temp_name}"'])
    if record is not None and not problems:
        record.restore_checked_at = timezone.now()
        record.save(update_fields=["restore_checked_at"])
    return (not problems), problems


def restore_media(path, target_dir):
    """فایل‌های مخزن مدارک را از پشتیبان کامل در پوشه‌ای جدا بیرون می‌آورد و sha256 هر فایل را تطبیق می‌دهد."""
    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)
    bad = []
    with tarfile.open(path, "r:gz") as tar:
        manifest = json.loads(tar.extractfile(MANIFEST_NAME).read().decode("utf-8"))
        for rel, digest in manifest.get("media", {}).items():
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            member = tar.extractfile("media/" + rel)
            with open(dest, "wb") as out:
                shutil.copyfileobj(member, out)
            if sha256_file(dest) != digest:
                bad.append(rel)
    if bad:
        raise BackupError("فایل‌های ناسازگار با sha256: " + "، ".join(bad[:5]))
    return len(manifest.get("media", {}))
