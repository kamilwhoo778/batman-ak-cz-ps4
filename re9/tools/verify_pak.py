#!/usr/bin/env python3
"""Read a built PAK back and check every translation file is reachable under
each prefix the TOC uses (natives/ps5/ and/or natives/stm/), with identical
bytes after decompression and a real or zero checksum.

The prefixes, compression (attr 0 none / 2 zstd) and checksum mode are detected
from the PAK. Each must be uniform across all entries, and every entry in the
TOC must map to a translation file. Pass --prefixes/--compression/--checksum to
also assert the expected values.

Usage: verify_pak.py [--prefixes P[,P]] [--compression none|zstd]
                     [--checksum real|zero] <pak> <translation_root_containing_natives>
"""
import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
from build_pak import PREFIXES, collect, data_checksum, path_hash  # noqa: E402

COMPRESSION = {0: "none", 2: "zstd"}


def main(pak, root, prefixes=None, compression=None, checksum=None):
    data = open(pak, "rb").read()
    magic, major, minor, feat, count, fp = struct.unpack_from("<IBBHII", data, 0)
    assert magic == 0x414B504B and (major, minor, feat) == (4, 0, 0), "bad header"
    toc = {}
    for i in range(count):
        h, off, csize, size, attr, csum = struct.unpack_from("<QqqqqQ", data, 16 + i * 48)
        assert attr in COMPRESSION, f"unsupported attr {attr:#x}"
        assert off + csize <= len(data), "entry past end of file"
        if attr == 0:
            assert csize == size
        toc[h] = (off, csize, size, attr, csum)
    files = collect(root)
    used = tuple(p for p in PREFIXES if any(path_hash(p + rel) in toc for rel, _ in files))
    assert used, "no translation path found under any known prefix"
    if prefixes is not None:
        assert used == tuple(prefixes), f"prefixes {used} != expected {tuple(prefixes)}"
    modes = {COMPRESSION[e[3]] for e in toc.values()}
    assert len(modes) == 1, f"mixed compression {modes}"
    mode = modes.pop()
    if compression is not None:
        assert mode == compression, f"compression {mode} != expected {compression}"
    if mode == "zstd":
        import zstandard
        dctx = zstandard.ZstdDecompressor()
    csum_modes = set()
    checked = 0
    for rel, full in files:
        src = open(full, "rb").read()
        for p in used:
            off, csize, size, attr, csum = toc[path_hash(p + rel)]
            blob = data[off:off + csize]
            if attr == 2:
                blob = dctx.decompress(blob, max_output_size=size)
            assert size == len(src) and blob == src, rel
            if csum == 0:
                csum_modes.add("zero")
            else:
                assert csum == data_checksum(src), rel
                csum_modes.add("real")
            checked += 1
    assert len(csum_modes) == 1, f"mixed checksum modes {csum_modes}"
    cmode = csum_modes.pop()
    if checksum is not None:
        assert cmode == checksum, f"checksum {cmode} != expected {checksum}"
    assert checked == count, (checked, count)
    print(f"OK: {checked} entries verified, header v{major}.{minor}, {len(data)} bytes, "
          f"prefixes={','.join(used)}, compression={mode}, checksum={cmode}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("pak")
    ap.add_argument("root")
    ap.add_argument("--prefixes")
    ap.add_argument("--compression", choices=("none", "zstd"))
    ap.add_argument("--checksum", choices=("real", "zero"))
    a = ap.parse_args()
    pre = tuple(p for p in a.prefixes.split(",") if p) if a.prefixes else None
    main(a.pak, a.root, pre, a.compression, a.checksum)
