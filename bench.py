"""Quick benchmark: python bench.py [n]"""
import shutil
import sys
import tempfile
import time

from lsmkv import DB

n = int(sys.argv[1]) if len(sys.argv) > 1 else 50000
d = tempfile.mkdtemp()
with DB(d, memtable_limit=1 << 20) as db:
    t = time.perf_counter()
    for i in range(n):
        db.put(f"key{i:08d}".encode(), b"x" * 100)
    w = time.perf_counter() - t
    t = time.perf_counter()
    for i in range(0, n, 7):
        assert db.get(f"key{i:08d}".encode())
    r = time.perf_counter() - t
    t = time.perf_counter()
    for i in range(2000):
        assert db.get(f"missing{i}".encode()) is None
    m = time.perf_counter() - t
    print(f"writes: {n/w:,.0f} ops/s | reads: {n/7/r:,.0f} ops/s | misses (bloom): {2000/m:,.0f} ops/s | sstables: {len(db.tables)}")
shutil.rmtree(d)
