import json
import sqlite3
from .config import DATA

class History:
    def __init__(self, path=DATA / "history.sqlite3"):
        self.path = str(path)
        with self.connect() as db:
            db.executescript("CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY,title TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);"
                             "CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,conversation_id INTEGER,role TEXT,payload TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def save(self, question, result, conversation_id=None):
        with self.connect() as db:
            if conversation_id is not None and not db.execute("SELECT id FROM conversations WHERE id=?", (conversation_id,)).fetchone():
                raise ValueError("Unknown conversation")
            if conversation_id is None:
                conversation_id = db.execute("INSERT INTO conversations(title) VALUES(?)", (question[:90],)).lastrowid
            for role, payload in (("user", {"answer": question}), ("assistant", result)):
                db.execute("INSERT INTO messages(conversation_id,role,payload) VALUES(?,?,?)", (conversation_id, role, json.dumps(payload, ensure_ascii=False)))
        return conversation_id

    def list(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM conversations ORDER BY id DESC")]

    def messages(self, identifier):
        with self.connect() as db:
            return [dict(r, payload=json.loads(r["payload"])) for r in db.execute("SELECT * FROM messages WHERE conversation_id=? ORDER BY id", (identifier,))]
