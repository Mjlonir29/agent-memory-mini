"""Persistent inverted index sidecar for fast BM25 and TF-IDF recall.

The JSONL store stays the source of truth. Next to it, recall keeps a
``<store>.index.json`` sidecar with token postings, stemmed postings,
document lengths and TF-IDF document norms, so a query only scores
candidate notes instead of retokenising every note. The sidecar is
keyed by the store file size and modification time plus the record
count; any mismatch, corruption or write failure silently falls back
to the plain full scan in ``search``. Encrypted stores never get an
index: callers only pass a store path for plain stores.
"""

from __future__ import annotations

import bisect
import json
import math
import os
from pathlib import Path

from . import search as search_mod

_VERSION = 1
_cache: dict = {}


def index_path(store_path) -> Path:
    path = Path(store_path)
    return path.with_name(path.name + ".index.json")


def _fingerprint(store_path, records: list) -> dict | None:
    try:
        stat = Path(store_path).stat()
    except OSError:
        return None
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "count": len(records)}


def _build(records: list, fingerprint: dict) -> dict:
    postings: dict = {}
    stem_postings: dict = {}
    doc_lens = []
    stem_docs = []
    for pos, record in enumerate(records):
        doc = search_mod._record_tokens(record)
        doc_lens.append(len(doc))
        counts: dict = {}
        for token in doc:
            counts[token] = counts.get(token, 0) + 1
        for token, tf in counts.items():
            postings.setdefault(token, []).append([pos, tf])
        stem_counts: dict = {}
        for token in doc:
            stem = search_mod._stem(token)
            stem_counts[stem] = stem_counts.get(stem, 0) + 1
        stem_docs.append(stem_counts)
        for stem, tf in stem_counts.items():
            stem_postings.setdefault(stem, []).append([pos, tf])
    total = len(records)
    doc_norms = []
    for stem_counts in stem_docs:
        norm_sq = 0.0
        for stem, tf in stem_counts.items():
            df = len(stem_postings[stem])
            weight = (1 + math.log(tf)) * math.log(1 + total / df)
            norm_sq += weight * weight
        doc_norms.append(math.sqrt(norm_sq))
    return {
        "version": _VERSION,
        "fingerprint": fingerprint,
        "postings": postings,
        "stem_postings": stem_postings,
        "doc_lens": doc_lens,
        "doc_norms": doc_norms,
    }


def load_or_build(store_path, records: list) -> dict | None:
    """Return the index for `records`, or None to fall back to full scan."""
    fingerprint = _fingerprint(store_path, records)
    if fingerprint is None or not records:
        return None
    key = (
        str(Path(store_path).resolve()),
        fingerprint["size"],
        fingerprint["mtime_ns"],
        fingerprint["count"],
    )
    cached = _cache.get(key)
    if cached is not None:
        return cached
    path = index_path(store_path)
    data = None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(loaded, dict)
            and loaded.get("version") == _VERSION
            and loaded.get("fingerprint") == fingerprint
            and len(loaded.get("doc_lens", [])) == len(records)
        ):
            data = loaded
    except (OSError, ValueError):
        data = None
    if data is None:
        data = _build(records, fingerprint)
        try:
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            pass
    _cache.clear()
    _cache[key] = data
    return data


def bm25_scores(index: dict, total: int, query_tokens: list) -> list:
    """BM25 scores from postings, identical maths to search.bm25_scores."""
    scores = [0.0] * total
    terms = list(dict.fromkeys(query_tokens))
    doc_lens = index["doc_lens"]
    if not total or not terms or not doc_lens:
        return scores
    avg_len = sum(doc_lens) / len(doc_lens)
    if avg_len == 0:
        return scores
    postings = index["postings"]
    for term in terms:
        frequencies: dict = {}
        if len(term) < 3:
            for pos, tf in postings.get(term, []):
                frequencies[pos] = tf
        else:
            vocab = index.get("_vocab")
            if vocab is None:
                vocab = sorted(postings)
                index["_vocab"] = vocab
            start = bisect.bisect_left(vocab, term)
            for token in vocab[start:]:
                if not token.startswith(term):
                    break
                for pos, tf in postings[token]:
                    frequencies[pos] = frequencies.get(pos, 0) + tf
        if not frequencies:
            continue
        df = len(frequencies)
        idf = math.log(1 + (total - df + 0.5) / (df + 0.5))
        for pos, tf in frequencies.items():
            length_norm = 1 - search_mod.BM25_B + search_mod.BM25_B * doc_lens[pos] / avg_len
            scores[pos] += (
                idf * tf * (search_mod.BM25_K1 + 1) / (tf + search_mod.BM25_K1 * length_norm)
            )
    return scores


def tfidf_scores(index: dict, total: int, query_tokens: list) -> list:
    """TF-IDF cosine scores from postings, identical to search.tfidf_scores."""
    scores = [0.0] * total
    if not total or not query_tokens:
        return scores
    stem_postings = index["stem_postings"]
    query_counts: dict = {}
    for token in query_tokens:
        stem = search_mod._stem(token)
        query_counts[stem] = query_counts.get(stem, 0) + 1

    def idf(stem: str) -> float:
        df = len(stem_postings.get(stem, [])) or total
        return math.log(1 + total / df)

    query_vec = {stem: (1 + math.log(count)) * idf(stem) for stem, count in query_counts.items()}
    query_norm = math.sqrt(sum(w * w for w in query_vec.values()))
    if query_norm == 0:
        return scores
    dots: dict = {}
    for stem, q_weight in query_vec.items():
        stem_idf = idf(stem)
        for pos, tf in stem_postings.get(stem, []):
            dots[pos] = dots.get(pos, 0.0) + q_weight * (1 + math.log(tf)) * stem_idf
    doc_norms = index["doc_norms"]
    for pos, dot in dots.items():
        if doc_norms[pos]:
            scores[pos] = dot / (query_norm * doc_norms[pos])
    return scores
