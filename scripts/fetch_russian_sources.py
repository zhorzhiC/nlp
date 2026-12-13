"""Download publisher PDFs; keep originals for reproducible text extraction."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import requests

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "bertscore-ru-2025": "https://m.mathnet.ru/php/getFT.phtml?jrnid=tisp&option_lang=rus&paperid=992&what=fullt",
    "sentiment-relations-2021": "https://m.mathnet.ru/php/getFT.phtml?jrnid=tisp&option_lang=rus&paperid=608&what=fullt",
    "multilevel-nlp-2023": "https://m.mathnet.ru/php/getFT.phtml?jrnid=iipr&option_lang=rus&paperid=20&what=fullt",
}

def fetch(item):
    key, url = item
    folder = ROOT / "data/raw/russian"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{key}.pdf"
    if target.exists():
        content = target.read_bytes()
    else:
        response = requests.get(url, timeout=90)
        response.raise_for_status()
        content = response.content
    if not content.startswith(b"%PDF"):
        raise ValueError(f"Not a PDF: {url}")
    lock = json.loads((ROOT / "resources.lock.json").read_text(encoding="utf-8"))
    expected = lock.get(target.relative_to(ROOT).as_posix(), {}).get("sha256")
    if expected and hashlib.sha256(content).hexdigest() != expected:
        raise ValueError(f"Source checksum changed: {key}")
    if not target.exists():
        target.write_bytes(content)
    print(key, len(content), flush=True)

if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fetch, SOURCES.items()))
