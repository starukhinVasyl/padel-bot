import asyncio
import logging
from aiogram import Router, F, Bot
from aiogram.types import (
    CallbackQuery, Message, InlineKeyboardMarkup, InlineKeyboardButton
)
from aiogram.filters import Command
from datetime import datetime, timedelta
import pytz

from database import (
    create_event, get_event, get_participants, set_message_id,
    join_event, leave_event, add_guest, remove_guest, delete_event,
    is_court_taken, both_courts_taken, schedule_message_deletion
)
from formatting import format_event_card, format_dt

router = Router()
KYIV_TZ = pytz.timezone("Europe/Kiev")
logger = logging.getLogger(__name__)

MAX_DAYS_AHEAD = 14
COURTS = (1, 2)
DELETE_AFTER = 60  # seconds

HELP_TEXT = (
    "📌 *How to book padel*\n\n"
    "🎾 *Create a booking:*\n"
    "`/book DD.MM HH:00 COURT`\n"
    "Example: `/book 15.07 19:00 1`\n"
    "• time — on the hour only\n"
    "• court — 1 or 2\n"
    "• up to 14 days ahead\n"
    "The creator automatically becomes the first player.\n\n"
    "🔘 *Buttons under a booking:*\n"
    "✅ Join — join the game\n"
    "❌ Leave — leave\n"
    "➕ +1 — add a guest under your name\n"
    "➖ −1 — remove your last guest\n"
    "🗑 Cancel event — cancel (creator only)\n\n"
    "👥 Max 4 players. If it's full, you go to the waitlist (⏳) "
    "and are promoted automatically when a spot opens.\n\n"
    "📋 `/list` — show all upcoming bookings.\n\n"
    "🔔 Reminders are sent automatically: the evening before (20:00) "
    "and 1 hour before the game."
)


def schedule_delete(bot: Bot, chat_id: int, message_id: int, delay: int = DELETE_AFTER):
    async def _job():
        await asyncio.sleep(delay)
        try:
            await bot.delete_message(chat_id, message_id)
        except Exception:
            pass
    asyncio.create_task(_job())


async def send_validation(message: Message, text: str):
    """Silent, auto-deleting reply; also removes the user's command after a delay."""
    sent = await message.answer(text, parse_mode="Markdown", disable_notification=True)
    schedule_delete(message.bot, message.chat.id, sent.message_id)
    schedule_delete(message.bot, message.chat.id, message.message_id)


def get_username(user) -> str:
    if user.username:
        return f"@{user.username}"
    return user.full_name


def parse_booking_args(args: str):
    """Parse '15.07 19:00 1' -> (event_dt, court). Raises ValueError with a user-facing message."""
    parts = args.split()
    if len(parts) != 3:
        raise ValueError(
            "Wrong format.\nUse: `/book DD.MM HH:00 COURT`\nExample: `/book 15.07 19:00 1`"
        )
    date_str, time_str, court_str = parts

    try:
        day, month = (int(x) for x in date_str.split("."))
    except ValueError:
        raise ValueError("Invalid date. Use `DD.MM`, e.g. `15.07`.")

    try:
        hour = int(time_str.split(":")[0])
        minute = int(time_str.split(":")[1]) if ":" in time_str else 0
    except ValueError:
        raise ValueError("Invalid time. Use `HH:00`, e.g. `19:00`.")
    if minute != 0:
        raise ValueError("Bookings are only on the hour (minutes must be `00`).")

    try:
        court = int(court_str)
    except ValueError:
        raise ValueError("Court must be a number (1 or 2).")
    if court not in COURTS:
        raise ValueError(f"Court must be one of: {', '.join(map(str, COURTS))}.")

    now = datetime.now(KYIV_TZ)
    year = now.year
    try:
        naive = datetime(year, month, day, hour, 0)
        event_dt = KYIV_TZ.localize(naive)
        if event_dt <= now:
            event_dt = KYIV_TZ.localize(datetime(year + 1, month, day, hour, 0))
    except ValueError:
        raise ValueError("That date doesn't exist. Check the day/month.")

    if event_dt <= now:
        raise ValueError("The date must be in the future.")
    if event_dt > now + timedelta(days=MAX_DAYS_AHEAD):
        raise ValueError(f"You can only book up to {MAX_DAYS_AHEAD} days ahead.")

    return event_dt, court


def build_event_message(event_id: int, court: int, event_time, creator_username: str, participants: list) -> str:
    return format_event_card(
        f"🎾 *Padel Booking #{event_id}*",
        court, event_time, creator_username, participants
    )


def build_event_keyboard(event_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Join", callback_data=f"join_{event_id}"),
            InlineKeyboardButton(text="❌ Leave", callback_data=f"leave_{event_id}"),
        ],
        [
            InlineKeyboardButton(text="➕ +1", callback_data=f"plus1_{event_id}"),
            InlineKeyboardButton(text="➖ −1", callback_data=f"minus1_{event_id}"),
        ],
        [
            InlineKeyboardButton(text="🗑 Cancel event", callback_data=f"delete_{event_id}"),
        ],
    ])


async def refresh_event_message(bot, event_id: int):
    event = await get_event(event_id)
    if not event:
        return
    participants = await get_participants(event_id)
    text = build_event_message(
        event_id, event['court'], event['event_time'],
        event['creator_username'], participants
    )
    keyboard = build_event_keyboard(event_id)
    try:
        await bot.edit_message_text(
            text=text,
            chat_id=event['chat_id'],
            message_id=event['message_id'],
            reply_markup=keyboard,
            parse_mode="Markdown"
        )
    except Exception:
        pass


async def notify_promoted(bot, event, promoted):
    if not promoted:
        return
    try:
        await bot.send_message(
            event['chat_id'],
            f"🎉 {promoted['username']} — a spot opened up! Moved from the waitlist to "
            f"*Court {event['court']}* on *{format_dt(event['event_time'])}*.",
            parse_mode="Markdown"
        )
    except Exception:
        pass


@router.message(Command("help"))
async def cmd_help(message: Message):
    sent = await message.answer(HELP_TEXT, parse_mode="Markdown", disable_notification=True)
    # Instruction message lives for 24h; the command itself goes after 60s
    delete_at = (datetime.now(KYIV_TZ) + timedelta(days=1)).isoformat()
    await schedule_message_deletion(message.chat.id, sent.message_id, delete_at)
    schedule_delete(message.bot, message.chat.id, message.message_id)


@router.message(F.new_chat_members)
async def on_new_members(message: Message):
    for user in message.new_chat_members:
        if user.is_bot:
            continue
        mention = f"@{user.username}" if user.username else f"[{user.full_name}](tg://user?id={user.id})"
        await message.answer(
            f"👋 *Welcome on board, {mention}!*\n\n{HELP_TEXT}",
            parse_mode="Markdown"
        )


@router.message(Command("book"))
async def cmd_book(message: Message, bot: Bot):
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await send_validation(
            message,
            "Use: `/book DD.MM HH:00 COURT`\nExample: `/book 15.07 19:00 1`"
        )
        return

    try:
        event_dt, court = parse_booking_args(args[1])
    except ValueError as e:
        await send_validation(message, f"❌ {e}")
        return

    if await both_courts_taken(event_dt, message.chat.id):
        await send_validation(
            message,
            f"❌ Both courts are already booked for *{format_dt(event_dt)}*."
        )
        return

    if await is_court_taken(court, event_dt, message.chat.id):
        other = 2 if court == 1 else 1
        await send_validation(
            message,
            f"❌ Court {court} is already booked for *{format_dt(event_dt)}*.\nTry Court {other}!"
        )
        return

    creator_username = get_username(message.from_user)
    event_id = await create_event(
        court=court,
        event_time=event_dt,
        creator_id=message.from_user.id,
        creator_username=creator_username,
        chat_id=message.chat.id
    )

    participants = await get_participants(event_id)
    text = build_event_message(event_id, court, event_dt, creator_username, participants)
    keyboard = build_event_keyboard(event_id)
    sent = await message.answer(text, reply_markup=keyboard, parse_mode="Markdown")
    await set_message_id(event_id, sent.message_id)

    try:
        await bot.pin_chat_message(message.chat.id, sent.message_id, disable_notification=True)
    except Exception as e:
        logger.warning(f"Failed to pin event {event_id}: {e}")

    # Remove the user's command message to keep the chat clean
    schedule_delete(bot, message.chat.id, message.message_id)


@router.callback_query(F.data.startswith("join_"))
async def cb_join(callback: CallbackQuery):
    event_id = int(callback.data.split("_")[1])
    if not await get_event(event_id):
        await callback.answer("❌ Event not found.", show_alert=True)
        return

    result = await join_event(event_id, callback.from_user.id, get_username(callback.from_user))
    if result == 'already_in':
        await callback.answer("You're already in this event!", show_alert=True)
    elif result == 'confirmed':
        await callback.answer("✅ You've joined the event!")
        await refresh_event_message(callback.bot, event_id)
    elif result == 'waitlist':
        await callback.answer("⏳ Court is full — you've been added to the waitlist!", show_alert=True)
        await refresh_event_message(callback.bot, event_id)


@router.callback_query(F.data.startswith("leave_"))
async def cb_leave(callback: CallbackQuery):
    event_id = int(callback.data.split("_")[1])
    event = await get_event(event_id)
    if not event:
        await callback.answer("❌ Event not found.", show_alert=True)
        return

    result, promoted = await leave_event(event_id, callback.from_user.id)
    if result == 'not_in':
        await callback.answer("You're not in this event.", show_alert=True)
        return

    await callback.answer("👋 You've left the event.")
    await refresh_event_message(callback.bot, event_id)
    await notify_promoted(callback.bot, event, promoted)


@router.callback_query(F.data.startswith("plus1_"))
async def cb_plus1(callback: CallbackQuery):
    event_id = int(callback.data.split("_")[1])
    if not await get_event(event_id):
        await callback.answer("❌ Event not found.", show_alert=True)
        return

    guest_name = f"{get_username(callback.from_user)} (+1)"
    status = await add_guest(event_id, callback.from_user.id, guest_name)
    if status == 'confirmed':
        await callback.answer("➕ Added your +1!")
    else:
        await callback.answer("⏳ Court is full — your +1 was added to the waitlist!", show_alert=True)
    await refresh_event_message(callback.bot, event_id)


@router.callback_query(F.data.startswith("minus1_"))
async def cb_minus1(callback: CallbackQuery):
    event_id = int(callback.data.split("_")[1])
    event = await get_event(event_id)
    if not event:
        await callback.answer("❌ Event not found.", show_alert=True)
        return

    result, promoted = await remove_guest(event_id, callback.from_user.id)
    if result == 'no_guest':
        await callback.answer("You haven't added any +1 to this event.", show_alert=True)
        return

    await callback.answer("➖ Removed your +1.")
    await refresh_event_message(callback.bot, event_id)
    await notify_promoted(callback.bot, event, promoted)


@router.callback_query(F.data.startswith("delete_"))
async def cb_delete(callback: CallbackQuery):
    event_id = int(callback.data.split("_")[1])
    event = await get_event(event_id)
    if not event:
        await callback.answer("❌ Event not found.", show_alert=True)
        return

    if not await delete_event(event_id, callback.from_user.id):
        await callback.answer("❌ Only the creator can cancel this event.", show_alert=True)
        return

    await callback.answer("🗑 Event cancelled.")
    try:
        await callback.bot.unpin_chat_message(event['chat_id'], event['message_id'])
    except Exception:
        pass
    try:
        await callback.message.edit_text(
            f"❌ *Booking #{event_id} was cancelled* by {get_username(callback.from_user)}\n"
            f"📅 {format_dt(event['event_time'])} | Court {event['court']}",
            parse_mode="Markdown"
        )
    except Exception:
        pass
