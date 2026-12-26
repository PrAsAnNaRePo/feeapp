import csv
import io
import uuid
import zipfile
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.deps import CurrentAdmin, SessionDep
from app.models import Invoice
from app.models.enums import InvoiceKind
from app.schemas.common import Page
from app.services.billing import add_months
from app.services.common import get_owned, unprocessable
from app.services.invoice_pdf import render_invoice_pdf

router = APIRouter(prefix="/invoices", tags=["invoices"])

Month = Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM")]


class InvoiceOut(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    payment_id: uuid.UUID
    number: str
    kind: InvoiceKind
    issued_on: date
    payer_name: str | None
    description: str
    taxable_paise: int
    cgst_paise: int
    sgst_paise: int
    igst_paise: int
    total_paise: int


def invoice_out(inv: Invoice) -> InvoiceOut:
    return InvoiceOut(
        id=inv.id,
        branch_id=inv.branch_id,
        payment_id=inv.payment_id,
        number=inv.number,
        kind=inv.kind,
        issued_on=inv.issued_on,
        payer_name=inv.snapshot["buyer"]["name"],
        description=inv.snapshot["item"]["description"],
        taxable_paise=inv.taxable_paise,
        cgst_paise=inv.cgst_paise,
        sgst_paise=inv.sgst_paise,
        igst_paise=inv.igst_paise,
        total_paise=inv.total_paise,
    )


def _month_range(month: str) -> tuple[date, date]:
    start = date.fromisoformat(f"{month}-01")
    return start, add_months(start, 1)


def _query(org_id: uuid.UUID, branch_id: uuid.UUID | None, month: str | None):
    stmt = select(Invoice).where(Invoice.org_id == org_id)
    if branch_id:
        stmt = stmt.where(Invoice.branch_id == branch_id)
    if month:
        start, end = _month_range(month)
        stmt = stmt.where(Invoice.issued_on >= start, Invoice.issued_on < end)
    return stmt


def pdf_response(inv: Invoice, inline: bool = True) -> Response:
    filename = f"{inv.number.replace('/', '-')}.pdf"
    disposition = "inline" if inline else "attachment"
    return Response(
        render_invoice_pdf(inv),
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"'},
    )


@router.get("", response_model=Page[InvoiceOut])
async def list_invoices(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
    month: Month | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
) -> Page[InvoiceOut]:
    stmt = _query(admin.org_id, branch_id, month)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await session.scalars(
        stmt.order_by(Invoice.issued_on.desc(), Invoice.number.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return Page(
        items=[invoice_out(i) for i in rows.all()], total=total, page=page, page_size=page_size
    )


@router.get("/export", response_class=Response)
async def export_month(
    admin: CurrentAdmin, session: SessionDep, month: Month, branch_id: uuid.UUID | None = None
) -> Response:
    """ZIP of every invoice PDF for a month, plus register.csv for the accountant."""
    rows = list(
        (
            await session.scalars(_query(admin.org_id, branch_id, month).order_by(Invoice.number))
        ).all()
    )
    if len(rows) > 5000:
        raise unprocessable("too many invoices for one download; filter by branch")
    register = io.StringIO()
    writer = csv.writer(register)
    writer.writerow(
        [
            "Number",
            "Date",
            "Type",
            "Billed to",
            "Description",
            "GSTIN (seller)",
            "Taxable (Rs)",
            "CGST (Rs)",
            "SGST (Rs)",
            "IGST (Rs)",
            "Total (Rs)",
            "Payment mode",
        ]
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for inv in rows:
            s = inv.snapshot
            writer.writerow(
                [
                    inv.number,
                    inv.issued_on.isoformat(),
                    "Tax invoice" if inv.kind == InvoiceKind.TAX_INVOICE else "Receipt",
                    s["buyer"]["name"],
                    s["item"]["description"],
                    s["seller"].get("gstin") or "",
                    *(
                        f"{v / 100:.2f}"
                        for v in (
                            inv.taxable_paise,
                            inv.cgst_paise,
                            inv.sgst_paise,
                            inv.igst_paise,
                            inv.total_paise,
                        )
                    ),
                    s["payment"]["mode"],
                ]
            )
            zf.writestr(f"{inv.number.replace('/', '-')}.pdf", render_invoice_pdf(inv))
        zf.writestr("register.csv", register.getvalue())
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="invoices-{month}.zip"'},
    )


@router.get("/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(
    invoice_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep
) -> InvoiceOut:
    return invoice_out(await get_owned(session, Invoice, invoice_id, admin.org_id, "invoice"))


@router.get("/{invoice_id}/pdf", response_class=Response)
async def invoice_pdf(invoice_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> Response:
    return pdf_response(await get_owned(session, Invoice, invoice_id, admin.org_id, "invoice"))
