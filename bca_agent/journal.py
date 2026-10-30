"""bca_agent 运行日志：所有事件追加到 <run_dir>/agent/<case_id>.jsonl。"""

from __future__ import annotations

import json
import time
from pathlib import Path


class Journal:
    """一次 BCA 循环的审计日志（追加写 JSONL，人/Agent 都可读）。"""

    def __init__(self, run_dir, case_id):
        self.dir = Path(run_dir) / "agent"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / (case_id + ".jsonl")
        self.events = []

    def write(self, event, **fields):
        record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event}
        record.update(fields)
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass
        self.events.append(record)
        return record
