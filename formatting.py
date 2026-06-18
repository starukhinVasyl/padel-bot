from datetime import datetime
import pytz

from database import MAX_PLAYERS

KYIV_TZ = pytz.timezone("Europe/Kiev")


def format_dt(dt) -> str:
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        dt = KYIV_TZ.localize(dt)
    return dt.strftime("%d.%m.%Y %H:%M")


def format_event_card(header: str, court: int, event_time, creator_username: str, participants: list) -> str:
    """Unified booking card. Only `header` differs between contexts."""
    confirmed = [p for p in participants if p['status'] == 'confirmed']
    waitlist = [p for p in participants if p['status'] == 'waitlist']

    slots_filled = len(confirmed)
    slot_icons = "🟢" * min(slots_filled, MAX_PLAYERS) + "⚪️" * max(0, MAX_PLAYERS - slots_filled)

    lines = [
        header,
        f"📅 {format_dt(event_time)}",
        f"🏟 Court {court}",
        "",
        f"👥 Players [{slots_filled}/{MAX_PLAYERS}] {slot_icons}",
    ]
    for i, p in enumerate(confirmed, 1):
        lines.append(f"  {i}. {p['username']}")

    if waitlist:
        lines.append("")
        lines.append("⏳ Waitlist:")
        for i, p in enumerate(waitlist, 1):
            lines.append(f"  {i}. {p['username']}")

    lines.append("")
    lines.append(f"👤 Created by {creator_username}")
    return "\n".join(lines)
