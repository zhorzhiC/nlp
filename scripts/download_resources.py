"""Download immutable source archives and a project-local Ollama runtime."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RESOURCES = {
    "data/raw/qasper-train-dev-v0.3.tgz": "https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-train-dev-v0.3.tgz",
    "data/raw/qasper-test-and-evaluator-v0.3.tgz": "https://qasper-dataset.s3.us-west-2.amazonaws.com/qasper-test-and-evaluator-v0.3.tgz",
    "runtime/ollama-windows-amd64-v0.40.15.zip": "https://github.com/ollama/ollama/releases/download/v0.40.15/ollama-windows-amd64.zip",
    "vendor/qasper_evaluator.py": "https://raw.githubusercontent.com/allenai/qasper-led-baseline/main/scripts/evaluator.py",
}

def download(item):
    name, url = item
    target = ROOT / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        temporary = target.with_suffix(target.suffix + ".part")
        request = urllib.request.Request(url, headers={"User-Agent": "ScientificRAG-Coursework18/1.0"})
        with urllib.request.urlopen(request, timeout=180) as response, temporary.open("wb") as output:
            size = 0
            checkpoint = 0
            while block := response.read(1024 * 1024):
                output.write(block)
                size += len(block)
                if size - checkpoint > 100 * 1024 * 1024:
                    print(f"{name}: {size // 1024**2} MiB", flush=True)
                    checkpoint = size
        temporary.replace(target)
    digest = hashlib.file_digest(target.open("rb"), "sha256").hexdigest()
    print(f"READY {name}: {target.stat().st_size} bytes", flush=True)
    return name, {"url": url, "sha256": digest, "bytes": target.stat().st_size}

if __name__ == "__main__":
    selected = {k: v for k, v in RESOURCES.items() if "--data-only" not in sys.argv or not k.startswith("runtime/")}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        records = dict(pool.map(download, selected.items()))
    manifest = ROOT / "resources.lock.json"
    previous = json.loads(manifest.read_text()) if manifest.exists() else {}
    manifest.write_text(json.dumps(previous | records, indent=2), encoding="utf-8")
    archive = ROOT / "runtime/ollama-windows-amd64-v0.40.15.zip"
    executable = ROOT / "runtime/ollama/ollama.exe"
    if archive.exists() and not executable.exists():
        with zipfile.ZipFile(archive) as z:
            destination = ROOT / "runtime/ollama"
            destination.mkdir(exist_ok=True)
            for info in z.infolist():
                if not (destination / info.filename).resolve().is_relative_to(destination.resolve()):
                    raise ValueError("Unsafe runtime archive member")
            z.extractall(destination)
        print("Ollama runtime extracted", flush=True)
