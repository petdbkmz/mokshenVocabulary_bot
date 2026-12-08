import html
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from database.cards import get_word_of_day_for_date, get_random_word_of_day
from database.users import update_activity, reset_reminder_flag
from bot.utils import delete_previous


def _build_word_of_day_message(card: dict) -> str:
    return (
        f"🌟 <b>СЛОВО ДНЯ</b>\n\n"
        f"Переведите слово на русский:\n<b>{html.escape(card['word'])}</b>?"
    )


def _build_reveal_message(card: dict) -> str:
    """Сообщение как из словаря: слово, перевод, тип, тематики и т.д."""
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


async def word_of_day_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ручной вызов «Слова дня» — то же, что в рассылке, но для одного пользователя"""
    user_id = update.effective_user.id
    await update_activity(user_id)
    await reset_reminder_flag(user_id)
    
    from datetime import datetime
    today = datetime.now()
    seed = today.year * 10000 + today.month * 100 + today.day
    card = await get_word_of_day_for_date(seed)
    
    if not card:
        await update.message.reply_text("📭 В базе пока нет мокшанских слов для «Слова дня».")
        return
    
    context.user_data['wod_card'] = card
    context.user_data['awaiting_word_of_day'] = True
    
    await update.message.reply_text(
        _build_word_of_day_message(card),
        reply_markup=_wod_keyboard(card['card_id']),
        parse_mode='HTML'
    )


async def wod_hint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать подсказку (без влияния на статистику)"""
    query = update.callback_query
    await query.answer()
    
    card = context.user_data.get('wod_card')
    if not card:
        await query.edit_message_text("❌ Слово дня не найдено. Попробуйте /word_of_day")
        return
    
    text = _build_word_of_day_message(card)
    if card.get('image_url'):
        # Подсказка — картинка
        try:
            await query.message.reply_photo(
                photo=card['image_url'],
                caption=f"💡 <b>Подсказка:</b>\n\n{text}",
                reply_markup=_wod_keyboard(card['card_id']),
                parse_mode='HTML'
            )
            return
        except Exception:
            pass
    
    # Без картинки — просто первая буква перевода
    first = card['translation'][0] if card['translation'] else '?'
    hint_msg = f"💡 <b>Подсказка:</b> перевод начинается на «{html.escape(first)}»"
    await query.edit_message_text(
        f"{text}\n\n{hint_msg}",
        reply_markup=_wod_keyboard(card['card_id']),
        parse_mode='HTML'
    )


async def wod_reveal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать слово из словаря + главное меню"""
    query = update.callback_query
    await query.answer()
    
    card = context.user_data.get('wod_card')
    if not card:
        await query.edit_message_text("❌ Слово дня не найдено.")
        return
    
    context.user_data['awaiting_word_of_day'] = False
    
    message = _build_reveal_message(card)
    reply_markup = _reveal_keyboard()
    
    await delete_previous(update)
    if card.get('image_url'):
        try:
            await query.message.reply_photo(
                photo=card['image_url'],
                caption=message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            return
        except Exception:
            pass
    
    await query.message.reply_text(message, reply_markup=reply_markup, parse_mode='HTML')


async def handle_word_of_day_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обработка текстового ответа на «Слово дня».
    НЕ влияет на статистику, НО обновляет last_activity
    (пользователь же проявил активность).
    """
    from database.users import update_activity, reset_reminder_flag
    
    user_id = update.effective_user.id
    user_answer = update.message.text.strip().lower()
    
    await update_activity(user_id)
    await reset_reminder_flag(user_id)
    
    card = context.user_data.get('wod_card')
    if not card:
        context.user_data['awaiting_word_of_day'] = False
        await update.message.reply_text("Сначала начните с /word_of_day")
        return
    
    correct = card['translation'].lower()
    alt = [t.lower().strip() for t in card.get('alternative_translations', [])]
    is_correct = (user_answer == correct) or (user_answer in alt)
    
    context.user_data['awaiting_word_of_day'] = False
    
    if is_correct:
        await update.message.reply_text("✅ Правильно! 🎉", parse_mode='HTML')
    else:
        await update.message.reply_text(
            f"❌ Неверно!\nПравильный ответ: <tg-spoiler>{html.escape(card['translation'])}</tg-spoiler>",
            parse_mode='HTML'
        )
    
    message = _build_reveal_message(card)
    reply_markup = _reveal_keyboard()
    if card.get('image_url'):
        try:
            await update.message.reply_photo(
                photo=card['image_url'],
                caption=message,
                reply_markup=reply_markup,
                parse_mode='HTML'
            )
            return
        except Exception:
            pass
    await update.message.reply_text(message, reply_markup=reply_markup, parse_mode='HTML')