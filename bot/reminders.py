import logging
import asyncio
import html
from datetime import datetime, timezone
from telegram.ext import ContextTypes
from telegram.error import Forbidden, RetryAfter
from database.users import (
    get_users_for_reminder, mark_reminder_sent, get_all_user_ids, set_user_wod_card,
)
from database.cards import get_word_of_day_for_date
from config import (
    REMINDER_DAYS, WORD_OF_DAY_TITLE,
)

logger = logging.getLogger(__name__)


def _plural_days(n: int) -> str:
    """Склонение: 1 день, 2 дня, 5 дней"""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} день"
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return f"{n} дня"
    return f"{n} дней"


async def send_reminders(context: ContextTypes.DEFAULT_TYPE):
    """Ежедневная рассылка напоминаний неактивным (один раз за период неактивности)"""
    try:
        users = await get_users_for_reminder(REMINDER_DAYS)
        
        if not users:
            logger.info("Напоминания: нет пользователей для отправки")
            return
        
        sent = 0
        blocked = 0
        failed = 0
        days_text = _plural_days(REMINDER_DAYS)
        
        for user_id, first_name, last_name, username in users:
            safe_name = html.escape(first_name) if first_name else 'Друг'
            try:
                await context.bot.send_message(
                    chat_id=user_id,
                    text=(
                        f"📚 <b>Напоминание!</b>\n\n"
                        f"{safe_name}, ты не занимался уже {days_text}.\n"
                        f"Не забывай учить новые слова каждый день.\n\n"
                        f"Начни сейчас: /study"
                    ),
                    parse_mode='HTML'
                )
                await mark_reminder_sent(user_id)
                sent += 1
                await asyncio.sleep(0.05)
            except Forbidden:
                # Юзер заблокировал бота — помечаем, чтобы не долбиться
                await mark_reminder_sent(user_id)
                blocked += 1
            except RetryAfter as e:
                logger.warning(f"Rate limit на {user_id}, жду {e.retry_after}с")
                await asyncio.sleep(e.retry_after)
                # Повторно не шлём, отметим — не критично
                await mark_reminder_sent(user_id)
            except Exception as e:
                logger.error(f"Не удалось отправить напоминание {user_id}: {e}")
                failed += 1
        
        logger.info(
            f"Напоминания: отправлено={sent}, заблокировали={blocked}, ошибок={failed}"
        )
    except Exception as e:
        logger.error(f"Ошибка при отправке напоминаний: {e}", exc_info=True)


async def send_word_of_day(context: ContextTypes.DEFAULT_TYPE):
    """Ежедневная рассылка «Шинь вал» всем пользователям"""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from config import WORD_OF_DAY_TITLE, WORD_OF_DAY_TITLE_LONG, WORD_OF_DAY_LONG_TYPES
    
    try:
        user_ids = await get_all_user_ids()
        if not user_ids:
            logger.info("Слово дня: нет пользователей для рассылки")
            return
        
        today = datetime.now(timezone.utc)
        seed = today.year * 10000 + today.month * 100 + today.day
        card = await get_word_of_day_for_date(seed)
        
        if not card:
            logger.warning("Слово дня: в базе нет подходящих мокшанских слов")
            return
        
        title = (WORD_OF_DAY_TITLE_LONG
                 if card['card_type'] in WORD_OF_DAY_LONG_TYPES
                 else WORD_OF_DAY_TITLE)
        
        text = (
            f"{title}\n\n"
            f"Переведите на русский:\n<b>{html.escape(card['word'])}</b>"
        )
        
        keyboard = [
            [InlineKeyboardButton("💡 Подсказка", callback_data=f"wod_hint_{card['card_id']}")],
            [InlineKeyboardButton("👁 Узнать ответ", callback_data=f"wod_reveal_{card['card_id']}")],
            [InlineKeyboardButton("🏠 Главное меню", callback_data="back_to_menu")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        sent = 0
        blocked = 0
        failed = 0
        successful_uids = []
        
        for uid in user_ids:
            try:
                await context.bot.send_message(
                    chat_id=uid,
                    text=text,
                    reply_markup=reply_markup,
                    parse_mode='HTML'
                )
                successful_uids.append(uid)
                sent += 1
                await asyncio.sleep(0.05)
            except Forbidden:
                blocked += 1
            except RetryAfter as e:
                await asyncio.sleep(e.retry_after)
            except Exception as e:
                failed += 1
                logger.error(f"Слово дня: ошибка для {uid}: {e}")
        
        # Сохраняем состояние «ждём ответ» в БД, чтобы текстовый ответ работал
        if successful_uids:
            from database.db import get_db
            db = await get_db()
            chunk_size = 500
            for i in range(0, len(successful_uids), chunk_size):
                chunk = successful_uids[i:i + chunk_size]
                placeholders = ','.join('?' * len(chunk))
                await db.execute(
                    f'UPDATE users SET wod_card_id = ? WHERE user_id IN ({placeholders})',
                    [card['card_id']] + chunk
                )
            await db.commit()
        
        logger.info(
            f"Слово дня: card_id={card['card_id']}, отправлено={sent}, "
            f"заблокировали={blocked}, ошибок={failed}"
        )
    except Exception as e:
        logger.error(f"Ошибка при рассылке слова дня: {e}", exc_info=True)