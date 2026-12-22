"""Optional local embeddings for meaning-based recall (`recall --embed`).

The core stays dependency-free. Installing the optional extra

    pip install "agent-memory-mini[embeddings]"

adds fastembed (ONNX runtime, no torch, no API key), which runs a
small local model - ``BAAI/bge-small-en-v1.5`` by default, override
with ``AGENT_MEMORY_EMBED_MODEL``. The model downloads once on first
use and then works offline. Without the extra, ``--embed`` fails with
a clear install hint and every other recall mode is unchanged;
``--hybrid`` simply includes the embedding ranking when the extra is
installed and skips it when it is not.

Note vectors are cached in a ``<store>.embed.json`` sidecar next to a
plain store, keyed by note id plus a hash of the embedded text, so
only new or edited notes are embedded again. The sidecar is a cache,
never the source of truth: any mismatch or corruption silently
re-embeds. Encrypted and filtered recall never write it (callers only
pass a store path for plain unfiltered stores, exactly like the
inverted index), so no plaintext-derived vectors sit next to an
encrypted store.

Tests and embedders in other tools can inject any callable taking a
list of texts and returning one vector per text; no model is loaded
then. Give such a callable a ``model_name`` attribute to keep its
cache separate from other embedders.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
MODEL_ENV = "AGENT_MEMORY_EMBED_MODEL"
INSTALL_HINT = (
    "embeddings need the optional extra: "
    'pip install "agent-memory-mini[embeddings]" '
    "(local model, no API key), or use --semantic / --hybrid instead"
)

_VERSION = 1
_model_cache: dict = {}
_cache: dict = {}


class EmbeddingsUnavailable(RuntimeError):
    """Raised when embedding recall is asked for but cannot run."""


def model_name() -> str:
    return os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL


def available() -> bool:
    """True when the optional fastembed dependency is installed."""
    return importlib.util.find_spec("fastembed") is not None


def _default_embedder():
    """Load (once) the fastembed model and return a texts-to-vectors callable."""
    name = model_name()
    if name not in _model_cache:
        try:
            from fastembed import TextEmbedding  # type: ignore[import-not-found]
        except ImportError as exc:
            raise EmbeddingsUnavailable(INSTALL_HINT) from exc
        try:
            _model_cache[name] = TextEmbedding(model_name=name)
        except Exception as exc:  # model download or load failure
            raise EmbeddingsUnavailable(f"could not load embedding model {name!r}: {exc}") from exc
    model = _model_cache[name]

    def embed(texts: list) -> list:
        return [[float(value) for value in vector] for vector in model.embed(texts)]

    embed.model_name = name  # type: ignore[attr-defined]
    return embed


def _resolve(embedder):
    if embedder is not None:
        return embedder
    if not available():
        raise EmbeddingsUnavailable(INSTALL_HINT)
    return _default_embedder()


def _record_text(record: dict) -> str:
    return " ".join([record.get("text") or "", " ".join(record.get("tags") or [])]).strip()


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cache_path(store_path) -> Path:
    path = Path(store_path)
    return path.with_name(path.name + ".embed.json")


def _load_cache(store_path, name: str) -> dict:
    # In-process cache keyed by sidecar size and mtime, so repeated
    # recall in one process does not reparse every cached vector.
    try:
        stat = cache_path(store_path).stat()
        key = (str(cache_path(store_path)), name, stat.st_size, stat.st_mtime_ns)
    except OSError:
        return {}
    if key in _cache:
        return _cache[key]
    try:
        data = json.loads(cache_path(store_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("version") != _VERSION:
        return {}
    if data.get("model") != name or not isinstance(data.get("vectors"), dict):
        return {}
    _cache.clear()
    _cache[key] = data["vectors"]
    return data["vectors"]


def _save_cache(store_path, name: str, vectors: dict) -> None:
    payload = {"version": _VERSION, "model": name, "vectors": vectors}
    try:
        target = cache_path(store_path)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, target)
        _cache.clear()
    except OSError:
        pass  # the cache is an optimisation; recall must not fail on it


def _cosine(a: list, b: list) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def embedding_scores(records: list, query: str, embedder=None, store_path=None) -> list:
    """Cosine similarity of every record to the query, aligned with `records`.

    Scores are clipped at 0.0, so unrelated notes never match. With
    `store_path` (plain unfiltered stores only) note vectors come from
    the sidecar cache and only new or edited notes are embedded.
    Raises EmbeddingsUnavailable when no embedder is injected and the
    optional extra is not installed.
    """
    if not records or not (query or "").strip():
        return [0.0] * len(records)
    embed = _resolve(embedder)
    name = getattr(embed, "model_name", "custom")
    texts = [_record_text(record) for record in records]
    vectors: list = [None] * len(records)
    cached = _load_cache(store_path, name) if store_path is not None else {}
    missing = []
    for i, (record, text) in enumerate(zip(records, texts)):
        entry = cached.get(str(record.get("id") or ""))
        if (
            isinstance(entry, dict)
            and entry.get("hash") == _text_hash(text)
            and isinstance(entry.get("vector"), list)
            and entry["vector"]
        ):
            vectors[i] = [float(value) for value in entry["vector"]]
        else:
            missing.append(i)
    if missing:
        fresh = embed([texts[i] for i in missing])
        for i, vector in zip(missing, fresh):
            vectors[i] = [float(value) for value in vector]
        if store_path is not None:
            merged = dict(cached)
            for i in missing:
                key = str(records[i].get("id") or "")
                if key:
                    merged[key] = {
                        "hash": _text_hash(texts[i]),
                        "vector": [round(value, 6) for value in vectors[i]],
                    }
            _save_cache(store_path, name, merged)
    query_vector = [float(value) for value in embed([query])[0]]
    return [max(0.0, _cosine(query_vector, vector or [])) for vector in vectors]
