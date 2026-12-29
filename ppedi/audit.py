"""Step 8: tamper-evident, hash-chained audit log (JSONL + SQLite). No raw PII is ever written."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Optional

GENESIS = "0" * 64


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, jsonl_path: str | Path, db_path: Optional[str | Path] = None) -> None:
        self.path = Path(jsonl_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = None
        if db_path:
            self._db = sqlite3.connect(str(db_path), check_same_thread=False)
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS audit_logs (seq INTEGER PRIMARY KEY, ts REAL, event TEXT, "
                "role TEXT, detail TEXT, prev_hash TEXT, hash TEXT)")
            self._db.commit()
        self._seq, self._prev = 0, GENESIS
        if self.path.exists():
            for rec in self.records():
                if "hash" in rec:
                    self._seq, self._prev = rec["seq"], rec["hash"]

    @staticmethod
    def _digest(prev: str, body: dict) -> str:
        return sha256_hex(prev + json.dumps(body, sort_keys=True, separators=(",", ":")))

    def append(self, event: str, role: str = "-", detail: Optional[dict] = None) -> dict:
        self._seq += 1
        body = {"seq": self._seq, "ts": round(time.time(), 3), "event": event, "role": role,
                "detail": detail or {}}
        rec = dict(body, prev_hash=self._prev, hash=self._digest(self._prev, body))
        with self.path.open("a") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
        if self._db is not None:
            self._db.execute("INSERT OR REPLACE INTO audit_logs VALUES (?,?,?,?,?,?,?)",
                             (rec["seq"], rec["ts"], event, role, json.dumps(rec["detail"], sort_keys=True),
                              rec["prev_hash"], rec["hash"]))
            self._db.commit()
        self._prev = rec["hash"]
        return rec

    def records(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text().splitlines():
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                out.append({"_corrupt": line})
        return out

    def verify(self) -> tuple[bool, str]:
        prev, recs = GENESIS, self.records()
        for n, rec in enumerate(recs, 1):
            try:
                body = {k: rec[k] for k in ("seq", "ts", "event", "role", "detail")}
                if rec["prev_hash"] != prev or rec["hash"] != self._digest(prev, body):
                    raise ValueError("hash mismatch")
            except (KeyError, ValueError):
                return False, f"Chain broken at record {n} (tampered or malformed)"
            prev = rec["hash"]
        return True, f"OK - {len(recs)} records, chain intact"
