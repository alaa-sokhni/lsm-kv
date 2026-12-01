# lsm-kv

A small, persistent key-value store built on a **log-structured merge tree**, written from scratch in Python with no dependencies. It is the same core design used by LevelDB, RocksDB and Cassandra.

## Features

- **Write-ahead log** with CRC32 per record. After a crash the log is replayed, and a torn or corrupt tail is ignored safely.
- **Memtable** in memory, flushed to an immutable **SSTable** when it passes a size limit.
- **SSTables** with a sparse index (one entry per 16 keys) and a **Bloom filter**, so lookups for missing keys usually touch no disk.
- **Tombstones** for deletes, which correctly shadow older tables.
- **Compaction** merges tables, keeps the newest value per key, and drops tombstones.
- **Ordered range scans** through a k-way merge (`heapq.merge`) across the memtable and all tables.
- Thread-safe with a re-entrant lock. Atomic table writes (write to temp file, fsync, rename).
- Small CLI and a benchmark script.

## Usage

```python
from lsmkv import DB

with DB("./data") as db:
    db.put(b"user:1", b"alaa")
    db.put(b"user:2", b"sam")
    db.delete(b"user:2")
    print(db.get(b"user:1"))                      # b'alaa'
    print(list(db.scan(b"user:", b"user;")))      # ordered range
```

CLI:

```bash
printf 'put a 1\nput b 2\nget a\nscan\n' | python -m lsmkv ./data
```

## Architecture

```
put/delete --> WAL (append, crc) --> memtable (dict)
                                         | flush when full
                                         v
              newest  SSTable N ... SSTable 1  oldest
              [records][sparse index][bloom bits][footer]
get: memtable -> tables newest to oldest (bloom check, index bisect, short scan)
compaction: k-way merge of all tables -> one table, tombstones dropped
```

Files: `wal.py` (log and recovery), `bloom.py`, `sstable.py` (format and reads), `db.py` (engine).

## Tests and benchmark

```bash
python -m unittest -v
python bench.py 50000
```

The test suite includes a randomized test that applies thousands of puts and deletes against both the store and a plain `dict` (with tiny memtables to force flushes and compactions) and checks they always agree. Sample benchmark on a laptop-class VM (pure Python): about 270k writes/s, 120k reads/s.

## Design trade-offs

- Compaction is a simple full merge. Leveled or size-tiered compaction would bound write amplification better.
- Tombstones are dropped only because compaction is full. A partial compaction would have to keep them.
- WAL `fsync` per write is off by default for speed; pass `sync=True` for durability on power loss.
