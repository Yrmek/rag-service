import click
import logging
from pathlib import Path
from dotenv import load_dotenv

from src.utils import batch_generator, generate_id
from src.services import get_chroma_collection, get_embeddings_with_retry, upsert_with_retry

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)


def process_file(file_path, batch_size, collection):
    logging.info(f"Processing file: {file_path}")

    for batch in batch_generator(file_path, batch_size):

        texts = []
        original_texts = []
        ids = []
        metadatas = []

        for item in batch:
            text = item.get("text")

            if not text:
                continue

            texts.append(text)
            original_texts.append(text)

            chunk_id = item.get("id") or generate_id(text)
            ids.append(chunk_id)

            metadatas.append(item.get("metadata", {}))

        if not texts:
            logging.warning("Empty batch skipped")
            continue

        try:
            embeddings = get_embeddings_with_retry(texts)
            upsert_with_retry(
                collection,
                ids=ids,
                embeddings=embeddings,
                documents=original_texts,
                metadatas=metadatas
            )
        except Exception as e:
            logging.error(f"Batch failed: {e}")
            continue

        logging.info(f"Processed batch: {len(texts)}")


@click.command()
@click.option(
    "--input_file",
    type=click.Path(exists=True, dir_okay=False),
    help="Path to JSONL file"
)
@click.option(
    "--input_dir",
    type=click.Path(exists=True, file_okay=False),
    help="Path to directory with JSONL files"
)
@click.option(
    "--batch_size",
    default=128,
    help="Batch size"
)
def main(input_file, input_dir, batch_size):
    if not input_file and not input_dir:
        raise click.BadParameter(
            "You must specify either --input_file or --input_dir"
        )

    collection = get_chroma_collection()

    if input_file:
        process_file(input_file, batch_size, collection)

    if input_dir:
        for file_path in Path(input_dir).rglob("*.jsonl"):
            process_file(file_path, batch_size, collection)


if __name__ == "__main__":
    main()