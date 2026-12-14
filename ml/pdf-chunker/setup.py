from setuptools import find_packages, setup

setup(
    name="pdf-chunker",
    version="0.1.0",
    description="CLI tool for splitting PDF documents into JSONL chunks",
    packages=find_packages(),
    install_requires=[
        "click==8.1.7",
        "PyMuPDF==1.27.2.2",
        "langchain-text-splitters==1.1.1",
    ],
    entry_points={
        "console_scripts": [
            "pdf-chunker=src.main:main",
        ],
    },
    python_requires=">=3.10",
)
