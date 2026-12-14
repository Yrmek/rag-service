# ingest-cli

CLI tool for loading chunked `.jsonl` documents into ChromaDB using an external embedding service.

## Installation

```bash
pip install .
```

## Configuration

Create a `.env` file:

```env
CHROMA_HOST=localhost
CHROMA_PORT=8000
CHROMA_COLLECTION_NAME=university_knowledge
EMBEDDING_URL=http://localhost:8081/v1/embeddings
```

## Usage

```bash
ingest-cli --input_file ./data/file.jsonl
ingest-cli --input_dir ./data/ --batch_size 128
```

## Input format (JSONL)

```json
{
  "id": "uuid",
  "text": "chunk text",
  "metadata": {
    "source_file": "file.pdf",
    "page_start": 1,
    "chunk_index": 0
  }
}
```
