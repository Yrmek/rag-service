from typing import Annotated, Any, Dict, Optional
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field
from typing_extensions import Literal, TypedDict

from app.config import settings


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class TestResults(BaseModel):
    math_score: int | None = None
    preferred_roles: list[str] | None = None


class ChatRequest(BaseModel):
    session_id: str = Field(..., description="session UUID")
    current_query: str = Field(..., description="user raw query")
    chat_history: list[ChatMessage] = Field(default_factory=list)
    test_results: TestResults | None = None


class RouterOutput(BaseModel):
    route: Literal["rag", "web", "chat", "direct_answer", "postgres_score"] = Field(
        description=(
            "'rag' — вопрос явно о РФиКТ (поиск по внутренней базе). "
            "'web' — вопрос о внешних вузах/структурах (прямой веб-поиск). "
            "'chat' — диалог: помощь с выбором специальности, предложить тест. "
            "'direct_answer' — приветствие, благодарность, мусор, оффтоп. "
            "'postgres_score' — ТОЛЬКО если вопрос про проходной балл, конкурс или план приема на специальности РФиКТ."
        )
    )
    rewritten_query: str = Field(
        default="",
        description=(
            "Для 'rag' и 'web': переписанный самодостаточный поисковый запрос. "
            "Для остальных — пустая строка."
        ),
    )
    direct_response: str = Field(
        default="",
        description=(
            "Для 'direct_answer' и 'chat': готовый ответ пользователю. "
            "Для остальных — пустая строка."
        ),
    )
    target_year: Optional[int] = Field(
        default=None,
        description="Год, если указан (например, 'в прошлом году' -> 2025). Иначе null.",
    )
    target_specialty: Optional[str] = Field(
        default=None,
        description=(
            f"СТРОГО ВЫБЕРИ ОДНО ИЗ ЭТОГО СПИСКА: {settings.official_specialties}. "
            "Если специальность не названа, верни null. Пойми сленг: "
            "'пи', 'прога' -> 'Прикладная информатика'; 'кибер' -> 'Кибербезопасность'; "
            "'радио', 'раф', 'рит' -> 'Радиофизика и информационные технологии'; "
            "'электроника', 'иэ' -> 'Интеллектуальная электроника'."
        ),
    )


class SubQueryClassified(BaseModel):
    query: str = Field(description="Самодостаточный подзапрос для поиска")
    target: Literal["rag", "web"] = Field(
        description="'rag' — о РФиКТ, 'web' — о внешних вузах"
    )


class DecomposeClassifyOutput(BaseModel):
    sub_queries: list[SubQueryClassified] = Field(
        description="1-3 самодостаточных подзапроса с указанием цели поиска"
    )


class TestAnalysisOutput(BaseModel):
    recommended_specialty: str = Field(
        description="Рекомендуемая специальность (например: 'Прикладная информатика')"
    )
    recommended_faculty: str = Field(
        description="Рекомендуемый факультет (например: 'РФиКТ БГУ' или 'ФПМИ БГУ')"
    )
    is_rfikt_specialty: bool = Field(
        description=(
            "True если рекомендуемая специальность есть на факультете РФиКТ БГУ. "
            "Специальности РФиКТ: Прикладная информатика, Кибербезопасность, Радиофизика."
        )
    )
    search_query: str = Field(
        description=(
            "Конкретный поисковый запрос для поиска подробной информации "
            "о рекомендованной специальности и факультете. 4-8 слов."
        )
    )
    explanation: str = Field(
        description=(
            "Краткое персонализированное объяснение рекомендации для пользователя. "
            "1-2 предложения, дружелюбный тон."
        )
    )


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    current_query: str
    original_query: str
    rewritten_query: str
    session_id: str
    evidence_index: list[Dict[str, Any]]
    evidence_coverage: float
    served_from_cache: bool
    rag_sub_queries: list[str]
    web_sub_queries: list[str]

    retry_count: int
    attempts: list[Dict[str, Any]]
    best_result: Dict[str, Any]
    web_results: list[Dict[str, Any]]

    route: Literal["rag", "web", "chat", "analyze_test", "direct_answer", "postgres_score", ""]
    direct_response: str
    used_web_fallback: bool
    test_results: dict | None
    sub_query_coverage: float
    web_search_queries: list[str]
    judge_sufficient: bool
    judge_partial: bool | None

    rfikt_match: bool | None
    test_recommendation: str
    skip_by_filter: bool

    target_year: int | None
    target_specialty: str | None
