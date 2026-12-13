"""A server-side allowlist; clients cannot supply model URLs or credentials."""
from .config import LOCAL_MODEL_ID, YANDEX_MODELS
from .generation import YandexGenerator

MODEL_NAMES = {LOCAL_MODEL_ID: "Qwen2.5 3B", "deepseek-v4.1-flash": "DeepSeek V4.1 Flash",
               "aliceai-llm": "AliceAI", "qwen3.6-35b-a3b": "Qwen3.6 35B"}
cloud_generators = {model: YandexGenerator(model) for model in YANDEX_MODELS}

def model_name(identifier):
    return MODEL_NAMES.get(identifier, identifier)

def model_catalog(local):
    status = local.status()
    options = [{"id": LOCAL_MODEL_ID, "name": model_name(LOCAL_MODEL_ID), "provider": "ollama",
                "available": status.get("available", False), "description": "Локальная · на компьютере",
                "reason": "" if status.get("available") else "Запустите локальную Qwen на компьютере"}]
    for identifier, generator in cloud_generators.items():
        cloud_status = generator.status()
        options.append({"id": identifier, "name": model_name(identifier), "provider": "yandex",
                        "available": cloud_status["available"], "description": "Облачная · Yandex AI Studio",
                        "reason": cloud_status["reason"]})
    return {"model": status, "default_model": LOCAL_MODEL_ID, "models": options,
            "retrieval_methods": ["bm25", "dense", "hybrid"]}
