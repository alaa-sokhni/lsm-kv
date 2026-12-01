import os
import random
import shutil
import tempfile
import unittest

from lsmkv import DB
from lsmkv.wal import WAL


class DBTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_put_get_delete(self):
        with DB(self.d) as db:
            db.put(b"a", b"1"); db.put(b"b", b"2"); db.delete(b"a")
            self.assertIsNone(db.get(b"a"))
            self.assertEqual(db.get(b"b"), b"2")

    def test_persistence_across_flush_and_reopen(self):
        with DB(self.d, memtable_limit=200) as db:
            for i in range(500):
                db.put(f"k{i:04d}".encode(), f"v{i}".encode())
        with DB(self.d) as db:
            self.assertEqual(db.get(b"k0123"), b"v123")
            self.assertEqual(len(list(db.scan())), 500)

    def test_wal_recovery_after_crash(self):
        db = DB(self.d)
        db.put(b"x", b"y")
        db.wal.f.flush()  # simulate crash: no close(), no flush to SSTable
        with DB(self.d) as db2:
            self.assertEqual(db2.get(b"x"), b"y")

    def test_torn_wal_tail_is_ignored(self):
        db = DB(self.d)
        db.put(b"good", b"1")
        db.wal.f.write(b"\x00\x01garbage")
        db.wal.f.flush()
        self.assertEqual(list(WAL.replay(os.path.join(self.d, "wal.log"))), [(b"good", b"1")])

    def test_tombstone_shadows_older_table(self):
        with DB(self.d, compact_at=99) as db:
            db.put(b"k", b"old"); db.flush()
            db.delete(b"k"); db.flush()
            self.assertIsNone(db.get(b"k"))
            self.assertEqual(list(db.scan()), [])
            db.compact()
            self.assertIsNone(db.get(b"k"))

    def test_scan_range_and_order(self):
        with DB(self.d, memtable_limit=100, compact_at=99) as db:
            for i in random.sample(range(100), 100):
                db.put(f"{i:03d}".encode(), b"v")
            keys = [k for k, _ in db.scan(b"010", b"020")]
            self.assertEqual(keys, [f"{i:03d}".encode() for i in range(10, 20)])

    def test_matches_dict_model_randomized(self):
        rnd = random.Random(7)
        model = {}
        with DB(self.d, memtable_limit=300, compact_at=3) as db:
            for _ in range(3000):
                k = f"k{rnd.randrange(200)}".encode()
                if rnd.random() < 0.25:
                    db.delete(k); model.pop(k, None)
                else:
                    v = str(rnd.random()).encode()
                    db.put(k, v); model[k] = v
            for k in {f"k{i}".encode() for i in range(200)}:
                self.assertEqual(db.get(k), model.get(k))
            self.assertEqual(dict(db.scan()), model)


if __name__ == "__main__":
    unittest.main()
