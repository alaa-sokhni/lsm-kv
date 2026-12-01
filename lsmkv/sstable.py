"""Immutable sorted table on disk.

Layout:  [data records][sparse index][bloom bits][footer]
Data record: klen u32 | vlen u32 | tomb u8 | key | value
Footer: index_off u64 | bloom_off u64 | bloom_k u32 | bloom_m u32 | count u32 | magic
"""
import bisect
import os
import struct
from typing import Iterator

from .bloom import BloomFilter

REC = struct.Struct(">IIB")
FOOTER = struct.Struct(">QQIII8s")
MAGIC = b"LSMKV001"
INDEX_EVERY = 16


class SSTable:
    def __init__(self, path: str):
        self.path = path
        with open(path, "rb") as f:
            f.seek(-FOOTER.size, os.SEEK_END)
            idx_off, bloom_off, k, m, self.count, magic = FOOTER.unpack(f.read(FOOTER.size))
            if magic != MAGIC:
                raise ValueError(f"bad sstable: {path}")
            self.data_end = idx_off
            f.seek(idx_off)
            raw = f.read(bloom_off - idx_off)
            bloom_bits = bytearray(f.read(os.path.getsize(path) - FOOTER.size - bloom_off))
        self.index_keys: list[bytes] = []
        self.index_offs: list[int] = []
        pos = 0
        while pos < len(raw):
            klen, off = struct.unpack_from(">IQ", raw, pos)
            pos += 12
            self.index_keys.append(raw[pos:pos + klen])
            self.index_offs.append(off)
            pos += klen
        self.bloom = BloomFilter(1, bits=bloom_bits, k=k)
        self.bloom.m = m

    @staticmethod
    def write(path: str, items) -> "SSTable | None":
        """items: iterable of (key, value|None) sorted by key, unique keys."""
        items = list(items)
        if not items:
            return None
        bloom = BloomFilter(len(items))
        tmp = path + ".tmp"
        index = bytearray()
        with open(tmp, "wb") as f:
            for i, (k, v) in enumerate(items):
                if i % INDEX_EVERY == 0:
                    index += struct.pack(">IQ", len(k), f.tell()) + k
                val = b"" if v is None else v
                f.write(REC.pack(len(k), len(val), int(v is None)) + k + val)
                bloom.add(k)
            idx_off = f.tell()
            f.write(index)
            bloom_off = f.tell()
            f.write(bytes(bloom.bits))
            f.write(FOOTER.pack(idx_off, bloom_off, bloom.k, bloom.m, len(items), MAGIC))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return SSTable(path)

    def _scan_from(self, f, off: int) -> Iterator[tuple[bytes, bytes | None]]:
        f.seek(off)
        while f.tell() < self.data_end:
            klen, vlen, tomb = REC.unpack(f.read(REC.size))
            k = f.read(klen)
            v = f.read(vlen)
            yield k, (None if tomb else v)

    def get(self, key: bytes):
        """Return (found, value|None). value None with found=True means tombstone."""
        if key not in self.bloom or not self.index_keys:
            return False, None
        i = bisect.bisect_right(self.index_keys, key) - 1
        if i < 0:
            return False, None
        with open(self.path, "rb") as f:
            for k, v in self._scan_from(f, self.index_offs[i]):
                if k == key:
                    return True, v
                if k > key:
                    break
        return False, None

    def items(self, start: bytes | None = None) -> Iterator[tuple[bytes, bytes | None]]:
        off = 0
        if start is not None and self.index_keys:
            i = max(0, bisect.bisect_right(self.index_keys, start) - 1)
            off = self.index_offs[i]
        with open(self.path, "rb") as f:
            for k, v in self._scan_from(f, off):
                if start is None or k >= start:
                    yield k, v
