"""
پشتیبان، بازیابی و بایگانی (A19؛ چک‌لیست ۶۰، ۹۳، ۱۲۱.۱۰). همه محلی و با داده ساختگی.
معیار پذیرش: بازیابی آزمایشی پرونده و مدارک همراه نسخه‌ها و سوابق، بدون افشای بین دفاتر.
"""

import io
import json
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from dastyar.backup import archive, service
from dastyar.backup.models import ArchiveRecord, BackupRecord
from dastyar.cases import operations as cases
from dastyar.documents import operations as docs

from . import factories as f
from .test_info_block import jpeg, passport_image


class SetupMixin:
    def setUp(self):
        self.media = tempfile.mkdtemp(prefix="dastyar-bk-media-")
        self.bk = tempfile.mkdtemp(prefix="dastyar-bk-dir-")
        self.copy = tempfile.mkdtemp(prefix="dastyar-bk-copy-")
        o = override_settings(PRIVATE_MEDIA_ROOT=self.media, BACKUP_ROOT=self.bk)
        o.enable()
        self.addCleanup(o.disable)
        for d in (self.media, self.bk, self.copy):
            self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        self.office = f.office()
        self.resp = f.responsible(self.office)
        self.customer = f.customer(self.office, "RAD", "راد")
        self.case, _ = cases.open_case(self.resp, self.customer, f.passport_service())
        self.att = docs.upload_document(self.resp, self.case.documents.get(item__code="passport_bio_page"),
                                        SimpleUploadedFile("p.jpg", jpeg(passport_image())))


class Base(SetupMixin, TestCase):
    pass


class TxBase(SetupMixin, TransactionTestCase):
    """pg_dump از یک اتصال جدا می‌خواند و فقط داده ثبت‌شده (commit) را می‌بیند؛ پس این آزمون‌ها تراکنشی‌اند."""

    serialized_rollback = True


class DatabaseBackupTests(TxBase):
    def test_db_backup_is_created_verified_recorded_and_copied_separately(self):
        rec = service.create_backup(BackupRecord.KIND_DB, copy_to=self.copy)
        self.assertTrue(rec.ok and rec.verified_at)
        self.assertTrue(Path(rec.path).is_file())
        self.assertEqual(oct(Path(rec.path).stat().st_mode & 0o777), "0o600")
        self.assertEqual(len(list(Path(self.copy).iterdir())), 1)
        self.assertEqual(rec.manifest["counts"]["cases_case"], 1)

    def test_full_backup_contains_database_media_and_manifest_with_hashes(self):
        rec = service.create_backup(BackupRecord.KIND_FULL)
        with tarfile.open(rec.path, "r:gz") as tar:
            names = tar.getnames()
        self.assertIn("MANIFEST.json", names)
        self.assertIn("database.dump", names)
        self.assertTrue(any(n.startswith("media/") for n in names))
        self.assertEqual(len(rec.manifest["media"]), len(service._media_files()))

    def test_corrupted_backup_is_detected(self):
        rec = service.create_backup(BackupRecord.KIND_DB)
        Path(rec.path).write_bytes(b"not a dump at all")
        with self.assertRaises(service.BackupError):
            service.verify(rec.path, rec.sha256)
        with self.assertRaises(service.BackupError):
            service.verify(rec.path)  # pg_restore --list هم نمی‌خواند

    def test_failure_is_recorded_without_leaking_the_password(self):
        with override_settings(DATABASES={"default": {**__import__("django.conf").conf.settings.DATABASES["default"],
                                                     "PASSWORD": "SECRET-PW-123", "NAME": "no_such_database_xyz"}}):
            with self.assertRaises(service.BackupError) as e:
                service.create_backup(BackupRecord.KIND_DB)
        bad = BackupRecord.objects.filter(ok=False).first()
        self.assertIsNotNone(bad)
        self.assertNotIn("SECRET-PW-123", bad.error + str(e.exception))

    def test_old_daily_dumps_are_pruned_but_full_backups_are_kept(self):
        d = Path(self.bk)
        for i in range(5):
            (d / f"dastyar-db-2020010{i}-000000.dump").write_bytes(b"x")
        (d / "dastyar-full-20200101-000000.tar.gz").write_bytes(b"x")
        service.prune(d, 2)
        self.assertEqual(len(list(d.glob("dastyar-db-*.dump"))), 2)
        self.assertTrue((d / "dastyar-full-20200101-000000.tar.gz").exists())


class RestoreTests(TxBase):
    def test_restore_check_restores_into_a_temporary_database_and_matches_the_counts(self):
        rec = service.create_backup(BackupRecord.KIND_FULL)
        ok, problems = service.restore_check(rec.path, rec)
        self.assertTrue(ok, problems)
        rec.refresh_from_db()
        self.assertIsNotNone(rec.restore_checked_at)

    def test_restore_check_catches_a_mismatch(self):
        rec = service.create_backup(BackupRecord.KIND_DB)
        manifest = dict(rec.manifest)
        manifest["counts"] = {**manifest["counts"], "cases_case": 99}
        rec.manifest = manifest
        rec.save()
        ok, problems = service.restore_check(rec.path, rec)
        self.assertFalse(ok)
        self.assertTrue(any("cases_case" in p for p in problems))

    def test_media_restore_checks_every_file_hash(self):
        rec = service.create_backup(BackupRecord.KIND_FULL)
        out = Path(tempfile.mkdtemp(prefix="dastyar-bk-out-"))
        self.addCleanup(shutil.rmtree, out, ignore_errors=True)
        self.assertEqual(service.restore_media(rec.path, out), len(rec.manifest["media"]))
        original = {p.name: p.read_bytes() for p in service._media_files()}
        restored = {p.name: p.read_bytes() for p in out.rglob("*") if p.is_file()}
        self.assertEqual(original, restored)

    def test_the_production_database_is_untouched_by_the_check(self):
        rec = service.create_backup(BackupRecord.KIND_DB)
        before = service.table_counts()
        service.restore_check(rec.path, rec)
        self.assertEqual(service.table_counts(), before)


class ArchiveTests(Base):
    def close_case(self):
        with self.captureOnCommitCallbacks(execute=True):
            return f.walk_workflow(self.resp, self.case)

    def test_closing_builds_an_archive_with_the_original_files_and_a_summary(self):
        self.close_case()
        rec = ArchiveRecord.objects.get(case=self.case)
        self.assertEqual((rec.status, rec.file_count, rec.drive_status), ("built", 1, "not_connected"))
        zf = zipfile.ZipFile(io.BytesIO(rec.file.open("rb").read()))
        self.assertIn("case.json", zf.namelist())
        summary = json.loads(zf.read("case.json"))
        self.assertEqual(summary["case_number"], self.case.number)
        self.assertEqual(len(summary["files"]), 1)
        # نسخه در اپ می‌ماند و اصل مدرک دست‌نخورده است
        self.att.stored_file.file.open("rb").close()

    def test_failure_does_not_reopen_the_case_and_retry_updates_the_same_record(self):
        with mock.patch.object(archive.zipfile, "ZipFile", side_effect=OSError("disk full")):
            case = self.close_case()
        case.refresh_from_db()
        self.assertFalse(case.is_open)
        rec = ArchiveRecord.objects.get(case=self.case)
        self.assertEqual(rec.status, "failed")
        self.assertIn("disk full", rec.error)
        archive.retry_archive(self.resp, case)
        self.assertEqual(ArchiveRecord.objects.filter(case=self.case).count(), 1)
        rec.refresh_from_db()
        self.assertEqual((rec.status, rec.attempts), ("built", 2))

    def test_retry_only_for_closed_cases_and_only_for_allowed_roles(self):
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            archive.retry_archive(self.resp, self.case)  # هنوز باز است
        col = f.colleague(self.office)
        case = self.close_case()
        with self.assertRaises(PermissionDenied):
            archive.retry_archive(col, case)
        other = f.responsible(f.office())
        with self.assertRaises(PermissionDenied):
            archive.retry_archive(other, case)

    def test_archive_download_is_access_checked(self):
        self.close_case()
        self.client.force_login(self.resp.user)
        r = self.client.get(reverse("archive_file", args=[self.case.pk]))
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/zip"))
        self.client.force_login(f.responsible(f.office()).user)
        self.assertEqual(self.client.get(reverse("archive_file", args=[self.case.pk])).status_code, 404)


class OfficeExportTests(Base):
    def test_export_has_only_this_office_and_restores_cases_documents_versions_and_history(self):
        other = f.responsible(f.office())
        other_customer = f.customer(other.office, "OTHERSURNAME", "دیگری")
        ocase, _ = cases.open_case(other, other_customer, f.passport_service())
        docs.upload_document(other, ocase.documents.get(item__code="passport_bio_page"),
                             SimpleUploadedFile("o.jpg", jpeg(passport_image())))
        self.client.force_login(self.resp.user)
        r = self.client.post(reverse("backup_office_export"))
        self.assertEqual(r.status_code, 200)
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        manifest = json.loads(zf.read("MANIFEST.json"))
        self.assertEqual(manifest["counts"]["cases"], 1)
        blob = b"".join(zf.read(n) for n in zf.namelist() if n.startswith("data/"))
        self.assertIn(self.case.number.encode(), blob)
        self.assertNotIn(ocase.number.encode(), blob)
        self.assertNotIn(b"OTHERSURNAME", blob)
        self.assertEqual(len(manifest["files"]), 1)  # فقط مدرک همین دفتر
        for rel, digest in manifest["files"].items():
            import hashlib
            self.assertEqual(hashlib.sha256(zf.read(rel)).hexdigest(), digest)
        for key in ("action_log", "attachments", "form_versions", "document_templates"):
            self.assertIn(key, manifest["counts"])

    def test_colleague_cannot_export_and_page_shows_status(self):
        col = f.colleague(self.office)
        self.client.force_login(col.user)
        self.assertEqual(self.client.post(reverse("backup_office_export")).status_code, 403)
        self.assertEqual(self.client.get(reverse("backup_page")).status_code, 403)
        self.client.force_login(self.resp.user)
        service.create_backup(BackupRecord.KIND_DB)
        page = self.client.get(reverse("backup_page"))
        self.assertContains(page, "موفق")
        self.assertNotContains(page, self.bk)  # مسیر سرور نشان داده نمی‌شود


class CommandTests(TxBase):
    def test_commands_make_verify_and_restore_check_a_backup(self):
        from io import StringIO

        from django.core.management import call_command
        from django.core.management.base import CommandError

        out = StringIO()
        call_command("backup_db", f"--copy-to={self.copy}", stdout=out)
        path = out.getvalue().split(" (")[0].strip()
        self.assertTrue(Path(path).is_file())
        out = StringIO()
        call_command("verify_backup", path, "--restore-check", stdout=out)
        self.assertIn("بازیابی آزمایشی موفق", out.getvalue())
        call_command("backup_full", stdout=StringIO())
        Path(path).write_bytes(b"broken")
        with self.assertRaises(CommandError):
            call_command("verify_backup", path, stdout=StringIO())
        self.assertEqual(BackupRecord.objects.filter(ok=True).count(), 2)


class CaseExportTests(Base):
    """«دانلود نسخه پرونده» (گزارش آزمون دفتر ۱ دسامبر، مورد ۶)."""

    def setUp(self):
        super().setUp()
        from dastyar.passport_renewal import form001_ops as f1ops
        from .test_form001 import complete_answers

        f1ops.save_draft(self.resp, self.case, complete_answers())
        self.version = f1ops.approve_version(self.resp, self.case)

    def zip_for(self, user):
        self.client.force_login(user.user)
        r = self.client.post(reverse("case_export", args=[self.case.pk]))
        self.assertEqual(r.status_code, 200, r.status_code)
        return zipfile.ZipFile(io.BytesIO(r.content))

    def test_zip_has_documents_with_app_names_form_pdf_and_a_summary(self):
        zf = self.zip_for(self.resp)
        names = zf.namelist()
        self.assertTrue(any(n.startswith("مدارک/") and self.att.display_name.rsplit(".", 1)[0] in n for n in names), names)
        self.assertIn("فرم 001 - نسخه 1.pdf", names)
        summary = json.loads(zf.read("خلاصه پرونده.json"))
        self.assertEqual(summary["case"]["number"], self.case.number)
        self.assertEqual(summary["form001"]["kind"], "confirmed")
        self.assertEqual(len(summary["documents"]), 1)
        self.assertEqual(zf.read("فرم 001 - نسخه 1.pdf")[:4], b"%PDF")
        # اصل مدرک دست‌نخورده است
        doc = [n for n in names if n.startswith("مدارک/")][0]
        with self.att.stored_file.file.open("rb") as fh:
            self.assertEqual(zf.read(doc), fh.read())

    def test_without_a_confirmed_version_the_draft_is_labelled_unconfirmed(self):
        from dastyar.officialforms.models import FormVersion
        other, _ = cases.open_case(self.resp, f.customer(self.office, "OTHER", "دیگر"), f.passport_service())
        self.client.force_login(self.resp.user)
        r = self.client.post(reverse("case_export", args=[other.pk]))
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        summary = json.loads(zf.read("خلاصه پرونده.json"))
        self.assertIn(summary["form001"]["kind"], ("draft", "none"))

    def test_finance_only_for_roles_with_finance_access_and_access_follows_the_case(self):
        from dastyar.finance import operations as fin
        fin.add_entry(self.resp, self.case.pk, "postage", "65")
        self.assertIn("finance", json.loads(self.zip_for(self.resp).read("خلاصه پرونده.json")))
        col = f.colleague(self.office)
        cases.assign_case(self.resp, self.case, col)
        self.assertNotIn("finance", json.loads(self.zip_for(col).read("خلاصه پرونده.json")))
        self.client.force_login(f.responsible(f.office()).user)
        self.assertEqual(self.client.post(reverse("case_export", args=[self.case.pk])).status_code, 404)
        self.client.force_login(f.colleague(self.office).user)  # محول‌نشده
        self.assertEqual(self.client.post(reverse("case_export", args=[self.case.pk])).status_code, 404)

    def test_button_is_on_the_case_page_and_download_is_logged(self):
        from dastyar.core.models import ActionLog
        self.client.force_login(self.resp.user)
        self.assertContains(self.client.get(reverse("case_detail", args=[self.case.pk])), "دانلود نسخه پرونده")
        self.zip_for(self.resp)
        self.assertTrue(ActionLog.objects.filter(action="backup.case_export").exists())
