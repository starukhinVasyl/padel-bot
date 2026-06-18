import asyncio
import logging
import os
from dotenv import load_dotenv

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from database import init_db
from scheduler import setup_scheduler
from handlers.list_events import router as list_router
from handlers.event_actions import router as actions_router

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main():
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise ValueError("BOT_TOKEN is not set in .env file")

    await init_db()
    logger.info("Database initialized.")

    bot = Bot(token=token)
    dp = Dispatcher(storage=MemoryStorage())

    dp.include_router(list_router)
    dp.include_router(actions_router)

    scheduler = setup_scheduler(bot)
    scheduler.start()
    logger.info("Scheduler started.")

    logger.info("Bot is running...")
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
