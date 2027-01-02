#!/usr/bin/env python3
"""Put the Czech text into the PS5 game's own MSG files and build the patch PAK.

Input: ps5_msg.zip from tools/ps5_fetch_msg.py (PS5 originals + manifest.json)
and the Czech v1.5.8 tree (cz/). For every PS5 entry whose GUID (or, failing
that, name) is in the Czech file, the English slot (language 1) gets the Czech
string. Every other PS5 entry and every other language slot stays as it is.

Output: out/from_console/re_chunk_000.pak.patch_004.pak (natives/ps5/ only,
uncompressed, real checksum, via build_pak.build) and RE9_PS5_CZ_FROM_CONSOLE.zip.
The merged MSG files are staged in out/from_console/merged/natives/stm/ because
build_pak.collect() reads that tree; their TOC paths are natives/ps5/.

Usage: PYTHONPATH=pylib:REMSG_Converter/src python3 tools/merge_cz_ps5.py ps5_msg.zip [cz]
       PYTHONPATH=pylib:REMSG_Converter/src python3 tools/merge_cz_ps5.py --self-test
"""
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile
import zlib

from REMSG_lax import MSG

import build_pak

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREFIX = "natives/ps5/"
EN = 1  # via.Language English; the translation stores Czech here
PAK_NAME = "re_chunk_000.pak.patch_004.pak"


def parse(buf):
    msg = MSG()
    msg.readMSG(io.BytesIO(buf))
    return msg


def decode(zf, rec):
    """Bytes of one fetched file, decompressing what the phone could not."""
    blob = zf.read(rec["member"])
    if not rec.get("raw"):
        return blob
    if rec.get("encryption"):
        raise ValueError(f"{rec['path']}: unknown encryption type {rec['encryption']}")
    import zstandard
    dctx = zstandard.ZstdDecompressor()
    size = rec["decompSize"] or rec["compSize"]
    if "chunks" in rec:
        block, out, pos = rec["chunks"]["block_size"], [], 0
        for clen in rec["chunks"]["lens"]:
            part = blob[pos:pos + clen]
            pos += clen
            out.append(part if clen == block else dctx.decompress(part, max_output_size=block))
        return b"".join(out)[:size]
    if rec["compression"] == 2:
        return dctx.decompress(blob, max_output_size=size)
    if rec["compression"] == 1:
        return zlib.decompress(blob, -15)
    raise ValueError(f"{rec['path']}: unknown compression {rec['compression']}")


def merge_msg(ps5_buf, cz_buf):
    """Return (merged bytes, matched, skipped, unused Czech entries)."""
    ps5, cz = parse(ps5_buf), parse(cz_buf)
    by_guid = {e.guid: e.langs[EN] for e in cz.entrys}
    by_name = {e.name: e.langs[EN] for e in cz.entrys}
    used, matched = set(), 0
    for e in ps5.entrys:
        if e.guid in by_guid:
            e.langs[EN], key = by_guid[e.guid], e.guid
        elif e.name in by_name:
            e.langs[EN], key = by_name[e.name], e.name
        else:
            continue
        matched += 1
        used.add(key)
    unused = sum(1 for e in cz.entrys if e.guid not in used and e.name not in used)
    out = bytes(ps5.writeMSG())
    if bytes(parse(out).writeMSG()) != out:
        raise ValueError("merged file does not round-trip")
    return out, matched, len(ps5.entrys) - matched, unused


def merge(ps5_zip, cz_root, work_dir, zip_path, install_md):
    stage = os.path.join(work_dir, "merged")
    shutil.rmtree(stage, ignore_errors=True)
    with zipfile.ZipFile(ps5_zip) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        n = 0
        for rec in sorted(manifest["files"], key=lambda r: r["path"]):
            rel = rec["path"][len(PREFIX):]
            cz_path = os.path.join(cz_root, "natives", "stm", *rel.split("/"))
            if not os.path.isfile(cz_path):
                print(f"{rel}: no Czech file, left out")
                continue
            out, matched, skipped, unused = merge_msg(decode(zf, rec), open(cz_path, "rb").read())
            dst = os.path.join(stage, "natives", "stm", *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as fh:
                fh.write(out)
            n += 1
            print(f"{rel}: {matched} matched, {skipped} skipped (kept English), "
                  f"{unused} Czech entries not in the PS5 file")
    if not n:
        sys.exit("nothing merged")
    for rel in manifest.get("missing", []):
        print(f"{rel[len(PREFIX):]}: not in the game, left out")
    pak = os.path.join(work_dir, PAK_NAME)
    build_pak.build(stage, pak, prefixes=(PREFIX,), compression="none", checksum="real")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(pak, PAK_NAME)
        if install_md and os.path.isfile(install_md):
            # Only the 5 install steps; the "## ..." console-fetch section is for FINAL.
            note = open(install_md, encoding="utf-8").read().split("\n## ", 1)[0]
            z.writestr(os.path.basename(install_md), note.rstrip("\n") + "\n")
    print(f"{zip_path}: {n} merged files")
    return stage, pak


def self_test():
    """Stand-in PS5 original = Czech gui_common with English placeholders in slot 1."""
    import verify_pak
    rel = "message/gui/gui_common.msg.23"
    cz_root = os.path.join(REPO, "cz")
    cz_buf = open(os.path.join(cz_root, "natives", "stm", *rel.split("/")), "rb").read()
    fake = parse(cz_buf)
    for e in fake.entrys:
        e.langs[EN] = "EN " + e.name
    fake_buf = bytes(fake.writeMSG())
    with tempfile.TemporaryDirectory() as tmp:
        ps5_zip = os.path.join(tmp, "ps5_msg.zip")
        with zipfile.ZipFile(ps5_zip, "w") as z:
            z.writestr(PREFIX + rel, fake_buf)
            z.writestr("manifest.json", json.dumps({"files": [
                dict(path=PREFIX + rel, member=PREFIX + rel, raw=False, compression=0,
                     compSize=len(fake_buf), decompSize=len(fake_buf))], "missing": []}))
        saved, sys.stdout = sys.stdout, io.StringIO()
        try:
            stage, pak = merge(ps5_zip, cz_root, tmp, os.path.join(tmp, "out.zip"), None)
            verify_pak.main(pak, stage, prefixes=(PREFIX,), compression="none", checksum="real")
        finally:
            log, sys.stdout = sys.stdout.getvalue(), saved
        assert f"{rel}: 304 matched, 0 skipped" in log, log
        merged_buf = open(os.path.join(stage, "natives", "stm", *rel.split("/")), "rb").read()
        with zipfile.ZipFile(os.path.join(tmp, "out.zip")) as z:
            assert z.namelist() == [PAK_NAME]
    merged, cz, fake = parse(merged_buf), parse(cz_buf), parse(fake_buf)
    assert bytes(merged.writeMSG()) == merged_buf  # round-trips
    assert len(merged.entrys) == 304
    czmap = {e.guid: e.langs[EN] for e in cz.entrys}
    for m, f in zip(merged.entrys, fake.entrys):
        assert m.guid == f.guid and m.name == f.name
        assert m.langs[EN] == czmap[m.guid]  # Czech in slot 1
        assert m.langs[:EN] + m.langs[EN + 1:] == f.langs[:EN] + f.langs[EN + 1:]
    assert {e.name: e.langs[EN] for e in merged.entrys}["Com_Yes"] == "Ano"
    print("merge self-test OK")


def main(argv):
    if argv[:1] == ["--self-test"]:
        self_test()
        return
    if not 1 <= len(argv) <= 2:
        sys.exit(__doc__)
    cz_root = argv[1] if len(argv) == 2 else os.path.join(REPO, "cz")
    work = os.path.join(REPO, "out", "from_console")
    os.makedirs(work, exist_ok=True)
    merge(argv[0], cz_root, work, os.path.join(REPO, "RE9_PS5_CZ_FROM_CONSOLE.zip"),
          os.path.join(REPO, "out", "INSTALL_CZ.md"))


if __name__ == "__main__":
    main(sys.argv[1:])
