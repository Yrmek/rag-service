from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def _load(filename: str) -> str:
    with open(PROMPTS_DIR / filename, "r", encoding="utf-8") as f:
        return f.read()


def _parse_control(raw: str) -> dict:
    result = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("["):
            continue
        if "=" not in line:
            continue

        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()

        if "," in value:
            result[key] = [v.strip().lower() for v in value.split(",") if v.strip()]
        else:
            result[key] = value
    return result


KNOWLEDGE_BASE = _load("knowledge_base.md")

_control = _parse_control(_load("control.md"))
SENSITIVE_TOPICS: list[str] = _control.get("SENSITIVE_TOPICS", [])
SENSITIVE_RESPONSE: str = _control.get("SENSITIVE_RESPONSE", "")
INJECTION_PATTERNS: list[str] = _control.get("INJECTION_PATTERNS", [])
INJECTION_RESPONSE: str = _control.get("INJECTION_RESPONSE", "")
OFFTOPIC_RESPONSE: str = _control.get("OFFTOPIC_RESPONSE", "")

ROUTER_SYSTEM_PROMPT = _load("router_system.md").replace("{knowledge_base}", KNOWLEDGE_BASE)
SYNTHESIS_SYSTEM_PROMPT = _load("synthesis_system.md").replace("{knowledge_base}", KNOWLEDGE_BASE)
JUDGE_SYSTEM_PROMPT = _load("judge_system.md").replace("{knowledge_base}", KNOWLEDGE_BASE)

REWRITE_SYSTEM_PROMPT = _load("rewrite_system.md")
WEB_REWRITE_SYSTEM_PROMPT = _load("web_rewrite_system.md")
WEB_PRIORITY_SYSTEM_PROMPT = _load("web_priority_system.md")
DECOMPOSE_CLASSIFY_SYSTEM_PROMPT = _load("decompose_classify_system.md")
TEST_ANALYSIS_SYSTEM_PROMPT = _load("test_analysis_system.md")

SYNTHESIS_USER_PROMPT_TEMPLATE = """Используя контекст ниже, ответь на вопрос пользователя.

ПРАВИЛА УПОМИНАНИЯ ИСТОЧНИКОВ:
1. Информация из "ВНУТРЕННЕЙ БАЗЫ ЗНАНИЙ": Выдавай факты как свои собственные знания. СТРОГО ЗАПРЕЩЕНО писать "По данным базы знаний" или упоминать внутренние документы.
2. Информация из "ВЕБ-РЕСУРСОВ": ОБЯЗАТЕЛЬНО ставь инлайн-ссылки прямо в тексте сразу после факта, используя формат `[id]`. 
Пример: "Мёд может храниться более 3000 лет [1][2]." 
В конце текста список источников НЕ пиши. Используй только те ID, которые указаны в блоке контекста.

Единственный допустимый ответ при отсутствии информации:
"К сожалению, мне не удалось найти эту информацию."
При частичной информации — расскажи что знаешь, про недостающее напиши только:
"По [X] информацией не располагаю." — без объяснений почему.

ВАЖНО (ПРАВИЛО ДЛЯ ПРОХОДНЫХ БАЛЛОВ РФиКТ):
Если вопрос пользователя касается проходных баллов, динамики поступления или конкурса на специальности РФиКТ БГУ:
1. Внимательно изучи данные в блоке "ИНФОРМАЦИЯ ИЗ ВНУТРЕННЕЙ БАЗЫ ЗНАНИЙ/БД" или "ОФИЦИАЛЬНАЯ СТАТИСТИКА".
2. Если видишь "ТЕКУЩАЯ ПРИЕМНАЯ КАМПАНИЯ", опиши динамику (если записей несколько). 
3. Если видишь "ИСТОРИЧЕСКИЕ ПРОХОДНЫЕ БАЛЛЫ", выдай сухую статистику (предупреждение о росте баллов не нужно).

ВАЖНО: Если в контексте есть раздел "ПЕРСОНАЛИЗИРОВАННАЯ РЕКОМЕНДАЦИЯ ПО ТЕСТУ" —
начни ответ с неё, затем развёрни детали на основе остального контекста.
ВАЖНО: Фокусируйся ИСКЛЮЧИТЕЛЬНО на новой теме. Не возвращайся к обсуждению прошлых вопросов из истории диалога и не пытайся искусственно их связывать.

[КОНТЕКСТ]
{context}"""

FALLBACK_NO_RESULTS_MESSAGE = (
    "К сожалению, мне не удалось найти нужную информацию по вашему запросу. "
    "Попробуйте переформулировать вопрос или обратитесь в деканат: +375 (17) 209-58-18."
)
