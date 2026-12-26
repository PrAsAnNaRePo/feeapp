import uuid

from fastapi import APIRouter, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.deps import CurrentAdmin, SessionDep
from app.models import CustomFieldDef
from app.models.enums import CustomFieldType
from app.schemas.member import CustomFieldCreate, CustomFieldOut, CustomFieldUpdate
from app.services.common import conflict, get_owned, reject_nulls, unprocessable

router = APIRouter(prefix="/custom-fields", tags=["custom fields"])


@router.get("", response_model=list[CustomFieldOut])
async def list_custom_fields(admin: CurrentAdmin, session: SessionDep) -> list[CustomFieldDef]:
    rows = await session.scalars(
        select(CustomFieldDef)
        .where(CustomFieldDef.org_id == admin.org_id)
        .order_by(CustomFieldDef.position, CustomFieldDef.label)
    )
    return list(rows.all())


@router.post("", response_model=CustomFieldOut, status_code=status.HTTP_201_CREATED)
async def create_custom_field(
    body: CustomFieldCreate, admin: CurrentAdmin, session: SessionDep
) -> CustomFieldDef:
    field = CustomFieldDef(org_id=admin.org_id, **body.model_dump())
    session.add(field)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise conflict(f"a custom field with key '{body.key}' already exists") from None
    return field


@router.patch("/{field_id}", response_model=CustomFieldOut)
async def update_custom_field(
    field_id: uuid.UUID, body: CustomFieldUpdate, admin: CurrentAdmin, session: SessionDep
) -> CustomFieldDef:
    field = await get_owned(session, CustomFieldDef, field_id, admin.org_id, "custom field")
    data = body.model_dump(exclude_unset=True)
    reject_nulls(data, {"label", "required", "position"})
    if "options" in data:
        opts = data["options"]
        if field.type != CustomFieldType.SELECT:
            if opts:
                raise unprocessable("options are only allowed for select fields")
        elif not opts or len(set(opts)) != len(opts):
            raise unprocessable("select fields need at least one option, without repeats")
    for key, value in data.items():
        setattr(field, key, value)
    await session.commit()
    return field


@router.delete("/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_custom_field(
    field_id: uuid.UUID, admin: CurrentAdmin, session: SessionDep
) -> Response:
    """Removes the definition. Old values stay in member rows but are no longer shown."""
    field = await get_owned(session, CustomFieldDef, field_id, admin.org_id, "custom field")
    await session.delete(field)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
