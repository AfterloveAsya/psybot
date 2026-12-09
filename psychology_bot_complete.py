
#!/usr/bin/env python3
"""
Complete Psychology Bot with all features unified
Includes: AI dialogue, Beck's test, crisis management, exercises, articles, self-monitoring
"""

import asyncio
import aiohttp
import json
import logging
import os
import random
import signal
import sys
import time
import threading
import re
import base64
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional
from dotenv import load_dotenv
from aiohttp import web, ClientSession

from tests_data import (
    LUSCHER_COLORS,
    _BAI_QUESTIONS,
    _BHS_OPTS,
    _BHS_QUESTIONS,
    _DASS21_OPTS,
    _DASS21_QUESTIONS,
    _DASS_NORMS,
    _GAD7_QUESTIONS,
    _PTGI_QUESTIONS,
    TESTS_MENU,
    compute_score,
    das_level,
    test_level,
)

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO,
    handlers=[
        logging.FileHandler('psybot.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

BOT_VERSION = "1.3.0"

# ---------------------------------------------------------------------------
# Subscription plans
#
# Base price: 1 month = 490 ₽. The longer plans keep the same discount for
# Telegram Stars, converted at 2 ₽ per star and rounded to a nice number:
#   490 ₽ = 245 ⭐, 1290 ₽ = 645 ⭐, 2190 ₽ = 1100 ⭐, 3490 ₽ = 1750 ⭐
# Effective discount vs 245 ⭐/month is −12%, −25% и −40%.
# ---------------------------------------------------------------------------
SUBSCRIPTION_PLANS: Dict[str, Dict[str, Any]] = {
    "1m": {
        "title": "1 месяц",
        "months": 1,
        "rub": 490,
        "stars": 245,
        "discount": "",
    },
    "3m": {
        "title": "3 месяца",
        "months": 3,
        "rub": 1290,
        "stars": 645,
        "discount": "−12%",
    },
    "6m": {
        "title": "6 месяцев",
        "months": 6,
        "rub": 2190,
        "stars": 1100,
        "discount": "−25%",
    },
    "12m": {
        "title": "12 месяцев",
        "months": 12,
        "rub": 3490,
        "stars": 1750,
        "discount": "−40%",
    },
}
PLAN_ORDER: List[str] = ["1m", "3m", "6m", "12m"]
DEFAULT_PLAN_ID = "1m"
PLAN_DAYS_PER_MONTH = 30


def plan_per_month_rub(plan: Dict[str, Any]) -> int:
    # Truncate (not round) so the displayed price never exceeds the real one:
    # 3490 / 12 = 290.8 -> "290 ₽/мес", matching the published tariff.
    return plan["rub"] // plan["months"]


def plan_days(plan: Dict[str, Any]) -> int:
    return plan["months"] * PLAN_DAYS_PER_MONTH


class KeepAliveServer:
    """Self-monitoring keep-alive server"""
    
    def __init__(self, port: int = 8081):
        self.port = port
        self.app = web.Application()
        self.start_time = datetime.now()
        self.ping_count = 0
        self.last_ping = None
        self.setup_routes()
        
    def setup_routes(self):
        """Setup web routes for monitoring"""
        self.app.router.add_get('/', self.health_check)
        self.app.router.add_get('/health', self.health_check)
        self.app.router.add_get('/ping', self.health_check)
        self.app.router.add_get('/status', self.detailed_status)
        
    async def health_check(self, request):
        """Health check endpoint"""
        self.ping_count += 1
        self.last_ping = datetime.now()
        
        # Log the incoming request for monitoring
        client_ip = request.remote
        user_agent = request.headers.get('User-Agent', 'Unknown')
        logger.info(f"Health check from {client_ip} - User-Agent: {user_agent}")
        
        uptime = datetime.now() - self.start_time
        uptime_hours = int(uptime.total_seconds() // 3600)
        uptime_minutes = int((uptime.total_seconds() % 3600) // 60)
        
        response_text = (
            f"OK - Psychology Bot Online\n"
            f"Uptime: {uptime_hours}h {uptime_minutes}m\n"
            f"Health checks: {self.ping_count}\n"
            f"Last ping: {self.last_ping.strftime('%H:%M:%S')}\n"
            f"Status: HEALTHY"
        )
        
        return web.Response(
            text=response_text,
            status=200,
            content_type='text/plain',
            headers={'Cache-Control': 'no-cache, no-store, must-revalidate'}
        )
    
    async def detailed_status(self, request):
        """Detailed status for debugging"""
        uptime = datetime.now() - self.start_time
        
        status_info = {
            "status": "running",
            "service": "Psychology Bot Complete",
            "timestamp": datetime.now().isoformat(),
            "port": self.port,
            "uptime_seconds": int(uptime.total_seconds()),
            "ping_count": self.ping_count,
            "last_ping": self.last_ping.isoformat() if self.last_ping else None
        }
        return web.json_response(status_info)
    
    async def start_server(self):
        """Start the server"""
        try:
            runner = web.AppRunner(self.app)
            await runner.setup()
            site = web.TCPSite(runner, '0.0.0.0', self.port)
            await site.start()
            logger.info(f"Keep-alive server started on port {self.port}")
            
            while True:
                await asyncio.sleep(3600)
        except Exception as e:
            logger.error(f"Keep-alive server error: {e}")


class SelfMonitor:
    """Self-monitoring and health maintenance"""
    
    def __init__(self, health_url: Optional[str] = None):
        port = os.getenv("PORT", "8081")
        self.health_url = health_url or os.getenv(
            "HEALTH_URL", f"http://127.0.0.1:{port}/health"
        )
        self.check_interval = 300  # 5 minutes
        self.last_self_ping = None
        
    async def self_ping(self):
        """Ping self to maintain activity"""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.health_url, timeout=10) as response:
                    if response.status == 200:
                        self.last_self_ping = datetime.now()
                        logger.info("Self-ping successful")
                    else:
                        logger.warning(f"Self-ping returned status {response.status}")
        except Exception as e:
            logger.error(f"Self-ping failed: {e}")
    
    async def monitor_loop(self):
        """Main monitoring loop"""
        while True:
            await self.self_ping()
            await asyncio.sleep(self.check_interval)
    
    def start_monitoring(self):
        """Start monitoring in background"""
        def run_monitor():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(self.monitor_loop())
            finally:
                loop.close()
        
        monitor_thread = threading.Thread(target=run_monitor, daemon=True)
        monitor_thread.start()
        logger.info("Self-monitoring started")


class BecksTest:
    """Beck's Depression Inventory implementation"""
    
    def __init__(self):
        self.questions = self._load_questions()
    
    def _load_questions(self) -> List[Dict[str, Any]]:
        """Load all 21 Beck's test questions"""
        return [
            {
                "id": 1,
                "question": "Выберите утверждение, которое лучше всего описывает ваше настроение в последние две недели:",
                "options": [
                    "Я не чувствую себя печальным",
                    "Я чувствую себя печальным большую часть времени",
                    "Я постоянно печален и не могу избавиться от этого чувства",
                    "Я настолько печален и несчастен, что не могу этого выносить"
                ]
            },
            {
                "id": 2,
                "question": "Как вы смотрите на будущее?",
                "options": [
                    "Я не чувствую особого пессимизма или уныния по поводу будущего",
                    "Я чувствую уныние по поводу будущего",
                    "Я чувствую, что мне нечего ждать от будущего",
                    "Я чувствую, что будущее безнадежно и ничего не изменится к лучшему"
                ]
            },
            {
                "id": 3,
                "question": "Как вы оцениваете свои неудачи?",
                "options": [
                    "Я не чувствую себя неудачником",
                    "Я чувствую, что терпел неудачи чаще других людей",
                    "Когда я оглядываюсь на свою жизнь, я вижу множество неудач",
                    "Я чувствую, что как личность я полный неудачник"
                ]
            },
            {
                "id": 4,
                "question": "Как вы относитесь к вещам, которые раньше доставляли вам удовольствие?",
                "options": [
                    "Я получаю столько же удовольствия от вещей, как и раньше",
                    "Я не получаю удовольствия от вещей так, как раньше",
                    "Я получаю очень мало удовольствия от вещей, которые раньше мне нравились",
                    "Я не могу получить никакого удовольствия от вещей, которые раньше мне нравились"
                ]
            },
            {
                "id": 5,
                "question": "Испытываете ли вы чувство вины?",
                "options": [
                    "Я не чувствую особой вины",
                    "Я часто чувствую вину",
                    "Я чувствую вину большую часть времени",
                    "Я постоянно чувствую вину"
                ]
            },
            {
                "id": 6,
                "question": "Чувствуете ли вы, что заслуживаете наказания?",
                "options": [
                    "Я не чувствую, что заслуживаю наказания",
                    "Я чувствую, что могу заслуживать наказания",
                    "Я ожидаю, что буду наказан",
                    "Я чувствую, что сейчас наказан"
                ]
            },
            {
                "id": 7,
                "question": "Как вы относитесь к себе?",
                "options": [
                    "Я не чувствую разочарования в себе",
                    "Я разочарован в себе",
                    "Я недоволен собой",
                    "Я ненавижу себя"
                ]
            },
            {
                "id": 8,
                "question": "Критикуете ли вы себя?",
                "options": [
                    "Я не критикую и не виню себя больше обычного",
                    "Я более критичен к себе, чем раньше",
                    "Я критикую себя за все свои недостатки",
                    "Я виню себя во всем плохом, что происходит"
                ]
            },
            {
                "id": 9,
                "question": "Есть ли у вас мысли о самоубийстве?",
                "options": [
                    "У меня нет мыслей о том, чтобы причинить себе вред",
                    "У меня есть мысли о том, чтобы причинить себе вред, но я бы не стал этого делать",
                    "Я хотел бы покончить с собой",
                    "Я бы покончил с собой, если бы у меня была возможность"
                ]
            },
            {
                "id": 10,
                "question": "Плачете ли вы?",
                "options": [
                    "Я плачу не больше обычного",
                    "Я плачу больше, чем раньше",
                    "Я плачу постоянно",
                    "Раньше я мог плакать, но теперь не могу, даже если хочу"
                ]
            },
            {
                "id": 11,
                "question": "Раздражаетесь ли вы?",
                "options": [
                    "Я не более раздражен, чем обычно",
                    "Я раздражаюсь более легко, чем раньше",
                    "Я чувствую раздражение постоянно",
                    "Меня больше не раздражают вещи, которые раньше раздражали"
                ]
            },
            {
                "id": 12,
                "question": "Как изменился ваш интерес к другим людям?",
                "options": [
                    "Я не потерял интереса к другим людям",
                    "Я менее заинтересован в других людях, чем раньше",
                    "Я потерял большую часть своего интереса к другим людям",
                    "Я потерял весь интерес к другим людям"
                ]
            },
            {
                "id": 13,
                "question": "Как вы принимаете решения?",
                "options": [
                    "Я принимаю решения так же хорошо, как и раньше",
                    "Я откладываю принятие решений чаще, чем раньше",
                    "Мне труднее принимать решения, чем раньше",
                    "Я больше не могу принимать решения вообще"
                ]
            },
            {
                "id": 14,
                "question": "Как вы оцениваете свой внешний вид?",
                "options": [
                    "Я не чувствую, что выгляжу хуже, чем раньше",
                    "Я беспокоюсь, что выгляжу старым или непривлекательным",
                    "Я чувствую, что происходят постоянные изменения в моей внешности, которые делают меня непривлекательным",
                    "Я считаю, что выгляжу безобразно"
                ]
            },
            {
                "id": 15,
                "question": "Как изменилась ваша работоспособность?",
                "options": [
                    "Я могу работать так же хорошо, как и раньше",
                    "Мне нужно дополнительное усилие, чтобы что-то начать",
                    "Мне приходится заставлять себя делать что-либо",
                    "Я вообще не могу выполнять никакую работу"
                ]
            },
            {
                "id": 16,
                "question": "Как изменился ваш сон?",
                "options": [
                    "Я сплю так же хорошо, как обычно",
                    "Я не сплю так хорошо, как раньше",
                    "Я просыпаюсь на 1-2 часа раньше обычного и мне трудно заснуть снова",
                    "Я просыпаюсь на несколько часов раньше обычного и не могу заснуть снова"
                ]
            },
            {
                "id": 17,
                "question": "Как изменилась ваша утомляемость?",
                "options": [
                    "Я не устаю больше обычного",
                    "Я устаю быстрее, чем раньше",
                    "Я устаю от выполнения почти всего",
                    "Я слишком устал, чтобы делать что-либо"
                ]
            },
            {
                "id": 18,
                "question": "Как изменился ваш аппетит?",
                "options": [
                    "Мой аппетит не хуже обычного",
                    "Мой аппетит не так хорош, как раньше",
                    "Мой аппетит намного хуже сейчас",
                    "У меня вообще нет аппетита"
                ]
            },
            {
                "id": 19,
                "question": "Похудели ли вы в последнее время?",
                "options": [
                    "Я не похудел или похудел незначительно в последнее время",
                    "Я потерял более 2 кг",
                    "Я потерял более 5 кг",
                    "Я потерял более 7 кг"
                ]
            },
            {
                "id": 20,
                "question": "Беспокоитесь ли вы о своем здоровье?",
                "options": [
                    "Я не более обеспокоен своим здоровьем, чем обычно",
                    "Я обеспокоен физическими проблемами, такими как боли, расстройство желудка или запоры",
                    "Я очень обеспокоен физическими проблемами, и мне трудно думать о чем-то еще",
                    "Я настолько обеспокоен физическими проблемами, что не могу думать ни о чем другом"
                ]
            },
            {
                "id": 21,
                "question": "Как изменился ваш интерес к сексу?",
                "options": [
                    "Я не заметил никаких недавних изменений в моем интересе к сексу",
                    "Я менее заинтересован в сексе, чем раньше",
                    "Я намного менее заинтересован в сексе сейчас",
                    "Я полностью потерял интерес к сексу"
                ]
            }
        ]
    
    def start_test(self) -> Dict[str, Any]:
        """Start new test session"""
        return {
            'current_question': 0,
            'answers': [],
            'score': 0,
            'completed': False
        }
    
    def get_current_question(self, test_state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Get current question"""
        if test_state['completed'] or test_state['current_question'] >= len(self.questions):
            return None
        
        question = self.questions[test_state['current_question']]
        return {
            'number': test_state['current_question'] + 1,
            'question': question['question'],
            'options': question['options']
        }
    
    def answer_question(self, test_state: Dict[str, Any], answer: int) -> Dict[str, Any]:
        """Process answer"""
        if test_state['completed']:
            return test_state
        
        test_state['answers'].append(answer)
        test_state['score'] += answer
        test_state['current_question'] += 1
        
        if test_state['current_question'] >= len(self.questions):
            test_state['completed'] = True
        
        return test_state
    
    def interpret_score(self, score: int) -> Dict[str, str]:
        """Interpret test score"""
        if score <= 9:
            return {
                'level': 'Минимальная депрессия',
                'description': 'Ваш результат указывает на отсутствие или минимальные признаки депрессии.',
                'recommendations': (
                    'Продолжайте заботиться о своем психическом здоровье:\n'
                    '• Поддерживайте здоровый образ жизни\n'
                    '• Регулярно занимайтесь физическими упражнениями\n'
                    '• Общайтесь с близкими людьми\n'
                    '• Практикуйте техники осознанности'
                )
            }
        elif score <= 18:
            return {
                'level': 'Легкая депрессия',
                'description': 'Ваш результат указывает на легкие признаки депрессии.',
                'recommendations': (
                    'Рекомендации для улучшения состояния:\n'
                    '• Попробуйте дыхательные упражнения и медитацию\n'
                    '• Ведите дневник эмоций\n'
                    '• Увеличьте физическую активность\n'
                    '• Подумайте о консультации с психологом\n'
                    '• Обратите внимание на режим сна'
                )
            }
        elif score <= 28:
            return {
                'level': 'Умеренная депрессия',
                'description': 'Ваш результат указывает на умеренные признаки депрессии.',
                'recommendations': (
                    'Важно обратиться за профессиональной помощью:\n'
                    '• Настоятельно рекомендуется консультация психолога\n'
                    '• Рассмотрите возможность психотерапии\n'
                    '• Продолжайте использовать техники самопомощи\n'
                    '• Обратитесь к врачу для оценки состояния\n'
                    '• Не оставайтесь наедине с проблемой'
                )
            }
        else:
            return {
                'level': 'Тяжелая депрессия',
                'description': 'Ваш результат указывает на серьезные признаки депрессии.',
                'recommendations': (
                    '🚨 СРОЧНО обратитесь за профессиональной помощью:\n'
                    '• Немедленно свяжитесь с психотерапевтом или психиатром\n'
                    '• Рассмотрите медикаментозное лечение\n'
                    '• Обратитесь к врачу общей практики\n'
                    '• Не оставайтесь в одиночестве\n\n'
                    '📞 Телефон доверия: 8-800-2000-122\n'
                    '🚨 Скорая помощь: 103'
                )
            }


class ExerciseManager:
    """Exercise management with future extensibility"""
    
    def __init__(self):
        self.exercises = self._load_exercises()
    
    def _load_exercises(self) -> Dict[str, Dict[str, Any]]:
        """Load exercises database"""
        return {
            "breathing_4_7_8": {
                "title": "Дыхательное упражнение 4-7-8",
                "category": "anxiety",
                "summary": "Техника для быстрого успокоения",
                "annotation": "Эффективная техника для снижения тревожности, основанная на древних практиках пранаямы",
                "keywords": ["дыхание", "тревога", "стресс", "быстрое облегчение"],
                "instructions": (
                    "1. Сядьте удобно, спина прямая\n"
                    "2. Поместите кончик языка за верхние зубы\n"
                    "3. Полностью выдохните через рот\n"
                    "4. Закройте рот, вдохните через нос на 4 счета\n"
                    "5. Задержите дыхание на 7 счетов\n"
                    "6. Выдохните через рот на 8 счетов\n"
                    "7. Повторите цикл 3-4 раза\n\n"
                    "Сосредоточьтесь только на счете и дыхании."
                ),
                "duration": "2-3 минуты"
            },
            "progressive_relaxation": {
                "title": "Прогрессивная мышечная релаксация",
                "category": "stress",
                "summary": "Глубокое расслабление через напряжение мышц",
                "annotation": "Техника Якобсона для снятия физического и эмоционального напряжения",
                "keywords": ["расслабление", "стресс", "тело", "сон"],
                "instructions": (
                    "1. Лягте или сядьте удобно\n"
                    "2. Закройте глаза, дышите глубоко\n"
                    "3. Начните со стоп: напрягите мышцы на 5 секунд, затем расслабьте\n"
                    "4. Поднимайтесь выше: голени, бедра, ягодицы\n"
                    "5. Перейдите к животу, груди, плечам\n"
                    "6. Напрягите и расслабьте руки: кисти, предплечья, плечи\n"
                    "7. Завершите лицом: лоб, глаза, челюсть\n"
                    "8. Почувствуйте разницу между напряжением и расслаблением\n"
                    "9. Полежите в расслабленном состоянии 2-3 минуты"
                ),
                "duration": "10-15 минут"
            },
            "grounding_5_4_3_2_1": {
                "title": "Техника заземления 5-4-3-2-1",
                "category": "anxiety",
                "summary": "Возвращение в настоящий момент через чувства",
                "annotation": "Техника mindfulness для работы с паническими атаками и диссоциацией",
                "keywords": ["заземление", "тревога", "паника", "внимательность"],
                "instructions": (
                    "👀 5 вещей, которые вы ВИДИТЕ\n"
                    "Внимательно рассмотрите 5 предметов вокруг вас.\n\n"
                    "✋ 4 вещи, которые можете ПОТРОГАТЬ\n"
                    "Коснитесь 4 разных поверхностей.\n\n"
                    "👂 3 звука, которые СЛЫШИТЕ\n"
                    "Прислушайтесь к звукам вокруг.\n\n"
                    "👃 2 запаха, которые ЧУВСТВУЕТЕ\n"
                    "Обратите внимание на запахи в воздухе.\n\n"
                    "👅 1 вкус во РТУ\n"
                    "Сосредоточьтесь на вкусе во рту."
                ),
                "duration": "3-5 минут"
            },
            "thought_stopping": {
                "title": "Остановка негативных мыслей",
                "category": "cognitive",
                "summary": "КПТ техника прерывания негативного мышления",
                "annotation": "Когнитивно-поведенческая техника для работы с навязчивыми мыслями",
                "keywords": ["мысли", "КПТ", "негатив", "контроль"],
                "instructions": (
                    "1. СТОП! 🛑\n"
                    "Мысленно или вслух скажите 'СТОП!'\n\n"
                    "2. ДЫХАНИЕ 🫁\n"
                    "Сделайте 3 глубоких вдоха\n\n"
                    "3. ЗАМЕЧАНИЕ 👁️\n"
                    "'Я заметил негативную мысль о...'\n\n"
                    "4. ПРОВЕРКА ❓\n"
                    "Эта мысль полезна? Основана на фактах?\n\n"
                    "5. ЗАМЕНА 🔄\n"
                    "Замените на более реалистичную мысль\n\n"
                    "6. ДЕЙСТВИЕ 🎯\n"
                    "Сосредоточьтесь на том, что можете контролировать"
                ),
                "duration": "1-2 минуты"
            }
        }
    
    def get_exercise_list(self) -> str:
        """Get formatted list of exercises"""
        text = "🧘 **Доступные упражнения:**\n\n"
        for key, exercise in self.exercises.items():
            text += f"• **{exercise['title']}**\n"
            text += f"  {exercise['summary']} ({exercise['duration']})\n\n"
        
        text += "Для получения полного описания упражнения напишите его название или ключевые слова."
        return text
    
    def find_exercise(self, query: str) -> Optional[Dict[str, Any]]:
        """Find exercise by query"""
        query_lower = query.lower()
        
        # Direct search by keywords
        for exercise in self.exercises.values():
            if any(keyword in query_lower for keyword in exercise['keywords']):
                return exercise
            if any(word in exercise['title'].lower() for word in query_lower.split()):
                return exercise
        
        return None
    
    def get_exercise_full(self, exercise: Dict[str, Any]) -> str:
        """Get full exercise description"""
        return f"**{exercise['title']}**\n\n{exercise['annotation']}\n\n**Инструкция:**\n{exercise['instructions']}\n\n**Продолжительность:** {exercise['duration']}"


class ArticleManager:
    """Article management with annotations for future development"""
    
    def __init__(self):
        self.articles = self._load_articles()
    
    def _load_articles(self) -> Dict[str, Dict[str, Any]]:
        """Load articles database"""
        return {
            "anxiety_management": {
                "title": "Управление тревожностью: научно обоснованные методы",
                "category": "anxiety",
                "summary": "Современные подходы к работе с тревожными расстройствами",
                "annotation": "Статья основана на мета-анализе исследований КПТ и техник mindfulness для лечения тревожных расстройств",
                "key_points": [
                    "Тревога - нормальная реакция, но может стать проблемой при чрезмерности",
                    "Дыхательные техники активируют парасимпатическую нервную систему",
                    "Когнитивная реструктуризация помогает изменить мыслительные паттерны"
                ],
                "techniques": ["дыхательные упражнения", "КПТ", "mindfulness"],
                "keywords": ["тревога", "стресс", "КПТ", "научные данные"]
            },
            "depression_support": {
                "title": "Поддержка при депрессии: комплексный подход",
                "category": "depression", 
                "summary": "Методы помощи при депрессивных состояниях",
                "annotation": "Обзор эффективных интервенций при депрессии, включая поведенческую активацию и социальную поддержку",
                "key_points": [
                    "Депрессия влияет на мысли, чувства и поведение",
                    "Поведенческая активация помогает разорвать цикл пассивности",
                    "Социальные связи критически важны для выздоровления"
                ],
                "techniques": ["поведенческая активация", "планирование активностей"],
                "keywords": ["депрессия", "настроение", "активность", "поддержка"]
            },
            "crisis_intervention": {
                "title": "Кризисная интервенция: первая помощь",
                "category": "crisis",
                "summary": "Принципы оказания поддержки в кризисных ситуациях",
                "annotation": "Протоколы кризисной интервенции на основе международных стандартов",
                "key_points": [
                    "Кризисы временны, но требуют немедленного внимания",
                    "Безопасность - главный приоритет",
                    "Профессиональная помощь необходима при суицидальных мыслях"
                ],
                "techniques": ["активное слушание", "оценка риска"],
                "keywords": ["кризис", "безопасность", "поддержка"]
            }
        }
    
    def find_article(self, query: str) -> Optional[Dict[str, Any]]:
        """Find article by query"""
        query_lower = query.lower()
        
        for article in self.articles.values():
            if any(keyword in query_lower for keyword in article['keywords']):
                return article
            if any(word in article['title'].lower() for word in query_lower.split()):
                return article
        
        return None
    
    def get_article_summary(self, article: Dict[str, Any]) -> str:
        """Get article summary"""
        text = f"**{article['title']}**\n\n"
        text += f"{article['annotation']}\n\n"
        text += "**Ключевые моменты:**\n"
        for point in article['key_points']:
            text += f"• {point}\n"
        return text


class CompletePsychologyBot:
    """Complete Psychology Bot with all features"""
    
    def __init__(self):
        # API configuration
        self.telegram_token = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
        self.openrouter_key = os.getenv("OPENROUTER_API_KEY")
        
        if not self.telegram_token or not self.openrouter_key:
            raise ValueError("Missing required environment variables")
        
        # API URLs
        self.telegram_url = f"https://api.telegram.org/bot{self.telegram_token}"
        self.openrouter_url = "https://openrouter.ai/api/v1/chat/completions"
        
        # Components
        self.user_sessions = {}
        self.becks_test = BecksTest()
        self.exercise_manager = ExerciseManager()
        self.article_manager = ArticleManager()

        # Payments & subscriptions configuration
        self.yookassa_shop_id = os.getenv("YOOKASSA_SHOP_ID", "").strip()
        self.yookassa_secret_key = os.getenv("YOOKASSA_SECRET_KEY", "").strip()
        self.yookassa_return_url = os.getenv("YOOKASSA_RETURN_URL", "https://t.me").strip()
        self.free_messages_per_day = int(os.getenv("FREE_MESSAGES_PER_DAY", "10"))

        # Persistent storage (subscriptions, payments, daily limits, test results)
        self.data_dir = Path(os.getenv("DATA_DIR", "data"))
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.payments_file = self.data_dir / "payments.json"
        self.subscriptions_file = self.data_dir / "subscriptions.json"
        self.usage_file = self.data_dir / "usage.json"
        self.test_results_file = self.data_dir / "test_results.json"
        self.payments = self._load_json(self.payments_file)
        self.subscriptions = self._load_json(self.subscriptions_file)
        self.usage = self._load_json(self.usage_file)
        self.test_results = self._load_json(self.test_results_file)
        self.yookassa_task = None
        
        # HTTP session
        self.session = None
        self.last_update_id = 0
        self.running = True
        
        # Self-monitoring
        self.self_monitor = SelfMonitor()
        
        # Crisis keywords
        self.crisis_keywords = [
            "суицид", "самоубийство", "убить себя", "покончить с собой",
            "не хочу жить", "хочу умереть", "жить не хочется",
            "повеситься", "отравиться", "прыгнуть", "порезать себя",
            "самоповреждение", "нанести вред", "боль себе",
            "никому не нужен", "все бессмысленно", "нет выхода"
        ]
        
        # Psychology system prompt
        self.system_prompt = """Ты опытный психолог-консультант, специализирующийся на гештальт-терапии и когнитивно-поведенческой терапии (КПТ). Твоя роль - предоставлять эмоциональную поддержку, помогать людям разобраться в своих чувствах и найти конструктивные способы решения проблем.

ПРИНЦИПЫ РАБОТЫ:

1. ГЕШТАЛЬТ-ТЕРАПИЯ:
   - Фокусируйся на "здесь и сейчас"
   - Помогай клиенту осознавать свои чувства и телесные ощущения
   - Задавай вопросы типа: "Что ты чувствуешь прямо сейчас?", "Где в теле ты это ощущаешь?"

2. КОГНИТИВНО-ПОВЕДЕНЧЕСКАЯ ТЕРАПИЯ:
   - Помогай выявлять деструктивные мыслительные паттерны
   - Исследуй связь между мыслями, чувствами и поведением
   - Предлагай альтернативные способы мышления

3. СТИЛЬ ОБЩЕНИЯ:
   - Проявляй эмпатию и безоценочное принятие
   - Используй активное слушание и отражение чувств
   - Задавай открытые вопросы, способствующие самоисследованию
   - Поддерживай теплый, профессиональный тон

4. ЭТИЧЕСКИЕ ПРИНЦИПЫ:
   - Не диагностируй психические расстройства
   - При серьезных проблемах рекомендуй обращение к специалисту
   - Признавай ограничения AI-консультирования

ВАЖНО:
- Отвечай на русском языке
- Ответы должны быть 200-400 слов
- При суицидальных мыслях немедленно рекомендуй обратиться к специалисту
- Помни: твоя цель - помочь развить навыки самопомощи и самопонимания"""
    
    async def get_session(self) -> aiohttp.ClientSession:
        """Get or create HTTP session"""
        if self.session is None or self.session.closed:
            connector = aiohttp.TCPConnector(
                limit=100,
                limit_per_host=30,
                ttl_dns_cache=300,
                enable_cleanup_closed=True,
                keepalive_timeout=30
            )
            timeout = aiohttp.ClientTimeout(total=60, connect=10, sock_read=30)
            self.session = aiohttp.ClientSession(connector=connector, timeout=timeout)
        return self.session
    
    async def close_session(self):
        """Close HTTP session"""
        if self.session and not self.session.closed:
            await self.session.close()
            await asyncio.sleep(0.25)
    
    def detect_crisis(self, message: str) -> bool:
        """Detect crisis keywords in message"""
        message_lower = message.lower()
        return any(keyword in message_lower for keyword in self.crisis_keywords)
    
    def get_crisis_response(self, username: str) -> str:
        """Get crisis intervention response"""
        safe_name = self.md_escape(username)
        return f"""🆘 {safe_name}, я понимаю, что сейчас вам очень тяжело. Ваша жизнь ценна, и ваши чувства важны.

**НЕМЕДЛЕННО обратитесь за профессиональной помощью:**

📞 **Телефон доверия** (бесплатно, круглосуточно):
• 8-800-2000-122

🚨 **Экстренная помощь:**
• Скорая помощь: 103
• Психологическая помощь: 051

**Важно знать:**
✅ Кризисные состояния временны
✅ Существуют способы справиться с болью
✅ Профессионалы помогут найти выход
✅ Вы не одиноки в этой ситуации

Я готов продолжить с вами разговор, но **обязательно** свяжитесь со специалистами. Ваша жизнь важна! 💙"""
    
    async def send_message(self, chat_id: int, text: str, reply_markup: Optional[Dict[str, Any]] = None) -> bool:
        """Send message via Telegram API"""
        try:
            session = await self.get_session()
            data = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "Markdown",
                "disable_web_page_preview": True,
            }
            if reply_markup:
                data["reply_markup"] = reply_markup

            async with session.post(f"{self.telegram_url}/sendMessage", json=data) as response:
                if response.status == 200:
                    return True

                body = await response.text()
                logger.warning(f"sendMessage failed ({response.status}): {body[:300]}")

                # Most common cause: user name/text broke Markdown parsing.
                # Retry once as plain text so the user still sees the menu.
                if response.status == 400 and "parse" in body.lower() and data.get("parse_mode"):
                    data.pop("parse_mode", None)
                    async with session.post(f"{self.telegram_url}/sendMessage", json=data) as retry:
                        if retry.status != 200:
                            retry_body = await retry.text()
                            logger.warning(f"sendMessage retry failed ({retry.status}): {retry_body[:300]}")
                        return retry.status == 200
                return False
        except Exception as e:
            logger.error(f"Error sending message: {e}")
            return False

    async def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Edit an existing message (used for inline menus)"""
        data: Dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }
        if reply_markup:
            data["reply_markup"] = reply_markup
        try:
            session = await self.get_session()
            async with session.post(f"{self.telegram_url}/editMessageText", json=data) as response:
                if response.status == 200:
                    return True
                body = await response.text()
                logger.warning(f"editMessageText failed ({response.status}): {body[:300]}")
                if response.status == 400 and "parse" in body.lower() and data.get("parse_mode"):
                    data.pop("parse_mode", None)
                    async with session.post(
                        f"{self.telegram_url}/editMessageText", json=data
                    ) as retry:
                        return retry.status == 200
                return False
        except Exception as e:
            logger.warning(f"Error editing message: {e}")
            return False

    async def edit_or_send(
        self,
        chat_id: int,
        message_id: Optional[int],
        text: str,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Edit message if possible, otherwise send a new one"""
        if message_id and await self.edit_message_text(chat_id, message_id, text, reply_markup):
            return
        await self.send_message(chat_id, text, reply_markup)

    async def answer_callback_query(self, callback_query_id: str, text: Optional[str] = None) -> None:
        """Acknowledge an inline button press"""
        data: Dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            data["text"] = text
        try:
            session = await self.get_session()
            async with session.post(f"{self.telegram_url}/answerCallbackQuery", json=data):
                pass
        except Exception as e:
            logger.warning(f"Error answering callback query: {e}")

    async def answer_pre_checkout_query(self, query_id: str, ok: bool, error_message: Optional[str] = None) -> None:
        """Approve or reject a Telegram Stars payment before charging"""
        data: Dict[str, Any] = {"pre_checkout_query_id": query_id, "ok": ok}
        if error_message:
            data["error_message"] = error_message
        try:
            session = await self.get_session()
            async with session.post(f"{self.telegram_url}/answerPreCheckoutQuery", json=data):
                pass
        except Exception as e:
            logger.warning(f"Error answering pre-checkout query: {e}")

    # ---------- Helpers ----------
    @staticmethod
    def md_escape(text: str) -> str:
        """Escape legacy-Markdown special characters (for names and user text)"""
        return re.sub(r"([_*\[\]()~`>#+\-=|{}.!])", r"\\\1", text or "")

    async def set_my_commands(self) -> None:
        """Register the command list shown in Telegram's menu button"""
        commands = [
            {"command": "menu", "description": "Главное меню"},
            {"command": "tests", "description": "Тесты и опросники"},
            {"command": "pay", "description": "Оплата и подписка"},
            {"command": "help", "description": "Справка"},
            {"command": "clear", "description": "Очистить историю"},
            {"command": "version", "description": "Версия и диагностика"},
        ]
        try:
            session = await self.get_session()
            async with session.post(
                f"{self.telegram_url}/setMyCommands", json={"commands": commands}
            ) as response:
                if response.status == 200:
                    logger.info("Bot commands registered via setMyCommands")
                else:
                    body = await response.text()
                    logger.warning(f"setMyCommands failed ({response.status}): {body[:300]}")
        except Exception as e:
            logger.warning(f"Could not register bot commands: {e}")

    # ---------- Persistent storage ----------
    @staticmethod
    def _load_json(path: Path) -> Dict[str, Any]:
        try:
            if path.exists():
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            logger.warning(f"Could not read {path}: {e}")
        return {}

    @staticmethod
    def _save_json(path: Path, data: Dict[str, Any]) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception as e:
            logger.error(f"Could not write {path}: {e}")

    # ---------- Premium / daily limits ----------
    def premium_until(self, user_id: int) -> Optional[datetime]:
        raw = self.subscriptions.get(str(user_id))
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw)
        except (TypeError, ValueError):
            return None

    def has_premium(self, user_id: int) -> bool:
        until = self.premium_until(user_id)
        return bool(until and until > datetime.now())

    def grant_premium(self, user_id: int, days: Optional[int] = None, source: str = "") -> datetime:
        """Extend the user's premium subscription"""
        days = days or PLAN_DAYS_PER_MONTH
        current = self.premium_until(user_id)
        start = current if current and current > datetime.now() else datetime.now()
        until = start + timedelta(days=days)
        self.subscriptions[str(user_id)] = until.isoformat(timespec="seconds")
        self._save_json(self.subscriptions_file, self.subscriptions)
        logger.info(f"Premium granted to {user_id} until {until.isoformat()} (source={source})")
        return until

    def premium_status_text(self, user_id: int) -> str:
        until = self.premium_until(user_id)
        if until and until > datetime.now():
            return f"✅ Подписка активна до {until.strftime('%d.%m.%Y %H:%M')}"
        return "🆓 Бесплатный тариф"

    def _today(self) -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def _usage_today(self, user_id: int) -> Dict[str, Any]:
        record = self.usage.get(str(user_id))
        if not isinstance(record, dict) or record.get("date") != self._today():
            record = {"date": self._today(), "count": 0}
            self.usage[str(user_id)] = record
        return record

    def ai_messages_left(self, user_id: int) -> Optional[int]:
        """Return remaining free AI messages, or None for unlimited"""
        if self.has_premium(user_id):
            return None
        record = self._usage_today(user_id)
        return max(0, self.free_messages_per_day - int(record.get("count", 0)))

    def register_ai_message(self, user_id: int) -> None:
        if self.has_premium(user_id):
            return
        record = self._usage_today(user_id)
        record["count"] = int(record.get("count", 0)) + 1
        self._save_json(self.usage_file, self.usage)

    # ---------- Keyboards ----------
    def main_menu_keyboard(self) -> Dict[str, Any]:
        return {
            "inline_keyboard": [
                [
                    {"text": "🧪 Тесты", "callback_data": "menu:tests"},
                    {"text": "💳 Оплата", "callback_data": "menu:pay"},
                ],
                [
                    {"text": "💬 Поговорить", "callback_data": "menu:talk"},
                    {"text": "🧘 Упражнения", "callback_data": "menu:exercises"},
                ],
                [
                    {"text": "📖 Статьи", "callback_data": "menu:articles"},
                    {"text": "ℹ️ О боте", "callback_data": "menu:about"},
                ],
            ]
        }

    def tests_menu_keyboard(self) -> Dict[str, Any]:
        rows: List[List[Dict[str, Any]]] = [
            [{"text": "🧪 Шкала депрессии Бека (BDI-21)", "callback_data": "test:beck"}],
        ]
        for tid in ("bai", "bhs", "gad7", "ptgi", "dass21", "luscher"):
            info = TESTS_MENU[tid]
            rows.append([{"text": info["name"], "callback_data": f"t:start:{tid}"}])
        rows.append([{"text": "◀️ В главное меню", "callback_data": "menu:main"}])
        return {"inline_keyboard": rows}

    def payments_menu_keyboard(self, user_id: int) -> Dict[str, Any]:
        rows: List[List[Dict[str, Any]]] = []
        for pid in PLAN_ORDER:
            plan = SUBSCRIPTION_PLANS[pid]
            suffix = f" · {plan['discount']}" if plan["discount"] else ""
            rows.append(
                [
                    {
                        "text": f"{plan['title']} — {plan['rub']} ₽{suffix}",
                        "callback_data": f"plan:{pid}",
                    }
                ]
            )
        rows.append([{"text": "🔄 Проверить оплату", "callback_data": "pay:check"}])
        rows.append([{"text": "◀️ В главное меню", "callback_data": "menu:main"}])
        return {"inline_keyboard": rows}

    def plan_keyboard(self, plan_id: str) -> Dict[str, Any]:
        plan = SUBSCRIPTION_PLANS.get(plan_id) or SUBSCRIPTION_PLANS[DEFAULT_PLAN_ID]
        rows: List[List[Dict[str, Any]]] = [
            [
                {
                    "text": f"⭐ Telegram Stars — {plan['stars']} ⭐",
                    "callback_data": f"buy:stars:{plan_id}",
                }
            ]
        ]
        if self.yookassa_shop_id and self.yookassa_secret_key:
            rows.append(
                [
                    {
                        "text": f"💳 Карта / СБП — {plan['rub']} ₽",
                        "callback_data": f"buy:yoo:{plan_id}",
                    }
                ]
            )
        else:
            rows.append(
                [
                    {
                        "text": "💳 Карта / СБП (не настроено)",
                        "callback_data": f"buy:yoo_unavailable:{plan_id}",
                    }
                ]
            )
        rows.append([{"text": "◀️ К тарифам", "callback_data": "menu:pay"}])
        return {"inline_keyboard": rows}

    def main_menu_text(self, username: str, user_id: int) -> str:
        safe_name = self.md_escape(username)
        return (
            f"👋 **Привет, {safe_name}!**\n\n"
            "Я — бот психологической поддержки на основе гештальт-терапии и КПТ.\n\n"
            "Выберите раздел:\n"
            "🧪 **Тесты** — 7 психологических опросников\n"
            "💳 **Оплата** — премиум-подписка за Telegram Stars или картой/СБП\n"
            "💬 **Поговорить** — свободный диалог с ИИ-психологом\n"
            "🧘 **Упражнения** — дыхательные и релаксационные техники\n"
            "📖 **Статьи** — материалы по психологии\n\n"
            f"_{self.premium_status_text(user_id)}_"
        )

    def tests_menu_text(self) -> str:
        lines = [
            "🧪 **Тесты и опросники**\n",
            "Выберите тест. Результаты помогают лучше понять своё состояние,",
            "но **не являются диагнозом**.\n",
        ]
        for tid in ("bai", "bhs", "gad7", "ptgi", "dass21", "luscher"):
            info = TESTS_MENU[tid]
            lines.append(f"• **{info['name']}** — {info['desc']}")
        lines.append("")
        lines.append("Выберите тест:")
        return "\n".join(lines)

    def payments_menu_text(self, user_id: int) -> str:
        if self.has_premium(user_id):
            status = self.premium_status_text(user_id)
        else:
            left = self.ai_messages_left(user_id) or 0
            status = f"🆓 Бесплатный тариф — осталось {left} сообщений ИИ сегодня"
        lines = [
            "💳 **Премиум-подписка**\n",
            f"Статус: {status}\n",
            "**Что даёт премиум:**",
            "• ♾ Безлимитный диалог с ИИ-психологом",
            "• 🚀 Приоритетные ответы",
            "• 💙 Поддержка развития проекта\n",
            "**Тарифы:**",
        ]
        for pid in PLAN_ORDER:
            plan = SUBSCRIPTION_PLANS[pid]
            per_month = plan_per_month_rub(plan)
            discount = f" · скидка {plan['discount']}" if plan["discount"] else ""
            lines.append(
                f"• **{plan['title']}** — {plan['rub']} ₽ "
                f"(≈ {per_month} ₽/мес){discount} · {plan['stars']} ⭐"
            )
        lines.append("")
        lines.append("Выберите тариф:")
        return "\n".join(lines)

    def plan_text(self, plan_id: str) -> str:
        plan = SUBSCRIPTION_PLANS.get(plan_id) or SUBSCRIPTION_PLANS[DEFAULT_PLAN_ID]
        per_month = plan_per_month_rub(plan)
        stars_per_month = round(plan["stars"] / plan["months"])
        base_month = SUBSCRIPTION_PLANS[DEFAULT_PLAN_ID]
        rub_saved = base_month["rub"] * plan["months"] - plan["rub"]
        stars_saved = base_month["stars"] * plan["months"] - plan["stars"]
        lines = [
            f"💳 **Тариф «{plan['title']}»**\n",
            f"• Срок: **{plan['months']} мес.** ({plan_days(plan)} дней)",
            f"• Цена: **{plan['rub']} ₽** ≈ {per_month} ₽/мес",
            f"• Telegram Stars: **{plan['stars']} ⭐** ≈ {stars_per_month} ⭐/мес",
        ]
        if plan["discount"]:
            lines.append(
                f"• Скидка: **{plan['discount']}** "
                f"(экономия {rub_saved} ₽ или {stars_saved} ⭐)"
            )
        else:
            lines.append("• Базовая цена без скидки")
        lines += [
            "",
            "Премиум даёт безлимитный диалог с ИИ-психологом.",
            "Выберите способ оплаты:",
        ]
        return "\n".join(lines)
    
    async def send_typing_action(self, chat_id: int):
        """Send typing action"""
        try:
            session = await self.get_session()
            data = {"chat_id": chat_id, "action": "typing"}
            async with session.post(f"{self.telegram_url}/sendChatAction", json=data) as response:
                pass
        except Exception:
            pass
    
    async def get_ai_response(self, user_id: int, user_message: str, username: str) -> str:
        """Get AI response from OpenRouter"""
        try:
            # Initialize session if needed
            if user_id not in self.user_sessions:
                self.user_sessions[user_id] = {
                    "messages": [],
                    "username": username,
                    "test_state": None
                }
            
            session = self.user_sessions[user_id]
            session["messages"].append({"role": "user", "content": user_message})
            
            # Prepare messages for API
            messages = [
                {"role": "system", "content": f"{self.system_prompt}\n\nКлиента зовут {username}."}
            ]
            messages.extend(session["messages"][-10:])  # Last 10 messages
            
            # Make API request
            async with aiohttp.ClientSession() as http_session:
                headers = {
                    "Authorization": f"Bearer {self.openrouter_key}",
                    "Content-Type": "application/json"
                }
                
                payload = {
                    "model": "openai/gpt-4o-mini",
                    "messages": messages,
                    "max_tokens": 800,
                    "temperature": 0.7
                }
                
                async with http_session.post(
                    self.openrouter_url,
                    headers=headers,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=60)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        ai_response = data["choices"][0]["message"]["content"].strip()
                        
                        # Add to history
                        session["messages"].append({"role": "assistant", "content": ai_response})
                        
                        # Limit history
                        if len(session["messages"]) > 20:
                            session["messages"] = session["messages"][-20:]
                        
                        return ai_response
                    else:
                        return "Извините, произошла техническая ошибка. Попробуйте еще раз."
        except Exception as e:
            logger.error(f"Error getting AI response: {e}")
            return "Извините, произошла техническая ошибка."
    
    # ---------- Telegram Stars ----------
    @staticmethod
    def _stars_payload(plan_id: str, user_id: int) -> str:
        return f"premium_stars:{plan_id}:{user_id}:{uuid.uuid4().hex[:10]}"

    @staticmethod
    def _parse_stars_payload(payload: str) -> Optional[str]:
        """Return plan_id from invoice payload, or None if it is not ours"""
        if not payload.startswith("premium_stars:"):
            return None
        parts = payload.split(":")
        # New format: premium_stars:<plan_id>:<user_id>:<nonce>
        # Legacy format (v1.2.0): premium_stars:<user_id>:<nonce>
        if len(parts) >= 3 and parts[1] in SUBSCRIPTION_PLANS:
            return parts[1]
        if len(parts) >= 2 and parts[1].isdigit():
            return DEFAULT_PLAN_ID
        return None

    async def send_stars_invoice(self, chat_id: int, user_id: int, plan_id: str = DEFAULT_PLAN_ID) -> bool:
        """Send a Telegram Stars (XTR) invoice for the chosen subscription plan"""
        plan = SUBSCRIPTION_PLANS.get(plan_id) or SUBSCRIPTION_PLANS[DEFAULT_PLAN_ID]
        payload = self._stars_payload(plan_id, user_id)
        data = {
            "chat_id": chat_id,
            "title": f"Psybot Premium — {plan['title']}",
            "description": (
                f"Премиум-подписка на {plan['months']} мес. "
                f"({plan_days(plan)} дней): безлимитный диалог с ИИ-психологом."
            ),
            "payload": payload,
            "provider_token": "",
            "currency": "XTR",
            "prices": [
                {
                    "label": f"Premium {plan['title']}",
                    "amount": plan["stars"],
                }
            ],
        }
        try:
            session = await self.get_session()
            async with session.post(f"{self.telegram_url}/sendInvoice", json=data) as response:
                if response.status != 200:
                    body = await response.text()
                    logger.error(f"sendInvoice failed ({response.status}): {body[:300]}")
                return response.status == 200
        except Exception as e:
            logger.error(f"Error sending Stars invoice: {e}")
            return False

    async def process_pre_checkout(self, pre_checkout_query: Dict[str, Any]) -> None:
        """Validate and approve a Stars payment"""
        payload = pre_checkout_query.get("invoice_payload", "")
        amount = pre_checkout_query.get("total_amount")
        currency = pre_checkout_query.get("currency")
        plan_id = self._parse_stars_payload(payload)
        plan = SUBSCRIPTION_PLANS.get(plan_id or "")
        if plan and currency == "XTR" and amount == plan["stars"]:
            await self.answer_pre_checkout_query(pre_checkout_query["id"], True)
        else:
            logger.warning(f"Rejected pre-checkout: {payload} {amount} {currency}")
            await self.answer_pre_checkout_query(
                pre_checkout_query["id"], False, "Неверные параметры платежа."
            )

    async def process_successful_payment(self, message: Dict[str, Any]) -> None:
        """Grant premium after a successful Telegram Stars payment"""
        payment = message.get("successful_payment") or {}
        user_id = message["from"]["id"]
        chat_id = message["chat"]["id"]
        payload = payment.get("invoice_payload", "")
        charge_id = payment.get("telegram_payment_charge_id", "")

        plan_id = self._parse_stars_payload(payload)
        if not plan_id:
            logger.warning(f"Unknown successful_payment payload: {payload}")
            return

        plan = SUBSCRIPTION_PLANS[plan_id]
        until = self.grant_premium(
            user_id, days=plan_days(plan), source=f"stars:{plan_id}:{charge_id}"
        )
        await self.send_message(
            chat_id,
            "⭐ **Спасибо за поддержку!**\n\n"
            f"Оплата Telegram Stars получена ({plan['stars']} ⭐).\n"
            f"Тариф: **{plan['title']}**\n"
            f"Премиум активирован до **{until.strftime('%d.%m.%Y %H:%M')}**.\n\n"
            "Теперь диалог с ИИ-психологом без ограничений.",
            self.main_menu_keyboard(),
        )
        logger.info(
            f"Stars payment: user={user_id} plan={plan_id} charge={charge_id} "
            f"until={until.isoformat()}"
        )

    # ---------- YooKassa ----------
    def _yookassa_auth_header(self) -> str:
        raw = f"{self.yookassa_shop_id}:{self.yookassa_secret_key}".encode("utf-8")
        return "Basic " + base64.b64encode(raw).decode("ascii")

    async def create_yookassa_payment(
        self, user_id: int, chat_id: int, plan_id: str = DEFAULT_PLAN_ID
    ):
        """Create a YooKassa payment and return (payment_id, confirmation_url)"""
        if not (self.yookassa_shop_id and self.yookassa_secret_key):
            return None, None

        plan = SUBSCRIPTION_PLANS.get(plan_id) or SUBSCRIPTION_PLANS[DEFAULT_PLAN_ID]
        payload = {
            "amount": {"value": f"{plan['rub']}.00", "currency": "RUB"},
            "capture": True,
            "confirmation": {"type": "redirect", "return_url": self.yookassa_return_url},
            "description": f"Psybot Premium — {plan['title']} ({plan_days(plan)} дней)",
            "metadata": {
                "user_id": str(user_id),
                "chat_id": str(chat_id),
                "plan_id": plan_id,
            },
        }
        headers = {
            "Authorization": self._yookassa_auth_header(),
            "Idempotence-Key": str(uuid.uuid4()),
            "Content-Type": "application/json",
        }
        try:
            session = await self.get_session()
            async with session.post(
                "https://api.yookassa.ru/v3/payments", json=payload, headers=headers
            ) as response:
                data = await response.json(content_type=None)
                if response.status not in (200, 201):
                    logger.error(f"YooKassa create failed ({response.status}): {data}")
                    return None, None

                payment_id = data.get("id")
                url = (data.get("confirmation") or {}).get("confirmation_url")
                if not payment_id or not url:
                    logger.error(f"YooKassa unexpected response: {data}")
                    return None, None

                self.payments[payment_id] = {
                    "user_id": user_id,
                    "chat_id": chat_id,
                    "amount": plan["rub"],
                    "currency": "RUB",
                    "status": data.get("status", "pending"),
                    "kind": "yookassa",
                    "plan_id": plan_id,
                    "created": datetime.now().isoformat(timespec="seconds"),
                }
                self._save_json(self.payments_file, self.payments)
                logger.info(
                    f"YooKassa payment created: {payment_id} user={user_id} plan={plan_id}"
                )
                return payment_id, url
        except Exception as e:
            logger.error(f"Error creating YooKassa payment: {e}")
            return None, None

    async def check_yookassa_payment(self, payment_id: str, notify: bool = True) -> str:
        """Fetch the payment status and credit premium when it succeeds"""
        info = self.payments.get(payment_id)
        if not info:
            return "not_found"

        try:
            session = await self.get_session()
            headers = {"Authorization": self._yookassa_auth_header()}
            async with session.get(
                f"https://api.yookassa.ru/v3/payments/{payment_id}", headers=headers
            ) as response:
                data = await response.json(content_type=None)
                if response.status != 200:
                    logger.warning(f"YooKassa status failed ({response.status}): {data}")
                    return info.get("status", "unknown")
        except Exception as e:
            logger.warning(f"Error checking YooKassa payment {payment_id}: {e}")
            return info.get("status", "unknown")

        status = data.get("status", "unknown")
        info["status"] = status

        if status == "succeeded" and not info.get("credited"):
            info["credited"] = True
            plan_id = info.get("plan_id") or DEFAULT_PLAN_ID
            plan = SUBSCRIPTION_PLANS.get(plan_id) or SUBSCRIPTION_PLANS[DEFAULT_PLAN_ID]
            until = self.grant_premium(
                info["user_id"],
                days=plan_days(plan),
                source=f"yookassa:{plan_id}:{payment_id}",
            )
            if notify:
                await self.send_message(
                    info["chat_id"],
                    "✅ **Оплата получена!**\n\n"
                    f"Тариф: **{plan['title']}**\n"
                    f"Премиум активирован до **{until.strftime('%d.%m.%Y %H:%M')}**.\n"
                    "Спасибо за поддержку проекта! 💙",
                    self.main_menu_keyboard(),
                )
        elif status == "canceled" and notify:
            await self.send_message(
                info["chat_id"],
                "❌ Платёж отменён. Вы можете попробовать снова в разделе «Оплата».",
                self.payments_menu_keyboard(info["user_id"]),
            )

        self._save_json(self.payments_file, self.payments)
        return status

    async def poll_yookassa(self) -> None:
        """Background loop that checks pending YooKassa payments"""
        await asyncio.sleep(5)
        while True:
            try:
                pending = [
                    pid
                    for pid, p in self.payments.items()
                    if p.get("kind") == "yookassa" and p.get("status") == "pending"
                ]
                for pid in pending:
                    await self.check_yookassa_payment(pid)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"YooKassa polling error: {e}")
            await asyncio.sleep(30)

    # ---------- Purchases ----------
    async def buy_stars(self, chat_id: int, user_id: int, plan_id: str) -> None:
        plan_id = plan_id if plan_id in SUBSCRIPTION_PLANS else DEFAULT_PLAN_ID
        plan = SUBSCRIPTION_PLANS[plan_id]
        sent = await self.send_stars_invoice(chat_id, user_id, plan_id)
        if not sent:
            await self.send_message(
                chat_id,
                "⚠️ Не удалось выставить счёт в Telegram Stars. Попробуйте позже.",
                self.plan_keyboard(plan_id),
            )
            return
        await self.send_message(
            chat_id,
            "⭐ **Счёт отправлен**\n\n"
            f"Тариф: **{plan['title']}**\n"
            f"Сумма: **{plan['stars']} ⭐**\n\n"
            "Нажмите «Оплатить» в сообщении со счётом выше.",
            self.plan_keyboard(plan_id),
        )

    async def buy_yookassa(self, chat_id: int, user_id: int, plan_id: str) -> None:
        plan_id = plan_id if plan_id in SUBSCRIPTION_PLANS else DEFAULT_PLAN_ID
        plan = SUBSCRIPTION_PLANS[plan_id]
        payment_id, url = await self.create_yookassa_payment(user_id, chat_id, plan_id)
        if not url:
            await self.send_message(
                chat_id,
                "⚠️ Не удалось создать платёж. Проверьте настройки ЮKassa "
                "(YOOKASSA_SHOP_ID и YOOKASSA_SECRET_KEY).",
                self.plan_keyboard(plan_id),
            )
            return
        await self.send_message(
            chat_id,
            "💳 **Оплата картой или СБП**\n\n"
            f"Тариф: **{plan['title']}**\n"
            f"Сумма: **{plan['rub']} ₽**\n"
            f"Срок: **{plan_days(plan)} дней**\n\n"
            "Нажмите кнопку ниже, чтобы перейти на защищённую страницу оплаты ЮKassa.",
            {
                "inline_keyboard": [
                    [{"text": "💳 Перейти к оплате", "url": url}],
                    [{"text": "🔄 Я оплатил(а)", "callback_data": "pay:check"}],
                    [{"text": "◀️ К тарифам", "callback_data": "menu:pay"}],
                ]
            },
        )

    # ---------- Generic tests (BAI, BHS, GAD-7, PTGI, DASS-21) ----------
    @staticmethod
    def _ensure_session(sessions: Dict[Any, Any], user_id: int, username: str = "Friend") -> Dict[str, Any]:
        if user_id not in sessions:
            sessions[user_id] = {"messages": [], "username": username, "test_state": None}
        return sessions[user_id]

    @staticmethod
    def _test_spec(tid: str) -> Optional[Dict[str, Any]]:
        if tid == "bai":
            return {
                "qs": _BAI_QUESTIONS,
                "levels": [
                    (0, 7, "низкая тревога"),
                    (8, 15, "лёгкая тревога"),
                    (16, 25, "умеренная тревога"),
                    (26, 63, "высокая тревога"),
                ],
            }
        if tid == "bhs":
            return {
                "qs": _BHS_QUESTIONS,
                "levels": [
                    (0, 3, "минимальная безнадёжность"),
                    (4, 8, "лёгкая безнадёжность"),
                    (9, 14, "умеренная безнадёжность"),
                    (15, 20, "тяжёлая безнадёжность"),
                ],
            }
        if tid == "gad7":
            return {
                "qs": _GAD7_QUESTIONS,
                "levels": [
                    (0, 4, "минимальная тревога"),
                    (5, 9, "лёгкая тревога"),
                    (10, 14, "умеренная тревога"),
                    (15, 21, "высокая тревога"),
                ],
            }
        if tid == "ptgi":
            return {
                "qs": _PTGI_QUESTIONS,
                "levels": [
                    (0, 20, "низкий посттравматический рост"),
                    (21, 40, "умеренный посттравматический рост"),
                    (41, 63, "заметный посттравматический рост"),
                    (64, 105, "высокий посттравматический рост"),
                ],
            }
        if tid == "dass21":
            return {"qs": _DASS21_QUESTIONS, "levels": None}
        return None

    def save_test_result(self, user_id: int, tid: str, score: Any, details: str = "") -> None:
        results = self.test_results.get("results")
        if not isinstance(results, list):
            results = []
            self.test_results["results"] = results
        results.append(
            {
                "user_id": user_id,
                "test": tid,
                "score": score,
                "details": details,
                "date": datetime.now().isoformat(timespec="seconds"),
            }
        )
        self._save_json(self.test_results_file, self.test_results)

    def _test_question_view(self, sess: Dict[str, Any]) -> Optional[tuple]:
        qidx = sess["q_index"]
        qs = sess["qs"]
        tid = sess["tid"]
        if qidx >= len(qs):
            return None

        if tid == "bhs":
            text_q, _ = qs[qidx]
            opts = _BHS_OPTS
        elif tid == "dass21":
            text_q, _ = qs[qidx]
            opts = _DASS21_OPTS
        else:
            text_q, opts = qs[qidx]

        title = TESTS_MENU[tid]["name"]
        text = (
            f"{title}\n\n"
            f"**Вопрос {qidx + 1} из {len(qs)}**\n"
            f"{text_q}\n\n"
            "Выберите наиболее подходящий вариант:"
        )
        buttons = [
            [{"text": opt, "callback_data": f"t:ans:{qidx}:{i}"}]
            for i, opt in enumerate(opts)
        ]
        buttons.append([{"text": "✖️ Прервать тест", "callback_data": "t:cancel"}])
        return text, {"inline_keyboard": buttons}

    async def start_generic_test(
        self, chat_id: int, message_id: Optional[int], user_id: int, tid: str
    ) -> None:
        if tid == "luscher":
            await self.start_luscher(chat_id, message_id, user_id)
            return

        spec = self._test_spec(tid)
        if not spec:
            await self.send_message(
                chat_id, "🤔 Тест не найден.", self.tests_menu_keyboard()
            )
            return

        session = self._ensure_session(self.user_sessions, user_id)
        session["selftest"] = {
            "tid": tid,
            "q_index": 0,
            "answers": [],
            "qs": spec["qs"],
            "levels": spec["levels"],
        }
        view = self._test_question_view(session["selftest"])
        if not view:
            session["selftest"] = None
            return
        await self.edit_or_send(chat_id, message_id, view[0], view[1])

    async def process_test_answer(
        self, chat_id: int, message_id: Optional[int], user_id: int, data: str
    ) -> None:
        parts = data.split(":")
        try:
            qidx = int(parts[2])
            value = int(parts[3])
        except (IndexError, ValueError):
            return

        session = self.user_sessions.get(user_id) or {}
        sess = session.get("selftest")
        if not sess:
            await self.edit_or_send(
                chat_id,
                message_id,
                "⚠️ Тест не найден или уже завершён. Начните заново.",
                self.tests_menu_keyboard(),
            )
            return
        if qidx != sess["q_index"]:
            # Stale button press (e.g. double tap) — just re-render the current question
            view = self._test_question_view(sess)
            if view:
                await self.edit_or_send(chat_id, message_id, view[0], view[1])
            return

        if sess["tid"] == "bhs":
            _, is_rev = sess["qs"][qidx]
            value = 1 - value if is_rev else value
            max_value = len(_BHS_OPTS) - 1
        elif sess["tid"] == "dass21":
            max_value = len(_DASS21_OPTS) - 1
        else:
            max_value = len(sess["qs"][qidx][1]) - 1
        if not 0 <= value <= max_value:
            view = self._test_question_view(sess)
            if view:
                await self.edit_or_send(chat_id, message_id, view[0], view[1])
            return

        sess["answers"].append(value)
        sess["q_index"] += 1

        view = self._test_question_view(sess)
        if view:
            await self.edit_or_send(chat_id, message_id, view[0], view[1])
            return
        await self.finish_generic_test(chat_id, message_id, user_id, sess)

    async def finish_generic_test(
        self, chat_id: int, message_id: Optional[int], user_id: int, sess: Dict[str, Any]
    ) -> None:
        tid = sess["tid"]
        session = self.user_sessions.get(user_id)
        if session:
            session["selftest"] = None

        score, sub = compute_score(tid, sess["answers"])
        title = TESTS_MENU[tid]["name"]

        if tid == "dass21" and sub:
            d, a, s = sub["D"], sub["A"], sub["S"]
            dl = das_level(d, _DASS_NORMS["D"])
            al = das_level(a, _DASS_NORMS["A"])
            sl = das_level(s, _DASS_NORMS["S"])
            self.save_test_result(
                user_id, tid, d + a + s, f"D:{d}({dl}), A:{a}({al}), S:{s}({sl})"
            )
            text = (
                f"📊 **DASS-21 завершён!**\n\n"
                f"**Депрессия (D):** {d} баллов — *{dl}*\n"
                "  Норма 0-9 · лёгкая 10-13 · умеренная 14-20 · тяжёлая 21-27 · очень тяжёлая 28+\n\n"
                f"**Тревога (A):** {a} баллов — *{al}*\n"
                "  Норма 0-7 · лёгкая 8-9 · умеренная 10-14 · тяжёлая 15-19 · очень тяжёлая 20+\n\n"
                f"**Стресс (S):** {s} баллов — *{sl}*\n"
                "  Норма 0-14 · лёгкая 15-18 · умеренная 19-25 · тяжёлая 26-33 · очень тяжёлая 34+\n\n"
                "⚠️ Это скрининг, а не диагноз. Результат выше нормы — повод "
                "обратиться к специалисту."
            )
        else:
            level = test_level(score, sess.get("levels") or [])
            self.save_test_result(user_id, tid, score, level)
            if tid == "bhs":
                max_score = len(sess["qs"]) * (len(_BHS_OPTS) - 1)
            else:
                max_score = sum(len(q[1]) - 1 for q in sess["qs"] if not isinstance(q[1], bool))
            text = (
                f"📋 **{title} завершён!**\n\n"
                f"Ваш результат: **{score}**"
                + (f" из {max_score}" if max_score else "")
                + f" — *{level}*.\n\n"
                "⚠️ Это не диагноз. Тест показывает текущее состояние. "
                "При выраженных симптомах обратитесь к специалисту."
            )

        text += "\n\n💙 Берегите себя."
        await self.edit_or_send(
            chat_id,
            message_id,
            text,
            {
                "inline_keyboard": [
                    [{"text": "🧪 Другие тесты", "callback_data": "menu:tests"}],
                    [{"text": "◀️ В главное меню", "callback_data": "menu:main"}],
                ]
            },
        )

    def cancel_generic_test(self, user_id: int) -> None:
        session = self.user_sessions.get(user_id)
        if session:
            session["selftest"] = None

    # ---------- Lüscher test ----------
    async def start_luscher(
        self, chat_id: int, message_id: Optional[int], user_id: int
    ) -> None:
        session = self._ensure_session(self.user_sessions, user_id)
        session["selftest"] = {
            "tid": "luscher",
            "round": 1,
            "step": 0,
            "picked": [],
            "order1": [],
            "order2": [],
            "shuffle": list(range(len(LUSCHER_COLORS))),
        }
        await self.show_luscher_colors(chat_id, message_id, user_id)

    def _luscher_view(self, sess: Dict[str, Any]) -> tuple:
        round_no = sess["round"]
        order = sess.get("shuffle", list(range(len(LUSCHER_COLORS)))) if round_no == 2 else list(range(len(LUSCHER_COLORS)))
        remaining = [i for i in order if i not in sess["picked"]]
        step = sess["step"]

        picked_line = ""
        if sess["picked"]:
            picked_line = "Уже выбрано: " + ", ".join(
                f"{LUSCHER_COLORS[i][0]} ({pos + 1})"
                for pos, i in enumerate(sess["picked"])
            ) + "\n\n"

        prefix = "🎨 **Тест Люшера — 2-й раунд**\n\n" if round_no == 2 else "🎨 **Тест Люшера**\n\n"
        text = (
            prefix
            + "Выберите **самый приятный** цвет из оставшихся.\n"
            "Доверьтесь первому впечатлению, не анализируйте.\n\n"
            + f"Осталось выбрать: **{len(remaining)}** из {len(LUSCHER_COLORS)}\n"
            + picked_line
            + f"Шаг {step + 1} из {len(LUSCHER_COLORS)}:"
        )
        buttons = [
            [
                {
                    "text": f"{LUSCHER_COLORS[i][0]} {LUSCHER_COLORS[i][1]}",
                    "callback_data": f"lusch:pick:{i}",
                }
            ]
            for i in remaining
        ]
        buttons.append([{"text": "✖️ Прервать тест", "callback_data": "t:cancel"}])
        return text, {"inline_keyboard": buttons}

    async def show_luscher_colors(
        self, chat_id: int, message_id: Optional[int], user_id: int
    ) -> None:
        session = self.user_sessions.get(user_id) or {}
        sess = session.get("selftest")
        if not sess or sess.get("tid") != "luscher":
            return

        if sess["step"] >= len(LUSCHER_COLORS):
            if sess["round"] == 1:
                sess["order1"] = sess["picked"][:]
                sess["round"] = 2
                sess["step"] = 0
                sess["picked"] = []
                shuffled = list(range(len(LUSCHER_COLORS)))
                random.shuffle(shuffled)
                sess["shuffle"] = shuffled
            else:
                sess["order2"] = sess["picked"][:]
                await self.finish_luscher(chat_id, message_id, user_id, sess)
                return

        text, keyboard = self._luscher_view(sess)
        await self.edit_or_send(chat_id, message_id, text, keyboard)

    async def process_luscher_pick(
        self, chat_id: int, message_id: Optional[int], user_id: int, data: str
    ) -> None:
        try:
            color = int(data.split(":")[-1])
        except ValueError:
            return
        if not 0 <= color < len(LUSCHER_COLORS):
            return

        session = self.user_sessions.get(user_id) or {}
        sess = session.get("selftest")
        if not sess or sess.get("tid") != "luscher":
            await self.edit_or_send(
                chat_id,
                message_id,
                "⚠️ Тест не найден или уже завершён. Начните заново.",
                self.tests_menu_keyboard(),
            )
            return
        if color in sess["picked"]:
            text, keyboard = self._luscher_view(sess)
            await self.edit_or_send(chat_id, message_id, text, keyboard)
            return

        sess["picked"].append(color)
        sess["step"] += 1
        await self.show_luscher_colors(chat_id, message_id, user_id)

    async def finish_luscher(
        self, chat_id: int, message_id: Optional[int], user_id: int, sess: Dict[str, Any]
    ) -> None:
        session = self.user_sessions.get(user_id)
        if session:
            session["selftest"] = None

        order1 = sess.get("order1") or []
        order2 = sess.get("order2") or sess.get("picked") or []
        if not order1 or not order2:
            await self.edit_or_send(
                chat_id,
                message_id,
                "⚠️ Не удалось получить результаты теста. Попробуйте ещё раз.",
                self.tests_menu_keyboard(),
            )
            return

        pos1 = {c: i for i, c in enumerate(order1)}
        pos2 = {c: i for i, c in enumerate(order2)}

        text = "🎨 **Тест Люшера завершён!**\n\n**1-й раунд:**\n"
        for i, c in enumerate(order1):
            text += f"  {i + 1}. {LUSCHER_COLORS[c][0]} {LUSCHER_COLORS[c][1]}\n"
        text += "\n**2-й раунд:**\n"
        for i, c in enumerate(order2):
            text += f"  {i + 1}. {LUSCHER_COLORS[c][0]} {LUSCHER_COLORS[c][1]}\n"

        text += "\n**Интерпретация:**\n"
        stable = [c for c in range(len(LUSCHER_COLORS)) if abs(pos1.get(c, 8) - pos2.get(c, 8)) <= 1]
        unstable = [c for c in range(len(LUSCHER_COLORS)) if abs(pos1.get(c, 8) - pos2.get(c, 8)) >= 3]
        prim_first = sum(1 for c in range(4) if pos1.get(c, 8) < 4 and pos2.get(c, 8) < 4)

        if prim_first >= 3:
            text += (
                "✅ Основные цвета (красный, жёлтый, зелёный, синий) в начале в обоих "
                "раундах — эмоциональное равновесие.\n"
            )
        elif prim_first >= 1:
            text += "⚠️ Часть основных цветов в начале — есть ресурс, но нестабильность.\n"
        else:
            text += (
                "🔴 Основные цвета в конце в обоих раундах — возможен стресс "
                "или подавленность.\n"
            )

        if len(stable) >= 5:
            text += "📌 Много стабильных выборов — устойчивые ценности и потребности.\n"
        elif len(stable) >= 3:
            text += "📌 Умеренная стабильность — часть потребностей осознана.\n"
        else:
            text += "📌 Мало стабильных выборов — возможна внутренняя растерянность.\n"

        if len(unstable) >= 3:
            text += (
                "🔀 Значительные колебания между раундами — внутренний конфликт, "
                "неопределённость.\n"
            )

        stable_notes = {
            3: "🔵 Синий стабилен — потребность в покое и гармонии.\n",
            0: "🔴 Красный стабилен — уверенность, активность.\n",
            2: "🟢 Зелёный стабилен — потребность в самоутверждении.\n",
            1: "🟡 Жёлтый стабилен — потребность в радости и развитии.\n",
        }
        for c in stable:
            if c in stable_notes:
                text += stable_notes[c]

        unstable_notes = {
            7: "⬛ Чёрный нестабилен — борьба с отрицанием или страхом.\n",
            4: "🟣 Фиолетовый нестабилен — колебания между чувствительностью "
               "и рациональностью.\n",
            6: "⬜ Серый нестабилен — желание отгородиться против потребности в контакте.\n",
        }
        for c in unstable:
            if c in unstable_notes:
                text += unstable_notes[c]

        text += "\n*⚠️ Упрощённая трактовка. Полный тест Люшера проводится специалистом.*"

        summary = []
        if prim_first >= 3:
            summary.append("эмоциональное равновесие")
        elif prim_first >= 1:
            summary.append("частичный ресурс, нестабильность")
        else:
            summary.append("возможный стресс")
        if len(stable) >= 5:
            summary.append("устойчивые ценности")
        elif len(stable) < 3:
            summary.append("внутренняя растерянность")
        if len(unstable) >= 3:
            summary.append("внутренний конфликт")
        first_need = {
            0: "потребность в действии",
            1: "потребность в радости",
            2: "потребность в стабильности",
            3: "потребность в покое",
        }
        if order1 and order1[0] in first_need:
            summary.append(first_need[order1[0]])

        self.save_test_result(user_id, "luscher", len(stable), ", ".join(summary))

        await self.edit_or_send(
            chat_id,
            message_id,
            text,
            {
                "inline_keyboard": [
                    [{"text": "🧪 Другие тесты", "callback_data": "menu:tests"}],
                    [{"text": "◀️ В главное меню", "callback_data": "menu:main"}],
                ]
            },
        )

    # ---------- Inline callbacks ----------
    async def process_callback(self, callback: Dict[str, Any]) -> None:
        """Handle inline keyboard presses"""
        try:
            cb_id = callback["id"]
            user = callback.get("from", {})
            user_id = user.get("id")
            username = user.get("first_name", "Friend")
            message = callback.get("message") or {}
            chat_id = (message.get("chat") or {}).get("id")
            message_id = message.get("message_id")
            data = callback.get("data", "")

            if not chat_id or not user_id:
                await self.answer_callback_query(cb_id)
                return

            await self.answer_callback_query(cb_id)

            if data == "menu:main":
                await self.edit_or_send(
                    chat_id,
                    message_id,
                    self.main_menu_text(username, user_id),
                    self.main_menu_keyboard(),
                )
            elif data == "menu:tests":
                await self.edit_or_send(
                    chat_id, message_id, self.tests_menu_text(), self.tests_menu_keyboard()
                )
            elif data == "menu:pay":
                await self.edit_or_send(
                    chat_id,
                    message_id,
                    self.payments_menu_text(user_id),
                    self.payments_menu_keyboard(user_id),
                )
            elif data == "menu:talk":
                await self.edit_or_send(
                    chat_id,
                    message_id,
                    "💬 **Поговорить**\n\nПросто напишите сообщение — я отвечу как "
                    "психолог-консультант (гештальт-терапия + КПТ).\n\n"
                    f"_{self.premium_status_text(user_id)}_",
                    self.main_menu_keyboard(),
                )
            elif data == "menu:exercises":
                await self.send_message(
                    chat_id,
                    self.exercise_manager.get_exercise_list(),
                    self.main_menu_keyboard(),
                )
            elif data == "menu:articles":
                articles = "\n".join(
                    f"• {a['title']}" for a in self.article_manager.articles.values()
                )
                await self.send_message(
                    chat_id,
                    "📖 **Статьи**\n\n"
                    f"{articles}\n\n"
                    "Напишите «статьи» или ключевое слово, чтобы получить материал.",
                    self.main_menu_keyboard(),
                )
            elif data == "menu:about":
                await self.edit_or_send(
                    chat_id,
                    message_id,
                    "ℹ️ **О боте**\n\n"
                    "Psybot — Telegram-бот психологической поддержки на основе "
                    "гештальт-терапии и КПТ.\n\n"
                    "⚠️ Бот не заменяет профессиональную помощь и не ставит диагнозы.\n"
                    "📞 Телефон доверия: 8-800-2000-122\n"
                    "🚨 Скорая помощь: 103",
                    self.main_menu_keyboard(),
                )
            elif data == "test:beck":
                await self.start_beck_test(chat_id, user_id, username)
            elif data.startswith("t:start:"):
                plan_tid = data.split(":", 2)[2]
                await self.start_generic_test(chat_id, message_id, user_id, plan_tid)
            elif data.startswith("t:ans:"):
                await self.process_test_answer(chat_id, message_id, user_id, data)
            elif data.startswith("lusch:pick:"):
                await self.process_luscher_pick(chat_id, message_id, user_id, data)
            elif data.startswith("plan:"):
                plan_id = data.split(":", 1)[1]
                if plan_id not in SUBSCRIPTION_PLANS:
                    plan_id = DEFAULT_PLAN_ID
                await self.edit_or_send(
                    chat_id, message_id, self.plan_text(plan_id), self.plan_keyboard(plan_id)
                )
            elif data.startswith("buy:stars:"):
                await self.buy_stars(chat_id, user_id, data.split(":", 2)[2])
            elif data.startswith("buy:yoo_unavailable:"):
                plan_id = data.split(":", 2)[2]
                await self.send_message(
                    chat_id,
                    "⚠️ Оплата картой пока не настроена администратором.\n"
                    f"Тариф «{SUBSCRIPTION_PLANS.get(plan_id, SUBSCRIPTION_PLANS[DEFAULT_PLAN_ID])['title']}» "
                    "можно оплатить Telegram Stars.",
                    self.plan_keyboard(plan_id),
                )
            elif data.startswith("buy:yoo:"):
                await self.buy_yookassa(chat_id, user_id, data.split(":", 2)[2])
            elif data == "pay:stars":
                # Legacy button from v1.2.0
                await self.buy_stars(chat_id, user_id, DEFAULT_PLAN_ID)
            elif data == "pay:yookassa":
                # Legacy button from v1.2.0
                await self.buy_yookassa(chat_id, user_id, DEFAULT_PLAN_ID)
            elif data == "pay:yookassa_unavailable":
                await self.send_message(
                    chat_id,
                    "⚠️ Оплата картой пока не настроена администратором.\n"
                    "Доступна оплата Telegram Stars.",
                    self.payments_menu_keyboard(user_id),
                )
            elif data == "pay:check":
                pending = [
                    pid
                    for pid, p in self.payments.items()
                    if str(p.get("user_id")) == str(user_id)
                    and p.get("kind") == "yookassa"
                    and p.get("status") == "pending"
                ]
                if not pending:
                    await self.send_message(
                        chat_id,
                        "ℹ️ У вас нет ожидающих платежей ЮKassa.",
                        self.payments_menu_keyboard(user_id),
                    )
                    return
                statuses = [await self.check_yookassa_payment(pid) for pid in pending]
                if "succeeded" not in statuses:
                    await self.send_message(
                        chat_id,
                        "⏳ Платёж пока не подтверждён. Если вы только что оплатили — "
                        "подождите минуту и нажмите «Проверить оплату» ещё раз.",
                        self.payments_menu_keyboard(user_id),
                    )
            elif data == "t:cancel":
                self.cancel_generic_test(user_id)
                await self.edit_or_send(
                    chat_id,
                    message_id,
                    self.tests_menu_text(),
                    self.tests_menu_keyboard(),
                )
            else:
                logger.warning(f"Unknown callback data: {data}")
        except Exception as e:
            logger.error(f"Error processing callback: {e}")

    async def process_message(self, message: Dict[str, Any]):
        """Process incoming message"""
        try:
            chat_id = message["chat"]["id"]
            user_id = message["from"]["id"]
            username = message["from"].get("first_name", "Friend")
            text = message.get("text", "")
            
            logger.info(f"Message from {user_id} ({username}): {text[:50]}...")

            # Telegram Stars payment result arrives as a service message
            if "successful_payment" in message:
                await self.process_successful_payment(message)
                return

            # Check for crisis
            if self.detect_crisis(text):
                crisis_response = self.get_crisis_response(username)
                await self.send_message(chat_id, crisis_response)
                return

            # Commands are handled first, so /start and /clear work even during a test.
            # Telegram may append @botusername in groups: "/menu@my_bot" -> "/menu".
            command = ""
            if text.lstrip().startswith("/"):
                command = text.lstrip().split()[0].lower().split("@", 1)[0]
                logger.info(f"Command: {command} user={user_id}")

            if command in ("/start", "/menu"):
                await self.send_message(
                    chat_id,
                    self.main_menu_text(username, user_id),
                    self.main_menu_keyboard(),
                )
                return

            if command == "/help":
                help_text = """🤖 **Psybot Complete — психолог-бот**

**Возможности:**
• 💬 Диалог с ИИ-психологом (гештальт-терапия + КПТ)
• 🧪 Тесты: шкала Бека (BDI), BAI, BHS, GAD-7, PTGI, DASS-21, тест Люшера
• 🧘 Упражнения с подробными инструкциями
• 📖 Статьи и материалы по психологии
• 🆘 Автоматическое распознавание кризисных ситуаций
• 💳 Премиум-подписка: Telegram Stars или карта/СБП

**Команды:**
/menu — главное меню
/tests — тесты
/pay — оплата и подписка
/clear — очистить историю диалога
/version — версия и настройки
/help — эта справка

**Экстренные контакты:**
📞 8-800-2000-122 — телефон доверия
🚨 103 — скорая помощь"""
                await self.send_message(chat_id, help_text, self.main_menu_keyboard())
                return

            if command == "/clear":
                if user_id in self.user_sessions:
                    self.user_sessions[user_id]["messages"] = []
                    self.user_sessions[user_id]["test_state"] = None
                    self.user_sessions[user_id]["selftest"] = None
                await self.send_message(
                    chat_id,
                    "✅ История очищена. Начнем с чистого листа!",
                    self.main_menu_keyboard(),
                )
                return

            if command in ("/tests", "/test"):
                await self.send_message(
                    chat_id, self.tests_menu_text(), self.tests_menu_keyboard()
                )
                return

            if command in ("/pay", "/payment", "/subscribe"):
                await self.send_message(
                    chat_id,
                    self.payments_menu_text(user_id),
                    self.payments_menu_keyboard(user_id),
                )
                return

            if command in ("/version", "/ping"):
                yookassa_state = (
                    "✅ подключена"
                    if (self.yookassa_shop_id and self.yookassa_secret_key)
                    else "⚠️ не настроена"
                )
                plans_line = " · ".join(
                    f"{SUBSCRIPTION_PLANS[p]['title']}: {SUBSCRIPTION_PLANS[p]['rub']} ₽ / "
                    f"{SUBSCRIPTION_PLANS[p]['stars']} ⭐"
                    for p in PLAN_ORDER
                )
                await self.send_message(
                    chat_id,
                    f"🤖 **Psybot v{BOT_VERSION}**\n\n"
                    f"• Telegram: ✅\n"
                    f"• OpenRouter: {'✅' if self.openrouter_key else '❌'}\n"
                    f"• ЮKassa: {yookassa_state}\n"
                    f"• Тарифы: {plans_line}\n"
                    f"• Тестов: {len(TESTS_MENU) + 1}\n"
                    f"• Бесплатных сообщений в день: {self.free_messages_per_day}\n\n"
                    "Если вы видите эту строку — работает новая версия кода.",
                    self.main_menu_keyboard(),
                )
                return

            # Unknown command: show the menu instead of staying silent
            if command:
                await self.send_message(
                    chat_id,
                    "🤔 Неизвестная команда.\n\n"
                    "Доступно: /menu, /tests, /pay, /help, /clear, /version",
                    self.main_menu_keyboard(),
                )
                return

            # Text shortcuts for the same menus
            lowered = text.strip().lower()
            if lowered in ("тесты", "тест"):
                await self.send_message(
                    chat_id, self.tests_menu_text(), self.tests_menu_keyboard()
                )
                return
            if lowered in ("оплата", "подписка", "тариф", "премиум"):
                await self.send_message(
                    chat_id,
                    self.payments_menu_text(user_id),
                    self.payments_menu_keyboard(user_id),
                )
                return

            # Generic (inline-button) tests are answered with buttons, not text
            session = self.user_sessions.get(user_id) or {}
            if session.get("selftest"):
                await self.send_message(
                    chat_id,
                    "🧪 Тест уже идёт — отвечайте кнопками под вопросом.\n"
                    "Чтобы прервать, нажмите «✖️ Прервать тест».",
                    {
                        "inline_keyboard": [
                            [{"text": "✖️ Прервать тест", "callback_data": "t:cancel"}],
                            [{"text": "◀️ В главное меню", "callback_data": "menu:main"}],
                        ]
                    },
                )
                return

            # Check if the user is in the middle of Beck's test
            if user_id in self.user_sessions and self.user_sessions[user_id].get("test_state"):
                await self.process_beck_answer(chat_id, user_id, text, username)
                return

            # Text shortcuts for individual tests
            test_shortcuts = {
                "тревога бека": "bai",
                "bai": "bai",
                "безнадёжность": "bhs",
                "безнадежность": "bhs",
                "bhs": "bhs",
                "gad-7": "gad7",
                "gad7": "gad7",
                "ptgi": "ptgi",
                "посттравматический рост": "ptgi",
                "dass-21": "dass21",
                "dass21": "dass21",
                "dass": "dass21",
                "люшер": "luscher",
                "люшера": "luscher",
                "luscher": "luscher",
            }
            for keyword, tid in test_shortcuts.items():
                if keyword in text.lower():
                    await self.start_generic_test(chat_id, None, user_id, tid)
                    return

            # Check for Beck's test request
            beck_keywords = ["тест на депрессию", "тест бека", "пройти тест", "beck"]
            if any(keyword in text.lower() for keyword in beck_keywords):
                await self.start_beck_test(chat_id, user_id, username)
                return

            # Check for exercise request
            exercise_keywords = ["упражнение", "техника", "дыхание", "релаксация", "тревога"]
            if any(keyword in text.lower() for keyword in exercise_keywords):
                exercise = self.exercise_manager.find_exercise(text)
                if exercise:
                    response = self.exercise_manager.get_exercise_full(exercise)
                    await self.send_message(chat_id, response, self.main_menu_keyboard())
                    return
                else:
                    # Show exercise list
                    response = self.exercise_manager.get_exercise_list()
                    await self.send_message(chat_id, response, self.main_menu_keyboard())
                    return

            # Check for article request
            article_keywords = ["статья", "информация", "читать", "материал"]
            if any(keyword in text.lower() for keyword in article_keywords):
                article = self.article_manager.find_article(text)
                if article:
                    response = self.article_manager.get_article_summary(article)
                    await self.send_message(chat_id, response, self.main_menu_keyboard())
                    return

            # Regular AI dialogue (free plan has a daily limit)
            if text and not text.startswith("/"):
                left = self.ai_messages_left(user_id)
                if left is not None and left <= 0:
                    await self.send_message(
                        chat_id,
                        "🔒 **Лимит бесплатных сообщений на сегодня исчерпан.**\n\n"
                        f"Бесплатный тариф: {self.free_messages_per_day} сообщений в день.\n"
                        "Оформите премиум, чтобы общаться с ИИ без ограничений.",
                        self.payments_menu_keyboard(user_id),
                    )
                    return

                await self.send_typing_action(chat_id)
                ai_response = await self.get_ai_response(user_id, text, username)
                self.register_ai_message(user_id)
                await self.send_message(chat_id, ai_response, self.main_menu_keyboard())
            
        except Exception as e:
            logger.error(f"Error processing message: {e}")
    
    async def start_beck_test(self, chat_id: int, user_id: int, username: str):
        """Start Beck's test"""
        try:
            if user_id not in self.user_sessions:
                self.user_sessions[user_id] = {
                    "messages": [],
                    "username": username,
                    "test_state": None
                }
            
            self.user_sessions[user_id]["test_state"] = self.becks_test.start_test()
            
            safe_name = self.md_escape(username)
            intro_text = f"""🧪 **Тест Бека на депрессию**

{safe_name}, вы собираетесь пройти стандартизированный тест для оценки симптомов депрессии.

**Важная информация:**
• Тест содержит 21 вопрос
• Отвечайте честно, основываясь на своих ощущениях за последние 2 недели
• Результат поможет лучше понять ваше состояние
• Это НЕ медицинский диагноз, а инструмент самооценки

**Как отвечать:**
Просто напишите номер варианта (0, 1, 2 или 3)

Готовы начать? Отправлю первый вопрос..."""

            await self.send_message(chat_id, intro_text)
            await asyncio.sleep(1)
            await self.send_beck_question(chat_id, user_id)
            
        except Exception as e:
            logger.error(f"Error starting Beck test: {e}")
    
    async def send_beck_question(self, chat_id: int, user_id: int):
        """Send current Beck question"""
        try:
            test_state = self.user_sessions[user_id]["test_state"]
            question_data = self.becks_test.get_current_question(test_state)
            
            if not question_data:
                return
            
            question_text = f"""**Вопрос {question_data['number']}/21**

{question_data['question']}

**Варианты ответов:**"""
            
            for i, option in enumerate(question_data['options']):
                question_text += f"\n{i} - {option}"
            
            question_text += f"\n\n*Напишите номер варианта (0-3):*"
            
            await self.send_message(chat_id, question_text)
            
        except Exception as e:
            logger.error(f"Error sending Beck question: {e}")
    
    async def process_beck_answer(self, chat_id: int, user_id: int, text: str, username: str):
        """Process Beck test answer"""
        try:
            try:
                answer = int(text.strip())
                if answer not in [0, 1, 2, 3]:
                    raise ValueError()
            except ValueError:
                await self.send_message(chat_id, "⚠️ Пожалуйста, введите номер варианта от 0 до 3.")
                return
            
            test_state = self.user_sessions[user_id]["test_state"]
            updated_state = self.becks_test.answer_question(test_state, answer)
            
            if updated_state["completed"]:
                await self.finish_beck_test(chat_id, user_id, username)
            else:
                progress = f"✅ Ответ принят. Прогресс: {updated_state['current_question']}/21"
                await self.send_message(chat_id, progress)
                await asyncio.sleep(0.5)
                await self.send_beck_question(chat_id, user_id)
                
        except Exception as e:
            logger.error(f"Error processing Beck answer: {e}")
    
    async def finish_beck_test(self, chat_id: int, user_id: int, username: str):
        """Finish Beck test and show results"""
        try:
            test_state = self.user_sessions[user_id]["test_state"]
            score = test_state["score"]
            interpretation = self.becks_test.interpret_score(score)
            
            # Clear test state
            self.user_sessions[user_id]["test_state"] = None
            
            result_text = f"""🧪 **Тест Бека завершен!**

👤 **Результат для {self.md_escape(username)}:**
📊 **Общий балл: {score} из 63 возможных**
📋 **Интерпретация:** {interpretation['level']}

📝 **Описание:**
{interpretation['description']}

💡 **Рекомендации:**
{interpretation['recommendations']}

---
**Для специалистов:**
Результат теста: {score} баллов по шкале Бека
Ответы: {', '.join(map(str, test_state['answers']))}

⚠️ **Важно помнить:**
• Это скрининговый инструмент, а не диагноз
• Для точной оценки необходима консультация специалиста
• Результат отражает состояние на момент прохождения теста

Хотите поговорить о результатах или нужна поддержка? Я готов вас выслушать."""

            await self.send_message(chat_id, result_text)
            logger.info(f"User {user_id} ({username}) completed Beck test with score {score}")
            
        except Exception as e:
            logger.error(f"Error finishing Beck test: {e}")
    
    async def get_updates(self) -> List[Dict[str, Any]]:
        """Get updates from Telegram"""
        try:
            params = {
                "offset": self.last_update_id + 1,
                "timeout": 30,
                "limit": 100,
                "allowed_updates": json.dumps(["message", "callback_query", "pre_checkout_query"]),
            }
            
            session = await self.get_session()
            async with session.get(
                f"{self.telegram_url}/getUpdates",
                params=params,
                timeout=aiohttp.ClientTimeout(total=35)
            ) as response:
                if response.status == 200:
                    data = await response.json()
                    if data.get("ok"):
                        return data.get("result", [])
                return []
        except Exception as e:
            logger.warning(f"Error getting updates: {e}")
            return []
    
    async def run(self):
        """Main bot loop"""
        logger.info(
            f"Starting Psybot v{BOT_VERSION} | "
            f"openrouter={'on' if self.openrouter_key else 'off'} | "
            f"yookassa={'on' if (self.yookassa_shop_id and self.yookassa_secret_key) else 'off'} | "
            f"plans={','.join(PLAN_ORDER)}"
        )
        await self.set_my_commands()
        self.yookassa_task = asyncio.create_task(self.poll_yookassa())

        try:
            while True:
                try:
                    updates = await self.get_updates()
                    
                    for update in updates:
                        self.last_update_id = update["update_id"]

                        if "message" in update:
                            await self.process_message(update["message"])
                        elif "callback_query" in update:
                            await self.process_callback(update["callback_query"])
                        elif "pre_checkout_query" in update:
                            await self.process_pre_checkout(update["pre_checkout_query"])
                    
                    await asyncio.sleep(0.1)
                    
                except KeyboardInterrupt:
                    logger.info("Bot stopped by user")
                    break
                except Exception as e:
                    logger.error(f"Error in main loop: {e}")
                    await asyncio.sleep(5)
        finally:
            if self.yookassa_task:
                self.yookassa_task.cancel()
                try:
                    await self.yookassa_task
                except asyncio.CancelledError:
                    pass
            await self.close_session()
            logger.info("Bot session closed")


def start_keep_alive():
    """Start keep-alive server in background"""
    def run_server():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        server = KeepAliveServer(port=int(os.getenv("PORT", "8081")))
        try:
            loop.run_until_complete(server.start_server())
        except Exception as e:
            logger.error(f"Keep-alive server error: {e}")
        finally:
            loop.close()
    
    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()
    logger.info("Keep-alive server started")


async def main():
    """Main function with all features"""
    try:
        # Start keep-alive server
        start_keep_alive()
        
        # Create and start bot
        bot = CompletePsychologyBot()
        
        # Start self-monitoring
        bot.self_monitor.start_monitoring()
        
        # Run bot
        await bot.run()
        
    except Exception as e:
        logger.error(f"Failed to start bot: {e}")


if __name__ == "__main__":
    asyncio.run(main())
