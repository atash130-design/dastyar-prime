from django.dispatch import Signal

# پس از تشکیل پرونده، داخل همان تراکنش. آرگومان‌ها: case، membership
case_opened = Signal()
# پس از بسته‌شدن پرونده (ارسال گذرنامه جدید و تأیید مسئول دفتر) فرستاده می‌شود؛ بایگانی به آن گوش می‌دهد.
case_closed = Signal()
