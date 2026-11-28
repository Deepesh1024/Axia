"""Content-addressed object storage.

Local filesystem backend by default; the interface matches what an S3/MinIO
backend needs (put/get by key, sha256 content addressing), so swapping in
boto3 is a contained change (see TASKS.md).
"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

from .config import settings


class LocalObjectStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = key.replace("..", "_").lstrip("/")
        return self.root / safe

    def put_bytes(self, key: str, data: bytes) -> str:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(p.with_suffix(p.suffix + ".gz"), "wb") as f:
            f.write(data)
        return hashlib.sha256(data).hexdigest()

    def get_bytes(self, key: str) -> bytes | None:
        p = self._path(key).with_suffix(self._path(key).suffix + ".gz")
        if not p.exists():
            return None
        with gzip.open(p, "rb") as f:
            return f.read()

    def exists(self, key: str) -> bool:
        p = self._path(key)
        return p.with_suffix(p.suffix + ".gz").exists()

    def put_json(self, key: str, obj: Any) -> str:
        return self.put_bytes(key, json.dumps(obj, default=str, sort_keys=True).encode())

    def get_json(self, key: str) -> Any:
        b = self.get_bytes(key)
        return None if b is None else json.loads(b)


store = LocalObjectStore(settings.object_store_dir)


def sha256_json(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, default=str, sort_keys=True).encode()).hexdigest()
