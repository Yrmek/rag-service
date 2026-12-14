import os
from typing import List, Tuple
from urllib.parse import urlparse

import chromadb
import requests
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from app.config import settings


class RemoteAPIEmbeddings(Embeddings):
    def __init__(self, url: str):
        self.url = url

    def _timeout(self, env_key: str, default: int = 10) -> int:
        try:
            return int(os.getenv(env_key, str(default)) or default)
        except (ValueError, TypeError):
            return default

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        response = requests.post(
            self.url,
            json={"input": texts},
            timeout=self._timeout("EMBED_DOC_TIMEOUT"),
        )
        response.raise_for_status()
        data = response.json()
        return [item["embedding"] for item in data["data"]]

    def embed_query(self, text: str) -> List[float]:
        response = requests.post(
            self.url,
            json={"input": [f"query: {text}"]},
            timeout=self._timeout("EMBED_TIMEOUT"),
        )
        response.raise_for_status()
        data = response.json()
        return data["data"][0]["embedding"]


_vector_store_instance = None
_retriever_instance = None


def get_vector_store() -> Chroma:
    global _vector_store_instance
    if _vector_store_instance is None:
        embeddings = RemoteAPIEmbeddings(url=settings.embedding_url)
        parsed_url = urlparse(settings.chroma_url)
        chroma_client = chromadb.HttpClient(
            host=parsed_url.hostname or "localhost",
            port=parsed_url.port or 8000,
        )
        _vector_store_instance = Chroma(
            client=chroma_client,
            collection_name=settings.chroma_collection_name,
            embedding_function=embeddings,
        )
    return _vector_store_instance


def get_retriever():
    global _retriever_instance
    if _retriever_instance is None:
        vector_store = get_vector_store()
        _retriever_instance = vector_store.as_retriever(
            search_type="mmr",
            search_kwargs={
                "k": settings.rag_k,
                "fetch_k": settings.rag_fetch_k,
                "lambda_mult": settings.rag_lambda_mult,
            },
        )
    return _retriever_instance


async def similarity_search_with_score(
    query: str,
    k: int | None = None,
) -> List[Tuple[Document, float]]:
    if k is None:
        k = settings.rag_k

    vector_store = get_vector_store()
    docs_with_distances = await vector_store.asimilarity_search_with_score(query, k=k)

    normalized_results = []
    for doc, distance in docs_with_distances:
        if settings.chroma_distance_metric == "cosine":
            similarity = max(0.0, 1.0 - distance)
        else:
            similarity = 1.0 / (1.0 + distance)
        normalized_results.append((doc, similarity))

    return normalized_results
