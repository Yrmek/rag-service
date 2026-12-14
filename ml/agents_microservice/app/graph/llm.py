from langchain_openai import ChatOpenAI
from app.config import settings


def get_chat_model(model_name: str, temperature: float = 0.0, tags: list[str] | None = None):
    model = ChatOpenAI(
        model=model_name,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        temperature=temperature,
        max_retries=2,
        default_headers={
            "HTTP-Referer": "https://localhost",
            "X-Title": "Edu Agent Microservice",
        },
    )
    if tags:
        model = model.with_config({"tags": tags})
    return model


router_llm = get_chat_model(model_name=settings.router_model, temperature=0.0)
rag_llm = get_chat_model(model_name=settings.rag_agent_model, temperature=0.0, tags=["agent_llm"])
