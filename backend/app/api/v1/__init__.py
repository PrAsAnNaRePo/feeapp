from fastapi import APIRouter

from app.api.v1 import (
    attendance,
    auth,
    branches,
    custom_fields,
    dashboard,
    dues,
    events,
    expenses,
    groups,
    invoices,
    member_io,
    members,
    parent,
    platform,
    public,
    reports,
    teachers,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(branches.router)
api_router.include_router(custom_fields.router)
api_router.include_router(member_io.router)  # before members: fixed paths win over /{id}
api_router.include_router(members.router)
api_router.include_router(groups.router)
api_router.include_router(attendance.router)
api_router.include_router(dues.router)
api_router.include_router(invoices.router)
api_router.include_router(events.router)
api_router.include_router(expenses.router)
api_router.include_router(dashboard.router)
api_router.include_router(reports.router)
api_router.include_router(teachers.router)
api_router.include_router(platform.router)
api_router.include_router(parent.router)
api_router.include_router(public.router)
