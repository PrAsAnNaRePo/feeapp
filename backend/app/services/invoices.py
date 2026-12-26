import secrets
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Branch, Due, Invoice, InvoiceCounter, Member, Organization, Payment
from app.models.enums import InvoiceKind, PaymentMode
from app.services.money import SAC_COACHING, amount_in_words, split_gst

MODE_LABELS = {
    PaymentMode.ONLINE: "Online (Cashfree)",
    PaymentMode.CASH: "Cash",
    PaymentMode.UPI_DIRECT: "UPI",
    PaymentMode.BANK_TRANSFER: "Bank transfer",
    PaymentMode.CHEQUE: "Cheque",
}


def financial_year(d: date) -> str:
    """Indian FY (April-March): 2026-08-10 -> '26-27', 2027-02-01 -> '26-27'."""
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


async def _lock_counter(session: AsyncSession, branch_id: uuid.UUID, fy: str) -> InvoiceCounter:
    stmt = (
        select(InvoiceCounter)
        .where(InvoiceCounter.branch_id == branch_id, InvoiceCounter.fy == fy)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    counter = await session.scalar(stmt)
    if counter is None:
        try:  # first invoice of the year; a concurrent request may create it first
            async with session.begin_nested():
                session.add(InvoiceCounter(branch_id=branch_id, fy=fy, next_no=1))
        except IntegrityError:
            pass
        counter = await session.scalar(stmt)
    assert counter is not None
    return counter


async def next_invoice_number(session: AsyncSession, branch: Branch, issued_on: date) -> str:
    fy = financial_year(issued_on)
    counter = await _lock_counter(session, branch.id, fy)
    number = counter.next_no
    counter.next_no += 1
    return f"{branch.invoice_prefix}/{fy}/{number:05d}"  # <= 16 chars (GST rule)


async def issue_invoice(session: AsyncSession, due: Due, payment: Payment) -> Invoice:
    """Number and snapshot an invoice for a payment. Same transaction as the payment.

    Requires due.member to be loaded (may be None for instant-collect payers).
    """
    branch = await session.get(Branch, due.branch_id)
    org = await session.get(Organization, due.org_id)
    assert branch is not None and org is not None
    member: Member | None = due.member

    taxed = bool(branch.gstin)
    if taxed:
        taxable, cgst, sgst, igst = split_gst(payment.amount_paise)
    else:
        taxable, cgst, sgst, igst = payment.amount_paise, 0, 0, 0
    part = payment.amount_paise < due.amount_paise
    issued_on = payment.paid_on

    snapshot = {
        "seller": {
            "name": branch.legal_name or org.name,
            "brand": org.name,
            "branch": branch.name,
            "address": branch.address,
            "gstin": branch.gstin,
            "state_code": branch.state_code,
        },
        "buyer": {
            "name": member.name if member else due.payer_name,
            "phone": member.phone if member else due.payer_phone,
            "guardian_name": member.guardian_name if member else None,
        },
        "item": {
            "description": f"{due.title}{' (part payment)' if part else ''}",
            "sac": SAC_COACHING if taxed else None,
            "period_start": due.period_start.isoformat() if due.period_start else None,
            "period_end": due.period_end.isoformat() if due.period_end else None,
        },
        "payment": {
            "mode": MODE_LABELS[payment.mode],
            "reference": payment.gateway_payment_id or payment.reference,
            "paid_on": payment.paid_on.isoformat(),
        },
        "due": {
            "amount_paise": due.amount_paise,
            "paid_to_date_paise": due.paid_paise,
            "balance_paise": due.amount_paise - due.paid_paise,
        },
        "amount_in_words": amount_in_words(payment.amount_paise),
    }
    invoice = Invoice(
        org_id=due.org_id,
        branch_id=due.branch_id,
        payment_id=payment.id,
        number=await next_invoice_number(session, branch, issued_on),
        kind=InvoiceKind.TAX_INVOICE if taxed else InvoiceKind.RECEIPT,
        issued_on=issued_on,
        taxable_paise=taxable,
        cgst_paise=cgst,
        sgst_paise=sgst,
        igst_paise=igst,
        total_paise=payment.amount_paise,
        snapshot=snapshot,
        public_token=secrets.token_urlsafe(18),
    )
    session.add(invoice)
    return invoice
