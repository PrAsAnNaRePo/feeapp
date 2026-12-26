# FeeLink API

FastAPI backend. See `../PLAN.md` for the product plan.

## Run locally

```bash
cp .env.example .env                        # then edit values
uv sync
uv run alembic upgrade head                 # needs Postgres running
uv run uvicorn app.main:app --reload        # http://localhost:8000/docs
uv run arq app.worker.WorkerSettings        # background jobs (needs Redis)
```

Works with no external credentials: `PAYMENT_GATEWAY=fake` and
`WHATSAPP_PROVIDER=console` (messages are printed to the log). With the fake
gateway, simulate a parent paying with
`POST /api/v1/dev/fake-gateway/orders/{order_id}/pay` (disabled in production).

## Tests

```bash
uv run pytest                               # in-memory SQLite, no setup needed
TEST_DATABASE_URL=postgresql+asyncpg://feeapp:feeapp@localhost:5432/feeapp_test uv run pytest
```

## What's where

| Area | Code |
|---|---|
| Auth, branches, custom fields | `api/v1/auth.py`, `branches.py`, `custom_fields.py` |
| Members + Excel import/export | `api/v1/members.py`, `member_io.py`, `services/member_io.py` |
| Groups, enrollments, attendance | `api/v1/groups.py`, `attendance.py` |
| Due generation (billing engine) | `services/billing.py` |
| Transactions, payments, instant collect | `api/v1/dues.py`, `services/payments.py` |
| Invoices (numbering, GST, PDF) | `services/invoices.py`, `invoice_pdf.py`, `money.py`, `api/v1/invoices.py` |
| WhatsApp (links, reminders, receipts) | `services/messaging.py`, `integrations/whatsapp.py` |
| Online payments (pay page, Cashfree, webhook) | `services/online.py`, `integrations/payments.py`, `api/v1/public.py` |
| Events, reminder rules | `api/v1/events.py`, `reminders.py` |
| Dashboard, reports | `api/v1/dashboard.py`, `reports.py` |
| Scheduled jobs | `worker.py` |

## Conventions

- Money is integer paise everywhere (Rs 1,500.50 -> `150050`). Dues store the final
  amount payable; GST-exclusive branches add 18% when dues are generated.
- Phones are stored as E.164 (`+919876543210`); the API accepts common Indian formats.
- Every tenant-owned row has `org_id`; every query filters on it. Another center's
  data returns 404, never 403.
- Deletes are archives (soft delete) so payment history survives.
- Every payment (offline, webhook, reconciliation) goes through
  `services.payments.record_payment`, which also numbers the invoice.
- New migration: `uv run alembic revision --autogenerate -m "message"`.

## Before going live

- Generate the initial migration against Postgres (`alembic revision --autogenerate -m init`).
- Verify the Cashfree client against the sandbox with partner keys
  (`integrations/payments.py` is marked `shortcut:`).
- Create and get approval for the WhatsApp templates listed in `integrations/whatsapp.py`.
- Cashfree merchant onboarding (partner API) is not built yet: `branches.cf_merchant_id`
  is the field it will fill.
