"""Build the local Chroma index from the guidance documents in /rag_docs.

Usage (from the repo root):  npm run ingest
The first run downloads Chroma's small local embedding model (~80 MB), once.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import config, rag  # noqa: E402


def main():
    started = time.time()
    print(f"Indexing guidance documents from {config.RAG_DOCS_DIR} ...")
    counts = rag.ingest()
    for name, n in counts.items():
        print(f"  {name}: {n} chunks")
    print(f"Done: {sum(counts.values())} chunks from {len(counts)} documents in {time.time() - started:.1f}s")
    print(f"Index stored in {config.CHROMA_DIR}")

    query = "How should I present pre/post test results to funders?"
    print(f"\nSample search: {query!r}")
    for hit in rag.search(query):
        print(f"  [{hit['score']:.2f}] {hit['source']}: {hit['text'][:90]!r}...")


if __name__ == "__main__":
    main()
