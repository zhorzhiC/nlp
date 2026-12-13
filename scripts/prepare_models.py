"""Reuse cached BGE and tokenizer files, downloading missing model assets only."""
from pathlib import Path
import shutil
import sys
import os
import ctypes
from ctypes import wintypes
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.config import ROOT, BGE_PATH, BGE_REVISION, QWEN_TOKENIZER, EXISTING_BGE
from huggingface_hub import snapshot_download

def readable_source(path):
    """Resolve Linux HF-cache symlinks without changing the shared cache."""
    if os.name != "nt" or getattr(os.lstat(path), "st_reparse_tag", 0) != 0xA000001D:
        return path
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateFileW(str(path), 0, 7, None, 3, 0x02200000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buffer = ctypes.create_string_buffer(16384)
        size = wintypes.DWORD()
        if not kernel.DeviceIoControl(handle, 0x900A8, None, 0, buffer, len(buffer), ctypes.byref(size), None):
            raise ctypes.WinError(ctypes.get_last_error())
        relative = buffer.raw[12:size.value].decode("utf-8").rstrip("\0")
        return (path.parent / relative).resolve()
    finally:
        kernel.CloseHandle(handle)

def materialize(source, destination):
    destination.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        target = destination / entry.name
        if entry.is_dir(follow_symlinks=False):
            materialize(entry, target)
        elif not target.exists():
            shutil.copyfile(readable_source(entry), target)

if EXISTING_BGE.exists():
    materialize(EXISTING_BGE, BGE_PATH)
if not (BGE_PATH / "config.json").exists():
    snapshot_download("BAAI/bge-m3", revision=BGE_REVISION, local_dir=ROOT / "models/bge-m3",
                      ignore_patterns=["*.onnx", "onnx/*", "*.h5", "*.ot", "*.safetensors"])
cached = Path("C:/Projects/ai-chat-project-master/hf_cache/hub/models--Qwen--Qwen2.5-3B-Instruct/snapshots/aa8e72537993ba99e69dfaafa59ed015b17504d1")
QWEN_TOKENIZER.mkdir(parents=True, exist_ok=True)
if cached.exists():
    for name in ("tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt", "config.json"):
        if os.path.lexists(cached / name):
            shutil.copyfile(readable_source(cached / name), QWEN_TOKENIZER / name)
else:
    snapshot_download("Qwen/Qwen2.5-3B-Instruct", revision="aa8e72537993ba99e69dfaafa59ed015b17504d1", local_dir=QWEN_TOKENIZER,
                      allow_patterns=["tokenizer*", "vocab.json", "merges.txt", "config.json"])
print("BGE:", BGE_PATH)
print("Qwen tokenizer:", QWEN_TOKENIZER)
