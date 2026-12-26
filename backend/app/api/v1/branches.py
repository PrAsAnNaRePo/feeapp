import uuid

from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.deps import CurrentAdmin, SessionDep
from app.models import Branch
from app.schemas.branch import BranchCreate, BranchOut, BranchUpdate
from app.services.branches import generate_invoice_prefix
from app.services.common import conflict, get_owned, reject_nulls, unprocessable

router = APIRouter(prefix="/branches", tags=["branches"])

_DUPLICATE = "a branch with this name or invoice prefix already exists"


@router.get("", response_model=list[BranchOut])
async def list_branches(admin: CurrentAdmin, session: SessionDep) -> list[Branch]:
    rows = await session.scalars(
        select(Branch).where(Branch.org_id == admin.org_id).order_by(Branch.created_at)
    )
    return list(rows.all())


@router.post("", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
async def create_branch(body: BranchCreate, admin: CurrentAdmin, session: SessionDep) -> Branch:
    data = body.model_dump()
    if not data["invoice_prefix"]:
        data["invoice_prefix"] = await generate_invoice_prefix(session, admin.org_id, body.name)
    branch = Branch(org_id=admin.org_id, **data)
    session.add(branch)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise conflict(_DUPLICATE) from None
    return branch


@router.get("/{branch_id}", response_model=BranchOut)
async def get_branch(branch_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep) -> Branch:
    return await get_owned(session, Branch, branch_id, admin.org_id, "branch")


@router.patch("/{branch_id}", response_model=BranchOut)
async def update_branch(
    branch_id: uuid.UUID, body: BranchUpdate, admin: CurrentAdmin, session: SessionDep
) -> Branch:
    branch = await get_owned(session, Branch, branch_id, admin.org_id, "branch")
    data = body.model_dump(exclude_unset=True)
    reject_nulls(data, {"name", "gst_pricing", "invoice_prefix", "auto_send_links"})
    for key, value in data.items():
        setattr(branch, key, value)

    if branch.gstin:
        if "state_code" not in data and "gstin" in data:
            branch.state_code = branch.gstin[:2]
        if branch.state_code and branch.state_code != branch.gstin[:2]:
            raise unprocessable("state_code must match the first two digits of the GSTIN")
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise conflict(_DUPLICATE) from None
    return branch
