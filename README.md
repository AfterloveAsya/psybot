# 🤖 Psybot — Telegram-бот психологической поддержки

Telegram-бот «Психолог» на основе гештальт-терапии и КПТ. Умеет вести диалог с
ИИ через OpenRouter, проводить тест Бека, выдавать упражнения и статьи,
распознавать кризисные сообщения, а также продавать премиум-подписку за
**Telegram Stars** и **картой / СБП через ЮKassa**.

> ⚠️ Бот не заменяет профессиональную психологическую или медицинскую помощь
> и не ставит диагнозы.

## ✨ Возможности

- 💬 **Диалог с ИИ-психологом** (OpenAI GPT-4o-mini через OpenRouter)
- 🧪 **Меню «Тесты»**: шкала депрессии Бека (21 вопрос) с интерпретацией
- 💳 **Меню «Оплата»**: премиум-подписка
  - ⭐ Telegram Stars (`XTR`)
  - 💳 ЮKassa: карта, СБП (redirect + проверка статуса)
- 🔓 **Премиум**: безлимитный диалог с ИИ; на бесплатном тарифе —
  ограничение сообщений в день
- 🧘 **Упражнения**: дыхательные и релаксационные техники
- 📖 **Статьи** по психологии
- 🆘 **Кризисный режим**: автоматическое распознавание суицидальных мыслей
- ⚡ **Keep-alive** HTTP-сервер для хостингов (Replit, Render и т. п.)

## 🚀 Быстрый старт

```bash
git clone https://github.com/<your-account>/psybot.git
cd psybot

python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # Windows: copy .env.example .env
```

Заполните `.env`:

```env
TELEGRAM_BOT_TOKEN=...
OPENROUTER_API_KEY=...
YOOKASSA_SHOP_ID=...
YOOKASSA_SECRET_KEY=...
```

Проверьте конфигурацию и запустите:

```bash
python check_secrets.py
python psychology_bot_complete.py
```

## ⚙️ Переменные окружения

| Переменная | Обязательна | По умолчанию | Назначение |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | да | — | токен от [@BotFather](https://t.me/botfather) |
| `OPENROUTER_API_KEY` | да | — | ключ [OpenRouter](https://openrouter.ai/) |
| `YOOKASSA_SHOP_ID` | для карты | — | shopId магазина ЮKassa |
| `YOOKASSA_SECRET_KEY` | для карты | — | секретный ключ ЮKassa |
| `YOOKASSA_RETURN_URL` | нет | `https://t.me` | куда вернуть после оплаты |
| `PREMIUM_PRICE_RUB` | нет | `299` | цена премиума, ₽ |
| `PREMIUM_PRICE_STARS` | нет | `150` | цена премиума, ⭐ |
| `PREMIUM_DAYS` | нет | `30` | срок подписки, дней |
| `FREE_MESSAGES_PER_DAY` | нет | `10` | лимит ИИ-сообщений на бесплатном тарифе |
| `DATA_DIR` | нет | `data` | папка для JSON-хранилища |
| `PORT` | нет | `8081` | порт keep-alive сервера |

## 🎮 Меню и команды

- `/start`, `/menu` — главное меню с кнопками
- `/tests` — меню тестов (тест Бека)
- `/pay` — меню оплаты и статус подписки
- `/help` — справка
- `/clear` — очистить историю диалога
- `/version` — версия кода и состояние настроек (проверка, что запущена новая версия)

Кнопки главного меню: **Тесты**, **Оплата**, **Поговорить**, **Упражнения**,
**Статьи**, **О боте**.

## 💳 Оплата

### Telegram Stars

1. Бот выставляет счёт через `sendInvoice` с валютой `XTR`
   (`provider_token` пустой — для цифровых товаров это нормально).
2. Telegram присылает `pre_checkout_query` — бот проверяет сумму, валюту и
   payload и подтверждает платёж.
3. После оплаты приходит `successful_payment` — подписка активируется
   автоматически.

Цена задаётся в `PREMIUM_PRICE_STARS` (целое число звёзд).

### ЮKassa (карта / СБП)

1. Создайте магазин в [ЮKassa](https://yookassa.ru/) и получите `shopId` и
   секретный ключ.
2. Укажите их в `YOOKASSA_SHOP_ID` и `YOOKASSA_SECRET_KEY`.
3. Бот создаёт платёж через API `https://api.yookassa.ru/v3/payments`
   (Basic Auth, `Idempotence-Key`), отправляет пользователю ссылку на оплату.
4. Фоновый цикл раз в 30 секунд проверяет статус платежа и активирует
   подписку при `succeeded`. Кнопка «🔄 Проверить оплату» проверяет статус
   вручную.

Вебхуки не требуются. Для продакшена можно добавить обработку HTTP-уведомлений
ЮKassa, чтобы активировать подписку мгновенно.

### Хранилище

Данные лежат в `DATA_DIR` (по умолчанию `data/`) и не попадают в git:

- `subscriptions.json` — срок подписки по `user_id`
- `payments.json` — созданные платежи и их статусы
- `usage.json` — дневной счётчик бесплатных ИИ-сообщений

## 📁 Структура проекта

```
psybot/
├── psychology_bot_complete.py  # бот: меню, тесты, ИИ, оплата
├── check_secrets.py            # проверка переменных окружения
├── diagnose.py                 # диагностика Telegram API и вебхука
├── articles.json               # статьи
├── exercises.json              # упражнения
├── Procfile                    # команда запуска для хостинга
├── requirements.txt
├── pyproject.toml
├── .env.example
└── README.md
```

## 🛠 Диагностика

```bash
python check_secrets.py
python diagnose.py          # getMe, вебхук, конфликты getUpdates
python -m py_compile psychology_bot_complete.py
tail -f psybot.log
```

Типовые проблемы:

- **`/menu` и `/pay` не отвечают** — запущена старая версия кода. Отправьте боту
  `/version`: новая версия отвечает `Psybot v1.2.0`. В логах при старте должно
  быть `Starting Psybot v1.2.0`.
- **409 Conflict в логах** — запущено два экземпляра бота (локально и на
  сервере). Оставьте один.
- **Установлен вебхук** — polling не получает обновления. Запустите
  `python diagnose.py`, при необходимости `python diagnose.py --delete-webhook`.
- **Бот не отвечает** — проверьте `TELEGRAM_BOT_TOKEN` и что запущен только
  один экземпляр (иначе конфликт `getUpdates`).
- **Ошибка ЮKassa 401** — неверные `shopId` / секретный ключ.
- **Ошибка ЮKassa 400** — проверьте сумму (`value` вида `299.00`) и
  `return_url`.
- **Stars-счёт не приходит** — проверьте, что цена в `XTR` целая и бот не
  заблокирован.

## 🔐 Безопасность

- Никогда не коммитьте `.env` — он уже в `.gitignore`.
- Секреты upstream-репозитория `Nauglamyr/psybot` (файл `.env`) были
  опубликованы в открытом доступе. **Отзовите старый токен Telegram-бота и
  ключ OpenRouter** и выпустите новые.
- Для хостинга используйте Secrets/Environment Variables, а не файл.

## 📄 Происхождение

Проект основан на [Nauglamyr/psybot](https://github.com/Nauglamyr/psybot)
(публичный репозиторий без указанной лицензии). Перед коммерческим
использованием уточните условия у автора оригинала.

---

💙 Берегите себя и своё психическое здоровье.
