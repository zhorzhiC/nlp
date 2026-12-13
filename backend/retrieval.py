"""BGE adapter and Qdrant/RRF retrieval adapted from AI Car Master.

BM25 is a new baseline; the original hashed sparse weights are not called BM25.
"""
from collections import defaultdict
import json
import math
import os
from pathlib import Path
import re
import threading
import time
import uuid
import numpy as np
from rank_bm25 import BM25Okapi
from qdrant_client import QdrantClient, models
from .config import DATA, BGE_PATH, BGE_REVISION
from .corpus import digest, load_corpus

def lexical_tokens(text):
    return re.findall(r"[\w]+", text.casefold(), flags=re.UNICODE)

class TextEmbeddingModel:
    def __init__(self, path=BGE_PATH):
        import torch
        torch.set_num_threads(min(8, torch.get_num_threads()))
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(str(path), device="cpu", local_files_only=True, trust_remote_code=False)
        self.tokenizer = self.model.tokenizer

    def encode(self, texts):
        return self.model.encode(texts, normalize_embeddings=True, batch_size=8, show_progress_bar=len(texts) > 50,
                                 convert_to_numpy=True).astype(np.float32)

    def encode_index(self, texts):
        """Optional preparation-only GPU use. Runtime query vectors stay on CPU."""
        if os.getenv("BGE_INDEX_DEVICE", "cpu") != "cuda":
            return self.encode(texts)
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("GPU indexing requested but CUDA is unavailable")
        try:
            self.model.to("cuda")
            return self.model.encode(texts, device="cuda", normalize_embeddings=True, batch_size=1,
                                     convert_to_numpy=True, show_progress_bar=False).astype(np.float32)
        finally:
            self.model.to("cpu")
            torch.cuda.empty_cache()

def chunk_papers(papers, tokenizer, size=512, overlap=64):
    if size <= overlap or overlap < 0:
        raise ValueError("Chunk size must exceed nonnegative overlap")
    output = []
    for paper in papers:
        sections = defaultdict(list)
        for paragraph in paper["paragraphs"]:
            sections[paragraph["section"]].append(paragraph)
        for section, paragraphs in sections.items():
            pieces, spans, offset = [], [], 0
            for paragraph in paragraphs:
                pieces.append(paragraph["text"])
                spans.append((offset, offset + len(paragraph["text"]), paragraph["id"]))
                offset += len(paragraph["text"]) + 2
            text = "\n\n".join(pieces)
            offsets = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]
            start = 0
            sentence_ends = {m.end() for m in re.finditer(r"[.!?](?=\s|$)|\n\n", text)}
            while start < len(offsets):
                end = min(start + size, len(offsets))
                if end < len(offsets):
                    boundaries = [i for i in range(start + size // 2, end) if offsets[i][1] in sentence_ends]
                    if boundaries:
                        end = boundaries[-1] + 1
                left, right = offsets[start][0], offsets[end - 1][1]
                body = text[left:right].strip()
                pids = [pid for a, b, pid in spans if a < right and b > left]
                if body:
                    key = digest([paper["id"], section, size, overlap, left, right, body])
                    output.append({"id": key, "paper_id": paper["id"], "title": paper["title"], "section": section,
                                   "text": body, "paragraph_ids": pids, "url": paper.get("url", ""), "token_count": end - start})
                if end == len(offsets):
                    break
                start = max(start + 1, end - overlap)
    return output

def rrf(rankings, limit=10):
    scores = defaultdict(float)
    for ranking in rankings:
        for rank, index in enumerate(ranking, 1):
            scores[index] += 1.0 / (60 + rank)
    return sorted(scores, key=lambda i: (-scores[i], i))[:limit]

class SearchIndex:
    def __init__(self, data=DATA, embedder=None):
        self.data = Path(data)
        self.corpus = load_corpus(self.data)
        self._embedder = embedder
        self._client = None
        self._banks = {}
        self.paragraphs = {p["id"]: p["text"] for paper in self.corpus["papers"] for p in paper["paragraphs"]}
        self.lock = threading.RLock()

    @property
    def embedder(self):
        if self._embedder is None:
            self._embedder = TextEmbeddingModel()
        return self._embedder

    @property
    def client(self):
        if self._client is None:
            self._client = QdrantClient(path=str(self.data / "qdrant"))
        return self._client

    def identity(self, size):
        return digest([self.corpus["sha256"], BGE_REVISION, size, 64, "section-sentences-v1"])

    def build(self, size=512, progress=None):
        with self.lock:
            if size in self._banks:
                bank = self._banks[size]
                return {"chunk_size": size, "chunks": len(bank["chunks"]), "index_version": bank["identity"]}
            if not self.corpus["papers"]:
                raise ValueError("Corpus is empty; run prepare-corpus.ps1")
            key = self.identity(size)
            folder = self.data / "indexes" / key
            folder.mkdir(parents=True, exist_ok=True)
            chunks_path = folder / "chunks.json"
            if chunks_path.exists():
                chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
            else:
                chunks = chunk_papers(self.corpus["papers"], self.embedder.tokenizer, size)
                chunks_path.write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
            collection = "chunks_" + key[:24]
            if self.client.collection_exists(collection) and self.client.get_collection(collection).points_count != len(chunks):
                self.client.delete_collection(collection)
            if not self.client.collection_exists(collection):
                embedded_path = folder / "embeddings.npy"
                if embedded_path.exists():
                    vectors = np.load(embedded_path)
                else:
                    parts = []
                    checkpoint = folder / "batches"
                    checkpoint.mkdir(exist_ok=True)
                    for start in range(0, len(chunks), 32):
                        batch = checkpoint / f"{start:07d}.npy"
                        if batch.exists():
                            part = np.load(batch)
                        else:
                            encode = getattr(self.embedder, "encode_index", self.embedder.encode)
                            part = encode([f'{c["title"]}\n{c["section"]}\n{c["text"]}' for c in chunks[start:start + 32]])
                            np.save(batch, part)
                            batch.with_suffix(".json").write_text(json.dumps({"device": os.getenv("BGE_INDEX_DEVICE", "cpu"), "precision": "float32"}), encoding="utf-8")
                        parts.append(part)
                        if progress:
                            progress({"stage": "embedding", "size": size, "completed": min(start + 32, len(chunks)), "total": len(chunks)})
                    vectors = np.concatenate(parts)
                    np.save(embedded_path, vectors)
                self.client.create_collection(collection, vectors_config=models.VectorParams(size=vectors.shape[1], distance=models.Distance.COSINE))
                try:
                    for start in range(0, len(chunks), 128):
                        self.client.upsert(collection, points=[models.PointStruct(id=str(uuid.UUID(c["id"][:32])), vector=v.tolist(), payload={"index": i, "paper_id": c["paper_id"]})
                            for i, c, v in zip(range(start, start + 128), chunks[start:start + 128], vectors[start:start + 128])])
                except BaseException:
                    self.client.delete_collection(collection)
                    raise
            if size not in self._banks:
                self._banks[size] = {"chunks": chunks, "bm25": BM25Okapi([lexical_tokens(f'{c["title"]}\n{c["section"]}\n{c["text"]}') for c in chunks]),
                                     "collection": collection, "identity": key}
            return {"chunk_size": size, "chunks": len(chunks), "index_version": key}

    def search(self, query, method="hybrid", size=512, top_k=5, paper_ids=None, use_query_cache=True):
        started = time.perf_counter()
        if method not in ("bm25", "dense", "hybrid"):
            raise ValueError("Unknown retrieval method")
        with self.lock:
            self.build(size)
            bank = self._banks[size]
            chunks = bank["chunks"]
            pool = [i for i, c in enumerate(chunks) if not paper_ids or c["paper_id"] in paper_ids]
            if not pool:
                return {"hits": [], "seconds": time.perf_counter() - started, "index_version": bank["identity"]}
            limit = max(30, top_k * 3)
            lexical = dense = []
            if method in ("bm25", "hybrid"):
                scores = bank["bm25"].get_scores(lexical_tokens(query))
                lexical = sorted(pool, key=lambda i: (-scores[i], i))[:limit]
            if method in ("dense", "hybrid"):
                cache = self.data / "query_embeddings"
                cache.mkdir(exist_ok=True)
                path = cache / f"{digest([query, BGE_REVISION])}.npy"
                if use_query_cache and path.exists():
                    vector = np.load(path)
                else:
                    vector = self.embedder.encode([query])[0]
                    if use_query_cache:
                        np.save(path, vector)
                scope = models.Filter(must=[models.FieldCondition(key="paper_id", match=models.MatchAny(any=paper_ids))]) if paper_ids else None
                dense = [point.payload["index"] for point in self.client.query_points(bank["collection"], query=vector.tolist(), query_filter=scope, limit=limit).points]
            ranking = rrf([lexical, dense], top_k) if method == "hybrid" else (lexical if method == "bm25" else dense)[:top_k]
            return {"hits": [dict(chunks[index], rank=rank, paragraph_texts={pid: self.paragraphs[pid] for pid in chunks[index]["paragraph_ids"]}) for rank, index in enumerate(ranking, 1)],
                    "seconds": time.perf_counter() - started, "index_version": bank["identity"]}

    def close(self):
        if self._client is not None:
            self._client.close()
