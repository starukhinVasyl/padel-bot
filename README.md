# 🎾 Padel Booking Bot

Telegram group bot for booking padel tennis courts.

## Setup

### 1. Get your bot token
- Open Telegram, message [@BotFather](https://t.me/BotFather)
- Send `/newbot`, follow the steps
- Copy the token you receive

### 2. Configure environment
```bash
cp .env.example .env
# Edit .env and paste your token
```

### 3. Run locally (for testing)
```bash
pip install -r requirements.txt
python bot.py
```

### 4. Deploy to Railway

1. Push this project to a GitHub repository
2. Go to [railway.app](https://railway.app) → New Project → Deploy from GitHub → select your repo
3. The bot runs as a **worker** (see `Procfile`) — no public port needed
4. Go to **Variables** → Add:
   - `BOT_TOKEN` = your token
   - `DB_PATH` = `/data/padel.db`
5. Add a **Volume** mounted at `/data` so the SQLite database survives redeploys
6. Railway will deploy and run the bot 24/7

> ⚠️ Run only **one** instance of the bot at a time — two pollers cause `TelegramConflictError`.
> Make the bot a group **admin** with *Pin messages* and *Delete messages* rights, and disable its *Group Privacy* in @BotFather so it can read commands.

## Commands

| Command | Description |
|---------|-------------|
| `/book DD.MM HH:00 COURT` | Create a booking (e.g. `/book 15.07 19:00 1`) |
| `/list` | Show all upcoming bookings |

The creator is automatically added as the first player. Each booking message has buttons:
**Join**, **Leave**, **+1** (add a guest under your name), **−1** (remove your last guest),
and **Cancel event** (creator only).

## Features

- 🏟 2 courts, conflict detection
- 🗓 Bookings on the hour, up to 14 days ahead (year filled in automatically)
- 👥 Max 4 players per booking; guests (+1) count toward the limit
- ⏳ Waitlist with auto-promotion
- 🔔 Reminders: 1 hour before & evening before at 20:00 Kyiv time
- 🗑 Creator can cancel their own event
- ♻️ Events auto-expire 1 hour after start