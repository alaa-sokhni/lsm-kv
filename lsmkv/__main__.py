"""Tiny CLI: python -m lsmkv <dir>  then: put k v | get k | del k | scan [a] [b] | flush | compact | quit"""
import sys

from .db import DB


def main():
    d = sys.argv[1] if len(sys.argv) > 1 else "./data"
    with DB(d) as db:
        for line in sys.stdin if not sys.stdin.isatty() else iter(lambda: input("lsm> "), "quit"):
            p = line.split()
            if not p:
                continue
            cmd, a = p[0], [x.encode() for x in p[1:]]
            if cmd == "put" and len(a) == 2:
                db.put(a[0], a[1]); print("OK")
            elif cmd == "get" and len(a) == 1:
                v = db.get(a[0]); print(v.decode() if v is not None else "(nil)")
            elif cmd == "del" and len(a) == 1:
                db.delete(a[0]); print("OK")
            elif cmd == "scan":
                for k, v in db.scan(*(a[:2] + [None] * (2 - len(a[:2])))):
                    print(k.decode(), v.decode())
            elif cmd == "flush":
                db.flush(); print("OK")
            elif cmd == "compact":
                db.compact(); print("OK")
            elif cmd == "quit":
                break
            else:
                print("unknown command")


if __name__ == "__main__":
    main()
