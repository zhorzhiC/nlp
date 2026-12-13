from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]

def read_env_file(path):
    """Read literal KEY=value settings; never execute or interpolate their contents."""
    values = {}
    if not path or not Path(path).is_file():
        return values
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        key, separator, value = line.strip().partition("=")
        if not separator or not key.replace("_", "").isalnum() or key.startswith("#"):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].rstrip()
        values[key] = value
    return values

for key, value in read_env_file(ROOT / ".env").items():
    os.environ.setdefault(key, value)

# Only Yandex settings are read from the explicitly configured shared connection.
_shared = read_env_file(os.getenv("SCIENTIFIC_RAG_YANDEX_ENV_FILE"))
def yandex_setting(key, default=""):
    return os.getenv(key, _shared.get(key, default)).strip()

YANDEX_API_KEY = yandex_setting("YANDEX_API_KEY")
YANDEX_FOLDER_ID = yandex_setting("YANDEX_FOLDER_ID")
YANDEX_URL = yandex_setting("YANDEX_AI_BASE_URL", "https://ai.api.cloud.yandex.net/v1").rstrip("/")
YANDEX_MODELS = tuple(dict.fromkeys(model.strip() for model in os.getenv(
    "SCIENTIFIC_RAG_CLOUD_MODELS", "deepseek-v4.1-flash,aliceai-llm,qwen3.6-35b-a3b").split(",") if model.strip()))
LOCAL_MODEL_ID = "local-qwen"
DATA = Path(os.getenv("SCIENTIFIC_RAG_DATA", ROOT / "data"))
REPORTS = ROOT / "reports"
MODEL_NAME = "qwen2.5:3b-instruct-q4_K_M"
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11435")
BGE_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
EXISTING_BGE = Path("C:/Projects/ai-chat-project-master/hf_cache/models--BAAI--bge-m3/snapshots") / BGE_REVISION
BGE_PATH = Path(os.getenv("BGE_MODEL_PATH", str(ROOT / "models/bge-m3")))
QWEN_TOKENIZER = ROOT / "models/qwen-tokenizer"
for directory in (DATA, REPORTS):
    directory.mkdir(parents=True, exist_ok=True)
