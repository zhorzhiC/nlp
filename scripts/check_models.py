"""Small live provider check, independent of held-out quality measurements."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.config import LOCAL_MODEL_ID
from backend.generation import LocalGenerator
from backend.llm_models import cloud_generators, model_name

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-cloud", action="store_true", help="Also call configured paid cloud models")
    args = parser.parse_args()
    text = "The experiment uses BLEU and SARI for automatic evaluation."
    hit = {"id": "integration-check", "paper_id": "synthetic-check", "title": "Integration check", "section": "Evaluation",
           "paragraph_ids": ["p1"], "text": text}
    models = {LOCAL_MODEL_ID: LocalGenerator()}
    if args.include_cloud:
        models.update(cloud_generators)
    def check(item):
        identifier, generator = item
        try:
            answer = generator.answer("Which two automatic evaluation metrics are used?", [hit])
            passed = (not answer.get("generation_error") and not answer["unanswerable"]
                      and all(term in answer["answer"].upper() for term in ("BLEU", "SARI"))
                      and bool(answer["sources"]) and all(source["quote"] in text for source in answer["sources"]))
            return {"model_id": identifier, "name": model_name(identifier), "status": "passed" if passed else "failed",
                    "answer": answer["answer"], "sources": len(answer["sources"]), "seconds": answer["seconds"],
                    "usage": answer.get("usage", {}), "generation_error": answer.get("generation_error")}
        except RuntimeError as error:
            return {"model_id": identifier, "name": model_name(identifier), "status": "failed", "error": str(error)}
    with ThreadPoolExecutor(max_workers=len(models)) as pool:
        checks = list(pool.map(check, models.items()))
    apk = ROOT / "artifacts/NLP-debug.apk"
    report = {"status": "passed" if all(c["status"] == "passed" for c in checks) else "failed",
              "scope": "Provider integration on an identical synthetic excerpt; not a quality benchmark",
              "checks": checks, "apk_sha256": hashlib.sha256(apk.read_bytes()).hexdigest() if apk.exists() else None}
    (ROOT / "reports/model-selection-check.json").write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True, indent=2), flush=True)
    return 0 if report["status"] == "passed" else 1

if __name__ == "__main__":
    raise SystemExit(main())
