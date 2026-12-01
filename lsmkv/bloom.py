"""Small Bloom filter used to skip SSTables that cannot contain a key."""
import hashlib
import math


class BloomFilter:
    def __init__(self, n_items: int, fp_rate: float = 0.01, bits: bytearray | None = None, k: int | None = None):
        n_items = max(1, n_items)
        self.m = max(8, int(-n_items * math.log(fp_rate) / (math.log(2) ** 2)))
        self.k = k or max(1, int(self.m / n_items * math.log(2)))
        self.bits = bits if bits is not None else bytearray((self.m + 7) // 8)

    def _positions(self, key: bytes):
        d = hashlib.sha256(key).digest()
        h1 = int.from_bytes(d[:8], "big")
        h2 = int.from_bytes(d[8:16], "big") | 1
        for i in range(self.k):
            yield (h1 + i * h2) % self.m

    def add(self, key: bytes) -> None:
        for p in self._positions(key):
            self.bits[p >> 3] |= 1 << (p & 7)

    def __contains__(self, key: bytes) -> bool:
        return all(self.bits[p >> 3] & (1 << (p & 7)) for p in self._positions(key))
