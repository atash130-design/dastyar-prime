"""تعریف خدمت تمدید گذرنامه بزرگسال — تنها خدمت فعال فاز اول."""

from dastyar.services.registry import ServiceDefinition, Workflow, WorkflowStatus

SERVICE_CODE = "passport-renewal-adult"

# هفت وضعیت مصوب (فصل ۶.۱). ثبت رسید و انتظار صدور اقدام میانی‌اند، نه وضعیت.
WORKFLOW = Workflow(
    statuses=(
        WorkflowStatus("new", "جدید"),
        WorkflowStatus("awaiting_documents", "در انتظار مدارک"),
        WorkflowStatus("documents_complete", "تکمیل مدارک"),
        WorkflowStatus("ready_form_001", "آماده فرم ۰۰۱"),
        WorkflowStatus("ready_mikhak", "آماده ثبت میخک"),
        WorkflowStatus("sent", "ارسال‌شده"),
        WorkflowStatus("closed", "بسته‌شده"),
    ),
    initial="new",
    closed="closed",
)

DEFINITION = ServiceDefinition(code=SERVICE_CODE, title="تمدید گذرنامه بزرگسال", workflow=WORKFLOW)
