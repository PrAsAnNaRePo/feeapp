"""Member Excel endpoints. Registered before the members router so /members/export
isn't captured by /members/{member_id}."""

import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, File, Query, Response, UploadFile
from sqlalchemy import func, select

from app.api.v1.members import WITH_GROUPS, member_query
from app.core.deps import CurrentAdmin, SessionDep
from app.models import Branch, CustomFieldDef, Member
from app.services.billing import generate_dues
from app.services.common import get_owned, today_ist, unprocessable
from app.services.member_io import build_export, build_template, import_members
from app.services.members import members_out

router = APIRouter(prefix="/members", tags=["members"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def _xlsx(data: bytes, filename: str) -> Response:
    return Response(
        content=data,
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _defs(session: SessionDep, org_id: uuid.UUID) -> list[CustomFieldDef]:
    stmt = (
        select(CustomFieldDef)
        .where(CustomFieldDef.org_id == org_id)
        .order_by(CustomFieldDef.position, CustomFieldDef.label)
    )
    return list((await session.scalars(stmt)).all())


@router.get("/import/template", response_class=Response)
async def import_template(admin: CurrentAdmin, session: SessionDep) -> Response:
    """Excel template with the org's custom fields as extra columns."""
    return _xlsx(build_template(await _defs(session, admin.org_id)), "members-template.xlsx")


@router.post("/import")
async def import_members_xlsx(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID,
    file: Annotated[UploadFile, File(description="Filled-in .xlsx template")],
    dry_run: bool = True,
) -> dict:
    """Upload with dry_run=true to check every row; dry_run=false to save.

    Saving is all-or-nothing: if any row has an error, nothing is created.
    """
    await get_owned(session, Branch, branch_id, admin.org_id, "branch")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise unprocessable("file is too large (max 5 MB)")

    today = today_ist()
    report, enrollment_ids = await import_members(
        session, admin.org_id, branch_id, data, commit=not dry_run, today=today
    )
    if report.committed:
        await generate_dues(session, today, enrollment_ids=enrollment_ids)
        await session.commit()
    return asdict(report)


@router.get("/export", response_class=Response)
async def export_members(
    admin: CurrentAdmin,
    session: SessionDep,
    branch_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    include_archived: bool = False,
) -> Response:
    """Same filters as the members list, as an .xlsx file (re-importable)."""
    stmt = member_query(admin.org_id, branch_id, group_id, q, include_archived)
    rows = await session.scalars(
        stmt.options(WITH_GROUPS).order_by(func.lower(Member.name), Member.id)
    )
    members = await members_out(session, list(rows.all()))
    data = build_export(await _defs(session, admin.org_id), members)
    return _xlsx(data, f"members-{today_ist().isoformat()}.xlsx")
