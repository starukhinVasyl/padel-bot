from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import pytz

from database import (
    get_events_for_notification, get_participants,
    get_expired_events, cleanup_old_events, pop_due_deletions
)
from formatting import format_event_card

KYIV_TZ = pytz.timezone("Europe/Kiev")


async def _send_reminders(bot, notify_type: str, header: str):
    events = await get_events_for_notification(notify_type)
    for event in events:
        participants = await get_participants(event['id'])
        if not any(p['status'] == 'confirmed' for p in participants):
            continue
        text = format_event_card(
            header, event['court'], event['event_time'],
            event['creator_username'], participants
        )
        try:
            await bot.send_message(event['chat_id'], text, parse_mode="Markdown")
        except Exception as e:
            print(f"Failed to send {notify_type} notification: {e}")


async def send_one_hour_notifications(bot):
    await _send_reminders(bot, 'one_hour', "⏰ *1 hour reminder!*")


async def send_evening_notifications(bot):
    await _send_reminders(bot, 'evening', "🌙 *Tomorrow's booking reminder*")


async def cleanup_job(bot):
    for event in await get_expired_events():
        if not event.get('message_id'):
            continue
        try:
            await bot.unpin_chat_message(event['chat_id'], event['message_id'])
        except Exception:
            pass
        try:
            await bot.delete_message(event['chat_id'], event['message_id'])
        except Exception:
            pass
    await cleanup_old_events()

    for d in await pop_due_deletions():
        try:
            await bot.delete_message(d['chat_id'], d['message_id'])
        except Exception:
            pass


def setup_scheduler(bot):
    scheduler = AsyncIOScheduler(timezone=KYIV_TZ)

    scheduler.add_job(
        send_one_hour_notifications,
        trigger=CronTrigger(minute="*", timezone=KYIV_TZ),
        args=[bot]
    )

    scheduler.add_job(
        send_evening_notifications,
        trigger=CronTrigger(hour=20, minute=0, timezone=KYIV_TZ),
        args=[bot]
    )

    scheduler.add_job(
        cleanup_job,
        trigger=CronTrigger(minute="*/5", timezone=KYIV_TZ),
        args=[bot]
    )

    return scheduler