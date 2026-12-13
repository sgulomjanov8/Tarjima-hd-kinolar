"""
Kino bot (Telegram) - aiogram 3
Ishga tushirish:  pip install -r requirements.txt  ->  python bot.py
"""
import asyncio
import html
import logging
import re
import sqlite3
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

# ================== SOZLAMALAR (faqat shu joyni o'zgartiring) ==================
BOT_TOKEN = "9012151955:AAFvsvkckpb5LkYosr9KBNMuzqLxMhjSJK8"   # @BotFather beradi
ADMIN_ID = 7349877336                          # sizning ID raqamingiz (botga /id yozing)

# (kanal, havola). Bot shu kanalda ADMIN bo'lishi shart.
# Ochiq kanal:  ("@kanalim", "https://t.me/kanalim")
# Yopiq kanal:  (-1001234567890, "https://t.me/+taklifHavolasi")
CHANNELS = [
    ("@Eng_sara_kinol", "https://t.me/Eng_sara_kinol"),
]
# ===============================================================================

db = sqlite3.connect(Path(__file__).with_name("kino.db"))
db.execute("CREATE TABLE IF NOT EXISTS movies (code TEXT PRIMARY KEY, file_id TEXT, kind TEXT, caption TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY)")
db.commit()

dp = Dispatcher()


def find_code(caption: str) -> str | None:
    """Izohdan kino kodini topadi: 'Kino kodi: 144' yoki birinchi qatorda faqat '144'."""
    match = re.search(r"\bkod\w*\s*[:\-–—#№]?\s*(\d+)", caption, re.IGNORECASE)
    if match:
        return match.group(1)
    first_line = caption.strip().split("\n")[0].strip()
    return first_line if re.fullmatch(r"\d+", first_line) else None


def get_movie(code: str):
    return db.execute("SELECT file_id, kind, caption FROM movies WHERE code = ?", (code,)).fetchone()


def save_user(user_id: int):
    db.execute("INSERT OR IGNORE INTO users VALUES (?)", (user_id,))
    db.commit()


async def not_joined(bot: Bot, user_id: int) -> list:
    """Foydalanuvchi hali a'zo bo'lmagan kanallar ro'yxati."""
    missing = []
    for chat_id, link in CHANNELS:
        try:
            member = await bot.get_chat_member(chat_id, user_id)
            joined = member.status in ("creator", "administrator", "member") or (
                member.status == "restricted" and member.is_member
            )
        except TelegramAPIError as error:
            logging.error("Kanalni tekshirib bo'lmadi (%s): %s. Bot kanalda adminmi?", chat_id, error)
            joined = False
        if not joined:
            missing.append((chat_id, link))
    return missing


def join_keyboard(channels: list, code: str) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"📢 {i}-kanalga a'zo bo'lish", url=link)]
            for i, (_, link) in enumerate(channels, 1)]
    rows.append([InlineKeyboardButton(text="✅ A'zo bo'ldim", callback_data=f"check:{code}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_movie(bot: Bot, chat_id: int, movie):
    file_id, kind, caption = movie
    if kind == "video":
        await bot.send_video(chat_id, file_id, caption=caption)
    else:
        await bot.send_document(chat_id, file_id, caption=caption)


async def give_movie(message: Message, bot: Bot, code: str):
    movie = get_movie(code)
    if not movie:
        await message.answer("❌ Bunday kodli kino topilmadi.")
        return
    missing = await not_joined(bot, message.from_user.id)
    if missing:
        await message.answer("Kinoni olish uchun avval kanalga a'zo bo'ling 👇",
                             reply_markup=join_keyboard(missing, code))
        return
    await send_movie(bot, message.chat.id, movie)


# ---------- Hamma uchun ----------
@dp.message(CommandStart(), F.chat.type == "private")
async def start(message: Message, command: CommandObject, bot: Bot):
    save_user(message.from_user.id)
    if command.args and command.args.isdigit():      # t.me/botingiz?start=144
        await give_movie(message, bot, command.args)
        return
    await message.answer("🎬 Assalomu alaykum! Kino kodini yuboring.\nMasalan: <code>144</code>")


@dp.message(Command("id"), F.chat.type == "private")
async def my_id(message: Message):
    await message.answer(f"Sizning ID: <code>{message.from_user.id}</code>")


# ---------- Faqat admin ----------
@dp.message(F.from_user.id == ADMIN_ID, F.chat.type == "private", F.video | F.document)
async def add_movie(message: Message):
    code = find_code(message.caption or "")
    if not code:
        await message.answer("⚠️ Kino kodi topilmadi. Videoni izoh bilan qayta yuboring, masalan:\n\n"
                             "Kino kodi: 144\nHajmi: 700 MB")
        return
    file = message.video or message.document
    kind = "video" if message.video else "document"
    existed = get_movie(code) is not None
    db.execute("INSERT OR REPLACE INTO movies VALUES (?, ?, ?, ?)",
               (code, file.file_id, kind, message.html_text))
    db.commit()
    status = "yangilandi (eskisi o'chdi)" if existed else "saqlandi"
    await message.answer(f"✅ Kino {status}. Kodi: <code>{code}</code>")


@dp.message(Command("ochir"), F.from_user.id == ADMIN_ID, F.chat.type == "private")
async def delete_movie(message: Message, command: CommandObject):
    code = (command.args or "").strip()
    deleted = db.execute("DELETE FROM movies WHERE code = ?", (code,)).rowcount
    db.commit()
    await message.answer("🗑 O'chirildi." if deleted else "Bunday kod yo'q. Masalan: /ochir 144")


@dp.message(Command("royxat"), F.from_user.id == ADMIN_ID, F.chat.type == "private")
async def list_movies(message: Message):
    rows = db.execute("SELECT code, caption FROM movies ORDER BY CAST(code AS INTEGER)").fetchall()
    if not rows:
        await message.answer("Hozircha kino yo'q.")
        return
    lines = []
    for code, caption in rows:
        plain = html.unescape(re.sub(r"<[^>]+>", "", caption)).replace("\n", " ")
        lines.append(f"{code} — {html.escape(plain[:40])}")
    for i in range(0, len(lines), 40):      # uzun ro'yxat bo'lib-bo'lib yuboriladi
        await message.answer("\n".join(lines[i:i + 40]))


@dp.message(Command("stat"), F.from_user.id == ADMIN_ID, F.chat.type == "private")
async def stats(message: Message):
    users = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    movies = db.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
    await message.answer(f"👥 Foydalanuvchilar: {users}\n🎬 Kinolar: {movies}")


@dp.message(Command("tekshir"), F.from_user.id == ADMIN_ID, F.chat.type == "private")
async def check_channels(message: Message, bot: Bot):
    for chat_id, _ in CHANNELS:
        try:
            chat = await bot.get_chat(chat_id)
            me = await bot.get_chat_member(chat_id, (await bot.me()).id)
            await bot.get_chat_member(chat_id, message.from_user.id)
            if me.status == "administrator":
                text = f"✅ {chat_id}: hammasi joyida ({html.escape(chat.title or '')})"
            else:
                text = f"⚠️ {chat_id}: bot bu kanalda admin emas"
        except TelegramAPIError as error:
            text = f"❌ {chat_id}: {html.escape(str(error))}"
        await message.answer(text)


# Kanaldagi postni botga forward qilsangiz, kanal ID sini aytadi
@dp.message(F.from_user.id == ADMIN_ID, F.chat.type == "private", F.forward_origin.type == "channel")
async def channel_id(message: Message):
    chat = message.forward_origin.chat
    await message.answer(f"Kanal: {html.escape(chat.title or '')}\nID: <code>{chat.id}</code>")


# ---------- Kod yozilganda va tugma bosilganda ----------
@dp.message(F.chat.type == "private", F.text)
async def by_code(message: Message, bot: Bot):
    save_user(message.from_user.id)
    code = message.text.strip()
    if not re.fullmatch(r"\d+", code):
        await message.answer("Faqat kino kodini raqam bilan yuboring. Masalan: <code>144</code>")
        return
    await give_movie(message, bot, code)


@dp.callback_query(F.data.startswith("check:"))
async def check_subscription(callback: CallbackQuery, bot: Bot):
    code = callback.data.split(":", 1)[1]
    if await not_joined(bot, callback.from_user.id):
        await callback.answer("❌ Siz hali kanalga a'zo bo'lmadingiz!", show_alert=True)
        return
    await callback.answer("✅ Rahmat!")
    movie = get_movie(code)
    if not movie:
        await bot.send_message(callback.from_user.id, "❌ Bu kino o'chirilgan.")
        return
    await send_movie(bot, callback.from_user.id, movie)
    try:
        await callback.message.delete()
    except TelegramAPIError:
        pass


async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())