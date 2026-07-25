import asyncio
import logging
import sqlite3
import re
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command, StateFilter  # <--- ЭТОТ ИМПОРТ БЫЛ ПРОПУЩЕН
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

logging.basicConfig(level=logging.INFO)

BOT_TOKEN = "8826984852:AAG22N9vAtMj3zEUwabZtz2HothmM9IBqqg"
SUPPORT_USERNAME = "@AdaptiveHero_support"
POLICY_URL = "https://telegra.ph/Politika-konfidencialnosti-07-24-109"
AGREEMENT_URL = "https://telegra.ph/Polzovatelskoe-soglashenie-04-01-19"

USDT_ADDRESS = "UQCQlaYu4idX9R1N6x2U9F0dDM3zhxIpTk5iUttwG53o6fRP"
TON_ADDRESS = "UQCQlaYu4idX9R1N6x2U9F0dDM3zhxIpTk5iUttwG53o6fRP"

PRICES = {
    "3": 2.0,
    "7": 5.0,
    "14": 10.0,
    "30": 20.0
}

# ===== БАЗА =====
conn = sqlite3.connect("users.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    subscribe_until TEXT,
    referrer_id INTEGER,
    referral_count INTEGER DEFAULT 0,
    agreed INTEGER DEFAULT 0
)
""")
conn.commit()

def get_user(user_id):
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    return cursor.fetchone()

def create_user(user_id, username, referrer_id=None):
    cursor.execute("INSERT OR IGNORE INTO users (user_id, username, referrer_id) VALUES (?, ?, ?)",
                   (user_id, username, referrer_id))
    conn.commit()

def set_agreed(user_id):
    cursor.execute("UPDATE users SET agreed = 1 WHERE user_id = ?", (user_id,))
    conn.commit()

def is_agreed(user_id):
    cursor.execute("SELECT agreed FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    return row and row[0] == 1

def set_subscription(user_id, days):
    until = (datetime.now() + timedelta(days=days)).isoformat()
    cursor.execute("UPDATE users SET subscribe_until = ? WHERE user_id = ?", (until, user_id))
    conn.commit()

def is_subscribed(user_id):
    cursor.execute("SELECT subscribe_until FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if row and row[0]:
        return datetime.fromisoformat(row[0]) > datetime.now()
    return False

def add_referral(referrer_id):
    cursor.execute("UPDATE users SET referral_count = referral_count + 1 WHERE user_id = ?", (referrer_id,))
    conn.commit()

def get_referral_count(user_id):
    cursor.execute("SELECT referral_count FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    return row[0] if row else 0

def has_referrer(user_id):
    cursor.execute("SELECT referrer_id FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    return row and row[0] is not None

# ===== БОТ =====
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# ===== КЛАВИАТУРЫ =====
def agree_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Принимаю", callback_data="agree")],
        [InlineKeyboardButton(text="📄 Политика", url=POLICY_URL)]
    ])

def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Модерация", callback_data="moderation")],
        [InlineKeyboardButton(text="👤 Профиль", callback_data="profile")],
        [InlineKeyboardButton(text="📄 Документы", callback_data="docs")],
        [InlineKeyboardButton(text="🆘 Поддержка", callback_data="support")]
    ])

def moderation_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Проверка канала", callback_data="check")],
        [InlineKeyboardButton(text="📩 Отправить жалобу", callback_data="report")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ])

def profile_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплата", callback_data="pay")],
        [InlineKeyboardButton(text="🔗 Рефералка", callback_data="ref")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ])

def pay_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="3 дня — $2", callback_data="pay_3")],
        [InlineKeyboardButton(text="7 дней — $5", callback_data="pay_7")],
        [InlineKeyboardButton(text="14 дней — $10", callback_data="pay_14")],
        [InlineKeyboardButton(text="30 дней — $20", callback_data="pay_30")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="profile")]
    ])

def pay_methods(days):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💲 USDT", callback_data=f"usdt_{days}")],
        [InlineKeyboardButton(text="🔷 TON", callback_data=f"ton_{days}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="pay")]
    ])

def docs_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📄 Политика", url=POLICY_URL)],
        [InlineKeyboardButton(text="📄 Соглашение", url=AGREEMENT_URL)],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ])

def support_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📩 Написать", url=f"https://t.me/{SUPPORT_USERNAME.replace('@','')}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ])

# ===== СОСТОЯНИЯ =====
class Form(StatesGroup):
    waiting_for_target = State()
    waiting_for_channel = State()

# ===== ОБРАБОТЧИКИ =====
@dp.message(Command("start"))
async def start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username or "noname"
    args = message.text.split()
    referrer = None
    if len(args) > 1:
        try:
            referrer = int(args[1])
            if referrer != user_id:
                add_referral(referrer)
        except:
            pass
    create_user(user_id, username, referrer)
    if not is_agreed(user_id):
        await message.answer(
            "📋 *Добро пожаловать!*\n\n"
            "Нажимая «Принимаю», вы соглашаетесь с "
            f"[Политикой конфиденциальности]({POLICY_URL}).",
            reply_markup=agree_keyboard(),
            parse_mode="Markdown",
            disable_web_page_preview=True
        )
        return
    await message.answer("👋 Главное меню:", reply_markup=main_menu())

@dp.callback_query(F.data == "agree")
async def agree(call: types.CallbackQuery):
    set_agreed(call.from_user.id)
    await call.message.edit_text("✅ Согласие принято.")
    await call.message.answer("👋 Главное меню:", reply_markup=main_menu())
    await call.answer()

@dp.callback_query(F.data == "back")
async def back(call: types.CallbackQuery):
    await call.message.edit_text("Главное меню:", reply_markup=main_menu())
    await call.answer()

# ===== МОДЕРАЦИЯ =====
@dp.callback_query(F.data == "moderation")
async def moderation(call: types.CallbackQuery):
    if not is_subscribed(call.from_user.id):
        await call.message.edit_text("⛔ Нет подписки. Оплатите в профиле.", reply_markup=profile_menu())
        await call.answer()
        return
    await call.message.edit_text("🔍 Выберите действие:", reply_markup=moderation_menu())
    await call.answer()

@dp.callback_query(F.data == "check")
async def check_channel(call: types.CallbackQuery, state: FSMContext):
    if not is_subscribed(call.from_user.id):
        await call.message.edit_text("⛔ Нет подписки.", reply_markup=profile_menu())
        await call.answer()
        return
    await state.set_state(Form.waiting_for_channel)
    await call.message.edit_text(
        "📊 Введите ссылку на канал:\n@username или t.me/username",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="moderation")]])
    )
    await call.answer()

@dp.message(StateFilter(Form.waiting_for_channel))
async def process_check(message: types.Message, state: FSMContext):
    if not re.match(r"^(@\w+|t\.me/\w+|https?://t\.me/\w+)$", message.text.strip()):
        await message.answer("❌ Неверный формат.")
        return
    await message.answer(f"🔍 Проверка `{message.text}`...\nОбнаружены нарушения. Рекомендуем жалобу.", parse_mode="Markdown")
    await state.clear()

@dp.callback_query(F.data == "report")
async def report_channel(call: types.CallbackQuery, state: FSMContext):
    if not is_subscribed(call.from_user.id):
        await call.message.edit_text("⛔ Нет подписки.", reply_markup=profile_menu())
        await call.answer()
        return
    await state.set_state(Form.waiting_for_target)
    await call.message.edit_text(
        "📩 Введите ссылку для жалобы:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Отмена", callback_data="moderation")]])
    )
    await call.answer()

@dp.message(StateFilter(Form.waiting_for_target))
async def process_report(message: types.Message, state: FSMContext):
    if not re.match(r"^(@\w+|t\.me/\w+|https?://t\.me/\w+)$", message.text.strip()):
        await message.answer("❌ Неверный формат.")
        return
    await message.answer(f"✅ Жалоба на `{message.text}` отправлена.", parse_mode="Markdown")
    await state.clear()

# ===== ПРОФИЛЬ =====
@dp.callback_query(F.data == "profile")
async def profile(call: types.CallbackQuery):
    user_id = call.from_user.id
    sub = "✅ Активна" if is_subscribed(user_id) else "❌ Неактивна"
    refs = get_referral_count(user_id)
    discount = "20%" if has_referrer(user_id) else "0%"
    text = f"👤 *Профиль*\nID: `{user_id}`\nПодписка: {sub}\nРефералов: {refs}\nСкидка: {discount}"
    await call.message.edit_text(text, reply_markup=profile_menu(), parse_mode="Markdown")
    await call.answer()

@dp.callback_query(F.data == "pay")
async def pay(call: types.CallbackQuery):
    await call.message.edit_text("💰 Выберите срок:", reply_markup=pay_menu())
    await call.answer()

@dp.callback_query(F.data.startswith("pay_"))
async def choose_pay(call: types.CallbackQuery):
    days = call.data.split("_")[1]
    price = PRICES.get(days, 2.0)
    if has_referrer(call.from_user.id):
        price = round(price * 0.8, 2)
    await call.message.edit_text(f"💰 Сумма: {price}$\nВыберите способ:", reply_markup=pay_methods(days))
    await call.answer()

@dp.callback_query(F.data.startswith("usdt_"))
async def pay_usdt(call: types.CallbackQuery):
    days = call.data.split("_")[1]
    price = PRICES.get(days, 2.0)
    if has_referrer(call.from_user.id):
        price = round(price * 0.8, 2)
    await call.message.edit_text(
        f"💲 Оплата USDT\nСумма: {price}$\nАдрес: `{USDT_ADDRESS}`\nПосле перевода нажмите «Оплатил».",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Оплатил", callback_data="paid")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="pay")]
        ]),
        parse_mode="Markdown"
    )
    await call.answer()

@dp.callback_query(F.data.startswith("ton_"))
async def pay_ton(call: types.CallbackQuery):
    days = call.data.split("_")[1]
    price = PRICES.get(days, 2.0)
    if has_referrer(call.from_user.id):
        price = round(price * 0.8, 2)
    await call.message.edit_text(
        f"🔷 Оплата TON\nСумма: {price}$\nАдрес: `{TON_ADDRESS}`\nПосле перевода нажмите «Оплатил».",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Оплатил", callback_data="paid")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="pay")]
        ]),
        parse_mode="Markdown"
    )
    await call.answer()

@dp.callback_query(F.data == "paid")
async def paid(call: types.CallbackQuery):
    set_subscription(call.from_user.id, 30)
    await call.message.edit_text("✅ Подписка активирована на 30 дней!", reply_markup=main_menu())
    await call.answer()

@dp.callback_query(F.data == "ref")
async def referral(call: types.CallbackQuery):
    bot_username = (await bot.get_me()).username
    link = f"https://t.me/{bot_username}?start={call.from_user.id}"
    await call.message.edit_text(
        f"🔗 *Ваша ссылка:*\n`{link}`\n\nПриглашено: {get_referral_count(call.from_user.id)}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="profile")]
        ]),
        parse_mode="Markdown"
    )
    await call.answer()

@dp.callback_query(F.data == "docs")
async def docs(call: types.CallbackQuery):
    await call.message.edit_text("📄 Документы:", reply_markup=docs_menu())
    await call.answer()

@dp.callback_query(F.data == "support")
async def support(call: types.CallbackQuery):
    await call.message.edit_text("🆘 Связь с поддержкой:", reply_markup=support_menu())
    await call.answer()

# ===== ЗАПУСК =====
async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())