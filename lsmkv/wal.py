"""Write-ahead log. Record: crc32 | key_len | val_len | flag | key | value."""
import os
import struct
import zlib

HEADER = struct.Struct(">IIIB")  # crc, klen, vlen, tombstone flag


class WAL:
    def __init__(self, path: str, sync: bool = False):
        self.path = path
        self.sync = sync
        self.f = open(path, "ab")

    def append(self, key: bytes, value: bytes | None) -> None:
        tomb = value is None
        v = b"" if tomb else value
        body = struct.pack(">IIB", len(key), len(v), int(tomb)) + key + v
        self.f.write(struct.pack(">I", zlib.crc32(body)) + body)
        self.f.flush()
        if self.sync:
            os.fsync(self.f.fileno())

    def close(self) -> None:
        self.f.close()

    def delete_file(self) -> None:
        self.close()
        if os.path.exists(self.path):
            os.remove(self.path)

    @staticmethod
    def replay(path: str):
        """Yield (key, value|None). Stops at the first torn or corrupt record."""
        if not os.path.exists(path):
            return
        with open(path, "rb") as f:
            while True:
                head = f.read(4 + 9)
                if len(head) < 13:
                    return
                crc = struct.unpack(">I", head[:4])[0]
                klen, vlen, tomb = struct.unpack(">IIB", head[4:])
                payload = f.read(klen + vlen)
                if len(payload) < klen + vlen or zlib.crc32(head[4:] + payload) != crc:
                    return
                yield payload[:klen], (None if tomb else payload[klen:])
