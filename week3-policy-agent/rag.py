import os, json, hashlib
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
gclient = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768                       # smaller vectors = smaller cache, still good quality
POLICY_DIR = Path(__file__).parent / "policies"
CACHE_PATH = Path(__file__).parent / "embeddings_cache.json"

_INDEX = None                         # (chunks, normalized matrix), built once per session


def chunk_text(text: str, max_words: int = 100) -> list[str]:
    """Split on blank lines, then pack paragraphs together up to max_words."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks, current, current_words = [], [], 0
    for p in paragraphs:
        n = len(p.split())
        if current and current_words + n > max_words:
            chunks.append("\n\n".join(current))
            current, current_words = [], 0
        current.append(p)
        current_words += n
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def load_chunks() -> list[dict]:
    chunks = []
    for path in sorted(POLICY_DIR.glob("*.txt")):
        for i, text in enumerate(chunk_text(path.read_text(encoding="utf-8")), start=1):
            chunks.append({"id": f"{path.name}#{i}", "source": path.name, "text": text})
    return chunks


def _key(text: str) -> str:
    # model and dimension are part of the key, so changing either invalidates old vectors
    return hashlib.sha256(f"{EMBED_MODEL}|{EMBED_DIM}|{text}".encode()).hexdigest()


def _embed(texts: list[str], task_type: str) -> list[list[float]]:
    result = gclient.models.embed_content(
        model=EMBED_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBED_DIM),
    )
    return [e.values for e in result.embeddings]


def build_index():
    """Embed every chunk once; later runs load vectors from the JSON cache."""
    global _INDEX
    chunks = load_chunks()

    cache = {}
    if CACHE_PATH.exists():
        with open(CACHE_PATH) as f:
            cache = json.load(f)

    missing = [c for c in chunks if _key(c["text"]) not in cache]
    for i in range(0, len(missing), 50):                  # batches of up to 50 chunks
        batch = missing[i:i + 50]
        vectors = _embed([c["text"] for c in batch], "RETRIEVAL_DOCUMENT")
        for c, v in zip(batch, vectors):
            cache[_key(c["text"])] = v
    if missing:
        with open(CACHE_PATH, "w") as f:
            json.dump(cache, f)

    print(f"{len(chunks)} chunks | {len(chunks) - len(missing)} from cache | {len(missing)} newly embedded")

    matrix = np.array([cache[_key(c["text"])] for c in chunks], dtype=float)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)   # unit length -> dot product = cosine
    _INDEX = (chunks, matrix)
    return _INDEX


def search_policy_docs(query: str, top_k: int = 3) -> dict:
    top_k = max(1, min(int(top_k), 5))
    chunks, matrix = _INDEX if _INDEX is not None else build_index()

    q = np.array(_embed([query], "RETRIEVAL_QUERY")[0], dtype=float)
    q /= np.linalg.norm(q)

    scores = matrix @ q
    best = np.argsort(scores)[::-1][:top_k]
    return {
        "query": query,
        "results": [
            {"chunk_id": chunks[i]["id"], "score": round(float(scores[i]), 3), "text": chunks[i]["text"]}
            for i in best
        ],
    }