"""Background jobs (ARQ on Redis).

Run with:  uv run arq app.worker.WorkerSettings

Every job is idempotent, so a missed or doubled run never double-bills or
double-messages anyone.
"""

import logging

from arq import cron
from arq.connections import RedisSettings

from app.core.config import settings
from app.core.db import SessionLocal
from app.services.billing import generate_dues
from app.services.common import today_ist, utc_now
from app.services.messaging import send_due_links, send_rule_reminders
from app.services.online import reconcile_orders

log = logging.getLogger("feeapp.worker")


async def nightly_billing(ctx) -> int:
    async with SessionLocal() as session:
        created = await generate_dues(session, today_ist())
        await session.commit()
    log.info("billing: %s dues created", created)
    return created


async def payment_links(ctx) -> int:
    async with SessionLocal() as session:
        sent = await send_due_links(session, utc_now())
        await session.commit()
    log.info("links: %s sent", sent)
    return sent


async def reminders(ctx) -> int:
    async with SessionLocal() as session:
        sent = await send_rule_reminders(session, utc_now())
        await session.commit()
    log.info("reminders: %s sent", sent)
    return sent


async def reconcile(ctx) -> int:
    async with SessionLocal() as session:
        recorded = await reconcile_orders(session, utc_now())
        await session.commit()
    if recorded:
        log.warning("reconcile: %s payments recorded without a webhook", recorded)
    return recorded


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    functions = [nightly_billing, payment_links, reminders, reconcile]
    # Times are UTC. 20:30 UTC = 02:00 IST.
    cron_jobs = [
        cron(nightly_billing, hour={20}, minute={30}),
        cron(payment_links, minute={0}),
        cron(reminders, minute={10}),
        cron(reconcile, minute={5, 20, 35, 50}),
    ]
    max_jobs = 4
