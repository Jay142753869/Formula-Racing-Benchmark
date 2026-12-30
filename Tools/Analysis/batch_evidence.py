"""Batch selection and identity checks shared by the report and visual tools."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Optional


_BATCH_ID = re.compile(r"\d{8}T\d{13}Z_(?:[\da-f]{32}|[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12})", re.I)


class Batch:
    """Never silently replace an incomplete batch with an older successful one."""

    def __init__(self, raw_root: Path, batch_id: Optional[str], configs_dir: Path):
        self.id = batch_id or max(
            (p.name for p in raw_root.glob("*") if p.is_dir() and _BATCH_ID.fullmatch(p.name)),
            default="",
        )
        self.root = raw_root / self.id
        self.runs = []
        self.ids = Counter()
        if not self.id:
            return
        if not _BATCH_ID.fullmatch(self.id) or self.root.is_symlink():
            raise ValueError("Invalid batch ID or directory")
        ledger = json.loads((self.root / "ledger.json").read_text(encoding="utf-8-sig"))
        if (not isinstance(ledger, dict) or ledger.get("batch_id") != self.id
                or not isinstance(ledger.get("runs"), list)
                or not all(isinstance(r, dict) for r in ledger["runs"])):
            raise ValueError("Malformed or mismatched batch ledger")
        # Do not reinterpret old samples using a revised matrix, camera or quality preset.
        configs = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in configs_dir.glob("*.json")}
        if ledger.get("provenance", {}).get("configs") != configs:
            raise ValueError("Configuration digest mismatch. Supply the original --configs-dir.")
        track = Path(__file__).resolve().parents[2] / "SharedAssets/Tracks/circuit_data.json"
        if ledger["provenance"].get("circuit_sha256") != hashlib.sha256(track.read_bytes()).hexdigest():
            raise ValueError("Replay track digest mismatch")
        self.runs = ledger["runs"]
        self.ids.update(r.get("run_id") for r in self.runs if isinstance(r.get("run_id"), str))

    def entries(self, engine: str, test_id: str) -> list[dict]:
        return [r for r in self.runs if r.get("engine") == engine and r.get("test_id") == test_id]

    def check(self, directory: Path, entry: dict, expected: dict, config: dict) -> dict:
        meta = json.loads((directory / "run_meta.json").read_text(encoding="utf-8-sig"))
        if meta != entry:
            raise ValueError("run_meta.json differs from ledger")
        run_id = meta.get("run_id")
        if not isinstance(run_id, str) or not run_id.strip() or self.ids[run_id] != 1:
            raise ValueError("Missing or duplicate run_id")
        if directory.resolve() != Path(meta["output_dir"]).resolve() or directory.is_symlink():
            raise ValueError("Wrong output directory")
        require(meta, {**expected, "batch_id": self.id, "status": "COMPLETED", "exit_code": 0})
        peers = [r for r in self.runs if r.get("status") == "COMPLETED"]
        self._check_digest(meta, "exe_sha256", [r for r in peers if r.get("engine") == meta["engine"]])
        if meta["suite"] in ("core", "ablation"):
            self._check_digest(meta, "pm_sha256", [r for r in peers if r.get("suite") in ("core", "ablation")])
        require(meta["config"], config)
        return meta

    @staticmethod
    def _check_digest(meta: dict, field: str, peers: list[dict]) -> None:
        digest = meta.get(field)
        if (not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
                or any(r.get(field) != digest for r in peers)):
            raise ValueError(f"Missing or inconsistent {field}")


def require(actual: dict, expected: dict[str, Any]) -> None:
    if not isinstance(actual, dict):
        raise ValueError("Expected an object")
    for key, value in expected.items():
        if type(actual.get(key)) is not type(value) or actual.get(key) != value:
            raise ValueError(f"Missing or mismatched {key}")
