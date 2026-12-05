"""Retrieval over the guidance documents in /rag_docs, using a local Chroma index.

Embeddings come from Chroma's default local model (all-MiniLM-L6-v2 via ONNX),
so indexing and searching use no API quota. The model is downloaded once on
first use and cached on disk.
"""
import re
from pathlib import Path

import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions

from backend import config

COLLECTION = "guidance"
CHUNK_SIZE = 500     # characters
CHUNK_OVERLAP = 100  # characters shared between neighbouring chunks


def _client():
    return chromadb.PersistentClient(path=str(config.CHROMA_DIR),
                                     settings=Settings(anonymized_telemetry=False))


def _collection(client=None):
    client = client or _client()
    return client.get_or_create_collection(
        COLLECTION,
        embedding_function=embedding_functions.DefaultEmbeddingFunction(),
        metadata={"hnsw:space": "cosine"},
    )


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Split text into ~size-character chunks that overlap, cutting at whitespace where possible."""
    text = re.sub(r"\n{3,}", "\n\n", text.strip())
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):  # back up to the last whitespace so words aren't cut in half
            space = text.rfind(" ", start + size // 2, end)
            end = space if space != -1 else end
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
        # Start the overlap at a sentence or line break if there is one, else at a word boundary,
        # so retrieved chunks read naturally in the "Guidance used" panel.
        window = text[start:end]
        breaks = [m.end() for m in re.finditer(r"(?<=[.!?:])\s+|\n", window)]
        if breaks:
            start += breaks[0]
        else:
            next_space = text.find(" ", start, end)
            start = next_space + 1 if next_space != -1 else start
    return chunks


def _doc_title(text: str, fallback: str) -> str:
    match = re.search(r"^#\s+(.+)$", text, re.M)
    return match.group(1).strip() if match else fallback


def guidance_files(folder: Path | None = None) -> list[Path]:
    folder = folder or config.RAG_DOCS_DIR
    return sorted(p for p in folder.glob("*.md") if p.name.lower() != "readme.md")


def ingest(folder: Path | None = None) -> dict:
    """(Re)build the index from scratch. Returns {file name: number of chunks}."""
    client = _client()
    try:
        client.delete_collection(COLLECTION)
    except Exception:  # noqa: BLE001 - collection didn't exist yet
        pass
    collection = _collection(client)

    counts = {}
    for path in guidance_files(folder):
        text = path.read_text(encoding="utf-8")
        title = _doc_title(text, path.stem.replace("_", " "))
        chunks = chunk_text(text)
        collection.add(
            ids=[f"{path.name}::{i}" for i in range(len(chunks))],
            documents=chunks,
            metadatas=[{"source": path.name, "title": title, "chunk": i} for i in range(len(chunks))],
        )
        counts[path.name] = len(chunks)
    return counts


def search(query: str, k: int = 3) -> list[dict]:
    """Top-k chunks for the query: [{source, title, text, score}]. Builds the index if it is empty."""
    collection = _collection()
    if collection.count() == 0:
        ingest()
        collection = _collection()
    res = collection.query(query_texts=[query], n_results=k)
    hits = []
    for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append({"source": meta["source"], "title": meta["title"], "text": text,
                     "score": round(1 - dist, 3)})  # cosine similarity
    return hits
