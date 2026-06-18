from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message
from datetime import datetime, timedelta
import pytz

from database import get_upcoming_events, get_participants, schedule_message_deletion
from handlers.event_actions import schedule_delete

router = Router()
KYIV_TZ = pytz.timezone("Europe/Kiev")


def format_dt(dt_str: str) -> str:
    dt = datetime.fromisoformat(dt_str)
    if dt.tzinfo is None:
        dt = KYIV_TZ.localize(dt)
    return dt.strftime("%d.%m.%Y %H:%M")


async def _schedule_list_cleanup(sent: Message):
    delete_at = (datetime.now(KYIV_TZ) + timedelta(days=1)).isoformat()
    await schedule_message_deletion(sent.chat.id, sent.message_id, delete_at)


@router.message(Command("list"))
async def cmd_list(message: Message):
    schedule_delete(message.bot, message.chat.id, message.message_id)
    events = await get_upcoming_events(message.chat.id)

    if not events:
        sent = await message.answer("📭 No upcoming bookings.")
        await _schedule_list_cleanup(sent)
        return

    lines = ["📋 *Upcoming Padel Bookings*\n"]
    for event in events:
        participants = await get_participants(event['id'])
        confirmed = [p for p in participants if p['status'] == 'confirmed']
        waitlist = [p for p in participants if p['status'] == 'waitlist']

        slots_filled = len(confirmed)
        slot_icons = "🟢" * slots_filled + "⚪️" * (4 - slots_filled)

        lines.append(f"*#{event['id']}* | Court {event['court']} | {format_dt(event['event_time'])}")
        lines.append(f"Players [{slots_filled}/4] {slot_icons}")

        player_names = ", ".join(p['username'] for p in confirmed) or "—"
        lines.append(f"👥 {player_names}")

        if waitlist:
            wait_names = ", ".join(p['username'] for p in waitlist)
            lines.append(f"⏳ Waitlist: {wait_names}")

        lines.append("")

    sent = await message.answer("\n".join(lines), parse_mode="Markdown")
    await _schedule_list_cleanup(sent)