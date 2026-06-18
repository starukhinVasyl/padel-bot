import os
import aiosqlite
from datetime import datetime, timedelta
import pytz

DB_PATH = os.getenv("DB_PATH", "padel.db")
KYIV_TZ = pytz.timezone("Europe/Kiev")

MAX_PLAYERS = 4


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                court INTEGER NOT NULL,
                event_time TEXT NOT NULL,
                creator_id INTEGER NOT NULL,
                creator_username TEXT NOT NULL,
                message_id INTEGER,
                chat_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS participants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                username TEXT NOT NULL,
                is_guest INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'confirmed',
                joined_at TEXT NOT NULL,
                FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS scheduled_deletions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                delete_at TEXT NOT NULL
            )
        """)
        await db.commit()


async def create_event(court: int, event_time: datetime, creator_id: int, creator_username: str, chat_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "INSERT INTO events (court, event_time, creator_id, creator_username, chat_id, created_at) VALUES (?,?,?,?,?,?)",
            (court, event_time.isoformat(), creator_id, creator_username, chat_id, datetime.now().isoformat())
        )
        event_id = cursor.lastrowid
        await db.execute(
            "INSERT INTO participants (event_id, user_id, username, is_guest, status, joined_at) VALUES (?,?,?,0,'confirmed',?)",
            (event_id, creator_id, creator_username, datetime.now().isoformat())
        )
        await db.commit()
        return event_id


async def get_event(event_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM events WHERE id = ?", (event_id,)) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def get_upcoming_events(chat_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        now = datetime.now(KYIV_TZ).isoformat()
        async with db.execute(
            "SELECT * FROM events WHERE chat_id = ? AND datetime(event_time, '+1 hour') > datetime(?) ORDER BY event_time ASC",
            (chat_id, now)
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def get_participants(event_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM participants WHERE event_id = ? ORDER BY joined_at ASC, id ASC",
            (event_id,)
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def _count_confirmed(db, event_id: int) -> int:
    async with db.execute(
        "SELECT COUNT(*) FROM participants WHERE event_id = ? AND status = 'confirmed'",
        (event_id,)
    ) as cursor:
        row = await cursor.fetchone()
        return row[0]


async def _promote_waitlist(db, event_id: int):
    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT * FROM participants WHERE event_id = ? AND status = 'waitlist' ORDER BY joined_at ASC, id ASC LIMIT 1",
        (event_id,)
    ) as cursor:
        waiter = await cursor.fetchone()
    if not waiter:
        return None
    await db.execute(
        "UPDATE participants SET status = 'confirmed' WHERE id = ?",
        (waiter['id'],)
    )
    return dict(waiter)


async def join_event(event_id: int, user_id: int, username: str):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT id FROM participants WHERE event_id = ? AND user_id = ? AND is_guest = 0",
            (event_id, user_id)
        ) as cursor:
            if await cursor.fetchone():
                return 'already_in'
        confirmed = await _count_confirmed(db, event_id)
        status = 'confirmed' if confirmed < MAX_PLAYERS else 'waitlist'
        await db.execute(
            "INSERT INTO participants (event_id, user_id, username, is_guest, status, joined_at) VALUES (?,?,?,0,?,?)",
            (event_id, user_id, username, status, datetime.now().isoformat())
        )
        await db.commit()
        return status


async def add_guest(event_id: int, user_id: int, username: str):
    async with aiosqlite.connect(DB_PATH) as db:
        confirmed = await _count_confirmed(db, event_id)
        status = 'confirmed' if confirmed < MAX_PLAYERS else 'waitlist'
        await db.execute(
            "INSERT INTO participants (event_id, user_id, username, is_guest, status, joined_at) VALUES (?,?,?,1,?,?)",
            (event_id, user_id, username, status, datetime.now().isoformat())
        )
        await db.commit()
        return status


async def leave_event(event_id: int, user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT id, status FROM participants WHERE event_id = ? AND user_id = ? AND is_guest = 0",
            (event_id, user_id)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return 'not_in', None
        was_confirmed = row['status'] == 'confirmed'
        await db.execute("DELETE FROM participants WHERE id = ?", (row['id'],))
        promoted = await _promote_waitlist(db, event_id) if was_confirmed else None
        await db.commit()
        return 'left', promoted


async def remove_guest(event_id: int, user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT id, status FROM participants WHERE event_id = ? AND user_id = ? AND is_guest = 1 ORDER BY joined_at DESC, id DESC LIMIT 1",
            (event_id, user_id)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return 'no_guest', None
        was_confirmed = row['status'] == 'confirmed'
        await db.execute("DELETE FROM participants WHERE id = ?", (row['id'],))
        promoted = await _promote_waitlist(db, event_id) if was_confirmed else None
        await db.commit()
        return 'removed', promoted


async def delete_event(event_id: int, user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT creator_id FROM events WHERE id = ?", (event_id,)
        ) as cursor:
            row = await cursor.fetchone()
        if not row or row[0] != user_id:
            return False
        await db.execute("DELETE FROM participants WHERE event_id = ?", (event_id,))
        await db.execute("DELETE FROM events WHERE id = ?", (event_id,))
        await db.commit()
        return True


async def is_court_taken(court: int, event_time: datetime, chat_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(*) FROM events WHERE chat_id = ? AND court = ? AND event_time = ?",
            (chat_id, court, event_time.isoformat())
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] > 0


async def both_courts_taken(event_time: datetime, chat_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(DISTINCT court) FROM events WHERE chat_id = ? AND event_time = ?",
            (chat_id, event_time.isoformat())
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] >= 2


async def set_message_id(event_id: int, message_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE events SET message_id = ? WHERE id = ?", (message_id, event_id))
        await db.commit()


async def get_events_for_notification(notify_type: str):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        now = datetime.now(KYIV_TZ)
        if notify_type == 'one_hour':
            target_start = (now + timedelta(minutes=55)).isoformat()
            target_end = (now + timedelta(minutes=65)).isoformat()
            async with db.execute(
                "SELECT * FROM events WHERE event_time BETWEEN ? AND ?",
                (target_start, target_end)
            ) as cursor:
                rows = await cursor.fetchall()
        else:
            tomorrow = (now + timedelta(days=1)).date()
            async with db.execute(
                "SELECT * FROM events WHERE date(event_time) = ?",
                (tomorrow.isoformat(),)
            ) as cursor:
                rows = await cursor.fetchall()
        return [dict(r) for r in rows]


async def schedule_message_deletion(chat_id: int, message_id: int, delete_at: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO scheduled_deletions (chat_id, message_id, delete_at) VALUES (?,?,?)",
            (chat_id, message_id, delete_at)
        )
        await db.commit()


async def pop_due_deletions():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        now = datetime.now(KYIV_TZ).isoformat()
        async with db.execute(
            "SELECT * FROM scheduled_deletions WHERE delete_at <= ?", (now,)
        ) as cursor:
            rows = [dict(r) for r in await cursor.fetchall()]
        if rows:
            await db.executemany(
                "DELETE FROM scheduled_deletions WHERE id = ?",
                [(r['id'],) for r in rows]
            )
            await db.commit()
        return rows


async def get_expired_events():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        now = datetime.now(KYIV_TZ).isoformat()
        async with db.execute(
            "SELECT * FROM events WHERE datetime(event_time, '+1 hour') <= datetime(?)",
            (now,)
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]


async def cleanup_old_events():
    async with aiosqlite.connect(DB_PATH) as db:
        now = datetime.now(KYIV_TZ).isoformat()
        await db.execute(
            "DELETE FROM participants WHERE event_id IN (SELECT id FROM events WHERE datetime(event_time, '+1 hour') <= datetime(?))",
            (now,)
        )
        await db.execute(
            "DELETE FROM events WHERE datetime(event_time, '+1 hour') <= datetime(?)",
            (now,)
        )
        await db.commit()
