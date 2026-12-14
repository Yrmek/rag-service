import shutil
from pathlib import Path

import click
from src.process import process_file


@click.command()
@click.option("--input_dir", type=click.Path(exists=True, file_okay=False, dir_okay=True))
@click.option("--input_file", type=click.Path(exists=True, file_okay=True, dir_okay=False))
@click.option("--output_dir", required=True)
@click.option("--chunk_size", default=1000)
@click.option("--overlap", default=200)
@click.option("--recreate", is_flag=True, help="Recreate existing JSONL files.")
@click.option("--clear_dir", is_flag=True, help="Clear output_dir before processing.")
def main(input_dir, input_file, output_dir, chunk_size, overlap, recreate, clear_dir):
    if not input_dir and not input_file:
        raise click.BadParameter("Specify either --input_dir or --input_file.")

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    if clear_dir:
        for item in output_path.iterdir():
            if item.is_file():
                item.unlink()
            elif item.is_dir():
                shutil.rmtree(item)

    if input_dir:
        for file in Path(input_dir).glob("*.pdf"):
            process_file(file, output_dir, chunk_size, overlap, recreate)

    if input_file:
        process_file(Path(input_file), output_dir, chunk_size, overlap, recreate)


if __name__ == "__main__":
    main()
