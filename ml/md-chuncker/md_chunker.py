import argparse
import json
import re
from pathlib import Path

from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter


def truncate_markdown_noise(text: str) -> str:
    header_match = re.search(r"^#+ ", text, re.MULTILINE)
    if header_match:
        text = text[header_match.start():]

    footer_markers = [
        r"## Наш сайт использует файлы cookie",
        r"\[Факультет\]· \[Программы обучения\]",
        r"The easiest way to extract",
        r"© \d{4} Firecrawl",
    ]
    for marker in footer_markers:
        footer_match = re.search(marker, text)
        if footer_match:
            text = text[: footer_match.start()]
            break
    return text.strip()


def clean_markdown_artifacts(text: str) -> str:
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\(.*?\)", r"\1", text)
    text = text.replace("\\", "")
    text = re.sub(r"\n\s*\n", "\n", text)
    return text.strip()


def process_md_file(file_path: Path, chunk_size: int, chunk_overlap: int) -> list[dict]:
    with open(file_path, "r", encoding="utf-8") as f:
        raw_text = f.read()

    content_only = truncate_markdown_noise(raw_text)

    headers_to_split_on = [("#", "H1"), ("##", "H2"), ("###", "H3")]
    md_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=headers_to_split_on)
    header_sections = md_splitter.split_text(content_only)

    recursive_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ".", " ", ""],
    )

    final_chunks = []
    chunk_counter = 0

    for section in header_sections:
        sub_chunks = recursive_splitter.split_text(section.page_content)

        h1 = section.metadata.get("H1", "").strip()
        h2 = section.metadata.get("H2", "").strip()
        h3 = section.metadata.get("H3", "").strip()
        context_parts = [part for part in (h1, h2, h3) if part]
        context_str = " > ".join(context_parts)

        for sub_content in sub_chunks:
            cleaned_text = clean_markdown_artifacts(sub_content)
            if not cleaned_text:
                continue

            final_text = f"passage: {context_str}: {cleaned_text}" if context_str else f"passage: {cleaned_text}"
            final_chunks.append({
                "id": f"{file_path.stem}-chunk-{chunk_counter}",
                "text": final_text,
                "metadata": {
                    "source_file": file_path.name,
                    "H1": h1,
                    "H2": h2,
                    "H3": h3,
                    "chunk_index": chunk_counter,
                },
            })
            chunk_counter += 1

    return final_chunks


def main():
    parser = argparse.ArgumentParser(description="Markdown chunker for E5 RAG")
    parser.add_argument("--input_dir", required=True, help="Directory with source .md files")
    parser.add_argument("--output_dir", required=True, help="Directory for output .jsonl files")
    parser.add_argument("--size", type=int, default=1000, help="Chunk size in characters")
    parser.add_argument("--overlap", type=int, default=200, help="Chunk overlap in characters")
    args = parser.parse_args()

    input_path = Path(args.input_dir)
    output_path = Path(args.output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    md_files = list(input_path.glob("*.md"))
    if not md_files:
        print(f"No .md files found in {args.input_dir}")
        return

    total_chunks = 0
    for md_file in md_files:
        chunks = process_md_file(md_file, args.size, args.overlap)
        total_chunks += len(chunks)

        out_file = output_path / f"{md_file.stem}.jsonl"
        with open(out_file, "w", encoding="utf-8") as f:
            for chunk in chunks:
                f.write(json.dumps(chunk, ensure_ascii=False) + "\n")
        print(f"{md_file.name} -> {len(chunks)} chunks")

    print(f"Done: {total_chunks} chunks total")


if __name__ == "__main__":
    main()
