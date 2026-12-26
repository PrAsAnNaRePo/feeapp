import uuid
from datetime import date

from app.models import Due, Invoice, Payment
from app.models.enums import DueStatus, PaymentMode
from app.services.common import unprocessable
from app.services.invoices import issue_invoice


def status_for(paid: int, amount: int) -> DueStatus:
    if paid == 0:
        return DueStatus.PENDING
    return DueStatus.PAID if paid >= amount else DueStatus.PARTIAL


def apply_payment(
    due: Due,
    amount_paise: int,
    mode: PaymentMode,
    paid_on: date,
    *,
    reference: str | None = None,
    gateway_payment_id: str | None = None,
    notes: str | None = None,
    recorded_by: uuid.UUID | None = None,
) -> Payment:
    """Attach a payment to a due and update its running total + status."""
    if due.status == DueStatus.CANCELLED:
        raise unprocessable("this due is cancelled")
    outstanding = due.amount_paise - due.paid_paise
    if outstanding <= 0:
        raise unprocessable("this due is already fully paid")
    if amount_paise > outstanding:
        raise unprocessable(f"amount is more than the outstanding {outstanding} paise")

    payment = Payment(
        id=uuid.uuid4(),
        org_id=due.org_id,
        branch_id=due.branch_id,
        due_id=due.id,
        amount_paise=amount_paise,
        mode=mode,
        paid_on=paid_on,
        reference=reference,
        gateway_payment_id=gateway_payment_id,
        notes=notes,
        recorded_by_admin_id=recorded_by,
    )
    due.paid_paise += amount_paise
    due.status = status_for(due.paid_paise, due.amount_paise)
    return payment


async def record_payment(
    session, due: Due, amount_paise: int, mode: PaymentMode, paid_on: date, **kw
) -> tuple[Payment, Invoice]:
    """The single path every payment goes through (offline, webhook, reconciliation):
    payment + running total + numbered invoice, all in the caller's transaction.

    The caller must hold a row lock on the due (SELECT ... FOR UPDATE), have
    due.member loaded, and commit.
    """
    payment = apply_payment(due, amount_paise, mode, paid_on, **kw)
    session.add(payment)
    await session.flush()
    invoice = await issue_invoice(session, due, payment)
    return payment, invoice
