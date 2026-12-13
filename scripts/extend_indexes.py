"""Reuse identical cached chunks and encode only the supplemental text."""
import json
import os
from pathlib import Path
import sys
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.retrieval import SearchIndex, chunk_papers

if __name__ == "__main__":
    import torch
    os.environ["BGE_INDEX_DEVICE"] = "cuda" if torch.cuda.is_available() else "cpu"
    index = SearchIndex()
    try:
        # Preparation runs alone: keep weights resident, preserving float32 and batch 1.
        device = os.environ['BGE_INDEX_DEVICE']
        index.embedder.model.to(device)
        for size in (256, 512, 1024):
            folder = index.data / "indexes" / index.identity(size)
            folder.mkdir(exist_ok=True)
            chunks = chunk_papers(index.corpus["papers"], index.embedder.tokenizer, size)
            (folder / "chunks.json").write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
            if (folder / "embeddings.npy").exists():
                print(index.build(size), flush=True)
                continue
            cached = {}
            for old in (index.data / "indexes").iterdir():
                if old == folder or not (old / "embeddings.npy").exists():
                    continue
                previous = json.loads((old / "chunks.json").read_text(encoding="utf-8"))
                if not previous or previous[0]["token_count"] > size or not any(c["id"] == chunks[-1]["id"] for c in previous):
                    continue
                vectors = np.load(old / "embeddings.npy", mmap_mode="r")
                cached.update({c["id"]: vectors[i] for i, c in enumerate(previous)})
            missing = [c for c in chunks if c["id"] not in cached]
            print(f"Size {size}: reuse {len(chunks)-len(missing)}, encode {len(missing)} on {os.environ['BGE_INDEX_DEVICE']}", flush=True)
            for start in range(0, len(missing), 16):
                batch = missing[start:start+16]
                checkpoint = folder / 'supplement_batches' / f'{start:07d}.npz'
                checkpoint.parent.mkdir(exist_ok=True)
                ids = [c['id'] for c in batch]
                if checkpoint.exists():
                    saved = np.load(checkpoint)
                    if saved['ids'].tolist() != ids:
                        raise ValueError('Checkpoint chunk order changed')
                    vectors = saved['vectors']
                else:
                    texts = [f'{c["title"]}\n{c["section"]}\n{c["text"]}' for c in batch]
                    vectors = index.embedder.model.encode(texts, device=device, normalize_embeddings=True, batch_size=1,
                                                          show_progress_bar=False, convert_to_numpy=True).astype(np.float32)
                    np.savez(checkpoint, ids=ids, vectors=vectors)
                cached.update({c["id"]: v for c, v in zip(batch, vectors)})
                print(f"  {min(start+16, len(missing))}/{len(missing)}", flush=True)
            np.save(folder / "embeddings.npy", np.stack([cached[c["id"]] for c in chunks]))
            print(index.build(size), flush=True)
    finally:
        index.close()
