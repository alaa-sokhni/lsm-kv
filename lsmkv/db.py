"""LSM-tree key-value store: memtable + WAL, SSTable flush, size-tiered compaction."""
import glob
import heapq
import os
import threading
from typing import Iterator

from .sstable import SSTable
from .wal import WAL

TOMBSTONE = None


class DB:
    def __init__(self, path: str, memtable_limit: int = 1 << 20, compact_at: int = 4, sync: bool = False):
        self.path = path
        self.memtable_limit = memtable_limit
        self.compact_at = compact_at
        self.lock = threading.RLock()
        os.makedirs(path, exist_ok=True)
        self.mem: dict[bytes, bytes | None] = {}
        self.mem_bytes = 0
        self.seq = 0
        self.tables: list[SSTable] = []  # oldest first
        for p in sorted(glob.glob(os.path.join(path, "*.sst"))):
            self.tables.append(SSTable(p))
            self.seq = max(self.seq, int(os.path.basename(p).split(".")[0]) + 1)
        wal_path = os.path.join(path, "wal.log")
        for k, v in WAL.replay(wal_path):  # crash recovery
            self._mem_put(k, v)
        self.wal = WAL(wal_path, sync=sync)

    def _mem_put(self, k, v):
        old = self.mem.get(k)
        self.mem_bytes += len(k) + (len(v) if v else 0) - (len(k) + len(old) if k in self.mem and old else (len(k) if k in self.mem else 0))
        self.mem[k] = v

    def put(self, key: bytes, value: bytes) -> None:
        with self.lock:
            self.wal.append(key, value)
            self._mem_put(key, value)
            self._maybe_flush()

    def delete(self, key: bytes) -> None:
        with self.lock:
            self.wal.append(key, TOMBSTONE)
            self._mem_put(key, TOMBSTONE)
            self._maybe_flush()

    def get(self, key: bytes) -> bytes | None:
        with self.lock:
            if key in self.mem:
                return self.mem[key]
            for t in reversed(self.tables):  # newest first
                found, v = t.get(key)
                if found:
                    return v
            return None

    def scan(self, start: bytes | None = None, end: bytes | None = None) -> Iterator[tuple[bytes, bytes]]:
        """Merged, ordered iteration; newest source wins; tombstones hidden."""
        with self.lock:
            mem_items = sorted((k, v) for k, v in self.mem.items() if start is None or k >= start)
            sources = [iter(mem_items)] + [t.items(start) for t in reversed(self.tables)]
            tagged = [((k, rank, v) for k, v in src) for rank, src in enumerate(sources)]
            last = object()
            for k, _, v in heapq.merge(*tagged, key=lambda x: (x[0], x[1])):
                if k == last:
                    continue
                last = k
                if end is not None and k >= end:
                    return
                if v is not None:
                    yield k, v

    def _maybe_flush(self):
        if self.mem_bytes >= self.memtable_limit:
            self.flush()

    def flush(self) -> None:
        with self.lock:
            if not self.mem:
                return
            p = os.path.join(self.path, f"{self.seq:08d}.sst")
            self.seq += 1
            t = SSTable.write(p, sorted(self.mem.items()))
            self.tables.append(t)
            self.mem.clear()
            self.mem_bytes = 0
            self.wal.delete_file()
            self.wal = WAL(os.path.join(self.path, "wal.log"))
            if len(self.tables) >= self.compact_at:
                self.compact()

    def compact(self) -> None:
        """Merge all tables into one. Tombstones are dropped (full compaction)."""
        with self.lock:
            if len(self.tables) < 2:
                return
            tagged = [((k, r, v) for k, v in t.items()) for r, t in enumerate(reversed(self.tables))]
            merged, last = [], object()
            for k, _, v in heapq.merge(*tagged, key=lambda x: (x[0], x[1])):
                if k == last:
                    continue
                last = k
                if v is not None:
                    merged.append((k, v))
            old = self.tables
            p = os.path.join(self.path, f"{self.seq:08d}.sst")
            self.seq += 1
            new = SSTable.write(p, merged)
            self.tables = [new] if new else []
            for t in old:
                os.remove(t.path)

    def close(self) -> None:
        with self.lock:
            self.flush()
            self.wal.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
