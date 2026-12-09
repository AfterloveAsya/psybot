#!/usr/bin/env python3
"""
Проверка переменных окружения для Psybot.

Запуск:
    python check_secrets.py
"""

import os
import sys

from dotenv import load_dotenv

load_dotenv()

REQUIRED = {
    "TELEGRAM_BOT_TOKEN": "токен Telegram-бота",
    "OPENROUTER_API_KEY": "ключ OpenRouter API",
}

OPTIONAL = {
    "YOOKASSA_SHOP_ID": "shopId магазина ЮKassa",
    "YOOKASSA_SECRET_KEY": "секретный ключ ЮKassa",
    "YOOKASSA_RETURN_URL": "URL возврата после оплаты",
    "PREMIUM_PRICE_RUB": "цена премиума в рублях",
    "PREMIUM_PRICE_STARS": "цена премиума в Telegram Stars",
    "PREMIUM_DAYS": "длительность премиума, дней",
    "FREE_MESSAGES_PER_DAY": "бесплатных сообщений ИИ в день",
    "DATA_DIR": "папка для subscriptions/payments/usage JSON",
    "PORT": "порт keep-alive сервера",
}

DEFAULTS = {
    "YOOKASSA_RETURN_URL": "https://t.me",
    "PREMIUM_PRICE_RUB": "299",
    "PREMIUM_PRICE_STARS": "150",
    "PREMIUM_DAYS": "30",
    "FREE_MESSAGES_PER_DAY": "10",
    "DATA_DIR": "data",
    "PORT": "8081",
}

SECRET_KEYS = {
    "TELEGRAM_BOT_TOKEN",
    "OPENROUTER_API_KEY",
    "YOOKASSA_SECRET_KEY",
}


def mask(key: str, value: str) -> str:
    if key not in SECRET_KEYS:
        return value
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-3:]}"


def main() -> int:
    ok = True

    print("Обязательные переменные:")
    for key, description in REQUIRED.items():
        value = os.getenv(key, "").strip()
        if value:
            print(f"  OK  {key}: {mask(key, value)} ({description})")
        else:
            print(f"  !!  {key} не задан ({description})")
            ok = False

    print("\nНеобязательные переменные:")
    for key, description in OPTIONAL.items():
        value = os.getenv(key, "").strip()
        if value:
            print(f"  OK  {key}: {mask(key, value)} ({description})")
        else:
            print(f"  --  {key}: по умолчанию {DEFAULTS.get(key, '—')} ({description})")

    print("\n" + "=" * 50)
    if ok:
        print("Конфигурация выглядит корректно.")
        print("Запуск: python psychology_bot_complete.py")
        return 0

    print("Не хватает обязательных переменных. Заполните .env (см. .env.example).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
