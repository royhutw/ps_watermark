#!/usr/bin/env python3
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


class DevelopmentTimingLog:
    def __init__(self, path: Path, run_id: str) -> None:
        self.path = path
        self.run_id = run_id

    def record(
        self,
        event: str,
        *,
        job_id: str | None = None,
        phase: str | None = None,
        elapsed_ns: int | None = None,
        status: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        record: dict[str, Any] = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "run_id": self.run_id,
            "event": event,
        }
        if job_id is not None:
            record["job_id"] = job_id
        if phase is not None:
            record["phase"] = phase
        if elapsed_ns is not None:
            record["elapsed_seconds"] = round(elapsed_ns / 1_000_000_000, 6)
        if status is not None:
            record["status"] = status
        if details:
            record["details"] = details

        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
