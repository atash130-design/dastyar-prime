from django.core.management.base import BaseCommand, CommandError

from dastyar.backup import service


class Command(BaseCommand):
    help = "راستی‌آزمایی یک فایل پشتیبان؛ با --restore-check بازیابی آزمایشی در پایگاه داده موقت و تطبیق شمار ردیف‌ها."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--restore-check", action="store_true")

    def handle(self, *args, path, **opts):
        from dastyar.backup.models import BackupRecord

        try:
            service.verify(path)
            if opts["restore_check"]:
                record = BackupRecord.objects.filter(path=path).first()
                ok, problems = service.restore_check(path, record)
                if not ok:
                    raise CommandError("بازیابی آزمایشی ناسازگار است: " + "؛ ".join(problems[:10]))
        except service.BackupError as exc:
            raise CommandError(str(exc))
        self.stdout.write("پشتیبان سالم است" + (" و بازیابی آزمایشی موفق بود." if opts["restore_check"] else "."))
