"""Excel template, bulk import and export for members.

Import is two-step and stateless: upload with dry_run=true to get a row-by-row
report, fix the sheet, then upload again with dry_run=false. Nothing is saved
unless every row is valid (all-or-nothing), so a half-imported sheet never happens.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from io import BytesIO
from typing import Any

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CustomFieldDef, Enrollment, Group, Member
from app.schemas.member import MemberCreate, MemberOut
from app.services.common import unprocessable
from app.services.custom_fields import clean_custom_fields

MAX_ROWS = 5000
SHEET = "Members"

# (key, header label, required)
CORE_COLUMNS = [
    ("name", "Name", True),
    ("phone", "Mobile", True),
    ("guardian_name", "Guardian name", False),
    ("guardian_phone", "Guardian mobile", False),
    ("email", "Parent's email", False),
    ("groups", "Groups", False),
]
# Present in exports; ignored on import so an export can be edited and re-uploaded.
EXPORT_ONLY = ["Total due (Rs)", "Total collected (Rs)", "Status"]
_PHONE_KEYS = {"phone", "guardian_phone"}


def _norm(header: Any) -> str:
    return str(header or "").strip().rstrip("*").strip().lower()


def _columns(defs: list[CustomFieldDef]) -> list[tuple[str, str, bool]]:
    return CORE_COLUMNS + [(f"cf:{d.key}", d.label, d.required) for d in defs]


def _autosize(ws, widths: list[int]) -> None:
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _to_bytes(wb: Workbook) -> bytes:
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---- template ------------------------------------------------------------------


def build_template(defs: list[CustomFieldDef]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    cols = _columns(defs)
    ws.append([f"{label} *" if required else label for _, label, required in cols])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for i, (key, _, _) in enumerate(cols, 1):
        if key in _PHONE_KEYS:  # keep leading zeros / +91 as typed
            for row in range(2, 1002):  # first 1000 rows; enough for typing by hand
                ws.cell(row=row, column=i).number_format = "@"
    ws.freeze_panes = "A2"
    _autosize(ws, [max(14, len(label) + 4) for _, label, _ in cols])

    help_ws = wb.create_sheet("Instructions")
    lines = [
        "How to fill this sheet",
        "",
        "* One member per row on the Members sheet. Columns marked * are required.",
        "* Mobile: 10-digit Indian mobile number (9876543210, +91 98765 43210 also work).",
        "* Groups: optional. Exact group names from this branch, separated by commas.",
        "  Members are added to those groups from today, and their fees start.",
        "* Members already in this branch with the same name and mobile are skipped.",
        f"* Up to {MAX_ROWS} rows per upload.",
    ]
    for d in defs:
        if d.type == "select":
            lines.append(f"* {d.label}: one of {', '.join(d.options or [])}")
        elif d.type == "date":
            lines.append(f"* {d.label}: a date (YYYY-MM-DD, or an Excel date cell)")
    for line in lines:
        help_ws.append([line])
    help_ws["A1"].font = Font(bold=True)
    help_ws.column_dimensions["A"].width = 90
    return _to_bytes(wb)


# ---- import ------------------------------------------------------------------------


@dataclass
class RowError:
    row: int
    messages: list[str]


@dataclass
class SkippedRow:
    row: int
    name: str
    reason: str


@dataclass
class ImportReport:
    total_rows: int = 0
    valid_rows: int = 0
    created: int = 0
    committed: bool = False
    skipped: list[SkippedRow] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)


@dataclass
class _Parsed:
    row: int
    member: MemberCreate
    group_ids: list[uuid.UUID]


def _cell(value: Any, key: str) -> Any:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Excel stores 9876543210 as 9876543210.0
    if key in _PHONE_KEYS or key in ("name", "guardian_name", "email", "groups"):
        value = str(value)
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _read_sheet(data: bytes) -> tuple[list[Any], list[tuple[int, tuple]]]:
    try:
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise unprocessable("couldn't read the file; upload the .xlsx template") from None
    ws = wb[SHEET] if SHEET in wb.sheetnames else wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = list(next(rows, None) or [])
    body = []
    for idx, values in enumerate(rows, start=2):
        if values is None or all(v is None or str(v).strip() == "" for v in values):
            continue
        if len(body) >= MAX_ROWS:
            raise unprocessable(f"too many rows; the limit is {MAX_ROWS} per upload")
        body.append((idx, values))
    wb.close()
    return header, body


def _pydantic_messages(exc: ValidationError, labels: dict[str, str]) -> list[str]:
    out = []
    for err in exc.errors():
        loc = str(err["loc"][0]) if err["loc"] else ""
        msg = err["msg"].removeprefix("Value error, ")
        out.append(f"{labels.get(loc, loc)}: {msg}" if loc else msg)
    return out


async def import_members(
    session: AsyncSession,
    org_id: uuid.UUID,
    branch_id: uuid.UUID,
    data: bytes,
    *,
    commit: bool,
    today: date,
) -> tuple[ImportReport, list[uuid.UUID]]:
    """Validate (and optionally create) members. Returns the report and new enrollment ids.

    The caller commits and runs billing for the returned enrollments.
    """
    defs = list(
        (await session.scalars(select(CustomFieldDef).where(CustomFieldDef.org_id == org_id))).all()
    )
    cols = _columns(defs)
    by_header = {_norm(label): key for key, label, _ in cols}
    by_header.update({key.removeprefix("cf:"): key for key, _, _ in cols})  # keys work too
    ignored = {_norm(h) for h in EXPORT_ONLY}
    labels = {key.removeprefix("cf:"): label for key, label, _ in cols}

    header, body = _read_sheet(data)
    positions: dict[int, str] = {}
    unknown = []
    for i, h in enumerate(header):
        name = _norm(h)
        if not name or name in ignored:
            continue
        if name not in by_header:
            unknown.append(str(h))
        else:
            positions[i] = by_header[name]
    if unknown:
        raise unprocessable(f"unknown columns: {', '.join(unknown)}")
    missing = [label for key, label, req in CORE_COLUMNS if req and key not in positions.values()]
    if missing:
        raise unprocessable(f"missing required columns: {', '.join(missing)}")

    groups = {
        g.name.strip().lower(): g.id
        for g in (
            await session.scalars(
                select(Group).where(
                    Group.org_id == org_id,
                    Group.branch_id == branch_id,
                    Group.inactive_since.is_(None),
                )
            )
        ).all()
    }
    existing = set(
        (
            await session.execute(
                select(func.lower(Member.name), Member.phone).where(
                    Member.org_id == org_id,
                    Member.branch_id == branch_id,
                    Member.archived_at.is_(None),
                )
            )
        ).all()
    )

    report = ImportReport(total_rows=len(body))
    parsed: list[_Parsed] = []
    seen: dict[tuple[str, str], int] = {}
    for row_no, values in body:
        raw: dict[str, Any] = {}
        for i, key in positions.items():
            raw[key] = _cell(values[i] if i < len(values) else None, key)
        custom = {k.removeprefix("cf:"): v for k, v in raw.items() if k.startswith("cf:")}
        core = {k: v for k, v in raw.items() if not k.startswith("cf:") and k != "groups"}

        messages: list[str] = []
        member: MemberCreate | None = None
        try:
            member = MemberCreate(branch_id=branch_id, **core)
        except ValidationError as exc:
            messages += _pydantic_messages(exc, labels)
        try:
            cleaned = clean_custom_fields(defs, custom)
        except HTTPException as exc:
            messages.append(str(exc.detail))
            cleaned = {}

        group_ids: list[uuid.UUID] = []
        for name in [g.strip() for g in (raw.get("groups") or "").split(",") if g.strip()]:
            gid = groups.get(name.lower())
            if gid is None:
                messages.append(f"Groups: no group named '{name}' in this branch")
            elif gid not in group_ids:
                group_ids.append(gid)

        if messages or member is None:
            report.errors.append(RowError(row_no, messages))
            continue
        ident = (member.name.lower(), member.phone)
        if ident in seen:
            report.errors.append(RowError(row_no, [f"duplicate of row {seen[ident]}"]))
            continue
        seen[ident] = row_no
        if ident in existing:
            report.skipped.append(SkippedRow(row_no, member.name, "already exists"))
            continue
        member.custom_fields = cleaned
        parsed.append(_Parsed(row_no, member, group_ids))

    report.valid_rows = len(parsed)
    if not commit or report.errors or not parsed:
        return report, []

    new_members = []
    for p in parsed:
        m = Member(
            org_id=org_id,
            **p.member.model_dump(exclude={"custom_fields"}),
            custom_fields=p.member.custom_fields,
        )
        new_members.append((m, p.group_ids))
    session.add_all(m for m, _ in new_members)
    await session.flush()

    enrollments = [
        Enrollment(org_id=org_id, member_id=m.id, group_id=gid, joined_on=today)
        for m, gids in new_members
        for gid in gids
    ]
    session.add_all(enrollments)
    await session.flush()

    report.created = len(new_members)
    report.committed = True
    return report, [e.id for e in enrollments]


# ---- export ------------------------------------------------------------------------


def build_export(defs: list[CustomFieldDef], members: list[MemberOut]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    cols = _columns(defs)
    ws.append([label for _, label, _ in cols] + EXPORT_ONLY)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for m in members:
        row: list[Any] = [
            m.name,
            m.phone,
            m.guardian_name,
            m.guardian_phone,
            m.email,
            ", ".join(g.name for g in m.groups),
        ]
        row += [m.custom_fields.get(d.key) for d in defs]
        row += [
            m.total_due_paise / 100,
            m.total_collected_paise / 100,
            "Archived" if m.archived_at else "Active",
        ]
        ws.append(row)
    money_cols = [len(cols) + 1, len(cols) + 2]
    for col in money_cols:
        for (cell,) in ws.iter_rows(min_row=2, min_col=col, max_col=col):
            cell.number_format = "#,##0.00"
    ws.freeze_panes = "A2"
    _autosize(ws, [max(14, len(label) + 4) for _, label, _ in cols] + [18, 22, 12])
    return _to_bytes(wb)
