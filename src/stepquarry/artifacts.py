"""Immutable, content-addressed local storage for large tool outputs."""
import hashlib
import os
import re
import tempfile
from pathlib import Path


class Artifacts:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def put(self, data: bytes) -> str:
        key = hashlib.sha256(data).hexdigest()
        fd, tmp = tempfile.mkstemp(dir=self.root)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, self.root / key)
            if os.name == "posix":
                directory = os.open(self.root, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            Path(tmp).unlink(missing_ok=True)
        return key

    def get(self, key: str) -> bytes:
        if not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError("bad artifact id")
        data = (self.root / key).read_bytes()
        if hashlib.sha256(data).hexdigest() != key:
            raise ValueError("artifact integrity failure")
        return data
