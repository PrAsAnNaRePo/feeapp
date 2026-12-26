"""Render an invoice/receipt PDF from its immutable snapshot (ReportLab, pure Python)."""

from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import Invoice
from app.models.enums import InvoiceKind
from app.services.money import format_inr

_INK = colors.HexColor("#1d2a24")
_MUTED = colors.HexColor("#5c6b63")
_RULE = colors.HexColor("#d5ddd8")


def _d(iso: str | None) -> str:
    return date.fromisoformat(iso).strftime("%d %b %Y") if iso else ""


def _escaped(value):
    """User-typed names/addresses must not be read as ReportLab markup."""
    if isinstance(value, str):
        return escape(value)
    if isinstance(value, dict):
        return {k: _escaped(v) for k, v in value.items()}
    return value


def render_invoice_pdf(invoice: Invoice) -> bytes:
    s = _escaped(invoice.snapshot)
    seller, buyer, item, pay, due = s["seller"], s["buyer"], s["item"], s["payment"], s["due"]
    taxed = invoice.kind == InvoiceKind.TAX_INVOICE

    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["Normal"], fontSize=9.5, leading=13, textColor=_INK)
    muted = ParagraphStyle("muted", parent=body, textColor=_MUTED, fontSize=8.5, leading=11)
    right = ParagraphStyle("right", parent=body, alignment=TA_RIGHT)

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=f"{'Tax Invoice' if taxed else 'Receipt'} {invoice.number}",
        author=seller["brand"],
    )

    seller_lines = [f"<b>{seller['name']}</b>"]
    if seller["name"] != seller["brand"]:
        seller_lines.append(seller["brand"])
    seller_lines.append(seller["branch"])
    if seller.get("address"):
        seller_lines.append(seller["address"].replace("\n", "<br/>"))
    if seller.get("gstin"):
        seller_lines.append(f"GSTIN: {seller['gstin']}  ·  State code: {seller['state_code']}")

    meta = [
        f"<b>{'TAX INVOICE' if taxed else 'PAYMENT RECEIPT'}</b>",
        f"No. {invoice.number}",
        f"Date: {invoice.issued_on.strftime('%d %b %Y')}",
    ]
    head = Table(
        [[Paragraph("<br/>".join(seller_lines), body), Paragraph("<br/>".join(meta), right)]],
        colWidths=[110 * mm, 64 * mm],
    )
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))

    buyer_lines = [f"<b>{buyer['name']}</b>", buyer.get("phone") or ""]
    if buyer.get("guardian_name"):
        buyer_lines.append(f"Parent / guardian: {buyer['guardian_name']}")

    desc = item["description"]
    if item.get("period_start"):
        period = f"Period: {_d(item['period_start'])} to {_d(item['period_end'])}"
        desc += f"<br/><font color='#5c6b63' size='8.5'>{period}</font>"
    rows = [["Description", "SAC" if taxed else "", "Amount"]]
    rows.append([Paragraph(desc, body), item.get("sac") or "", format_inr(invoice.taxable_paise)])
    if taxed:
        if invoice.igst_paise:
            rows.append(["", "IGST 18%", format_inr(invoice.igst_paise)])
        else:
            rows.append(["", "CGST 9%", format_inr(invoice.cgst_paise)])
            rows.append(["", "SGST 9%", format_inr(invoice.sgst_paise)])
    rows.append(["", "Total paid", format_inr(invoice.total_paise)])
    lines = Table(rows, colWidths=[110 * mm, 30 * mm, 34 * mm])
    lines.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9),
                ("TEXTCOLOR", (0, 0), (-1, 0), _MUTED),
                ("FONT", (0, 1), (-1, -1), "Helvetica", 9.5),
                ("FONT", (1, -1), (-1, -1), "Helvetica-Bold", 10.5),
                ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                ("LINEBELOW", (0, 0), (-1, 0), 0.6, _RULE),
                ("LINEABOVE", (1, -1), (-1, -1), 0.6, _RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    payment_line = f"Paid by {pay['mode']} on {_d(pay['paid_on'])}"
    if pay.get("reference"):
        payment_line += f"  ·  Ref: {pay['reference']}"
    balance = due["balance_paise"]
    balance_line = (
        f"Balance still due on this fee: {format_inr(balance)}"
        if balance > 0
        else "This fee is fully paid."
    )

    story = [
        head,
        Spacer(1, 8 * mm),
        Paragraph("Billed to", muted),
        Paragraph("<br/>".join(x for x in buyer_lines if x), body),
        Spacer(1, 7 * mm),
        lines,
        Spacer(1, 3 * mm),
        Paragraph(s["amount_in_words"], body),
        Spacer(1, 6 * mm),
        Paragraph(payment_line, muted),
        Paragraph(balance_line, muted),
        Spacer(1, 12 * mm),
        Paragraph("This is a computer-generated document and needs no signature.", muted),
    ]
    doc.build(story)
    return buf.getvalue()
