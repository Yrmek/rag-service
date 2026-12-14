import asyncio
import json
from fastapi import Request

from app.graph.core import app_graph as graph
from app.logger import logger
from app.schemas import ChatRequest

NODE_ACTION_MAP = {
    "router_node": "Анализирую запрос...",
    "cache_lookup_node": "Проверяю историю диалога...",
    "parallel_search_node": "Выполняю поиск по базе знаний...",
    "rewrite_and_retry_rag_node": "Уточняю параметры поиска...",
    "web_fallback_node": "Ищу дополнительные данные в интернете...",
    "synthesis_node": "Формирую итоговый ответ...",
    "analyze_test_node": "Анализирую результаты теста...",
}


async def stream_graph_response(request: Request, body: ChatRequest):
    session_id = body.session_id
    logger.info(f"[{session_id}] query={body.current_query!r} test_results={bool(body.test_results)}")

    initial_state = {
        "current_query": body.current_query,
        "messages": [{"role": m.role, "content": m.content} for m in body.chat_history],
        "test_results": body.test_results.model_dump() if body.test_results else None,
        "session_id": session_id,
        "original_query": "",
        "rewritten_query": "",
        "route": "",
        "direct_response": "",
        "rag_sub_queries": [],
        "web_sub_queries": [],
        "retry_count": 0,
        "attempts": [],
        "best_result": {"docs": [], "score": 0.0, "query": "", "coverage": 0.0},
        "web_results": [],
        "used_web_fallback": False,
        "sub_query_coverage": 0.0,
        "web_search_queries": [],
        "judge_sufficient": False,
        "judge_partial": None,
        "evidence_index": [],
        "evidence_coverage": 0.0,
        "served_from_cache": False,
        "rfikt_match": None,
        "test_recommendation": "",
        "skip_by_filter": False,
    }

    try:
        async for event in graph.astream_events(initial_state, version="v2"):
            if await request.is_disconnected():
                logger.warning(f"[{session_id}] client disconnected")
                break

            kind = event["event"]
            name = event.get("name")
            tags = event.get("tags", [])

            if kind == "on_custom_event" and name == "sources":
                sources_data = event.get("data", [])
                yield f"event: sources\ndata: {json.dumps(sources_data, ensure_ascii=False)}\n\n"

            if kind == "on_chain_start" and name in NODE_ACTION_MAP:
                action_text = NODE_ACTION_MAP[name]
                if name == "parallel_search_node":
                    node_input = event.get("data", {}).get("input", {})
                    if node_input.get("web_sub_queries"):
                        action_text = "Выполняю поиск в базе знаний и интернете..."
                yield f"event: action\ndata: {json.dumps({'status': action_text}, ensure_ascii=False)}\n\n"

            if kind == "on_chain_end" and name == "router_node":
                output = event["data"].get("output", {}) or {}
                if output.get("route"):
                    metadata = {
                        "route": output["route"],
                        "rewritten_query": output.get("rewritten_query", ""),
                        "rag_sub_queries": output.get("rag_sub_queries", []),
                        "web_sub_queries": output.get("web_sub_queries", []),
                    }
                    yield f"event: metadata\ndata: {json.dumps(metadata, ensure_ascii=False)}\n\n"
                    logger.info(
                        f"[{session_id}] route={output['route']} "
                        f"rag={output.get('rag_sub_queries')} web={output.get('web_sub_queries')}"
                    )

            elif kind == "on_chain_end" and name == "analyze_test_node":
                output = event["data"].get("output", {}) or {}
                if output.get("rfikt_match") is not None:
                    metadata = {
                        "route": "analyze_test",
                        "rfikt_match": output.get("rfikt_match"),
                        "rag_sub_queries": output.get("rag_sub_queries", []),
                        "web_sub_queries": output.get("web_sub_queries", []),
                        "recommendation": output.get("test_recommendation", ""),
                    }
                    yield f"event: metadata\ndata: {json.dumps(metadata, ensure_ascii=False)}\n\n"

            elif kind == "on_chain_end" and name == "parallel_search_node":
                output = event["data"].get("output", {}) or {}
                logger.info(
                    f"[{session_id}] parallel_search: "
                    f"rag_score={output.get('best_result', {}).get('score', 0):.4f} "
                    f"web={len(output.get('web_results', []))} "
                    f"judge_sufficient={output.get('judge_sufficient')}"
                )

            elif kind == "on_chain_end" and name == "web_fallback_node":
                output = event["data"].get("output", {}) or {}
                logger.info(f"[{session_id}] web_fallback: web={len(output.get('web_results', []))}")

            elif kind == "on_chain_end" and name in ("direct_answer_node", "chat_node"):
                output = event["data"].get("output", {}) or {}
                msgs = output.get("messages", [])
                if msgs:
                    try:
                        content = msgs[0].content
                        if content:
                            yield f"event: message\ndata: {json.dumps(content, ensure_ascii=False)}\n\n"
                    except (IndexError, AttributeError) as e:
                        logger.error(f"[{session_id}] {name} output error: {e}")

            elif kind == "on_chat_model_stream" and "final_answer" in tags:
                chunk = event["data"]["chunk"].content
                if chunk:
                    yield f"event: message\ndata: {json.dumps(chunk, ensure_ascii=False)}\n\n"

        logger.info(f"[{session_id}] stream finished")

    except asyncio.CancelledError:
        logger.warning(f"[{session_id}] stream cancelled")
        raise

    except Exception as e:
        logger.exception(f"[{session_id}] stream failed: {e}")
        yield f"event: error\ndata: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
