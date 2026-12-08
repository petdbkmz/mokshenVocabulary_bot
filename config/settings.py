import os
from dotenv import load_dotenv

load_dotenv()

# ТОКЕН БОТА (ОБЯЗАТЕЛЬНО!)
BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("❌ BOT_TOKEN не найден! Создай файл .env")

# ID АДМИНИСТРАТОРА (обязателен)
_admin_raw = os.environ.get("ADMIN_ID", "6376219906")
try:
    ADMIN_ID = int(_admin_raw)
except ValueError:
    raise ValueError(f"❌ ADMIN_ID должен быть числом, получено: {_admin_raw!r}")

# Настройки напоминаний
# REMINDER_DAYS — через сколько дней неактивности напомнить (один раз)
REMINDER_DAYS = int(os.environ.get("REMINDER_DAYS", 7))
if REMINDER_DAYS < 1:
    raise ValueError(f"REMINDER_DAYS должен быть >= 1, получено {REMINDER_DAYS}")

REMINDER_HOUR = int(os.environ.get("REMINDER_HOUR", 7))
if not (0 <= REMINDER_HOUR <= 23):
    raise ValueError(f"REMINDER_HOUR должен быть 0..23, получено {REMINDER_HOUR}")

REMINDER_MINUTE = int(os.environ.get("REMINDER_MINUTE", 0))
if not (0 <= REMINDER_MINUTE <= 59):
    raise ValueError(f"REMINDER_MINUTE должен быть 0..59, получено {REMINDER_MINUTE}")

# Слово дня
DAILY_WORD_HOUR = int(os.environ.get("DAILY_WORD_HOUR", 6))
if not (0 <= DAILY_WORD_HOUR <= 23):
    raise ValueError(f"DAILY_WORD_HOUR должен быть 0..23, получено {DAILY_WORD_HOUR}")

DAILY_WORD_MINUTE = int(os.environ.get("DAILY_WORD_MINUTE", 0))
if not (0 <= DAILY_WORD_MINUTE <= 59):
    raise ValueError(f"DAILY_WORD_MINUTE должен быть 0..59, получено {DAILY_WORD_MINUTE}")

# Ссылка для благодарности
THANKS_LINK = os.environ.get("THANKS_LINK", "https://pay.cloudtips.ru/p/551d8791")

# Имя файла базы данных
DB_NAME = "words.db"

# Количество правильных ответов для заучивания
MASTERY_THRESHOLD = 3