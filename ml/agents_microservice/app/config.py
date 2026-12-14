from typing import List, Optional
from dotenv import find_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    host: str = "0.0.0.0"
    port: int = 8000

    llm_base_url: str
    llm_api_key: str = "sk-placeholder"
    router_model: str
    rag_agent_model: str
    score_agent_model: Optional[str] = None
    career_agent_model: Optional[str] = None
    embedding_url: str
    chroma_url: str
    chroma_collection_name: str
    max_history_pairs: int = 5
    rag_k: int = 5
    rag_fetch_k: int = 20
    rag_lambda_mult: float = 0.6
    similarity_threshold: float = 0.60
    max_retries: int = 3
    coverage_threshold: float = 0.80
    chroma_distance_metric: str = "cosine"
    use_web_fallback: bool = True
    web_max_results: int = 5
    allowed_domains: List[str] = [".by", "bsu.by"]
    web_timeout_seconds: int = 5
    web_max_retries: int = 3
    deep_fetch_enabled: bool = True
    deep_fetch_snippet_threshold: int = 400
    deep_fetch_top_chunks: int = 6
    deep_fetch_timeout: int = 8
    deep_fetch_max_chunk_chars: int = 500
    deep_fetch_follow_links: bool = True
    deep_fetch_max_followed_pages: int = 7
    deep_fetch_max_depth: int = 2
    deep_fetch_max_total_pages: int = 14
    deep_fetch_good_enough_score: float = 0.5
    deep_fetch_slug_target_score: float = 0.6
    web_max_deep_fetch: int = 8
    web_max_synthesis: int = 12
    judge_max_uncovered_topics: int = 8

    official_domains: List[str] = [
        "fpmi.bsu.by",
        "rfe.bsu.by",
        "rct.bsu.by",
        "abiturient.bsu.by",
        "ums.bsu.by",
        "bsu.by",
        "bguir.by",
    ]

    evidence_store_enabled: bool = True
    evidence_max_chunks_per_session: int = 200
    evidence_ttl_seconds: int = 1800
    evidence_top_k: int = 5
    evidence_min_score: float = 0.34

    official_specialties: List[str] = [
        "Радиофизика и информационные технологии",
        "Прикладная информатика",
        "Кибербезопасность",
        "Интеллектуальная электроника",
    ]

    postgres_url: str = "postgresql://"

    model_config = SettingsConfigDict(
        env_file=find_dotenv(),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
