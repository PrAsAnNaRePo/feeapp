from enum import StrEnum


class OrgStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"  # set by the platform owner: nobody at the center can sign in


class Role(StrEnum):
    OWNER = "owner"  # runs the center: everything
    TEACHER = "teacher"  # marks attendance for the groups they're given


class GstPricing(StrEnum):
    INCLUSIVE = "inclusive"
    EXCLUSIVE = "exclusive"


class CustomFieldType(StrEnum):
    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    SELECT = "select"


class BillingType(StrEnum):
    FIXED = "fixed"
    ATTENDANCE = "attendance"


class Recurrence(StrEnum):
    ONE_TIME = "one_time"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class BillingCycle(StrEnum):
    MONTHLY = "monthly"


class JoinPolicy(StrEnum):
    FULL = "full"
    PRORATED = "prorated"
    NEXT_CYCLE = "next_cycle"


class InstallmentDueRule(StrEnum):
    ON_JOIN = "on_join"
    FIXED_DATE = "fixed_date"
    OFFSET_DAYS = "offset_days"


class DueSource(StrEnum):
    RECURRING = "recurring"
    ONE_TIME = "one_time"
    INSTALLMENT = "installment"
    ATTENDANCE = "attendance"
    INSTANT = "instant"
    EVENT = "event"


class DueStatus(StrEnum):
    PENDING = "pending"
    PARTIAL = "partial"
    PAID = "paid"
    CANCELLED = "cancelled"


class PaymentMode(StrEnum):
    ONLINE = "online"  # via Cashfree, recorded by webhook only
    CASH = "cash"
    UPI_DIRECT = "upi_direct"  # paid to the center's own UPI, outside Cashfree
    BANK_TRANSFER = "bank_transfer"
    CHEQUE = "cheque"


class InvoiceKind(StrEnum):
    TAX_INVOICE = "tax_invoice"  # branch has a GSTIN
    RECEIPT = "receipt"  # not GST-registered


class SessionStatus(StrEnum):
    HELD = "held"
    CANCELLED = "cancelled"


class AttendanceStatus(StrEnum):
    PRESENT = "present"
    ABSENT = "absent"


class NotificationKind(StrEnum):
    PAYMENT_LINK = "payment_link"
    REMINDER = "reminder"
    RECEIPT = "receipt"


class NotificationStatus(StrEnum):
    SENT = "sent"
    FAILED = "failed"
    SKIPPED = "skipped"  # no opt-in / no phone


class OrderStatus(StrEnum):
    ACTIVE = "active"
    PAID = "paid"
    FAILED = "failed"
