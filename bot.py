import asyncio
import logging
import os
import re
import sqlite3
from contextlib import closing
from urllib.parse import urlparse
from uuid import UUID

import aiohttp
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

router = Router()
lock = asyncio.Lock()


def db():
    conn = sqlite3.connect(os.getenv("SHOP_DB", "shop.sqlite3"))
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with closing(db()) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS files (offer TEXT PRIMARY KEY, file_id TEXT)")
        conn.execute("""CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, offer TEXT NOT NULL,
            file_id TEXT NOT NULL, url TEXT NOT NULL, delivered INTEGER DEFAULT 0
        )""")


def admin(message):
    return str(message.from_user.id) == os.getenv("ADMIN_ID", "")


async def lava(method, path, **kwargs):
    async with aiohttp.ClientSession(
        headers={"X-Api-Key": os.environ["LAVA_API_KEY"]},
        timeout=aiohttp.ClientTimeout(total=20),
    ) as session:
        async with session.request(
            method, "https://gate.lava.top" + path, allow_redirects=False, **kwargs
        ) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError(f"Lava HTTP {response.status}")
            return await response.json()


def paid(data, invoice_id):
    return (
        data.get("id") == invoice_id
        and data.get("type") == "INVOICE"
        and data.get("status") == "COMPLETED"
    )


@router.message(Command("start", "help"))
async def greet(message: Message):
    await message.answer(
        "Привет! Добро пожаловать в наш магазин цифровых продуктов!\n"
        "Журнал «Мой путь» — /buy email@example.com\n"
        "Проверить оплату — /check"
    )


@router.message(Command("id"))
async def identity(message: Message):
    await message.answer(str(message.from_user.id))


@router.message(F.document)
async def upload(message: Message):
    if not admin(message) or message.chat.type != "private":
        return
    offer = os.getenv("LAVA_OFFER_ID")
    if not offer:
        await message.answer("Настройте LAVA_OFFER_ID.")
        return
    if message.document.mime_type != "application/pdf":
        await message.answer("Пришлите PDF.")
        return
    with closing(db()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO files VALUES (?, ?)",
                     (offer, message.document.file_id))
    await message.answer("PDF сохранён для текущего товара.")


@router.message(Command("buy"))
async def buy(message: Message):
    if message.chat.type != "private":
        return
    email = (message.text or "").partition(" ")[2].strip()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        await message.answer("Введите /buy и email для чека.")
        return
    offer = os.getenv("LAVA_OFFER_ID", "")
    with closing(db()) as conn:
        file = conn.execute("SELECT file_id FROM files WHERE offer=?", (offer,)).fetchone()
    if not file or not os.getenv("LAVA_API_KEY"):
        await message.answer("Продажи пока не настроены.")
        return
    async with lock:
        try:
            data = await lava("POST", "/api/v3/invoice", json={
                "email": email, "offerId": offer, "currency": "RUB",
            })
            invoice = str(UUID(data["id"]))
            url = data["paymentUrl"]
            if urlparse(url).scheme != "https" or not urlparse(url).hostname:
                raise ValueError("Invalid payment URL")
            with closing(db()) as conn, conn:
                conn.execute("INSERT INTO orders VALUES (?, ?, ?, ?, ?, 0)",
                             (invoice, message.from_user.id, offer, file["file_id"], url))
        except Exception as exc:
            logging.warning("Invoice creation failed: %s", type(exc).__name__)
            await message.answer("Не удалось создать заказ. Попробуйте позже.")
            return
    await message.answer("Оплатите журнал. После оплаты бот пришлёт PDF.",
                         reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                             [InlineKeyboardButton(text="Оплатить", url=url)]
                         ]))


async def deliver(bot, user_id=None):
    async with lock:
        with closing(db()) as conn:
            query = "SELECT * FROM orders WHERE delivered=0"
            rows = conn.execute(query if user_id is None else query + " AND user_id=?",
                                () if user_id is None else (user_id,)).fetchall()
        count = 0
        for row in rows:
            try:
                data = await lava("GET", "/api/v2/invoices/" + row["id"])
                if not paid(data, row["id"]):
                    continue
                await bot.send_document(row["user_id"], row["file_id"],
                                        caption="Спасибо за покупку! Ваш журнал «Мой путь».")
                with closing(db()) as conn, conn:
                    conn.execute("UPDATE orders SET delivered=1 WHERE id=?", (row["id"],))
                count += 1
            except Exception as exc:
                logging.warning("Payment check failed: %s", type(exc).__name__)
        return count


@router.message(Command("check"))
async def check(message: Message, bot: Bot):
    if message.chat.type == "private":
        count = await deliver(bot, message.from_user.id)
        if not count:
            await message.answer("Нет новых подтверждённых оплат. Проверьте позже.")


async def poll(bot):
    while True:
        await deliver(bot)
        await asyncio.sleep(30)


async def main():
    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    init_db()
    dp = Dispatcher()
    dp.include_router(router)
    async with Bot(token=os.environ["BOT_TOKEN"]) as bot:
        task = asyncio.create_task(poll(bot))
        try:
            await dp.start_polling(bot)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
