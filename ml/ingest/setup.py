from setuptools import find_packages, setup

setup(
    name="ingest-cli",
    version="0.1.0",
    description="CLI tool for ingesting JSONL chunks into ChromaDB",
    packages=find_packages(),
    install_requires=[
        "click==8.1.7",
        "requests",
        "chromadb",
        "python-dotenv",
    ],
    entry_points={
        "console_scripts": [
            "ingest-cli=src.main:main",
        ],
    },
    python_requires=">=3.10",
)
