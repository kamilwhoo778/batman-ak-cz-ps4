#!/usr/bin/env python3
"""Build an RE Engine patch PAK (KPKA v4.0, uncompressed) from the
Lokalizace.net PC translation so the PS5 build of Resident Evil Requiem can load it.

PC loose files live under natives/stm/. The PS5 build resolves natives/ps5/.
By default every file is indexed under both prefixes; both TOC entries point at
the same data, so the extra prefix costs 48 bytes per file and nothing else.

Usage: build_pak.py [--prefixes natives/ps5/[,natives/stm/]] [--compression none|zstd]
                    [--checksum real|zero] <translation_root_containing_natives> <out.pak>
"""
import argparse
import os
import struct
import sys

import xxhash

SEED = 0xFFFFFFFF
PREFIXES = ("natives/ps5/", "natives/stm/")


def murmur3_32(data: bytes, seed: int = SEED) -> int:
    c1, c2 = 0xCC9E2D51, 0x1B873593
    h = seed
    n = len(data)
    rounded = n & ~3
    for i in range(0, rounded, 4):
        k = int.from_bytes(data[i:i + 4], "little")
        k = (k * c1) & 0xFFFFFFFF
        k = ((k << 15) | (k >> 17)) & 0xFFFFFFFF
        k = (k * c2) & 0xFFFFFFFF
        h ^= k
        h = ((h << 13) | (h >> 19)) & 0xFFFFFFFF
        h = (h * 5 + 0xE6546B64) & 0xFFFFFFFF
    tail = data[rounded:]
    if tail:
        k = int.from_bytes(tail, "little")
        k = (k * c1) & 0xFFFFFFFF
        k = ((k << 15) | (k >> 17)) & 0xFFFFFFFF
        k = (k * c2) & 0xFFFFFFFF
        h ^= k
    h ^= n
    h ^= h >> 16
    h = (h * 0x85EBCA6B) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * 0xC2B2AE35) & 0xFFFFFFFF
    h ^= h >> 16
    return h


def path_hash(path: str) -> int:
    lo = murmur3_32(path.lower().encode("utf-16-le"))
    hi = murmur3_32(path.upper().encode("utf-16-le"))
    return (hi << 32) | lo


def data_checksum(buf: bytes) -> int:
    # Same as REE.Packer: (xxh64 << 32 | xxh32(xxh64 bytes)), truncated to 64 bits.
    h64 = xxhash.xxh64_intdigest(buf, SEED)
    h32 = xxhash.xxh32_intdigest(struct.pack("<Q", h64), SEED)
    return ((h64 << 32) | h32) & 0xFFFFFFFFFFFFFFFF


def collect(root: str):
    base = os.path.join(root, "natives", "stm")
    out = []
    for d, _, files in os.walk(base):
        for f in files:
            full = os.path.join(d, f)
            rel = os.path.relpath(full, base).replace(os.sep, "/")
            out.append((rel, full))
    out.sort()
    return out


def build(root: str, out_path: str, *, prefixes=PREFIXES, compression="none",
          checksum="real"):
    """Write a KPKA v4.0 patch PAK of every file under <root>/natives/stm/.

    prefixes: TOC path prefixes each file is indexed under (all share one blob).
    compression: "none" (attr 0) or "zstd" (attr 2, compSize = compressed length).
    checksum: "real" ((xxh64 << 32) | xxh32 of the uncompressed bytes) or "zero".
    """
    if compression not in ("none", "zstd"):
        raise ValueError(f"compression must be none or zstd, not {compression!r}")
    if checksum not in ("real", "zero"):
        raise ValueError(f"checksum must be real or zero, not {checksum!r}")
    prefixes = tuple(prefixes)
    files = collect(root)
    if not files:
        sys.exit("no files under natives/stm")
    if compression == "zstd":
        import zstandard
        cctx = zstandard.ZstdCompressor()
    n_entries = len(files) * len(prefixes)
    header_size = 16 + n_entries * 48
    entries = []
    blobs = []
    offset = header_size
    for rel, full in files:
        buf = open(full, "rb").read()
        csum = data_checksum(buf) if checksum == "real" else 0
        if compression == "zstd":
            blob, attr = cctx.compress(buf), 2
        else:
            blob, attr = buf, 0
        for p in prefixes:
            entries.append((path_hash(p + rel), offset, len(blob), len(buf), attr, csum))
        blobs.append(blob)
        offset += len(blob)
    entries.sort(key=lambda e: e[0])
    if len({e[0] for e in entries}) != len(entries):
        sys.exit("hash collision")
    with open(out_path, "wb") as fh:
        # magic KPKA, major 4, minor 0, feature 0, count, fingerprint
        fh.write(struct.pack("<IBBHII", 0x414B504B, 4, 0, 0, n_entries, 0xDEC0ADDE))
        for e in entries:
            fh.write(struct.pack("<QqqqqQ", *e))
        for b in blobs:
            fh.write(b)
    print(f"{out_path}: {len(files)} files, {n_entries} TOC entries, {offset} bytes")


def main(argv=None):
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("root")
    ap.add_argument("out")
    ap.add_argument("--prefixes", default=",".join(PREFIXES),
                    help="comma-separated TOC prefixes (default: both)")
    ap.add_argument("--compression", choices=("none", "zstd"), default="none")
    ap.add_argument("--checksum", choices=("real", "zero"), default="real")
    a = ap.parse_args(argv)
    prefixes = tuple(p for p in a.prefixes.split(",") if p)
    build(a.root, a.out, prefixes=prefixes, compression=a.compression, checksum=a.checksum)


if __name__ == "__main__":
    main()
