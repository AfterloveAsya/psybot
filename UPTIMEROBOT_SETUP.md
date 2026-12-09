
# 🤖 Настройка UptimeRobot для Psychology Bot

## Что такое UptimeRobot?

UptimeRobot - это бесплатный сервис мониторинга, который отправляет HTTP-запросы к вашему боту каждые 5 минут. Это предотвращает "засыпание" Replit контейнера и поддерживает бота онлайн 24/7.

## 📋 Пошаговая настройка

### 1. Получите URL вашего Repl

Ваш Repl доступен по адресу:
```
https://[ваш-repl-name].[ваш-username].replit.dev
```

Пример: `https://psychology-bot-v2.johndoe.replit.dev`

### 2. Настройте UptimeRobot

1. **Зарегистрируйтесь** на [UptimeRobot.com](https://uptimerobot.com)

2. **Создайте новый монитор:**
   - Click "Add New Monitor"
   - Monitor Type: `HTTP(s)`
   - Friendly Name: `Psychology Bot Replit`
   - URL: `https://[ваш-repl-url]/health`
   - Monitoring Interval: `5 minutes` (бесплатный план)

3. **Настройки мониторинга:**
   ```
   Monitor Type: HTTP(s)
   Sub-Type: HTTP
   URL: https://your-repl-name.your-username.replit.dev/health
   Port: (leave empty)
   Keyword: (leave empty или добавьте "HEALTHY")
   HTTP Method: GET
   ```

### 3. Доступные эндпоинты для мониторинга

Бот предоставляет несколько эндпоинтов:

- `/` - Главная страница health check
- `/health` - **Рекомендуемый для UptimeRobot**
- `/ping` - Альтернативный health check
- `/status` - Детальная JSON информация
- `/uptime` - Статистика uptime

### 4. Что ожидать

✅ **Успешный ответ (200 OK):**
```
OK - Psychology Bot Online
Uptime: 5h 23m
Health checks: 64
Last ping: 14:35:12
Status: HEALTHY
```

❌ **При проблемах:**
- 503 Service Unavailable - бот перезапускается
- Timeout - возможны сетевые проблемы

### 5. Настройка уведомлений (опционально)

В UptimeRobot можете настроить:
- Email уведомления при downtime
- Webhook'и для интеграции с другими сервисами
- SMS уведомления (платные планы)

### 6. Мониторинг работы

После настройки UptimeRobot будет:
- ✅ Отправлять GET запрос каждые 5 минут
- ✅ Поддерживать Replit контейнер активным
- ✅ Предотвращать автоматическое "засыпание"
- ✅ Отслеживать uptime и downtime

## 🔧 Альтернативные сервисы

Вместо UptimeRobot можно использовать:
- **Pingdom** (платный, но более продвинутый)
- **StatusCake** (есть бесплатный план)
- **Site24x7** (бесплатный план до 5 мониторов)

## 📊 Проверка работы

Чтобы убедиться, что всё работает:

1. Откройте в браузере: `https://your-repl-url/health`
2. Должны увидеть: `OK - Psychology Bot Online`
3. В UptimeRobot статус должен быть `Up`

## ⚠️ Важные замечания

- **Не превышайте лимиты Replit** - UptimeRobot не должен перегружать ваш Repl
- **Мониторьте расход ресурсов** - health check эндпоинты легковесные и не расходуют API токены
- **Backup план** - если UptimeRobot не работает, используйте кнопку "Run" в Replit

Ваш бот теперь будет работать 24/7! 🚀
