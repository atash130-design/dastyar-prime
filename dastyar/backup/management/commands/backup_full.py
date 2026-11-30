from django.core.management.base import BaseCommand, CommandError

from dastyar.backup import service
from dastyar.backup.models import BackupRecord


class Command(BaseCommand):
    help = "پشتیبان full (برای اجرای روزانه خودکار با cron یا systemd timer). شکست هم در سابقه ثبت می‌شود و کد خروج غیرصفر می‌دهد."

    def add_arguments(self, parser):
        parser.add_argument("--copy-to", help="مسیر نگهداری نسخه جداگانه (دیسک یا مسیر دیگر)")

    def handle(self, *args, **opts):
        try:
            rec = service.create_backup(BackupRecord.KIND_FULL, copy_to=opts.get("copy_to"))
        except service.BackupError as exc:
            raise CommandError(f"پشتیبان‌گیری ناموفق: {exc}")
        self.stdout.write(f"{rec.path} ({rec.size} بایت، sha256 {rec.sha256[:12]}…)")
