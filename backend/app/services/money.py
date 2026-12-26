"""Money helpers: GST maths, Indian number formatting and amount-in-words."""

from decimal import ROUND_HALF_UP, Decimal

from app.models import Branch
from app.models.enums import GstPricing

GST_RATE_PERCENT = 18
SAC_COACHING = "999293"  # Commercial training and coaching services


def _round(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def with_gst(base_paise: int) -> int:
    """Pre-tax amount -> amount the parent pays (exclusive pricing)."""
    return base_paise + _round(Decimal(base_paise) * GST_RATE_PERCENT / 100)


def priced_for_branch(amount_paise: int, branch: Branch) -> int:
    """Fee-plan amounts are pre-tax when the branch prices GST-exclusive.

    Dues always store the final amount the parent pays.
    """
    if branch.gstin and branch.gst_pricing == GstPricing.EXCLUSIVE:
        return with_gst(amount_paise)
    return amount_paise


def split_gst(total_paise: int, inter_state: bool = False) -> tuple[int, int, int, int]:
    """GST-inclusive total -> (taxable, cgst, sgst, igst). Parts always add up to total."""
    taxable = _round(Decimal(total_paise) * 100 / (100 + GST_RATE_PERCENT))
    tax = total_paise - taxable
    if inter_state:
        return taxable, 0, 0, tax
    cgst = tax // 2
    return taxable, cgst, tax - cgst, 0


def format_inr(paise: int) -> str:
    """150000050 -> 'Rs 15,00,000.50' (Indian digit grouping)."""
    sign = "-" if paise < 0 else ""
    rupees, p = divmod(abs(paise), 100)
    digits = str(rupees)
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups) + "," + tail
    return f"{sign}Rs {digits}.{p:02d}"


_ONES = [
    "Zero",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
]
_TENS = ["_", "_", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _below_hundred(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return _TENS[tens] + (f" {_ONES[ones]}" if ones else "")


def _below_thousand(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        parts.append(f"{_ONES[hundreds]} Hundred")
    if rest:
        parts.append(_below_hundred(rest))
    return " ".join(parts)


def _words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts = []
    for size, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
        if n >= size:
            count, n = divmod(n, size)
            parts.append(f"{_words(count) if count >= 1000 else _below_thousand(count)} {name}")
    if n:
        parts.append(_below_thousand(n))
    return " ".join(parts)


def amount_in_words(paise: int) -> str:
    """250050 -> 'Rupees Two Thousand Five Hundred and Fifty Paise Only'."""
    rupees, p = divmod(paise, 100)
    text = f"Rupees {_words(rupees)}"
    if p:
        text += f" and {_below_hundred(p)} Paise"
    return text + " Only"
