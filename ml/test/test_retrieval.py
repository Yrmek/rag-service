import os
import chromadb
import requests

EMBEDDING_URL = os.getenv("EMBEDDING_URL", "http://localhost:8081/v1/embeddings")
CHROMA_HOST = os.getenv("CHROMA_HOST", "localhost")
CHROMA_PORT = int(os.getenv("CHROMA_PORT", "8000"))
COLLECTION_NAME = os.getenv("CHROMA_COLLECTION_NAME", "university_knowledge")
TOP_K = 2

QUESTIONS = [
    "Какие документы нужны для заселения в общежитие?",
    "До какого времени можно заходить в общежитие?",
    "До скольки могут находиться гости в общежитии?",
    "Можно ли приводить посетителей в общежитие ночью?",
    "Что запрещено хранить в общежитии?",
    "Можно ли курить в общежитии или на балконе?",
    "До какого числа нужно платить за общежитие?",
    "Что будет за нарушение правил проживания в общежитии?",
    "Сколько часов общественно полезного труда должен выполнять проживающий?",
    "Как восстановиться после отчисления?",
    "Какие документы нужны для восстановления в университете?",
    "Как перевестись в другой университет?",
    "Какие документы нужны для перевода в другой вуз?",
    "Когда обычно осуществляется перевод или восстановление?",
    "Сколько дней рассматривается заявление на перевод или восстановление?",
]


def get_query_embedding(question: str) -> list:
    response = requests.post(
        EMBEDDING_URL,
        json={"input": [f"query: {question}"]},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()
    if "data" not in data or not data["data"]:
        raise ValueError("Invalid response from embedding API")
    return data["data"][0]["embedding"]


def main():
    client = chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)
    collection = client.get_collection(COLLECTION_NAME)

    for question in QUESTIONS:
        print("=" * 80)
        print(f"Q: {question}")

        embedding = get_query_embedding(question)
        results = collection.query(query_embeddings=[embedding], n_results=TOP_K)
        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]

        for i, doc in enumerate(documents):
            print(f"\nTOP {i + 1} | {metadatas[i]}")
            print(f"{doc[:500]}...\n")


if __name__ == "__main__":
    main()
