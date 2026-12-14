import hashlib


def generate_id(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def batch_generator(file_path, batch_size):
    import json

    batch = []

    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            data = json.loads(line)
            batch.append(data)

            if len(batch) >= batch_size:
                yield batch
                batch = []

        if batch:
            yield batch