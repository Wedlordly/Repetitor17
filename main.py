import asyncio
import sqlite3
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

# ==========================================
BOT_TOKEN = "9254609674:AAE9ZNRl9G9NPsUWDx_ZXhfjTJcRiNGf1mo"
ADMIN_USERNAME = "wedlordly"

DIRECTIONS = [
    "Математика 5–9 класс",
    "Математика 10–11 класс",
    "Математика ОГЭ",
    "Математика ЕГЭ База/профиль",
    "Физика 5–9 класс",
    "Физика 10–11 класс",
    "Физика ОГЭ",
    "Физика ЕГЭ"
]
# ==========================================

DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

SLOTS = []
for h in range(8, 22):
    SLOTS.append(f"{h:02d}:00")
    SLOTS.append(f"{h:02d}:30")

STATUS_ICONS = {0: "⬜", 1: "🟢", 2: "🔴"}
STATUS_NAMES = {0: "Не работает", 1: "Готов работать", 2: "Уже работает"}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

conn = sqlite3.connect("school_schedule_v2.db")
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS tutors (
    username TEXT PRIMARY KEY,
    user_id INTEGER,
    full_name TEXT,
    directions TEXT
)
""")

cursor.execute("""
CREATE TABLE IF NOT EXISTS schedule (
    username TEXT,
    day_idx INTEGER,
    slot_str TEXT,
    status INTEGER,
    PRIMARY KEY (username, day_idx, slot_str)
)
""")
conn.commit()


def is_user_admin(username: str) -> bool:
    if not username:
        return False
    return username.lower().lstrip("@") == ADMIN_USERNAME.lower().lstrip("@")


def get_tutor(username: str):
    if not username:
        return None
    cursor.execute("SELECT * FROM tutors WHERE LOWER(username) = LOWER(?)", (username.lstrip("@"),))
    return cursor.fetchone()


def get_slot_status(username: str, day_idx: int, slot_str: str) -> int:
    cursor.execute(
        "SELECT status FROM schedule WHERE LOWER(username) = LOWER(?) AND day_idx = ? AND slot_str = ?",
        (username.lstrip("@"), day_idx, slot_str)
    )
    row = cursor.fetchone()
    return row[0] if row else 0


def set_slot_status(username: str, day_idx: int, slot_str: str, status: int):
    cursor.execute("""
    INSERT INTO schedule (username, day_idx, slot_str, status)
    VALUES (LOWER(?), ?, ?, ?)
    ON CONFLICT(username, day_idx, slot_str) DO UPDATE SET status = excluded.status
    """, (username.lstrip("@"), day_idx, slot_str, status))
    conn.commit()


def main_menu_kb(is_admin: bool):
    buttons = [
        [KeyboardButton(text="📅 Моё расписание"), KeyboardButton(text="📚 Мои направления")]
    ]
    if is_admin:
        buttons.append([KeyboardButton(text="👑 Админ: Расписание репетиторов")])
        buttons.append([KeyboardButton(text="➕ Добавить репетитора"), KeyboardButton(text="➖ Удалить репетитора")])
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)


def directions_kb(selected_dirs: list):
    buttons = []
    for d in DIRECTIONS:
        mark = "✅ " if d in selected_dirs else "⬜ "
        buttons.append([InlineKeyboardButton(text=mark + d, callback_data=f"dir:{d}")])
    buttons.append([InlineKeyboardButton(text="➡️ Сохранить и перейти к расписанию", callback_data="dir_done")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def days_kb(username: str, is_admin_view: bool = False):
    prefix = f"adm_day:{username}:" if is_admin_view else "tut_day:"
    row = [InlineKeyboardButton(text=day, callback_data=f"{prefix}{idx}") for idx, day in enumerate(DAYS)]
    buttons = [row[:4], row[4:]]
    if is_admin_view:
        buttons.append([InlineKeyboardButton(text="🔙 К списку репетиторов", callback_data="adm_list")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def slots_kb(username: str, day_idx: int, is_admin_view: bool = False):
    buttons = []
    row = []
    for slot in SLOTS:
        st = get_slot_status(username, day_idx, slot)
        icon = STATUS_ICONS[st]
        cb = f"adm_slot:{username}:{day_idx}:{slot}" if is_admin_view else f"tut_slot:{day_idx}:{slot}"
        row.append(InlineKeyboardButton(text=f"{icon} {slot}", callback_data=cb))
        if len(row) == 4:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)

    back_cb = f"adm_tut:{username}" if is_admin_view else "tut_back_days"
    buttons.append([InlineKeyboardButton(text="🔙 Выбрать другой день", callback_data=back_cb)])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


waiting_for_add = set()
waiting_for_del = set()


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username

    if not username:
        await message.answer("Нет доступа")
        return

    is_admin = is_user_admin(username)

    if is_admin:
        if not get_tutor(username):
            cursor.execute("INSERT INTO tutors (username, user_id, full_name) VALUES (LOWER(?), ?, ?)",
                           (username, user_id, message.from_user.full_name))
            conn.commit()
        await message.answer(
            "Вы вошли как администратор. Нажмите «➕ Добавить репетитора»",
            reply_markup=main_menu_kb(True)
        )
        return

    tutor = get_tutor(username)
    if not tutor:
        await message.answer("Нет доступа")
        return

    cursor.execute("UPDATE tutors SET user_id = ?, full_name = ? WHERE LOWER(username) = LOWER(?)",
                   (user_id, message.from_user.full_name, username))
    conn.commit()

    current_dirs = tutor[3].split("|") if (tutor and tutor[3]) else []
    await message.answer(
        f"✅ Добро пожаловать, **{message.from_user.full_name}**!\n"
        "Выберите ваши **направления** (можно отметить несколько):",
        reply_markup=directions_kb(current_dirs),
        parse_mode="Markdown"
    )


@dp.message(F.text == "📚 Мои направления")
async def change_directions(message: types.Message):
    username = message.from_user.username
    tutor = get_tutor(username)
    if not tutor:
        await message.answer("Нет доступа")
        return
    current_dirs = tutor[3].split("|") if tutor[3] else []
    await message.answer("Отметьте ваши **направления**:", reply_markup=directions_kb(current_dirs), parse_mode="Markdown")


@dp.callback_query(F.data.startswith("dir:"))
async def toggle_direction(callback: types.CallbackQuery):
    d = callback.data.split(":", 1)[1]
    username = callback.from_user.username
    tutor = get_tutor(username)
    current_dirs = tutor[3].split("|") if (tutor and tutor[3]) else []

    if d in current_dirs:
        current_dirs.remove(d)
    else:
        current_dirs.append(d)

    new_val = "|".join(current_dirs)
    cursor.execute("UPDATE tutors SET directions = ? WHERE LOWER(username) = LOWER(?)", (new_val, username))
    conn.commit()

    await callback.message.edit_reply_markup(reply_markup=directions_kb(current_dirs))


@dp.callback_query(F.data == "dir_done")
async def directions_done(callback: types.CallbackQuery):
    username = callback.from_user.username
    tutor = get_tutor(username)
    if not tutor or not tutor[3]:
        await callback.answer("Выберите хотя бы одно направление!", show_alert=True)
        return

    is_admin = is_user_admin(username)
    await callback.message.edit_text(
        "✅ Направления сохранены!\n\n"
        "Выберите **день недели**, чтобы отметить окошки (с 08:00 до 22:00):",
        reply_markup=days_kb(username, is_admin_view=False),
        parse_mode="Markdown"
    )
    await callback.message.answer("Меню управления внизу 👇", reply_markup=main_menu_kb(is_admin))


@dp.message(F.text == "📅 Моё расписание")
async def my_schedule(message: types.Message):
    username = message.from_user.username
    if not get_tutor(username):
        await message.answer("Нет доступа")
        return
    await message.answer(
        "Выберите **день недели**:\n"
        "⬜ — Не работает\n🟢 — Готов работать\n🔴 — Уже работает",
        reply_markup=days_kb(username, is_admin_view=False),
        parse_mode="Markdown"
    )


@dp.callback_query(F.data == "tut_back_days")
async def back_to_days(callback: types.CallbackQuery):
    username = callback.from_user.username
    await callback.message.edit_text(
        "Выберите **день недели**:\n"
        "⬜ — Не работает\n🟢 — Готов работать\n🔴 — Уже работает",
        reply_markup=days_kb(username, is_admin_view=False),
        parse_mode="Markdown"
    )


@dp.callback_query(F.data.startswith("tut_day:"))
async def open_tutor_day(callback: types.CallbackQuery):
    day_idx = int(callback.data.split(":")[1])
    username = callback.from_user.username
    await callback.message.edit_text(
        f"📅 **{DAYS[day_idx]}** — нажимайте на окошки (30 мин):\n"
        "⬜ Не работает ➡️ 🟢 Готов работать ➡️ 🔴 Уже работает",
        reply_markup=slots_kb(username, day_idx, is_admin_view=False),
        parse_mode="Markdown"
    )


@dp.callback_query(F.data.startswith("tut_slot:"))
async def toggle_tutor_slot(callback: types.CallbackQuery):
    _, day_str, slot = callback.data.split(":", 2)
    day_idx = int(day_str)
    username = callback.from_user.username

    current_st = get_slot_status(username, day_idx, slot)
    next_st = (current_st + 1) % 3
    set_slot_status(username, day_idx, slot, next_st)

    await callback.answer(f"{slot}: {STATUS_NAMES[next_st]}")
    await callback.message.edit_reply_markup(reply_markup=slots_kb(username, day_idx, is_admin_view=False))


@dp.message(F.text == "➕ Добавить репетитора")
async def admin_add_prompt(message: types.Message):
    if not is_user_admin(message.from_user.username):
        return
    waiting_for_del.discard(message.from_user.id)
    waiting_for_add.add(message.from_user.id)
    await message.answer("Введите **никнейм репетитора** в Telegram (например: `@ivan_teacher`):", parse_mode="Markdown")


@dp.message(F.text == "➖ Удалить репетитора")
async def admin_del_prompt(message: types.Message):
    if not is_user_admin(message.from_user.username):
        return
    waiting_for_del.discard(message.from_user.id)
    waiting_for_add.add(message.from_user.id)
    await message.answer("Введите **никнейм репетитора** в Telegram (например: `@ivan_teacher`):", parse_mode="Markdown")


@dp.message(F.text == "➖ Удалить репетитора")
async def admin_del_prompt(message: types.Message):
    if not is_user_admin(message.from_user.username):
        return
    waiting_for_add.discard(message.from_user.id)
    waiting_for_del.add(message.from_user.id)
    await message.answer("Введите **никнейм репетитора**, которого нужно удалить:", parse_mode="Markdown")


@dp.message(F.text == "👑 Админ: Расписание репетиторов")
async def admin_view_tutors(message: types.Message):
    if not is_user_admin(message.from_user.username):
        return
    await show_tutors_list(message)


async def show_tutors_list(target, is_edit: bool = False):
    cursor.execute("SELECT username, full_name, directions FROM tutors")
    rows = cursor.fetchall()
    if not rows:
        text = "В базе пока нет репетиторов. Нажмите «➕ Добавить репетитора»."
        if is_edit:
            await target.edit_text(text)
        else:
            await target.answer(text)
        return

    buttons = []
    for uname, fname, dirs in rows:
        dir_short = dirs.replace("|", ", ") if dirs else "Направления не выбраны"
        if len(dir_short) > 35:
            dir_short = dir_short[:32] + "..."
        label = f"@{uname} | {dir_short}"
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"adm_tut:{uname}")])

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    text = "👥 **Репетиторы в базе** (нажмите, чтобы открыть окошки):"
    if is_edit:
        await target.edit_text(text, reply_markup=kb, parse_mode="Markdown")
    else:
        await target.answer(text, reply_markup=kb, parse_mode="Markdown")


@dp.callback_query(F.data == "adm_list")
async def cb_admin_list(callback: types.CallbackQuery):
    await show_tutors_list(callback.message, is_edit=True)


@dp.callback_query(F.data.startswith("adm_tut:"))
async def cb_admin_tutor_card(callback: types.CallbackQuery):
    uname = callback.data.split(":", 1)[1]
    tutor = get_tutor(uname)
    if not tutor:
        await callback.answer("Репетитор не найден")
        return

    dirs_text = tutor[3].replace("|", ", ") if tutor[3] else "Не выбраны"

    summary_lines = []
    for d_idx, d_name in enumerate(DAYS):
        free_s = []
        busy_s = []
        for s in SLOTS:
            st = get_slot_status(uname, d_idx, s)
            if st == 1:
                free_s.append(s)
            elif st == 2:
                busy_s.append(s)
        if free_s or busy_s:
            parts = []
            if free_s:
                parts.append(f"🟢 {', '.join(free_s)}")
            if busy_s:
                parts.append(f"🔴 {', '.join(busy_s)}")
            summary_lines.append(f"**{d_name}:** " + " | ".join(parts))

    schedule_text = "\n".join(summary_lines) if summary_lines else "_Окошки ещё не заполнены_"

    text = (
        f"👤 **Репетитор:** {tutor[2] or 'Не заходил в бот'} (@{tutor[0]})\n"
        f"📚 **Направления:** {dirs_text}\n\n"
        f"📋 **Сводка на неделю:**\n{schedule_text}\n\n"
        "Выберите день ниже, чтобы посмотреть или изменить окошки:"
    )
    await callback.message.edit_text(text, reply_markup=days_kb(uname, is_admin_view=True), parse_mode="Markdown")


@dp.callback_query(F.data.startswith("adm_day:"))
async def cb_admin_day(callback: types.CallbackQuery):
    _, uname, day_str = callback.data.split(":", 2)
    day_idx = int(day_str)
    await callback.message.edit_text(
        f"📅 **{DAYS[day_idx]}** — окошки @{uname}:\n"
        "⬜ Не работает | 🟢 Готов работать | 🔴 Уже работает",
        reply_markup=slots_kb(uname, day_idx, is_admin_view=True),
        parse_mode="Markdown"
    )


@dp.callback_query(F.data.startswith("adm_slot:"))
async def cb_admin_slot(callback: types.CallbackQuery):
    _, uname, day_str, slot = callback.data.split(":", 3)
    day_idx = int(day_str)

    current_st = get_slot_status(uname, day_idx, slot)
    next_st = (current_st + 1) % 3
    set_slot_status(uname, day_idx, slot, next_st)

    await callback.answer(f"@{uname} ({DAYS[day_idx]} {slot}): {STATUS_NAMES[next_st]}")
    await callback.message.edit_reply_markup(reply_markup=slots_kb(uname, day_idx, is_admin_view=True))


@dp.message()
async def handle_text(message: types.Message):
    uid = message.from_user.id
    if uid in waiting_for_add:
        waiting_for_add.remove(uid)
        clean_uname = message.text.strip().lstrip("@").lower()
        if not clean_uname:
            await message.answer("❌ Некорректный никнейм.")
            return
        cursor.execute("INSERT OR IGNORE INTO tutors (username) VALUES (?)", (clean_uname,))
        conn.commit()
        await message.answer(f"✅ Репетитор **@{clean_uname}** добавлен в базу.", parse_mode="Markdown")
        return

    if uid in waiting_for_del:
        waiting_for_del.remove(uid)
        clean_uname = message.text.strip().lstrip("@").lower()
        cursor.execute("DELETE FROM tutors WHERE LOWER(username) = ?", (clean_uname,))
        cursor.execute("DELETE FROM schedule WHERE LOWER(username) = ?", (clean_uname,))
        conn.commit()
        await message.answer(f"🗑 Репетитор **@{clean_uname}** удален из базы.", parse_mode="Markdown")
        return


async def main():
    print("Бот успешно запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
