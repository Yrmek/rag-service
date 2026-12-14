import asyncio
import datetime
import json

from langchain_core.callbacks import adispatch_custom_event
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.runnables import RunnableConfig

from app.config import settings
from app.graph.llm import rag_llm, router_llm
from app.graph.prompts import (
    DECOMPOSE_CLASSIFY_SYSTEM_PROMPT,
    FALLBACK_NO_RESULTS_MESSAGE,
    INJECTION_PATTERNS,
    INJECTION_RESPONSE,
    JUDGE_SYSTEM_PROMPT,
    REWRITE_SYSTEM_PROMPT,
    ROUTER_SYSTEM_PROMPT,
    SENSITIVE_RESPONSE,
    SENSITIVE_TOPICS,
    SYNTHESIS_SYSTEM_PROMPT,
    SYNTHESIS_USER_PROMPT_TEMPLATE,
    TEST_ANALYSIS_SYSTEM_PROMPT,
    WEB_PRIORITY_SYSTEM_PROMPT,
)
from app.logger import logger
from app.schemas import (
    AgentState,
    DecomposeClassifyOutput,
    RouterOutput,
    TestAnalysisOutput,
)
from app.services.evidence_store import _score as _ev_score
from app.services.evidence_store import evidence_store, tokenize
from app.services.postgres import fetch_admission_scores_context
from app.services.vector_store import similarity_search_with_score
from app.services.web_search import fetch_and_extract_relevant, search_web


async def safety_node(state: AgentState) -> dict:
    query = state["current_query"].lower()

    if any(topic in query for topic in SENSITIVE_TOPICS):
        logger.warning(f"[Safety] sensitive topic: {query[:60]!r}")
        return {"route": "direct_answer", "direct_response": SENSITIVE_RESPONSE, "rewritten_query": ""}

    if any(pattern in query for pattern in INJECTION_PATTERNS):
        logger.warning(f"[Safety] prompt injection pattern: {query[:60]!r}")
        return {"route": "direct_answer", "direct_response": INJECTION_RESPONSE, "rewritten_query": ""}

    return {}


async def _decompose_and_classify(query: str) -> tuple[list[str], list[str]]:
    prompt = f"{DECOMPOSE_CLASSIFY_SYSTEM_PROMPT}\n\nЗапрос: {query}"

    try:
        parser = JsonOutputParser(pydantic_object=DecomposeClassifyOutput)
        result_dict = await (router_llm | parser).ainvoke(prompt)
        result = DecomposeClassifyOutput(**result_dict)

        rag_qs = [sq.query for sq in result.sub_queries if sq.target == "rag"]
        web_qs = [sq.query for sq in result.sub_queries if sq.target == "web"]

        if not rag_qs and not web_qs:
            return [query], []

        logger.info(f"[Decompose] rag={rag_qs} web={web_qs}")
        return rag_qs, web_qs

    except Exception as e:
        logger.warning(f"[Decompose] failed ({e}), falling back to single RAG query")
        return [query], []


async def router_node(state: AgentState) -> dict:
    current_query = state["current_query"]
    messages = state.get("messages", [])

    if state.get("test_results"):
        logger.info("[Router] test_results present -> analyze_test")
        return {
            "route": "analyze_test",
            "rewritten_query": current_query,
            "original_query": current_query,
            "direct_response": "",
            "rag_sub_queries": [],
            "web_sub_queries": [],
        }

    history_text = (
        "\n".join(f"{m.type}: {m.content}" for m in messages[-4:])
        if messages
        else "Нет истории"
    )

    filled_prompt = (
        ROUTER_SYSTEM_PROMPT
        .replace("{history}", history_text)
        .replace("{query}", current_query)
    )

    parser = JsonOutputParser(pydantic_object=RouterOutput)
    chain = router_llm | parser

    try:
        result_dict = await chain.ainvoke(
            f"{filled_prompt}\n\nОБЯЗАТЕЛЬНЫЙ ФОРМАТ ОТВЕТА:\n{parser.get_format_instructions()}"
        )
        route_result = RouterOutput(**result_dict)
    except Exception as e:
        logger.error(f"[Router] JSON parse error: {e}, falling back to rag")
        route_result = RouterOutput(route="rag", rewritten_query=current_query, direct_response="")

    logger.info(f"[Router] route={route_result.route!r} rewritten={route_result.rewritten_query[:60]!r}")

    if route_result.route in ("direct_answer", "chat"):
        return {
            "route": route_result.route,
            "rewritten_query": "",
            "original_query": current_query,
            "direct_response": route_result.direct_response,
            "rag_sub_queries": [],
            "web_sub_queries": [],
            "target_year": route_result.target_year,
            "target_specialty": route_result.target_specialty,
        }

    rewritten = route_result.rewritten_query or current_query
    rag_sub_queries, web_sub_queries = await _decompose_and_classify(rewritten)

    return {
        "route": route_result.route,
        "rewritten_query": rewritten,
        "original_query": current_query,
        "direct_response": "",
        "rag_sub_queries": rag_sub_queries,
        "web_sub_queries": web_sub_queries,
        "target_year": route_result.target_year,
        "target_specialty": route_result.target_specialty,
    }


async def direct_answer_node(state: AgentState) -> dict:
    direct_resp = state["direct_response"]
    logger.info(f"[DirectAnswer] len={len(direct_resp)}")
    return {"messages": [AIMessage(content=direct_resp)]}


async def chat_node(state: AgentState) -> dict:
    direct_resp = state.get("direct_response", "")
    logger.info(f"[Chat] len={len(direct_resp)}")
    return {"messages": [AIMessage(content=direct_resp)]}


async def analyze_test_node(state: AgentState) -> dict:
    test_results = state.get("test_results") or {}
    logger.info(f"[TestAnalysis] payload={test_results}")

    parser = JsonOutputParser(pydantic_object=TestAnalysisOutput)
    prompt = (
        f"{TEST_ANALYSIS_SYSTEM_PROMPT}\n\n"
        f"ФОРМАТ ОТВЕТА:\n{parser.get_format_instructions()}\n\n"
        f"Данные теста: {json.dumps(test_results, ensure_ascii=False)}"
    )

    try:
        result_dict = await (router_llm | parser).ainvoke(prompt)
        result = TestAnalysisOutput(**result_dict)

        logger.info(
            f"[TestAnalysis] {result.recommended_specialty} @ {result.recommended_faculty} "
            f"rfikt={result.is_rfikt_specialty} query={result.search_query!r}"
        )

        rag_sub = [result.search_query] if result.is_rfikt_specialty else []
        web_sub = [] if result.is_rfikt_specialty else [result.search_query]

        return {
            "rfikt_match": result.is_rfikt_specialty,
            "test_recommendation": result.explanation,
            "rewritten_query": result.search_query,
            "original_query": state.get("original_query") or state["current_query"],
            "rag_sub_queries": rag_sub,
            "web_sub_queries": web_sub,
            "skip_by_filter": False,
            "retry_count": 0,
            "attempts": [],
            "best_result": {"docs": [], "score": 0.0, "query": "", "coverage": 0.0},
            "web_results": [],
            "used_web_fallback": False,
            "sub_query_coverage": 0.0,
            "web_search_queries": [],
            "judge_sufficient": False,
            "judge_partial": None,
        }

    except Exception as e:
        logger.error(f"[TestAnalysis] failed: {e}", exc_info=True)
        fallback_msg = "Не удалось обработать результаты теста. Опиши свои интересы — помогу с выбором!"
        return {
            "route": "direct_answer",
            "direct_response": fallback_msg,
            "rfikt_match": None,
            "test_recommendation": "",
            "rag_sub_queries": [],
            "web_sub_queries": [],
        }


def _merge_rag_results(sub_queries: list[str], all_results_nested) -> dict:
    seen_contents: dict[str, float] = {}
    seen_docs: dict[str, object] = {}
    max_score = 0.0

    for sub_q, results in zip(sub_queries, all_results_nested):
        if isinstance(results, Exception):
            logger.warning(f"[MergeRAG] search failed for {sub_q!r}: {results}")
            continue
        for doc, similarity in results:
            content = doc.page_content
            if content not in seen_contents or similarity > seen_contents[content]:
                seen_contents[content] = similarity
                seen_docs[content] = doc
            if similarity > max_score:
                max_score = similarity

    sorted_contents = sorted(seen_contents.keys(), key=lambda c: seen_contents[c], reverse=True)
    valid_docs = [seen_docs[c] for c in sorted_contents[: settings.rag_k]]

    logger.info(f"[MergeRAG] docs={len(valid_docs)} max_score={max_score:.4f}")
    return {"docs": valid_docs, "score": max_score, "query": "", "coverage": 0.0}


class _SimpleDoc:
    def __init__(self, text: str, metadata: dict | None = None):
        self.page_content = text
        self.metadata = metadata or {}


async def cache_lookup_node(state: AgentState) -> dict:
    sid = state.get("session_id", "")
    if not settings.evidence_store_enabled or not sid:
        return {"served_from_cache": False}

    rag_qs = state.get("rag_sub_queries", [])
    web_qs = state.get("web_sub_queries", [])
    original = state.get("original_query") or state.get("current_query", "")
    queries = (rag_qs or []) + (web_qs or []) or [original]

    top_k = settings.evidence_top_k
    seen_keys: set[str] = set()
    pooled: list[dict] = []
    for q in queries:
        for ch in evidence_store.retrieve(sid, q, top_k=top_k):
            if ch["_key"] in seen_keys:
                continue
            seen_keys.add(ch["_key"])
            pooled.append(ch)

    best = evidence_store.best_score(sid, original)
    logger.info(f"[Cache] session={sid} chunks={len(pooled)} best_score={best:.2f}")

    if best < settings.evidence_min_score or not pooled:
        return {"served_from_cache": False, "evidence_coverage": best}

    docs = [_SimpleDoc(c["text"]) for c in pooled]
    judge_query = state.get("rewritten_query") or original
    judge = await _llm_judge(judge_query, docs)

    if judge["sufficient"]:
        logger.info("[Cache] hit, skipping search")
        query_tokens = tokenize(original)
        evidence_index = [
            {
                "url": c["url"],
                "source": c["source"],
                "score": round(_ev_score(c["text"], query_tokens), 2),
            }
            for c in pooled
        ]
        return {
            "served_from_cache": True,
            "judge_sufficient": True,
            "evidence_coverage": best,
            "evidence_index": evidence_index,
            "best_result": {"docs": docs, "score": best, "query": original, "coverage": best},
            "web_results": [
                {"title": "", "url": c["url"], "content": c["text"]}
                for c in pooled
                if c["source"] == "web"
            ],
        }

    uncovered = judge.get("uncovered_topics") or rag_qs
    logger.info(f"[Cache] partial hit, remaining={uncovered}")

    return {
        "served_from_cache": False,
        "evidence_coverage": best,
        "rag_sub_queries": uncovered if rag_qs else rag_qs,
    }


def _persist_evidence(session_id: str, rag_result: dict, web_raw: list[dict]) -> None:
    if not settings.evidence_store_enabled or not session_id:
        return
    try:
        chunks: list[dict] = []
        for d in (rag_result or {}).get("docs", []) or []:
            txt = getattr(d, "page_content", "") or ""
            if txt.strip():
                chunks.append({"text": txt, "url": "rag://chroma", "source": "rag", "topic": None})
        for r in web_raw or []:
            content = r.get("content", "") or ""
            url = r.get("url", "")
            if content.strip():
                chunks.append({"text": content, "url": url, "source": "web", "topic": None})
            if url:
                evidence_store.mark_url_fetched(session_id, url)
        if chunks:
            evidence_store.add(session_id, chunks)
    except Exception as e:
        logger.warning(f"[Evidence] failed to store chunks: {e}")


async def parallel_search_node(state: AgentState) -> dict:
    rag_qs = state.get("rag_sub_queries", [])
    web_qs = state.get("web_sub_queries", [])
    original = state.get("original_query") or state.get("current_query", "")
    skip_by = state.get("skip_by_filter", False)

    logger.info(f"[ParallelSearch] rag={len(rag_qs)} web={len(web_qs)}")

    async def _do_rag() -> dict:
        if not rag_qs:
            return {"docs": [], "score": 0.0, "query": "", "coverage": 0.0}
        tasks = [similarity_search_with_score(q, k=settings.rag_k) for q in rag_qs]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        return _merge_rag_results(rag_qs, results)

    async def _do_web() -> list[dict]:
        if not web_qs:
            return []
        tasks = [search_web(q, use_domain_filter=not skip_by) for q in web_qs]
        all_raw = await asyncio.gather(*tasks, return_exceptions=True)
        merged: list[dict] = []
        seen: set[str] = set()

        for r in all_raw:
            if isinstance(r, Exception):
                logger.error(f"[ParallelSearch/Web] error: {r}")
                continue
            for item in r:
                if item["url"] not in seen:
                    seen.add(item["url"])
                    merged.append(item)

        if merged:
            core_domains = settings.official_domains
            priority = [r for r in merged if any(d in r["url"] for d in core_domains)]
            others = [r for r in merged if not any(d in r["url"] for d in core_domains)]
            merged = priority + others
        return merged

    rag_result, web_raw = await asyncio.gather(_do_rag(), _do_web())
    logger.info(f"[ParallelSearch] rag_score={rag_result['score']:.4f} web_raw={len(web_raw)}")

    if web_raw:
        priority_indices = await _select_priority_urls(original, web_raw)
        priority_urls = {web_raw[i]["url"] for i in priority_indices if i < len(web_raw)}
        web_raw = await _deep_fetch_results(original, web_raw, priority_urls)

    _persist_evidence(state.get("session_id", ""), rag_result, web_raw)
    judge_result = {"sufficient": True, "partial": False, "uncovered_topics": []}
    web_search_queries: list[str] = []

    if rag_qs:
        score = rag_result["score"]
        if score >= settings.similarity_threshold:
            judge_query = state.get("rewritten_query") or original
            judge_result = await _llm_judge(judge_query, rag_result["docs"])

            if not judge_result["sufficient"]:
                uncovered = judge_result.get("uncovered_topics") or []
                if len(uncovered) > settings.judge_max_uncovered_topics:
                    logger.warning(
                        f"[ParallelSearch] judge returned {len(uncovered)} topics "
                        f"(limit {settings.judge_max_uncovered_topics}), using rag_qs"
                    )
                    uncovered = rag_qs
                web_search_queries = uncovered or rag_qs
        else:
            web_search_queries = rag_qs
            judge_result["sufficient"] = False
            logger.warning(
                f"[ParallelSearch] rag_score={score:.4f} < {settings.similarity_threshold}, "
                f"fallback={web_search_queries}"
            )

    return {
        "best_result": rag_result,
        "web_results": web_raw,
        "used_web_fallback": bool(web_raw),
        "original_query": original,
        "judge_sufficient": judge_result["sufficient"],
        "judge_partial": judge_result.get("partial", False),
        "web_search_queries": web_search_queries,
        "attempts": [],
        "sub_query_coverage": rag_result.get("coverage", 0.0),
    }


async def rewrite_and_retry_rag_node(state: AgentState) -> dict:
    base_query = state.get("rewritten_query") or state.get("original_query", "")
    rag_qs = state.get("rag_sub_queries", [])
    retry_count = state.get("retry_count", 0)

    logger.info(f"[RAGRetry] attempt={retry_count + 1}/{settings.max_retries} queries={rag_qs}")

    new_qs: list[str] = []
    for q in rag_qs:
        prompt = (
            f"{REWRITE_SYSTEM_PROMPT}\n\n"
            f"Оригинальный вопрос: {base_query}\n"
            f"Неудачный поисковый запрос: {q}\n"
            f"Сгенерируй принципиально другой вариант запроса для поиска по базе знаний."
        )
        try:
            resp = await router_llm.ainvoke([HumanMessage(content=prompt)])
            new_q = resp.content.strip().replace('"', "").replace("'", "")
            new_qs.append(new_q if new_q else q)
            logger.info(f"[RAGRetry] {q!r} -> {new_q!r}")
        except Exception as e:
            logger.warning(f"[RAGRetry] rewrite failed for {q!r}: {e}")
            new_qs.append(q)

    return {
        "rag_sub_queries": new_qs,
        "retry_count": retry_count + 1,
        "judge_sufficient": False,
    }


async def _llm_judge(original_query: str, docs: list) -> dict:
    if not docs:
        return {"sufficient": False, "partial": False, "uncovered_topics": [original_query]}

    docs_text = "\n---\n".join(d.page_content[:300] for d in docs[:3])
    prompt = (
        f"{JUDGE_SYSTEM_PROMPT}\n\n"
        f"Вопрос пользователя: {original_query}\n\n"
        f"Найденные документы:\n{docs_text}"
    )

    try:
        result = await (router_llm | JsonOutputParser()).ainvoke(prompt)
        sufficient = bool(result.get("sufficient", False))
        partial = bool(result.get("partial", False))
        uncovered = [
            t.strip()
            for t in result.get("uncovered_topics", [])
            if isinstance(t, str) and 3 <= len(t.strip()) <= 100
        ]
        logger.info(f"[Judge] sufficient={sufficient} partial={partial} uncovered={uncovered}")
        return {"sufficient": sufficient, "partial": partial, "uncovered_topics": uncovered}
    except Exception as e:
        logger.error(f"[Judge] failed: {e}, defaulting to sufficient=True")
        return {"sufficient": True, "partial": False, "uncovered_topics": []}


async def _select_priority_urls(query: str, results: list[dict]) -> set[int]:
    indices: set[int] = set()
    core_domains = settings.official_domains

    for i, r in enumerate(results):
        if any(d in r.get("url", "").lower() for d in core_domains):
            indices.add(i)

    results_text = "\n".join(
        f"[{i}] {r['title']} | {r['url']}\n   {r.get('content', '')[:150]}..."
        for i, r in enumerate(results)
    )

    try:
        result = await (router_llm | JsonOutputParser()).ainvoke([
            SystemMessage(content=WEB_PRIORITY_SYSTEM_PROMPT),
            HumanMessage(content=f"Запрос: {query}\n\nСтраницы:\n{results_text}"),
        ])
        for idx in result.get("priority", []):
            if isinstance(idx, int) and idx < len(results):
                indices.add(idx)
        logger.info(f"[Priority] selected={indices}")
    except Exception as e:
        logger.warning(f"[Priority] LLM selection failed: {e}, using domain heuristic {indices}")

    return indices


async def _deep_fetch_results(
    query: str,
    results: list[dict],
    priority_urls: set[str] | None = None,
) -> list[dict]:
    if not settings.deep_fetch_enabled:
        return results

    threshold = settings.deep_fetch_snippet_threshold
    if priority_urls is None:
        priority_urls = set()

    max_fetch = getattr(settings, "web_max_deep_fetch", 8)
    priority_indices = {i for i, r in enumerate(results) if r.get("url", "") in priority_urls}
    other_indices = [
        i
        for i, r in enumerate(results)
        if i not in priority_indices and len(r.get("content", "")) < threshold
    ]
    fetch_indices = sorted(priority_indices) + other_indices[: max(0, max_fetch - len(priority_indices))]
    needs_fetch = [i for i in fetch_indices if i < len(results)]

    if not needs_fetch:
        return results

    logger.info(f"[DeepFetch] fetching {len(needs_fetch)}/{len(results)} pages (priority={len(priority_indices)})")

    tasks = [fetch_and_extract_relevant(results[i]["url"], query) for i in needs_fetch]
    fetched = await asyncio.gather(*tasks, return_exceptions=True)

    enriched = list(results)
    for idx, content in zip(needs_fetch, fetched):
        url_short = enriched[idx]["url"][:60]
        if isinstance(content, Exception):
            logger.warning(f"[DeepFetch] error on {url_short}: {content}")
        elif content:
            enriched[idx] = dict(enriched[idx])
            enriched[idx]["content"] = content
        else:
            logger.warning(f"[DeepFetch] empty content: {url_short}")

    return enriched


async def web_fallback_node(state: AgentState) -> dict:
    logger.warning(
        f"[WebFallback] rag_score={state['best_result']['score']:.4f} "
        f"queries={state.get('web_search_queries', [])}"
    )

    search_queries = state.get("web_search_queries") or [state["original_query"]]
    tasks = [search_web(q, use_domain_filter=True) for q in search_queries]
    all_raw = await asyncio.gather(*tasks, return_exceptions=True)

    existing_urls = {r["url"] for r in state.get("web_results", [])}
    merged = list(state.get("web_results", []))

    for r in all_raw:
        if isinstance(r, Exception):
            continue
        for item in r:
            if item["url"] not in existing_urls:
                existing_urls.add(item["url"])
                merged.append(item)

    if merged:
        core_domains = settings.official_domains
        priority_first = [r for r in merged if any(d in r["url"] for d in core_domains)]
        others = [r for r in merged if not any(d in r["url"] for d in core_domains)]
        merged = priority_first + others

        priority_indices = await _select_priority_urls(state["original_query"], merged)
        priority_urls = {merged[i]["url"] for i in priority_indices if i < len(merged)}
        merged = await _deep_fetch_results(state["original_query"], merged, priority_urls)

    _persist_evidence(state.get("session_id", ""), {}, merged)

    existing = state.get("web_results", [])
    existing_urls = {r["url"] for r in existing}
    combined = list(existing)
    for r in merged:
        if r["url"] not in existing_urls:
            existing_urls.add(r["url"])
            combined.append(r)

    logger.info(f"[WebFallback] combined_results={len(combined)}")
    return {"used_web_fallback": True, "web_results": combined}


def _select_synthesis_sources(results: list[dict]) -> list[dict]:
    max_n = settings.web_max_synthesis
    if len(results) <= max_n:
        return results

    official = settings.official_domains
    priority = sorted(
        [r for r in results if any(d in r.get("url", "") for d in official)],
        key=lambda r: len(r.get("content", "")),
        reverse=True,
    )
    others = sorted(
        [r for r in results if not any(d in r.get("url", "") for d in official)],
        key=lambda r: len(r.get("content", "")),
        reverse=True,
    )
    return (priority + others)[:max_n]


async def synthesis_node(state: AgentState, config: RunnableConfig) -> dict:
    logger.info("[Synthesis] building final response")

    context_parts = []
    test_recommendation = state.get("test_recommendation", "")
    best_score = state["best_result"]["score"]

    if test_recommendation:
        context_parts.append(
            f"=== ПЕРСОНАЛИЗИРОВАННАЯ РЕКОМЕНДАЦИЯ ПО ТЕСТУ ===\n{test_recommendation}"
        )

    if best_score >= settings.similarity_threshold:
        db_docs = state["best_result"]["docs"]
        db_context = "\n\n---\n\n".join(doc.page_content for doc in db_docs)
        context_parts.append(f"=== ИНФОРМАЦИЯ ИЗ ВНУТРЕННЕЙ БАЗЫ ЗНАНИЙ ===\n{db_context}")
        logger.info(f"[Synthesis] db_docs={len(db_docs)} score={best_score:.4f}")

    raw_web = state.get("web_results", [])
    if raw_web:
        web_results = _select_synthesis_sources(raw_web)
        web_context_list = []
        sources_payload = []

        for idx, r in enumerate(web_results, start=1):
            sources_payload.append({
                "id": idx,
                "title": r.get("title", "Источник"),
                "url": r["url"],
                "type": "web",
            })
            web_context_list.append(
                f"[ID: {idx}] Источник: {r['url']}\nНазвание: {r['title']}\nТекст: {r['content']}"
            )

        web_context = "\n\n---\n\n".join(web_context_list)
        context_parts.append(f"=== ИНФОРМАЦИЯ ИЗ ВЕБ-РЕСУРСОВ ===\n{web_context}")
        logger.info(f"[Synthesis] web_sources={len(web_results)}/{len(raw_web)}")
        await adispatch_custom_event("sources", sources_payload, config=config)

    if not context_parts:
        logger.error(f"[Synthesis] no context found for {state['original_query']!r}")
        await _save_analytics(state, success=False)
        return {"messages": [AIMessage(content=FALLBACK_NO_RESULTS_MESSAGE)]}

    question = (
        state.get("rewritten_query")
        or state.get("original_query")
        or state.get("current_query", "")
    )

    system_context_content = SYNTHESIS_USER_PROMPT_TEMPLATE.format(
        context="\n\n\n".join(context_parts),
    )

    llm_messages = [SystemMessage(content=SYNTHESIS_SYSTEM_PROMPT)]
    state_messages = state.get("messages", [])
    if len(state_messages) > 1:
        llm_messages.extend(state_messages[:-1])
    llm_messages.append(SystemMessage(content=system_context_content))
    llm_messages.append(HumanMessage(content=question))

    try:
        response = await rag_llm.ainvoke(llm_messages, config={"tags": ["final_answer"]})
        logger.info(f"[Synthesis] response_len={len(response.content)}")
    except Exception as e:
        logger.error(f"[Synthesis] generation error: {e}", exc_info=True)
        response = AIMessage(content="Извините, произошла ошибка при обработке запроса.")

    await _save_analytics(state, success=True)
    return {"messages": [response]}


async def _save_analytics(state: AgentState, success: bool):
    entry = {
        "timestamp": datetime.datetime.now().isoformat(),
        "original_query": state.get("original_query", ""),
        "rewritten_query": state.get("rewritten_query", ""),
        "route": state.get("route", ""),
        "rag_sub_queries": state.get("rag_sub_queries", []),
        "web_sub_queries": state.get("web_sub_queries", []),
        "rag_score": float(state["best_result"]["score"]),
        "web_count": len(state.get("web_results", [])),
        "rfikt_match": state.get("rfikt_match"),
        "success": success,
    }
    try:
        with open("analytics.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        logger.error(f"[Analytics] {e}")


async def fetch_postgres_node(state: AgentState) -> dict:
    query = state.get("rewritten_query") or state.get("current_query", "")
    target_year = state.get("target_year")
    target_specialty = state.get("target_specialty")

    db_context = await fetch_admission_scores_context(target_year, target_specialty)

    return {
        "best_result": {
            "docs": [_SimpleDoc(db_context, {"source": "Официальная база данных приемной комиссии"})],
            "score": 1.0,
            "query": query,
            "coverage": 1.0,
        },
        "used_web_fallback": False,
        "judge_sufficient": True,
    }
