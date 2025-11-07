import os
import logging
import threading
import telebot
from openai import OpenAI
from dotenv import load_dotenv

# Загружаем .env
load_dotenv()

# Логирование
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Проверяем переменные окружения перед импортом telebot/OpenAI (импорт оставил ниже,
# т.к. пользователь может захотеть увидеть явную ошибку при отсутствии пакетов)
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
OPENAI_KEY = os.getenv("OPENAI_API_KEY")
BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

OPENAI_KEY = os.getenv("OPENAI_API_KEY")
if not TELEGRAM_TOKEN:
    logger.error("Не установлена переменная окружения TELEGRAM_BOT_TOKEN")
    raise SystemExit(1)

if not OPENAI_KEY:
    logger.error("Не установлена переменная окружения OPENAI_API_KEY")
    raise SystemExit(1)


# Теперь безопасно импортируем и инициализируем
try:
    import telebot
except ImportError as e:
    logger.exception("telebot не установлен. Установите: pip install pyTelegramBotAPI")
    raise

try:
    from openai import OpenAI
except ImportError:
    logger.exception("openai не установлен. Установите: pip install openai")
    raise

# Инициализация
bot = telebot.TeleBot(TELEGRAM_TOKEN)
client = OpenAI(api_key=OPENAI_KEY, base_url=BASE_URL)

def extract_text_from_openai_response(resp) -> str:
    # 1) output_text
    try:
        t = getattr(resp, "output_text", None)
        if t and isinstance(t, str) and t.strip():
            return t.strip()
    except Exception:
        pass

    # 2) dict-style parsing
    try:
        if isinstance(resp, dict):
            if "output_text" in resp and isinstance(resp["output_text"], str):
                return resp["output_text"].strip()
            if "choices" in resp and resp["choices"]:
                ch = resp["choices"][0]
                if isinstance(ch, dict) and "text" in ch:
                    return ch["text"].strip()
            if "output" in resp:
                # попытка достать текст из output
                out = resp["output"]
                if isinstance(out, list) and out:
                    first = out[0]
                    if isinstance(first, dict) and "content" in first:
                        content = first["content"]
                        if isinstance(content, list) and content and "text" in content[0]:
                            return content[0]["text"].strip()
    except Exception:
        pass

    # 3) попытка через repr (ограничиваем длину)
    try:
        r = repr(resp)
        return (r[:2000] + "...") if len(r) > 2000 else r
    except Exception:
        return "Не удалось получить текст ответа от OpenAI."

def get_chatgpt_response(user_message: str) -> str:
    if not user_message or not user_message.strip():
        return "Пожалуйста, отправьте непустое сообщение."
    try:
        resp = client.responses.create(
            model="gpt-4o",
            input=f"Ты вежливый и профессиональный личный помощник, работающий в Telegram.\n\nПользователь: {user_message}",
            # если SDK поддерживает параметры таймаута, их можно добавить здесь
        )
        return extract_text_from_openai_response(resp)
    except Exception as e:
        logger.exception("Ошибка при обращении к OpenAI")
        return "Извините, произошла ошибка при обработке вашего запроса. Попробуйте позже."

def send_typing_periodically(chat_id, stop_event, interval=4):
    while not stop_event.is_set():
        try:
            bot.send_chat_action(chat_id, 'typing')
        except Exception as e:
            logger.debug("send_chat_action error: %s", e)
        stop_event.wait(interval)

@bot.message_handler(content_types=['text'])
def handle_text_message(message):
    try:
        user_message = message.text or ""
        user_id = message.from_user.id
        username = message.from_user.username or "пользователь"
        logger.info("Получено сообщение от %s (ID: %s): %s", username, user_id, user_message)

        stop_event = threading.Event()
        t = threading.Thread(target=send_typing_periodically, args=(message.chat.id, stop_event), daemon=True)
        t.start()

        response = get_chatgpt_response(user_message)

        stop_event.set()
        bot.reply_to(message, response)
        logger.info("Ответ отправлен пользователю %s", username)
    except Exception:
        logger.exception("Ошибка при обработке сообщения")
        try:
            bot.reply_to(message, "Произошла ошибка при обработке вашего сообщения.")
        except Exception:
            pass

@bot.message_handler(content_types=['photo', 'video', 'document', 'audio', 'voice'])
def handle_non_text_message(message):
    bot.reply_to(message, "Извините, я принимаю только текстовые сообщения.")

def main():
    logger.info("Бот запущен...")
    logger.info("Нажмите Ctrl+C для остановки")
    try:
        bot.infinity_polling(timeout=10, long_polling_timeout=5, skip_pending=True)
    except KeyboardInterrupt:
        logger.info("Бот остановлен пользователем")
    except Exception:
        logger.exception("Критическая ошибка: ")

if __name__ == "__main__":
    main()
