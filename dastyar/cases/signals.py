from django.dispatch import Signal

# پس از تشکیل پرونده، داخل همان تراکنش. آرگومان‌ها: case، membership
case_opened = Signal()
