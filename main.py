import asyncio
import sqlite3
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove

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

DENIED_TEXT = "❌ Нет доступа ❌"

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


def clean_username(raw: str) -> str:
    if not raw:
        return ""
    return raw.strip().lstrip("@").lower()


def is_user_admin(username: str) -> bool:
    return clean_username(username) == clean_username(ADMIN_USERNAME)


def get_tutor(username: str):
    target = clean_username(username)
    if not target:
        return None
    cursor.execute("SELECT username, user_id, full_name, directions FROM tutors")
    for row in cursor.fetchall():
        if clean_username(row[0]) == target:
            return row
    return None


def delete_tutor_from_db(username: str):
    target = clean_username(username)
    tutor = get_tutor(target)
    saved_user_id = tutor[1] if tutor else None

    cursor.execute("SELECT username FROM tutors")
    for (db_uname,) in cursor.fetchall():
        if clean_username(db_uname) == target:
            cursor.execute("DELETE FROM tutors WHERE username = ?", (db_uname,))

    cursor.execute("SELECT DISTINCT username FROM schedule")
    for (db_uname,) in cursor.fetchall():
        if clean_username(db_uname) == target:
            cursor.execute("DELETE FROM schedule WHERE username = ?", (db_uname,))

    conn.commit()
    return tutor is not None, saved_user_id


delete_tutor_from_db(ADMIN_USERNAME)


def get_slot_status(username: str, day_idx: int, slot_str: str) -> int:
    target = clean_username(username)
    cursor.execute(
        "SELECT status FROM schedule WHERE LOWER(username) = ? AND day_idx = ? AND slot_str = ?",
        (target, day_idx, slot_str)
    )
    row = cursor.fetchone()
    return row[0] if row else 0


def set_slot_status(username: str, day_idx: int, slot_str: str, status: int):
    target = clean_username(username)
    cursor.execute("""
    INSERT INTO schedule (username, day_idx, slot_str, status)
    VALUES (?, ?, ?, ?)
    ON CONFLICT(username, day_idx, slot_str) DO UPDATE SET status = excluded.status
    """, (target, day_idx, slot_str, status))
    conn.commit()


def admin_menu_kb():
    buttons = [
        [KeyboardButton(text="👑 Расписание репетиторов")],
        [KeyboardButton(text="➕ Добавить репетитора"), KeyboardButton(text="➖ Удалить репетитора")]
    ]
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)


def tutor_menu_kb():
    buttons = [
        [KeyboardButton(text="📅 Моё расписание"), KeyboardButton(text="📚 Мои направления")]
    ]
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


# Хранение ID последнего активного окна для каждого пользователя, чтобы удалять старые
last_active_msg = {}


async def replace_window(chat_id: int, text: str, reply_markup=None):
    old_msg_id = last_active_msg.get(chat_id)
    if old_msg_id:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=old_msg_id)
        except Exception:
            pass
    sent = await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
    last_active_msg[chat_id] = sent.message_id
    return sent


async def deny_callback(callback: types.CallbackQuery):
    await callback.answer(DENIED_TEXT, show_alert=True)
    try:
        await callback.message.delete()
    except Exception:
        pass
    last_active_msg.pop(callback.message.chat.id, None)
    await callback.message.answer(DENIED_TEXT, reply_markup=ReplyKeyboardRemove())


waiting_for_add = set()
waiting_for_del = set()


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username
    chat_id = message.chat.id

    if not username:
        await message.answer(DENIED_TEXT, reply_markup=ReplyKeyboardRemove())
        return

    if is_user_admin(username):
        await message.answer(
            "Вы вошли как администратор. Нажмите «➕ Добавить репетитора»",
            reply_markup=admin_menu_kb()
        )
        return

    tutor = get_tutor(username)
    if not tutor:
        await message.answer(DENIED_TEXT, reply_markup=ReplyKeyboardRemove())
        return

    cursor.execute("UPDATE tutors SET user_id = ?, full_name = ? WHERE username = ?",
                   (user_id, message.from_user.full_name, tutor[0]))
    conn.commit()

    # Один раз выдаем нижнее меню репетитора при входе
    await message.answer(f"✅ Добро пожаловать, {message.from_user.full_name}!", reply_markup=tutor_menu_kb())

    current_dirs = tutor[3].split("|") if tutor[3] else []
    await replace_window(
        chat_id,
        "Выберите ваши направления (можно отметить несколько):",
        reply_markup=directions_kb(current_dirs)
    )


# --- МЕНЮ И ЛОГИКА РЕПЕТИТОРА ---
@dp.message(F.text == "📚 Мои направления")
async def change_directions(message: types.Message):
    username = message.from_user.username
    if is_user_admin(username):
        return
    try:
        await message.delete()
    except Exception:
        pass
    tutor = get_tutor(username)
    if not tutor:
        await message.answer(DENIED_TEXT, reply_markup=ReplyKeyboardRemove())
        return
    current_dirs = tutor[3].split("|") if tutor[3] else []
    await replace_window(
        message.chat.id,
        "Отметьте ваши направления:",
        reply_markup=directions_kb(current_dirs)
    )


@dp.callback_query(F.data.startswith("dir:"))
async def toggle_direction(callback: types.CallbackQuery):
    username = callback.from_user.username
    tutor = get_tutor(username)
    if not tutor:
        await deny_callback(callback)
        return

    d = callback.data.split(":", 1)[1]
    current_dirs = tutor[3].split("|") if tutor[3] else []

    if d in current_dirs:
        current_dirs.remove(d)
    else:
        current_dirs.append(d)

    new_val = "|".join(current_dirs)
    cursor.execute("UPDATE tutors SET directions = ? WHERE username = ?", (new_val, tutor[0]))
    conn.commit()

    await callback.answer()
    await callback.message.edit_reply_markup(reply_markup=directions_kb(current_dirs))


@dp.callback_query(F.data == "dir_done")
async def directions_done(callback: types.CallbackQuery):
    username = callback.from_user.username
    tutor = get_tutor(username)
    if not tutor:
        await deny_callback(callback)
        return
    if not tutor[3]:
        await callback.answer("Выберите хотя бы одно направление!", show_alert=True)
        return

    await callback.answer("Направления сохранены!")
    await callback.message.edit_text(
        "✅ Направления сохранены!\n\n"
        "Выберите день недели:\n"
        "⬜ — Не работает\n🟢 — Готов работать\n🔴 — Уже работает",
        reply_markup=days_kb(tutor[0], is_admin_view=False)
    )
    last_active_msg[callback.message.chat.id] = callback.message.message_id


@dp.message(F.text == "📅 Моё расписание")
async def my_schedule(message: types.Message):
    username = message.from_user.username
    if is_user_admin(username):
        return
    try:
        await message.delete()
    except Exception:
        pass
    tutor = get_tutor(username)
    if not tutor:
        await deny_callback(callback)
        return

    d = callback.data.split(":", 1)[1]
    current_dirs = tutor[3].split("|") if tutor[3] else []

    if d in current_dirs:
        current_dirs.remove(d)
    else:
        current_dirs.append(d)

    new_val = "|".join(current_dirs)
    cursor.execute("UPDATE tutors SET directions = ? WHERE username = ?", (new_val, tutor[0]))
    conn.commit()

    await callback.answer()
    await callback.message.edit_reply_markup(reply_markup=directions_kb(current_dirs))


@dp.callback_query(F.data == "dir_done")
async def directions_done(callback: types.CallbackQuery):
    username = callback.from_user.username
    tutor = get_tutor(username)
    if not tutor:
        await deny_callback(callback)
        return
    if not tutor[3]:
        await callback.answer("Выберите хотя бы одно направление!", show_alert=True)
        return

    await callback.answer("Направления сохранены!")
    await callback.message.edit_text(
        "✅ Направления сохранены!\n\n"
        "Выберите день недели:\n"
        "⬜ — Не работает\n🟢 — Готов работать\n🔴 — Уже работает",
        reply_markup=days_kb(tutor[0], is_admin_view=False)
    )
    last_active_msg[callback.message.chat.id] = callback.message.message_id


@dp.message(F.text == "📅 Моё расписание")
async def my_schedule(message: types.Message):
    username = message.from_user.username
    if is_user_admin(username):
        return
    try:
        await message.delete()
    except Exception:
        pass
    tutor = get_tutor(username)
    if not tutor:
        await message.answer(DENIED_TEXT, reply_markup=ReplyKeyboardRemove())
        return
    await replace_window(
        message.chat.id,
        "Выберите день недели:\n⬜ — Не работает\n🟢 — Готов работать\n🔴 — Уже работает",
        reply_markup=days_kb(tutor[0], is_admin_view=False)
    )


@dp.callback_query(F.data == "tut_back_days")
async def back_to_days(callback: types.CallbackQuery):
    username = callback.from_user.username
    tutor = get_tutor(username)
    if not tutor:
        await deny_callback(callback)
        return
    await callback.answer()
    await callback.message.edit_text(
        "Выберите день недели:\n"
        "⬜ — Не работает\n🟢 — Готов работать\n🔴 — Уже работает",
        reply_markup=days_kb(tutor[0], is_admin_view=False)
    )


@dp.callback_query(F.data.startswith("tut_day:"))
async def open_tutor_day(callback: types.CallbackQuery):
    username = callback.from_user.username
    tutor = get_tutor(username)
    if not tutor:
        await deny_callback(callback)
        return
    await callback.answer()
    day_idx = int(callback.data.split(":")[1])
    await callback.message.edit_text(
        f"📅 {DAYS[day_idx]} — нажимайте на окошки (30 мин):\n"
        "⬜ Не работает ➡️ 🟢 Готов работать ➡️ 🔴 Уже работает",
        reply_markup=slots_kb(tutor[0], day_idx, is_admin_view=False)
    )


@dp.callback_query(F.data.startswith("tut_slot:"))
async def toggle_tutor_slot(callback: types.CallbackQuery):
    username = callback.from_user.username
    tutor = get_tutor(username)
    if not tutor:
        await deny_callback(callback)
        return
    _, day_str, slot = callback.data.split(":", 2)
    day_idx = int(day_str)

    current_st = get_slot_status(tutor[0], day_idx, slot)
    next_st = (current_st + 1) % 3
    set_slot_status(tutor[0], day_idx, slot, next_st)

    await callback.answer(f"{slot}: {STATUS_NAMES[next_st]}")
    await callback.message.edit_reply_markup(reply_markup=slots_kb(tutor[0], day_idx, is_admin_view=False))


# --- МЕНЮ И ЛОГИКА АДМИНИСТРАТОРА ---
@dp.message(F.text == "➕ Добавить репетитора")
async def admin_add_prompt(message: types.Message):
    if not is_user_admin(message.from_user.username):
        return
    try:
        await message.delete()
    except Exception:
        pass
    waiting_for_del.discard(message.from_user.id)
    waiting_for_add.add(message.from_user.id)
    await replace_window(message.chat.id, "Введите никнейм репетитора в Telegram (например: @ivan_teacher):")


@dp.message(F.text == "➖ Удалить репетитора")
async def admin_del_prompt(message: types.Message):
    if not is_user_admin(message.from_user.username):
        return
    try:
        await message.delete()
    except Exception:
        pass
    waiting_for_add.discard(message.from_user.id)
    waiting_for_del.add(message.from_user.id)
    await replace_window(message.chat.id, "Введите никнейм репетитора, которого нужно удалить:")


@dp.message(F.text == "👑 Расписание репетиторов")
async def admin_view_tutors(message: types.Message):
    if not is_user_admin(message.from_user.username):
        return
    try:
        await message.delete()
    except Exception:
        pass
    waiting_for_add.discard(message.from_user.id)
    waiting_for_del.discard(message.from_user.id)
    await show_tutors_list(message.chat.id, is_edit=False)


async def show_tutors_list(target, is_edit: bool = False):
    cursor.execute("SELECT username, full_name, directions FROM tutors")
    rows = [r for r in cursor.fetchall() if not is_user_admin(r[0])]
    if not rows:
        text = "В базе пока нет репетиторов. Нажмите «➕ Добавить репетитора»."
        if is_edit:
            await target.edit_text(text)
        else:
            await replace_window(target, text)
        return

    buttons = []
    for uname, fname, dirs in rows:
        dir_short = dirs.replace("|", ", ") if dirs else "Направления не выбраны"
        if len(dir_short) > 35:
            dir_short = dir_short[:32] + "..."
        label = f"@{uname} | {dir_short}"
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"adm_tut:{uname}")])

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    text = "👥 Репетиторы в базе (нажмите, чтобы открыть окошки):"
    if is_edit:
        await target.edit_text(text, reply_markup=kb)
    else:
        await replace_window(target, text, reply_markup=kb)


@dp.callback_query(F.data == "adm_list")
async def cb_admin_list(callback: types.CallbackQuery):
    if not is_user_admin(callback.from_user.username):
        return
    await callback.answer()
    await show_tutors_list(callback.message, is_edit=True)


@dp.callback_query(F.data.startswith("adm_tut:"))
async def cb_admin_tutor_card(callback: types.CallbackQuery):
    if not is_user_admin(callback.from_user.username):
        return
    await callback.answer()
    uname = callback.data.split(":", 1)[1]
    tutor = get_tutor(uname)
    if not tutor:
        await callback.message.edit_text("Репетитор не найден")
        return

    dirs_text = tutor[3].replace("|", ", ") if tutor[3] else "Не выбраны"

    summary_lines = []
    for d_idx, d_name in enumerate(DAYS):
        free_s = []
        busy_s = []
        for s in SLOTS:
            st = get_slot_status(tutor[0], d_idx, s)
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
            summary_lines.append(f"{d_name}: " + " | ".join(parts))

    schedule_text = "\n".join(summary_lines) if summary_lines else "Окошки ещё не заполнены"

    text = (
        f"👤 Репетитор: {tutor[2] or 'Не заходил в бот'} (@{tutor[0]})\n"
        f"📚 Направления: {dirs_text}\n\n"
        f"📋 Сводка на неделю:\n{schedule_text}\n\n"
        "Выберите день ниже, чтобы посмотреть или изменить окошки:"
    )
    await callback.message.edit_text(text, reply_markup=days_kb(tutor[0], is_admin_view=True))


@dp.callback_query(F.data.startswith("adm_day:"))
async def cb_admin_day(callback: types.CallbackQuery):
    if not is_user_admin(callback.from_user.username):
        return
    await callback.answer()
    _, uname, day_str = callback.data.split(":", 2)
    day_idx = int(day_str)
    await callback.message.edit_text(
        f"📅 {DAYS[day_idx]} — окошки @{uname}:\n"
        "⬜ Не работает | 🟢 Готов работать | 🔴 Уже работает",
        reply_markup=slots_kb(uname, day_idx, is_admin_view=True)
    )


@dp.callback_query(F.data.startswith("adm_slot:"))
async def cb_admin_slot(callback: types.CallbackQuery):
    if not is_user_admin(callback.from_user.username):
        return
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
    username = message.from_user.username

    if is_user_admin(username):
        if uid in waiting_for_add:
            waiting_for_add.remove(uid)
            clean_uname = clean_username(message.text)
            if not clean_uname:
                await replace_window(message.chat.id, "❌ Некорректный никнейм.")
                return
            if is_user_admin(clean_uname):
                await replace_window(message.chat.id, "⚠️ Администратора нельзя добавить в список репетиторов.")
                return
            if not get_tutor(clean_uname):
                cursor.execute("INSERT INTO tutors (username) VALUES (?)", (clean_uname,))
                conn.commit()
            await replace_window(message.chat.id, "Репетитор добавлен 👍")
            return

        if uid in waiting_for_del:
            waiting_for_del.remove(uid)
            clean_uname = clean_username(message.text)
            if not clean_uname:
                await replace_window(message.chat.id, "❌ Некорректный никнейм.")
                return
            if was_deleted:
                await replace_window(message.chat.id, "Репетитор удален 👍")
                if tutor_user_id:
                    try:
                        await bot.send_message(tutor_user_id, DENIED_TEXT, reply_markup=ReplyKeyboardRemove())
                    except Exception:
                        pass
            else:
                await replace_window(message.chat.id, f"⚠️ Репетитор @{clean_uname} не найден в базе.")
            return
        return

    if not get_tutor(username):
        await message.answer(DENIED_TEXT, reply_markup=ReplyKeyboardRemove())


async def main():
    print("Бот успешно запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
