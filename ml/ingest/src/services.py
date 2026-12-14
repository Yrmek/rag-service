import logging
import os
import time

import chromadb
import requests
from dotenv import load_dotenv

load_dotenv()

CHROMA_HOST = os.getenv("CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.getenv("CHROMA_PORT", "8000"))
EMBEDDING_URL = os.getenv("EMBEDDING_URL", "http://localhost:8081/v1/embeddings")
COLLECTION_NAME = os.getenv("CHROMA_COLLECTION_NAME", "university_knowledge")


def get_chroma_collection():
    client = chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def get_embeddings_with_retry(texts, retries=3, delay=1):
    for attempt in range(retries):
        try:
            response = requests.post(EMBEDDING_URL, json={"input": texts}, timeout=30)
            response.raise_for_status()
            data = response.json()
            if "data" not in data:
                raise ValueError("No data in response")
            return [item["embedding"] for item in data["data"]]
        except Exception as e:
            logging.error(f"Embedding API error (attempt {attempt + 1}): {e}")
            time.sleep(delay * (attempt + 1))

    raise RuntimeError("Failed to get embeddings after retries")


def upsert_with_retry(collection, ids, embeddings, documents, metadatas, retries=3, delay=1):
    for attempt in range(retries):
        try:
            collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas,
            )
            return
        except Exception as e:
            logging.error(f"ChromaDB error (attempt {attempt + 1}): {e}")
            time.sleep(delay * (attempt + 1))

    raise RuntimeError("Failed to upsert after retries")
