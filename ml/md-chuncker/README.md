# Markdown Chunker

Splits crawled Markdown documents into E5-ready `.jsonl` chunks: strips header/footer noise, cleans links and images, preserves `H1 > H2 > H3` heading context, and prepends the `passage: ` prefix.

## Requirements

```bash
pip install langchain-text-splitters
```

## Usage

```bash
python md_chunker.py --input_dir ./raw_md --output_dir ./jsonl_out --size 1000 --overlap 200
```

## Output format (JSONL)

```json
{
  "id": "filename-chunk-0",
  "text": "passage: H1 > H2: chunk text...",
  "metadata": {
    "source_file": "filename.md",
    "H1": "H1",
    "H2": "H2",
    "H3": "",
    "chunk_index": 0
  }
}
```
