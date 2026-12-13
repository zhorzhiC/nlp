import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.corpus import prepare
stats = prepare()
print(json.dumps({k: v for k, v in stats.items() if k != "selected_papers"}, ensure_ascii=False, indent=2))
