"""Import every model here so Base.metadata is complete for Alembic and tests."""

from app.models.attendance import AttendanceRecord, ClassSession
from app.models.base import Base
from app.models.billing import (
    Due,
    Event,
    GatewayOrder,
    Invoice,
    InvoiceCounter,
    Payment,
    PayToken,
    WebhookEvent,
)
from app.models.expense import Expense, ExpenseCategory
from app.models.group import Enrollment, FeePlan, Group, InstallmentTemplate
from app.models.member import CustomFieldDef, Member
from app.models.messaging import NotificationLog, ReminderRule
from app.models.org import Admin, Branch, Organization
from app.models.parent import ParentLoginCode
from app.models.platform import PlatformAdmin, SubscriptionPayment

__all__ = [
    "Admin",
    "AttendanceRecord",
    "Base",
    "Branch",
    "ClassSession",
    "CustomFieldDef",
    "Due",
    "Enrollment",
    "Event",
    "Expense",
    "ExpenseCategory",
    "FeePlan",
    "GatewayOrder",
    "Group",
    "InstallmentTemplate",
    "Invoice",
    "InvoiceCounter",
    "Member",
    "NotificationLog",
    "Organization",
    "ParentLoginCode",
    "PayToken",
    "Payment",
    "PlatformAdmin",
    "ReminderRule",
    "SubscriptionPayment",
    "WebhookEvent",
]
