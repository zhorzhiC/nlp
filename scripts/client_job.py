import argparse
import json
import time
import httpx

parser = argparse.ArgumentParser()
parser.add_argument("operation", choices=["index", "experiments"])
parser.add_argument("--url", default="http://127.0.0.1:38018")
parser.add_argument("--size", type=int, default=512)
args = parser.parse_args()
with httpx.Client(base_url=args.url, timeout=30, trust_env=False) as client:
    response = client.post("/api/index/build" if args.operation == "index" else "/api/experiments/run", json={"chunk_size": args.size})
    response.raise_for_status()
    identifier = response.json()["id"]
    previous = None
    while True:
        response = client.get("/api/jobs/" + identifier)
        response.raise_for_status()
        value = response.json()
        snapshot = json.dumps({k: v for k, v in value.items() if k != "result"}, ensure_ascii=False)
        if snapshot != previous:
            print(snapshot, flush=True)
            previous = snapshot
        if value["status"] == "failed":
            raise SystemExit(1)
        if value["status"] == "completed":
            break
        time.sleep(3)
