#!/usr/bin/env python3
"""
Диагностика Psybot: проверка токена, вебхука и конфликтов getUpdates.

Запуск:
    python diagnose.py
    python diagnose.py --delete-webhook   # если установлен лишний вебхук
"""

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

from dotenv import load_dotenv

load_dotenv()

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def read_version() -> str:
    try:
        with open(
            os.path.join(SCRIPT_DIR, "psychology_bot_complete.py"), encoding="utf-8"
        ) as f:
            match = re.search(r'BOT_VERSION\s*=\s*"([^"]+)"', f.read())
            return match.group(1) if match else "unknown"
    except OSError:
        return "unknown"


def api(token: str, method: str, params=None):
    url = f"https://api.telegram.org/bot{token}/{method}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=25) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return e.code, {"description": str(e)}
    except Exception as e:
        return None, {"description": f"network error: {e}"}


def main() -> int:
    token = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
    print(f"Версия кода: {read_version()}")

    if not token:
        print("ОШИБКА: не задан TELEGRAM_BOT_TOKEN (или TELEGRAM_TOKEN) в .env")
        return 1

    print(f"Токен: {token[:6]}...{token[-3:]} (len={len(token)})")

    status, me = api(token, "getMe")
    if status != 200 or not me.get("ok"):
        print(f"ОШИБКА getMe ({status}): {me.get('description')}")
        print("Токен неверный/отозван либо нет доступа к api.telegram.org.")
        return 1
    bot = me["result"]
    print(f"Бот: @{bot.get('username')} (id={bot.get('id')})")

    status, wh = api(token, "getWebhookInfo")
    if status == 200 and wh.get("ok"):
        info = wh["result"]
        url = info.get("url") or ""
        print(f"Вебхук: {url or 'не установлен'}")
        print(f"Ожидает обновлений: {info.get('pending_update_count', 0)}")
        if info.get("last_error_message"):
            print(f"Последняя ошибка Telegram: {info['last_error_message']}")
        if url:
            print("\n⚠️  Установлен вебхук. При polling (getUpdates) обновления")
            print("   приходить НЕ БУДУТ — Telegram отвечает 409 Conflict.")
            if "--delete-webhook" in sys.argv:
                st, res = api(token, "deleteWebhook", {"drop_pending_updates": "false"})
                print(f"deleteWebhook: {st} {res.get('description')}")
            else:
                print("   Исправление: python diagnose.py --delete-webhook")
    else:
        print(f"getWebhookInfo: {status} {wh.get('description')}")

    print("\nПроверка getUpdates (кто получает обновления):")
    status, upd = api(
        token, "getUpdates", {"offset": -1, "limit": 1, "timeout": 0}
    )
    if status == 409:
        print("  409 Conflict — бот уже запущен где-то ещё (или два экземпляра).")
        print("  Остановите лишний процесс: иначе команды обрабатывает старая копия.")
    elif status == 200 and upd.get("ok"):
        updates = upd.get("result", [])
        print(f"  OK, доступных обновлений в ответе: {len(updates)}")
        if updates:
            last = updates[-1]
            kinds = [k for k in last.keys() if k != "update_id"]
            print(f"  Последнее обновление: {', '.join(kinds)}")
    else:
        print(f"  Ошибка ({status}): {upd.get('description')}")

    print("\nНастройки оплаты:")
    print(
        "  Telegram Stars:",
        os.getenv("PREMIUM_PRICE_STARS", "150"),
        "⭐ (валюта XTR)",
    )
    print(
        "  ЮKassa:",
        "настроена"
        if (os.getenv("YOOKASSA_SHOP_ID") and os.getenv("YOOKASSA_SECRET_KEY"))
        else "НЕ настроена (YOOKASSA_SHOP_ID / YOOKASSA_SECRET_KEY пустые)",
    )

    print("\nГотово.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
