#!/usr/bin/env python3
"""Parse every *.msg.23 under <root>/natives/ with REMSG_lax and check that
writeMSG() reproduces the file byte-for-byte.

Usage: PYTHONPATH=pylib:REMSG_Converter/src python3 tools/check_msg.py <root>
"""
import io
import os
import sys

from REMSG_lax import MSG


def main(root):
    paths = []
    for d, _, files in os.walk(os.path.join(root, "natives")):
        paths += [os.path.join(d, f) for f in files if f.endswith(".msg.23")]
    paths.sort()
    if not paths:
        sys.exit(f"no *.msg.23 under {root}/natives")
    ok = 0
    for p in paths:
        src = open(p, "rb").read()
        try:
            msg = MSG()
            msg.readMSG(io.BytesIO(src))
            out = bytes(msg.writeMSG())
        except Exception as e:  # report and keep counting the rest
            print(f"FAIL parse {p}: {e}")
            continue
        if out != src:
            print(f"FAIL round-trip {p}: {len(out)} != {len(src)} bytes or content differs")
            continue
        ok += 1
    print(f"{ok}/{len(paths)} MSG parsed and round-tripped")
    sys.exit(0 if ok == len(paths) else 1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
