import html
from datetime import datetime, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from database.cards import (
    get_word_of_day_for_date, get_card_by_id,
    get_hints_for_card, get_multiple_choice_hints,
)
from database.users import (
    update_activity, reset_reminder_flag,
    set_user_wod_card, get_user_wod_card_id, clear_user_wod_card,
)
from bot.utils import delete_previous, is_no_hint_type
from config import (
    WORD_OF_DAY_TITLE, WORD_OF_DAY_TITLE_LONG, WORD_OF_DAY_LONG_TYPES,
)


def _title_for(card: dict) -> str:
    if card['card_type'] in WORD_OF_DAY_LONG_TYPES:
        return WORD_OF_DAY_TITLE_LONG
    return WORD_OF_DAY_TITLE


def _build_word_of_day_message(card: dict) -> str:
    return (
        f"{_title_for(card)}\n\n"
        f"Переведите на русский:\n<b>{html.escape(card['word'])}</b>"
    )


def _build_reveal_message(card: dict) -> str:
    from config import CARD_TYPES
    card_type_display = CARD_TYPES.get(card['card_type'], card['card_type'])
    lang_label = "мокш." if card['language_from'] == 'mdf' else "рус."
    
    msg = f"📖 <b>{html.escape(card['word'])}</b> — {html.escape(card['translation'])}\n"
    msg += f"Тип: {card_type_display}\n"
    msg += f"Язык: {lang_label}\n"
    if card.get('alternative_translations'):
        msg += f"🔄 Версии перевода: {html.escape(', '.join(card['alternative_translations']))}\n"
    if card.get('topics'):
        msg += f"🏷️ Тематики: {html.escape(', '.join(card['topics']))}"
    return msg


def _wod_keyboard(card_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💡 Подсказка", callback_data=f"wod_hint_{card_id}")],
        [InlineKeyboardButton("👁 Узнать ответ", callback_data=f"wod_reveal_{card_id}")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="back_to_menu")]
    ])


def _reveal_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏠 Главное меню", callback_data="back_to_menu")]
    ])


async def _send_reveal(context, chat_id: int, card: dict):
    """Отправить сообщение-раскрытие (с фото или без)"""
    message = _build_reveal_message(card)
    reply_markup = _reveal_keyboard()
    
    if card.get('image_url'):
        try:
            await context.bot.send_photo(
                chat_id=chat_id,
                photo=card['image_url'],
                caption=message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            return
        except Exception:
            pass
    
    await context.bot.send_message(
        chat_id=chat_id,
        text=message,
        reply_markup=reply_markup,
        parse_mode='HTML'
    )


def _parse_card_id(data: str, prefix: str):
    """Достать card_id из callback_data вида '{prefix}{card_id}' или '{prefix}{card_id}_...'"""
    if not data.startswith(prefix):
        return None
    rest = data[len(prefix):]
    try:
        return int(rest.split('_')[0])
    except (ValueError, IndexError):
        return None


async def word_of_day_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ручной вызов «Шинь вал» — для одного пользователя"""
    user_id = update.effective_user.id
    await update_activity(user_id)
    await reset_reminder_flag(user_id)
    
    today = datetime.now(timezone.utc)
    seed = today.year * 10000 + today.month * 100 + today.day
    card = await get_word_of_day_for_date(seed)
    
    if not card:
        await update.message.reply_text(
            "📭 В базе пока нет подходящих мокшанских слов для «Шинь вал»."
        )
        return
    
    await set_user_wod_card(user_id, card['card_id'])
    
    await update.message.reply_text(
        _build_word_of_day_message(card),
        reply_markup=_wod_keyboard(card['card_id']),
        parse_mode='HTML'
    )


async def wod_hint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Подсказка: картинка (если есть) или 4 варианта (как в обучении)"""
    query = update.callback_query
    await query.answer()
    
    card_id = _parse_card_id(query.data, "wod_hint_")
    if not card_id:
        await query.edit_message_text("❌ Слово дня не найдено. Попробуйте /word_of_day")
        return
    
    card = await get_card_by_id(card_id)
    if not card:
        await query.edit_message_text("❌ Слово дня не найдено. Попробуйте /word_of_day")
        return
    
    chat_id = query.message.chat_id
    
    # 1. Картинка, если есть
    if card.get('image_url'):
        text = _build_word_of_day_message(card)
        try:
            await context.bot.send_photo(
                chat_id=chat_id,
                photo=card['image_url'],
                caption=f"💡 <b>Подсказка:</b>\n\n{text}",
                reply_markup=_wod_keyboard(card_id),
                parse_mode='HTML'
            )
            return
        except Exception:
            pass
    
    # 2. Четыре варианта
    correct = card['translation']
    if is_no_hint_type(card['card_type']):
        hints = await get_multiple_choice_hints(card_id, correct)
    else:
        hints = await get_hints_for_card(
            card_id, correct, card['card_type'], card['language_to']
        )
    
    keyboard = []
    for hint_text, is_correct in hints:
        cb = f"wod_choice_{card_id}_{'correct' if is_correct else 'wrong'}"
        keyboard.append([InlineKeyboardButton(hint_text, callback_data=cb)])
    keyboard.append([InlineKeyboardButton("👁 Узнать ответ", callback_data=f"wod_reveal_{card_id}")])
    keyboard.append([InlineKeyboardButton("🏠 Главное меню", callback_data="back_to_menu")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    text = _build_word_of_day_message(card) + "\n\n💡 <i>Выберите правильный вариант:</i>"
    
    try:
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')
    except Exception:
        await context.bot.send_message(
            chat_id=chat_id, text=text, reply_markup=reply_markup, parse_mode='HTML'
        )


async def wod_reveal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать ответ (кнопка «Узнать ответ»)"""
    query = update.callback_query
    await query.answer()
    
    card_id = _parse_card_id(query.data, "wod_reveal_")
    if not card_id:
        await query.edit_message_text("❌ Слово дня не найдено.")
        return
    
    card = await get_card_by_id(card_id)
    if not card:
        await query.edit_message_text("❌ Слово дня не найдено.")
        return
    
    user_id = query.from_user.id
    await clear_user_wod_card(user_id)
    
    chat_id = query.message.chat_id
    try:
        await query.delete_message()
    except Exception:
        pass
    
    await _send_reveal(context, chat_id, card)


async def wod_choice_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Клик по варианту ответа из подсказки"""
    query = update.callback_query
    await query.answer()
    
    # wod_choice_{card_id}_{correct|wrong}
    parts = query.data.split('_')
    if len(parts) < 4:
        return
    
    try:
        card_id = int(parts[2])
    except ValueError:
        return
    result = parts[3]
    
    card = await get_card_by_id(card_id)
    if not card:
        await query.edit_message_text("❌ Слово дня не найдено. Попробуйте /word_of_day")
        return
    
    user_id = query.from_user.id
    await clear_user_wod_card(user_id)
    
    chat_id = query.message.chat_id
    try:
        await query.delete_message()
    except Exception:
        pass
    
    if result == 'correct':
        await context.bot.send_message(chat_id=chat_id, text="✅ Правильно! 🎉", parse_mode='HTML')
    else:
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"❌ Неверно!\nПравильный ответ: <tg-spoiler>{html.escape(card['translation'])}</tg-spoiler>",
            parse_mode='HTML'
        )
    
    await _send_reveal(context, chat_id, card)


async def handle_word_of_day_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка текстового ответа на «Шинь вал» (не влияет на статистику)"""
    user_id = update.effective_user.id
    user_answer = update.message.text.strip().lower()
    
    await update_activity(user_id)
    await reset_reminder_flag(user_id)
    
    card_id = await get_user_wod_card_id(user_id)
    if not card_id:
        await update.message.reply_text("Сначала начните с /word_of_day")
        return
    
    card = await get_card_by_id(card_id)
    if not card:
        await clear_user_wod_card(user_id)
        await update.message.reply_text("❌ Слово дня не найдено. Попробуйте /word_of_day")
        return
    
    correct = card['translation'].lower()
    alt = [t.lower().strip() for t in card.get('alternative_translations', [])]
    is_correct = (user_answer == correct) or (user_answer in alt)
    
    await clear_user_wod_card(user_id)
    
    if is_correct:
        await update.message.reply_text("✅ Правильно! 🎉", parse_mode='HTML')
    else:
        await update.message.reply_text(
            f"❌ Неверно!\nПравильный ответ: <tg-spoiler>{html.escape(card['translation'])}</tg-spoiler>",
            parse_mode='HTML'
        )
    
    await _send_reveal(context, update.message.chat_id, card)