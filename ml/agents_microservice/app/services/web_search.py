import asyncio
import re
from typing import Any, Dict, List
from urllib.parse import urljoin, urlparse

import aiohttp
from bs4 import BeautifulSoup
from langchain_core.messages import HumanMessage, SystemMessage

from app.config import settings
from app.graph.prompts import WEB_REWRITE_SYSTEM_PROMPT
from app.logger import logger
from app.services.evidence_store import tokenize as _stem_tokens

try:
    from ddgs import DDGS
except ImportError:
    try:
        from duckduckgo_search import DDGS
        logger.warning("[WebSearch] deprecated duckduckgo_search installed, prefer ddgs")
    except ImportError:
        logger.error("[WebSearch] ddgs package not installed")
        DDGS = None

_FETCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,be;q=0.8,en;q=0.7",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_NOISE_PATH_HINTS = (
    "media", "news", "gallery", "review", "panorama", "photo", "video",
    "contact", "feedback", "vacancy", "afisha", "blog", "press",
    "faculty-is-proud", "council", "commission", "innovation", "ideological",
    "partnerskaya", "partner", "pdf", ".pdf",
)

_SPECIALTY_PATH_HINTS = (
    "catalog", "discipline", "speciality", "specialty", "enrollee",
    "educational-process", "program", "kafedra", "node",
)

_EN_RU_STEMS = {
    "applied": {"прикладн"},
    "computer": {"компьютерн", "вычислительн"},
    "science": {"наук"},
    "informatics": {"информатик"},
    "information": {"информац", "информатик"},
    "mathematics": {"математик", "матем"},
    "math": {"математик"},
    "cybersecurity": {"кибербезопасн", "безопасн", "кибер"},
    "security": {"безопасн", "защит"},
    "data": {"данн"},
    "analysis": {"анализ"},
    "intelligent": {"интеллектуальн", "интеллект"},
    "systems": {"систем"},
    "system": {"систем"},
    "bioinformatics": {"биоинформатик"},
    "physics": {"физик"},
    "radio": {"радио"},
    "engineering": {"инженер", "техн"},
    "software": {"программн", "обеспечен"},
    "programming": {"программирован"},
    "network": {"сетев", "сет"},
    "discipline": {"дисциплин"},
    "disciplines": {"дисциплин"},
    "academic": {"учебн", "академическ"},
    "profiling": {"профил", "профилизац"},
    "economics": {"экономик", "эконом"},
}


def _get_router_llm():
    from app.graph.llm import router_llm
    return router_llm


async def _rewrite_search_query(original_query: str, failed_attempts: list[str]) -> str | None:
    failed_text = "\n".join(f"- {q}" for q in failed_attempts)
    user_message = (
        f"Исходный запрос: {original_query}\n\n"
        f"Неудачные попытки (дали 0 результатов):\n{failed_text}"
    )

    try:
        llm = _get_router_llm()
        response = await llm.ainvoke([
            SystemMessage(content=WEB_REWRITE_SYSTEM_PROMPT),
            HumanMessage(content=user_message),
        ])
        new_query = response.content.strip().replace('"', "").replace("'", "")
        logger.info(f"[WebSearch] rewrite: {original_query!r} -> {new_query!r}")
        return new_query
    except Exception as e:
        logger.error(f"[WebSearch] rewrite error: {e}")
        return None


def _search_sync(query: str) -> List[Dict[str, Any]]:
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=20))
        logger.debug(f"[WebSearch] ddg returned {len(results)} results")
        return results
    except Exception as e:
        logger.error(f"[WebSearch] ddg error: {e}")
        return []


async def search_web(
    query: str,
    use_domain_filter: bool = True,
) -> List[Dict[str, Any]]:
    if not settings.use_web_fallback or DDGS is None:
        return []

    accumulated: list[dict] = []
    seen_urls: set[str] = set()
    failed_queries: list[str] = []
    current_query = query
    max_attempts = getattr(settings, "web_max_retries", 3)

    for attempt in range(1, max_attempts + 1):
        search_query = f"{current_query} site:.by" if use_domain_filter else current_query
        logger.info(f"[WebSearch] attempt {attempt}/{max_attempts}: {search_query!r}")

        try:
            loop = asyncio.get_running_loop()
            raw = await asyncio.wait_for(
                loop.run_in_executor(None, _search_sync, search_query),
                timeout=settings.web_timeout_seconds,
            )
        except asyncio.TimeoutError:
            logger.error(f"[WebSearch] attempt {attempt} timed out ({settings.web_timeout_seconds}s)")
            raw = []
        except Exception as e:
            logger.error(f"[WebSearch] attempt {attempt} failed: {e}", exc_info=True)
            raw = []

        new_count = 0
        for r in raw:
            url = r.get("href", "").lower()
            title = r.get("title", "")
            body = r.get("body", "")

            if use_domain_filter and not any(d in url for d in settings.allowed_domains):
                continue

            if url and url not in seen_urls:
                seen_urls.add(url)
                accumulated.append({"title": title, "url": url, "content": body})
                new_count += 1

        logger.info(f"[WebSearch] attempt {attempt}: +{new_count} (total={len(accumulated)})")

        if attempt < max_attempts:
            failed_queries.append(current_query)
            new_q = await _rewrite_search_query(query, failed_queries)
            if new_q and new_q != current_query:
                current_query = new_q

    return accumulated


async def search_web_fallback(query: str) -> List[Dict[str, Any]]:
    return await search_web(query, use_domain_filter=True)


def _html_to_chunks(html: str, min_len: int = 80) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript", "iframe", "button"]):
        tag.decompose()

    max_chunk = settings.deep_fetch_max_chunk_chars
    chunks: list[str] = []

    for tag in soup.find_all(["p", "li", "td", "h2", "h3", "h4", "div", "span"]):
        text = tag.get_text(separator=" ", strip=True)
        if len(text) < min_len or len(text) > max_chunk * 6:
            continue

        if len(text) <= max_chunk:
            chunks.append(text)
        else:
            sentences = re.split(r"(?<=[.!?»])\s+", text)
            current = ""
            for s in sentences:
                if len(current) + len(s) + 1 <= max_chunk:
                    current = (current + " " + s).strip()
                else:
                    if len(current) >= min_len:
                        chunks.append(current)
                    current = s
            if len(current) >= min_len:
                chunks.append(current)

    seen: set[str] = set()
    result: list[str] = []
    for c in chunks:
        if c not in seen:
            seen.add(c)
            result.append(c)
    return result


def _score_chunk(chunk: str, query_tokens: set[str]) -> float:
    if not query_tokens:
        return 0.0
    chunk_stems = _stem_tokens(chunk)
    matched = sum(
        1 for qt in query_tokens
        if any(cs.startswith(qt) or qt.startswith(cs) for cs in chunk_stems)
    )
    return matched / len(query_tokens)


def _slug_query_match(path_low: str, query_tokens: set[str]) -> float:
    if not query_tokens:
        return 0.0

    words = [w for w in re.split(r"[/_\-]", path_low) if w]
    slug_ru_stems: set[str] = set()
    for w in words:
        slug_ru_stems |= _EN_RU_STEMS.get(w, set())

    if "computer" in words and "science" in words:
        slug_ru_stems |= {"информатик", "компьютерн"}

    if not slug_ru_stems:
        return 0.0

    translatable_query = {
        qt
        for qt in query_tokens
        if any(
            qt.startswith(rs) or rs.startswith(qt)
            for ru in _EN_RU_STEMS.values()
            for rs in ru
        )
    }
    if not translatable_query:
        return 0.0

    covered = sum(
        1
        for qt in translatable_query
        if any(qt.startswith(rs) or rs.startswith(qt) for rs in slug_ru_stems)
    )
    return covered / len(translatable_query)


def _score_and_rank_links(
    html: str,
    base_url: str,
    query_tokens: set[str],
) -> list[tuple[str, float, float]]:
    soup = BeautifulSoup(html, "html.parser")
    base_parsed = urlparse(base_url)
    base_domain = base_parsed.netloc
    base_path = base_parsed.path.rstrip("/")

    seen: set[str] = set()
    scored: list[tuple[str, float, float]] = []

    for a in soup.find_all("a", href=True):
        href = a.get("href", "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue

        full_url = urljoin(base_url, href).split("#")[0]
        parsed = urlparse(full_url)
        if parsed.netloc != base_domain or full_url in seen:
            continue

        link_path = parsed.path.rstrip("/")
        if link_path == base_path:
            continue

        seen.add(full_url)
        link_text = a.get_text(strip=True).lower()
        path_low = parsed.path.lower()
        path_words = re.split(r"[/_\-]", path_low)
        combined_stems = _stem_tokens(" ".join([link_text] + path_words))

        lexical = (
            sum(
                1
                for qt in query_tokens
                if any(cs.startswith(qt) or qt.startswith(cs) for cs in combined_stems)
            )
            / max(len(query_tokens), 1)
        )

        is_child = bool(base_path) and link_path.startswith(base_path + "/")
        depth_bonus = 0.5 if is_child else 0.0
        is_specialty = any(h in path_low for h in _SPECIALTY_PATH_HINTS)
        specialty_bonus = 0.4 if is_specialty else 0.0
        slug_match = _slug_query_match(path_low, query_tokens)
        slug_bonus = 1.5 * slug_match
        is_noise = any(h in path_low for h in _NOISE_PATH_HINTS)
        noise_penalty = 1.0 if is_noise else 0.0

        score = lexical + depth_bonus + specialty_bonus + slug_bonus - noise_penalty
        keep = ((score > 0) or is_child or is_specialty or slug_match > 0) and not is_noise
        if keep:
            scored.append((full_url, score, slug_match))

    scored.sort(key=lambda x: x[1], reverse=True)
    return scored


async def fetch_and_extract_relevant(url: str, query: str) -> str | None:
    top_n = settings.deep_fetch_top_chunks
    connect_to = getattr(settings, "deep_fetch_connect_timeout", 6)
    read_to = getattr(settings, "deep_fetch_read_timeout", 20)
    retries = getattr(settings, "deep_fetch_retries", 2)
    query_tokens = _stem_tokens(query)

    async def _fetch_html(target_url: str) -> str | None:
        last_err = None
        for attempt in range(1, retries + 1):
            try:
                connector = aiohttp.TCPConnector(ssl=False, limit_per_host=2)
                timeout = aiohttp.ClientTimeout(
                    total=connect_to + read_to,
                    connect=connect_to,
                    sock_read=read_to,
                )
                async with aiohttp.ClientSession(
                    headers=_FETCH_HEADERS,
                    connector=connector,
                    timeout=timeout,
                ) as session:
                    async with session.get(target_url, allow_redirects=True) as resp:
                        if resp.status != 200:
                            logger.warning(f"[DeepFetch] {target_url[:60]} HTTP {resp.status}")
                            return None
                        return await resp.text(errors="ignore")
            except asyncio.TimeoutError:
                last_err = "timeout"
                if attempt < retries:
                    await asyncio.sleep(0.5 * attempt)
                    continue
            except Exception as e:
                last_err = str(e)
                if attempt < retries:
                    await asyncio.sleep(0.3 * attempt)
                    continue
        logger.warning(f"[DeepFetch] failed {target_url[:60]} ({last_err})")
        return None

    html = await _fetch_html(url)
    if not html:
        return None

    all_chunks: list[tuple[str, float]] = []
    main_chunks = _html_to_chunks(html)
    for c in main_chunks:
        all_chunks.append((c, _score_chunk(c, query_tokens)))

    best_main_score = max((s for _, s in all_chunks), default=0.0)
    main_scored = list(all_chunks)
    logger.info(f"[DeepFetch] main {url[:60]}: chunks={len(main_chunks)} best={best_main_score:.2f}")

    max_depth = getattr(settings, "deep_fetch_max_depth", 1)
    per_level = settings.deep_fetch_max_followed_pages
    max_total = getattr(settings, "deep_fetch_max_total_pages", 12)
    good_enough = getattr(settings, "deep_fetch_good_enough_score", 0.5)
    slug_target = getattr(settings, "deep_fetch_slug_target_score", 0.5)

    visited: set[str] = {url.split("#")[0].rstrip("/")}
    frontier: list[tuple[float, float, int, str]] = []

    def _enqueue(parent_html: str, parent_url: str, depth: int) -> None:
        if depth > max_depth:
            return
        ranked = _score_and_rank_links(parent_html, parent_url, query_tokens)
        added = 0
        for u, link_score, slug_m in ranked:
            key = u.split("#")[0].rstrip("/")
            if key in visited:
                continue
            visited.add(key)
            frontier.append((link_score, slug_m, depth, u))
            added += 1
            if added >= per_level:
                break

    pages_fetched = 0
    found_good = False

    if settings.deep_fetch_follow_links and best_main_score < good_enough:
        _enqueue(html, url, 1)

        while frontier and pages_fetched < max_total and not found_good:
            frontier.sort(key=lambda x: x[0], reverse=True)
            batch = frontier[:per_level]
            frontier = frontier[per_level:]

            batch_urls = [u for _, _, _, u in batch]
            sub_htmls = await asyncio.gather(*[_fetch_html(u) for u in batch_urls], return_exceptions=True)
            pages_fetched += len(batch_urls)

            for (_, slug_m, depth, sub_url), sub_html in zip(batch, sub_htmls):
                if isinstance(sub_html, Exception) or not sub_html:
                    continue
                sub_chunks = _html_to_chunks(sub_html)
                sub_best = 0.0
                is_target = slug_m >= slug_target
                floor = (0.5 + 0.5 * slug_m) if is_target else 0.0
                for c in sub_chunks:
                    s = max(_score_chunk(c, query_tokens), floor)
                    all_chunks.append((c, s))
                    sub_best = max(sub_best, s)
                logger.info(f"[DeepFetch] depth={depth} {sub_url[:60]}: chunks={len(sub_chunks)} best={sub_best:.2f}")
                if is_target or sub_best >= good_enough:
                    found_good = True
                elif depth < max_depth and pages_fetched < max_total:
                    _enqueue(sub_html, sub_url, depth + 1)

    main_reserved = max(1, top_n // 2 + 1)
    main_scored.sort(key=lambda x: x[1], reverse=True)
    chosen: list[str] = []
    seen_chunks: set[str] = set()

    for c, s in main_scored[:main_reserved]:
        if s > 0 and c not in seen_chunks:
            seen_chunks.add(c)
            chosen.append(c)

    all_chunks.sort(key=lambda x: x[1], reverse=True)
    for c, s in all_chunks:
        if len(chosen) >= top_n:
            break
        if s > 0 and c not in seen_chunks:
            seen_chunks.add(c)
            chosen.append(c)

    if not chosen:
        chosen = [c for c, _ in main_scored[:top_n]] or [c for c, _ in all_chunks[:top_n]]
    if not chosen:
        return None

    result = "\n\n".join(chosen)
    logger.info(f"[DeepFetch] extracted chunks={len(chosen)} chars={len(result)}")
    return result
