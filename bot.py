import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, Router
from aiogram.types import Message
from dotenv import load_dotenv

router = Router()


@router.message()
async def greet(message: Message) -> None:
    await message.answer("Привет! Добро пожаловать в наш магазин цифровых продуктов!")


async def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    dp = Dispatcher()
    dp.include_router(router)
    async with Bot(token=os.environ["BOT_TOKEN"]) as bot:
        await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
