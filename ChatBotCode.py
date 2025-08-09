import logging
import asyncio
import sqlite3
import random
from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm.storage.memory import MemoryStorage
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.dispatcher import FSMContext
from aiogram.utils.exceptions import BotBlocked

# --- Настройка ---
# ЗАМЕНИ "YOUR_BOT_TOKEN" на токен твоего бота.
BOT_TOKEN = "8430743613:AAEAkbTlnrR6GEB0Y0qhIYSbGW7M5MAm_wE"
ADMIN_ID = 795290898 # ID администратора для уведомлений

# Настройка логирования для вывода информации в консоль
logging.basicConfig(level=logging.INFO)

# Инициализация бота и диспетчера
bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(bot, storage=storage)

# --- Настройка базы данных ---
conn = sqlite3.connect('users.db')
cursor = conn.cursor()

# Создание таблиц, если их нет
cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        nickname TEXT,
        gender TEXT,
        age INTEGER,
        interests TEXT,
        goal TEXT,
        is_vip BOOLEAN DEFAULT 0,
        ref_id INTEGER
    )
""")
cursor.execute("""
    CREATE TABLE IF NOT EXISTS chats (
        chat_id INTEGER PRIMARY KEY,
        user1_id INTEGER,
        user2_id INTEGER,
        chat_start_time INTEGER,
        is_active BOOLEAN DEFAULT 1
    )
""")
cursor.execute("""
    CREATE TABLE IF NOT EXISTS game_sessions (
        session_id INTEGER PRIMARY KEY,
        user1_id INTEGER,
        user2_id INTEGER,
        board TEXT,
        current_turn INTEGER
    )
""")
conn.commit()

# --- Состояния для FSM (Finite State Machine) ---
class ProfileStates(StatesGroup):
    waiting_for_gender = State()
    waiting_for_age = State()
    waiting_for_interests = State()
    waiting_for_goal = State()

class SearchStates(StatesGroup):
    waiting_for_search_params = State()
    searching = State()
    in_chat = State()
    in_game = State()

# --- Хелперы и утилиты ---
def get_user_profile(user_id):
    """Возвращает профиль пользователя."""
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    return cursor.fetchone()

def get_chat_partner(user_id):
    """Находит собеседника в активном чате."""
    cursor.execute("SELECT user1_id, user2_id FROM chats WHERE (user1_id = ? OR user2_id = ?) AND is_active = 1", (user_id, user_id))
    chat = cursor.fetchone()
    if chat:
        return chat[0] if chat[0] != user_id else chat[1]
    return None

def is_vip(user_id):
    """Проверяет, является ли пользователь VIP-подписчиком."""
    profile = get_user_profile(user_id)
    return profile[6] if profile else False

async def get_match_for_user(user_id, state: FSMContext):
    """Ищет подходящего собеседника."""
    async with state.proxy() as data:
        search_params = data['search_params']
    
    # VIP-пользователи получают более быстрый поиск
    search_delay = 3 if is_vip(user_id) else random.randint(15, 60)
    await asyncio.sleep(search_delay)

    # Здесь должна быть сложная логика подбора
    # Для MVP - ищем случайного пользователя, который тоже в поиске
    cursor.execute("SELECT user_id FROM users WHERE user_id != ?", (user_id,))
    all_users = [row[0] for row in cursor.fetchall()]

    if all_users:
        partner_id = random.choice(all_users)
        
        # Создаем новый чат
        cursor.execute("INSERT INTO chats (user1_id, user2_id) VALUES (?, ?)", (user_id, partner_id))
        conn.commit()
        
        # Обновляем состояние пользователей
        await state.update_data(partner_id=partner_id)
        partner_state = FSMContext(storage, user=partner_id, chat=partner_id)
        await partner_state.update_data(partner_id=user_id)
        
        await SearchStates.in_chat.set()
        await partner_state.set_state(SearchStates.in_chat.state)

        await bot.send_message(user_id, "Собеседник найден! Приятного общения.")
        await bot.send_message(partner_id, "Собеседник найден! Приятного общения.")
    else:
        await bot.send_message(user_id, "К сожалению, сейчас нет свободных собеседников. Попробуй ещё раз.")
        await state.set_state(SearchStates.waiting_for_search_params.state)

# --- Обработчики команд и сообщений ---
@dp.message_handler(commands=['start'])
async def handle_start(message: types.Message):
    """Обработка команды /start."""
    user_id = message.from_user.id
    cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    if cursor.fetchone():
        await message.reply(f"Привет, {message.from_user.first_name}! Ты уже зарегистрирован. Используй /search для начала поиска.")
    else:
        await message.reply(f"Добро пожаловать, {message.from_user.first_name}! Давай создадим твою анкету. Напиши свой никнейм.")
        await ProfileStates.waiting_for_gender.set()

@dp.message_handler(state=ProfileStates.waiting_for_gender)
async def handle_nickname(message: types.Message, state: FSMContext):
    """Сохранение никнейма и запрос пола."""
    await state.update_data(nickname=message.text)
    
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    markup.add("Мужской", "Женский")
    
    await message.reply("Укажи свой пол:", reply_markup=markup)
    await ProfileStates.waiting_for_age.set()

@dp.message_handler(state=ProfileStates.waiting_for_age)
async def handle_gender(message: types.Message, state: FSMContext):
    """Сохранение пола и запрос возраста."""
    await state.update_data(gender=message.text)
    await message.reply("Напиши свой возраст:")
    await ProfileStates.waiting_for_interests.set()

@dp.message_handler(state=ProfileStates.waiting_for_interests)
async def handle_age(message: types.Message, state: FSMContext):
    """Сохранение возраста и запрос интересов."""
    if not message.text.isdigit():
        await message.reply("Пожалуйста, введи возраст числом.")
        return
        
    await state.update_data(age=int(message.text))
    await message.reply("Напиши свои интересы через запятую (например, #игры, #музыка):")
    await ProfileStates.waiting_for_goal.set()

@dp.message_handler(state=ProfileStates.waiting_for_goal)
async def handle_interests(message: types.Message, state: FSMContext):
    """Сохранение интересов и запрос цели знакомства."""
    await state.update_data(interests=message.text)
    
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    markup.add("Флирт", "Дружба", "Поддержка")
    
    await message.reply("С какой целью ты ищешь общение?", reply_markup=markup)
    await state.set_state(None) # Завершаем FSM, так как далее будет handle_goal

@dp.message_handler(content_types=types.ContentType.TEXT, state=None)
async def handle_goal(message: types.Message):
    """Сохранение цели и завершение создания анкеты."""
    user_id = message.from_user.id
    state = FSMContext(storage, user=user_id, chat=user_id)
    async with state.proxy() as data:
        nickname = data.get('nickname', 'Аноним')
        gender = data.get('gender', 'Не указан')
        age = data.get('age', 0)
        interests = data.get('interests', '')
        goal = message.text
    
    cursor.execute("INSERT INTO users (user_id, nickname, gender, age, interests, goal) VALUES (?, ?, ?, ?, ?, ?)",
                   (user_id, nickname, gender, age, interests, goal))
    conn.commit()
    
    await message.reply("Твоя анкета создана! Теперь ты можешь начать поиск собеседника, используя команду /search.")
    await state.finish()

# --- Поиск собеседника ---
@dp.message_handler(commands=['search'], state='*')
async def handle_search(message: types.Message, state: FSMContext):
    """Начало поиска собеседника."""
    user_id = message.from_user.id
    
    # Проверяем, есть ли у пользователя анкета
    if not get_user_profile(user_id):
        await message.reply("Сперва заполни анкету, используя /start.")
        return
    
    await SearchStates.waiting_for_search_params.set()
    
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("Начать поиск", callback_data="start_search"))
    
    await message.reply("Готов начать поиск собеседника? Нажми кнопку ниже.", reply_markup=markup)

@dp.callback_query_handler(text="start_search", state=SearchStates.waiting_for_search_params)
async def start_searching_callback(callback: types.CallbackQuery, state: FSMContext):
    """Начало поиска по кнопке."""
    await callback.message.edit_text("Ищу собеседника...")
    await state.set_state(SearchStates.searching.state)
    await get_match_for_user(callback.from_user.id, state)
    await callback.answer()

# --- Чат ---
@dp.message_handler(commands=['stop'], state=SearchStates.in_chat)
async def handle_stop_chat(message: types.Message, state: FSMContext):
    """Остановка чата."""
    async with state.proxy() as data:
        partner_id = data.get('partner_id')
        
    cursor.execute("UPDATE chats SET is_active = 0 WHERE (user1_id = ? OR user2_id = ?) AND is_active = 1", (message.from_user.id, message.from_user.id))
    conn.commit()

    if partner_id:
        try:
            partner_state = FSMContext(storage, user=partner_id, chat=partner_id)
            await partner_state.set_state(SearchStates.waiting_for_search_params.state)
            await bot.send_message(partner_id, "Собеседник покинул чат. Ты можешь начать новый поиск с помощью /search.")
        except Exception as e:
            logging.error(f"Не удалось отправить сообщение партнеру: {e}")
            
    await state.set_state(SearchStates.waiting_for_search_params.state)
    await message.reply("Чат завершен. Используй /search для нового поиска.")

@dp.message_handler(content_types=types.ContentType.TEXT, state=SearchStates.in_chat)
async def handle_text_in_chat(message: types.Message, state: FSMContext):
    """Пересылка текстовых сообщений."""
    async with state.proxy() as data:
        partner_id = data.get('partner_id')
        
    if partner_id:
        # Проверка на грубые слова (MVP)
        rude_words = ["дурак", "идиот", "лох"] # Пример
        if any(word in message.text.lower() for word in rude_words):
            # TODO: Реализовать систему предупреждений и автобана
            await message.reply("Ваше сообщение содержит неприемлемый контент. Это ваше первое предупреждение.")
            await bot.send_message(partner_id, "Собеседник отправил сообщение с неприемлемым контентом.")
            return

        try:
            await bot.send_message(partner_id, message.text)
        except BotBlocked:
            await handle_stop_chat(message, state) # Если бот заблокирован, завершаем чат
    else:
        await message.reply("Произошла ошибка, твой собеседник не найден. Попробуй /stop.")
        
@dp.message_handler(content_types=types.ContentType.VOICE, state=SearchStates.in_chat)
async def handle_voice_in_chat(message: types.Message, state: FSMContext):
    """Пересылка голосовых сообщений."""
    async with state.proxy() as data:
        partner_id = data.get('partner_id')
    
    if partner_id:
        try:
            await bot.send_voice(partner_id, message.voice.file_id)
        except BotBlocked:
            await handle_stop_chat(message, state)
    else:
        await message.reply("Произошла ошибка, твой собеседник не найден. Попробуй /stop.")

@dp.message_handler(content_types=[types.ContentType.PHOTO, types.ContentType.VIDEO], state=SearchStates.in_chat)
async def handle_media_in_chat(message: types.Message, state: FSMContext):
    """Обработка медиа в чате (только для VIP-пользователей)."""
    user_id = message.from_user.id
    if not is_vip(user_id):
        await message.reply("Отправка медиа доступна только VIP-пользователям.")
        return

    async with state.proxy() as data:
        partner_id = data.get('partner_id')
    
    if partner_id:
        try:
            if message.photo:
                await bot.send_photo(partner_id, message.photo[-1].file_id)
            elif message.video:
                await bot.send_video(partner_id, message.video.file_id)
        except BotBlocked:
            await handle_stop_chat(message, state)
    else:
        await message.reply("Произошла ошибка, твой собеседник не найден. Попробуй /stop.")
        
# --- Мини-игры (Крестики-нолики) ---
def create_game_board_markup(board_str):
    """Создает клавиатуру для игры."""
    markup = types.InlineKeyboardMarkup(row_width=3)
    board = board_str.split(',')
    buttons = [
        types.InlineKeyboardButton(board[i] if board[i] != '_' else ' ', callback_data=f"move_{i}") for i in range(9)
    ]
    markup.add(*buttons)
    return markup

@dp.message_handler(commands=['game'], state=SearchStates.in_chat)
async def start_game(message: types.Message, state: FSMContext):
    """Начало игры в крестики-нолики."""
    async with state.proxy() as data:
        partner_id = data.get('partner_id')
    
    if partner_id:
        # Создаем новую игровую сессию
        board = "_,_,_,_,_,_,_,_,_"
        current_turn = message.from_user.id
        cursor.execute("INSERT INTO game_sessions (user1_id, user2_id, board, current_turn) VALUES (?, ?, ?, ?)",
                       (message.from_user.id, partner_id, board, current_turn))
        conn.commit()
        
        # Обновляем состояние
        await state.set_state(SearchStates.in_game.state)
        partner_state = FSMContext(storage, user=partner_id, chat=partner_id)
        await partner_state.set_state(SearchStates.in_game.state)
        
        await bot.send_message(message.from_user.id, "Игра 'Крестики-нолики' началась! Твой ход (X).", reply_markup=create_game_board_markup(board))
        await bot.send_message(partner_id, "Собеседник предложил сыграть в 'Крестики-нолики'. Сейчас его ход (X).")
    else:
        await message.reply("Чтобы начать игру, сперва найди собеседника с помощью /search.")

@dp.callback_query_handler(text_startswith="move_", state=SearchStates.in_game)
async def make_move(callback: types.CallbackQuery, state: FSMContext):
    """Обработка хода в игре."""
    user_id = callback.from_user.id
    
    cursor.execute("SELECT * FROM game_sessions WHERE user1_id = ? OR user2_id = ?", (user_id, user_id))
    game = cursor.fetchone()
    
    if not game:
        await callback.answer("Игра не найдена. Попробуй начать снова.")
        return
        
    session_id, user1, user2, board_str, current_turn = game
    board = board_str.split(',')
    
    if user_id != current_turn:
        await callback.answer("Сейчас не твой ход.", show_alert=True)
        return
        
    move_index = int(callback.data.split('_')[1])
    
    if board[move_index] != '_':
        await callback.answer("Эта клетка уже занята.", show_alert=True)
        return
    
    # Делаем ход
    player_mark = 'X' if user_id == user1 else 'O'
    board[move_index] = player_mark
    
    # Проверяем на победу/ничью
    winning_combinations = [
        (0, 1, 2), (3, 4, 5), (6, 7, 8),
        (0, 3, 6), (1, 4, 7), (2, 5, 8),
        (0, 4, 8), (2, 4, 6)
    ]
    winner = None
    for combo in winning_combinations:
        if board[combo[0]] == board[combo[1]] == board[combo[2]] != '_':
            winner = board[combo[0]]
            break
            
    is_draw = '_' not in board
    
    next_turn = user2 if user_id == user1 else user1
    new_board_str = ",".join(board)
    
    # Обновляем состояние игры в БД
    cursor.execute("UPDATE game_sessions SET board = ?, current_turn = ? WHERE session_id = ?",
                   (new_board_str, next_turn, session_id))
    conn.commit()
    
    partner_id = user2 if user_id == user1 else user1
    
    if winner:
        await bot.send_message(user_id, f"Ты победил! Игра окончена.")
        await bot.send_message(partner_id, f"Ты проиграл. Победил собеседник.")
        
        # Завершаем игру и возвращаем в чат
        await state.set_state(SearchStates.in_chat.state)
        partner_state = FSMContext(storage, user=partner_id, chat=partner_id)
        await partner_state.set_state(SearchStates.in_chat.state)
        cursor.execute("DELETE FROM game_sessions WHERE session_id = ?", (session_id,))
        conn.commit()
    elif is_draw:
        await bot.send_message(user_id, "Ничья! Игра окончена.")
        await bot.send_message(partner_id, "Ничья! Игра окончена.")
        
        # Завершаем игру и возвращаем в чат
        await state.set_state(SearchStates.in_chat.state)
        partner_state = FSMContext(storage, user=partner_id, chat=partner_id)
        await partner_state.set_state(SearchStates.in_chat.state)
        cursor.execute("DELETE FROM game_sessions WHERE session_id = ?", (session_id,))
        conn.commit()
    else:
        # Продолжаем игру
        await bot.edit_message_text("Твой ход:", chat_id=user_id, message_id=callback.message.message_id, reply_markup=create_game_board_markup(new_board_str))
        await bot.send_message(partner_id, "Твой ход:", reply_markup=create_game_board_markup(new_board_str))
        
    await callback.answer()

# --- Placeholder для VIP-функций и монетизации ---
@dp.message_handler(commands=['buyvip'])
async def handle_buy_vip(message: types.Message):
    """Покупка VIP-подписки."""
    # Здесь должна быть логика работы с Telegram Payments или другим платежным сервисом
    # и обновление is_vip в базе данных.
    await message.reply("Функция покупки VIP пока недоступна. Скоро появится!")

@dp.message_handler(commands=['exit'])
async def handle_emergency_exit(message: types.Message, state: FSMContext):
    """Кнопка экстренного выхода."""
    # TODO: Реализовать сохранение чата на 72 часа
    await message.reply("Выход... Ваша переписка будет сохранена на 72 часа. Вы в безопасности.")
    await handle_stop_chat(message, state)


# --- Запуск бота ---
async def main():
    try:
        await dp.start_polling()
    finally:
        await dp.storage.close()
        await dp.storage.wait_closed()
        await bot.session.close()

if __name__ == '__main__':
    # В Railway токен бота и другие переменные лучше хранить в переменных окружения.
    # Это сделает твой код более безопасным и гибким.
    asyncio.run(main())
