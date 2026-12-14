from langgraph.graph import END, StateGraph
from app.config import settings
from app.graph.nodes import (
    analyze_test_node,
    cache_lookup_node,
    chat_node,
    direct_answer_node,
    fetch_postgres_node,
    parallel_search_node,
    rewrite_and_retry_rag_node,
    router_node,
    safety_node,
    synthesis_node,
    web_fallback_node,
)
from app.logger import logger
from app.schemas import AgentState


def route_after_safety(state: AgentState) -> str:
    if state.get("route") == "direct_answer":
        return "to_direct"
    return "to_router"


def route_after_router(state: AgentState) -> str:
    route = state.get("route", "")
    mapping = {
        "direct_answer": "to_direct",
        "chat": "to_chat",
        "analyze_test": "to_analyze_test",
        "rag": "to_search",
        "web": "to_search",
        "postgres_score": "to_postgres",
    }
    result = mapping.get(route)
    if not result:
        logger.warning(f"[Core] unknown route {route!r}, falling back to search")
        return "to_search"
    return result


def route_after_test_analysis(state: AgentState) -> str:
    if state.get("route") == "direct_answer":
        return "to_direct"
    return "to_search"


def route_after_cache_lookup(state: AgentState) -> str:
    if state.get("served_from_cache"):
        logger.info("[Core] cache hit -> synthesis")
        return "to_synthesis"
    return "to_search"


def route_after_parallel_search(state: AgentState) -> str:
    judge_sufficient = state.get("judge_sufficient", True)
    web_search_queries = state.get("web_search_queries", [])
    web_sub_queries = state.get("web_sub_queries", [])
    retry_count = state.get("retry_count", 0)

    if web_sub_queries:
        if not judge_sufficient:
            logger.info("[Core] web_sub_queries already searched -> synthesis")
        return "to_synthesis"

    if judge_sufficient:
        logger.info("[Core] judge sufficient -> synthesis")
        return "to_synthesis"

    if web_search_queries:
        if retry_count < settings.max_retries:
            logger.info(f"[Core] RAG insufficient, retry {retry_count + 1}/{settings.max_retries}")
            return "to_rewrite_rag"
        logger.warning(f"[Core] RAG retries exhausted ({retry_count}/{settings.max_retries}) -> web_fallback")
        return "to_web_fallback"

    return "to_synthesis"


def create_graph():
    workflow = StateGraph(AgentState)

    workflow.add_node("safety_node", safety_node)
    workflow.add_node("router_node", router_node)
    workflow.add_node("direct_answer_node", direct_answer_node)
    workflow.add_node("chat_node", chat_node)
    workflow.add_node("analyze_test_node", analyze_test_node)
    workflow.add_node("cache_lookup_node", cache_lookup_node)
    workflow.add_node("parallel_search_node", parallel_search_node)
    workflow.add_node("rewrite_and_retry_rag_node", rewrite_and_retry_rag_node)
    workflow.add_node("web_fallback_node", web_fallback_node)
    workflow.add_node("synthesis_node", synthesis_node)
    workflow.add_node("fetch_postgres_node", fetch_postgres_node)
    workflow.set_entry_point("safety_node")

    workflow.add_conditional_edges(
        "safety_node",
        route_after_safety,
        {"to_direct": "direct_answer_node", "to_router": "router_node"},
    )

    workflow.add_conditional_edges(
        "router_node",
        route_after_router,
        {
            "to_direct": "direct_answer_node",
            "to_chat": "chat_node",
            "to_analyze_test": "analyze_test_node",
            "to_search": "cache_lookup_node",
            "to_postgres": "fetch_postgres_node",
        },
    )

    workflow.add_conditional_edges(
        "analyze_test_node",
        route_after_test_analysis,
        {"to_direct": "direct_answer_node", "to_search": "cache_lookup_node"},
    )

    workflow.add_conditional_edges(
        "cache_lookup_node",
        route_after_cache_lookup,
        {"to_synthesis": "synthesis_node", "to_search": "parallel_search_node"},
    )

    workflow.add_conditional_edges(
        "parallel_search_node",
        route_after_parallel_search,
        {
            "to_synthesis": "synthesis_node",
            "to_rewrite_rag": "rewrite_and_retry_rag_node",
            "to_web_fallback": "web_fallback_node",
        },
    )

    workflow.add_edge("rewrite_and_retry_rag_node", "parallel_search_node")
    workflow.add_edge("web_fallback_node", "synthesis_node")
    workflow.add_edge("fetch_postgres_node", "synthesis_node")
    workflow.add_edge("direct_answer_node", END)
    workflow.add_edge("chat_node", END)
    workflow.add_edge("synthesis_node", END)

    compiled = workflow.compile()
    logger.info("[Graph] compiled")
    return compiled


app_graph = create_graph()
