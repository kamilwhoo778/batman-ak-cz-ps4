#!/usr/bin/env python3
"""Fetch the PS5 game's own message files (natives/ps5/**/*.msg.23) of
Resident Evil Requiem (PPSA31246) over FTP and pack them into ps5_msg.zip.

Pure Python standard library: runs in a-Shell on an iPhone, no pip.

    python3 ps5_fetch_msg.py                 # PS5 at 192.168.0.190
    python3 ps5_fetch_msg.py 192.168.0.55    # other address
    python3 ps5_fetch_msg.py --self-test     # offline check, no network

Keep the game running on the PS5 (its app0 is only mounted while it runs) and
the PS5 FTP server on (port 2121 or 1337). Only the pak index and the wanted
entries are downloaded, a few MB in total; nothing is written to the PS5.

Format sources: REE.PAK.Tool/REE.Unpacker/.../PakUnpack.cs, PakChunks.cs,
Encryption/PakCipher.cs, Encryption/ResourceCipher.cs and ree-pak-rs
ree-pak-core/src/read/mod.rs, read/chunk_table.rs, pak/cipher/*.rs.
"""
import ftplib
import io
import json
import os
import re
import socket
import struct
import sys
import tempfile
import zipfile
import zlib

TITLE = "PPSA31246"
DEFAULT_HOST = "192.168.0.190"
PORTS = (2121, 1337)
APP0_PARENTS = ("/mnt/sandbox/pfsmnt/", "/mnt/sandbox/")
BACKPORT_DIR = "/data/homebrew/backports/" + TITLE + "/"
PAK_BASE = "re_chunk_000.pak"
PAK_RE = re.compile(r"^re_chunk_000\.pak(?:\.patch_(\d+)\.pak)?$", re.I)
OUT_ZIP = "ps5_msg.zip"
PREFIX = "natives/ps5/"

# The 138 *.msg.23 paths of REE.PAK.Tool/Projects/RE9_STM_Release.list
# (natives/stm/ stripped) plus message/dialog/dialog_battlepl2.msg.23, which the
# v1.5.8 translation also has. Fetched as natives/ps5/<path>.
TARGETS = """
develop/gui/developguimessage.msg.23
develop/message/developoverwriteitem.msg.23
develop/message/dialog_spare.msg.23
importedpackage/dev1term/message/series/dev1_term_reseries.msg.23
importedpackage/dev1term/message/term/dev1_term_common.msg.23
importedpackage/dev1term/message/term/dev1_term_dlc.msg.23
importedpackage/dev1term/message/term/dev1_term_eula.msg.23
importedpackage/dev1term/message/term/dev1_term_gdpr.msg.23
importedpackage/dev1term/message/term/dev1_term_ingame.msg.23
importedpackage/dev1term/message/term/dev1_term_option.msg.23
importedpackage/dev1term/message/term/dev1_term_photomode.msg.23
importedpackage/dev1term/message/term/dev1_term_saveload.msg.23
importedpackage/dev1term/message/term/dev1_term_shopbonus.msg.23
importedpackage/dev1term/message/term/dev1_term_store.msg.23
importedpackage/dev1term/message/term/dev1_term_system.msg.23
importedpackage/dev1term/message/trial/dev1_term_trial.msg.23
message/dialog/dialog_battlepl.msg.23
message/dialog/dialog_centba.msg.23
message/dialog/dialog_centce.msg.23
message/dialog/dialog_centhw.msg.23
message/dialog/dialog_centrb.msg.23
message/dialog/dialog_centuc.msg.23
message/dialog/dialog_ending.msg.23
message/dialog/dialog_ff2nd.msg.23
message/dialog/dialog_hotel3.msg.23
message/dialog/dialog_mange.msg.23
message/dialog/dialog_mangl.msg.23
message/dialog/dialog_mangm2.msg.23
message/dialog/dialog_mangm3.msg.23
message/dialog/dialog_mangu.msg.23
message/dialog/dialog_mangua.msg.23
message/dialog/dialog_mangw.msg.23
message/dialog/dialog_manlc.msg.23
message/dialog/dialog_manlh.msg.23
message/dialog/dialog_manlm.msg.23
message/dialog/dialog_movie.msg.23
message/dialog/dialog_platform.msg.23
message/dialog/dialog_reactionspl.msg.23
message/dialog/dialog_streetms.msg.23
message/dialog/dialog_underco.msg.23
message/dialog/dialog_underhb.msg.23
message/dialog/dialog_underlb.msg.23
message/ec/ec_0003.msg.23
message/ec/ec_0005.msg.23
message/ec/ec_0006.msg.23
message/ec/ec_0007.msg.23
message/ec/ec_0008.msg.23
message/ec/ec_0009.msg.23
message/ec/ec_0010.msg.23
message/ec/ec_0011.msg.23
message/ec/ec_0012.msg.23
message/ec/ec_0013.msg.23
message/ec/ec_0014.msg.23
message/ec/ec_0015.msg.23
message/ec/ec_0016.msg.23
message/ec/ec_0017.msg.23
message/ec/ec_0018.msg.23
message/ec/ec_0019.msg.23
message/gamesystem/activity.msg.23
message/gamesystem/bonus.msg.23
message/gamesystem/charaname.msg.23
message/gamesystem/cstelop.msg.23
message/gamesystem/extra.msg.23
message/gamesystem/file.msg.23
message/gamesystem/item.msg.23
message/gamesystem/objective.msg.23
message/gamesystem/powerupability.msg.23
message/gamesystem/quest.msg.23
message/gamesystem/scenariojump.msg.23
message/gamesystem/searchtelop.msg.23
message/gamesystem/tipscommonid.msg.23
message/gamesystem/tipsgameoverid.msg.23
message/gamesystem/tipssummaryid.msg.23
message/gamesystem/trophy.msg.23
message/gamesystem/tutorial.msg.23
message/gamesystem/tutoriallist.msg.23
message/gui/gui_common.msg.23
message/gui/gui_credits.msg.23
message/gui/gui_dialogbox.msg.23
message/gui/gui_gimmick.msg.23
message/gui/gui_hard.msg.23
message/gui/gui_inventory.msg.23
message/gui/gui_keybindings.msg.23
message/gui/gui_map.msg.23
message/gui/gui_menu.msg.23
message/gui/gui_option.msg.23
message/gui/gui_pause.msg.23
message/gui/gui_pc.msg.23
message/gui/gui_savearea.msg.23
message/gui/gui_saveload.msg.23
message/gui/gui_telop.msg.23
message/soundsupport/soundsupport_dialog_centba.msg.23
message/soundsupport/soundsupport_dialog_centce.msg.23
message/soundsupport/soundsupport_dialog_centhw.msg.23
message/soundsupport/soundsupport_dialog_centrb.msg.23
message/soundsupport/soundsupport_dialog_centuc.msg.23
message/soundsupport/soundsupport_dialog_ending.msg.23
message/soundsupport/soundsupport_dialog_ff2nd.msg.23
message/soundsupport/soundsupport_dialog_hotel3.msg.23
message/soundsupport/soundsupport_dialog_mange.msg.23
message/soundsupport/soundsupport_dialog_mangl.msg.23
message/soundsupport/soundsupport_dialog_mangm2.msg.23
message/soundsupport/soundsupport_dialog_mangm3.msg.23
message/soundsupport/soundsupport_dialog_mangu.msg.23
message/soundsupport/soundsupport_dialog_mangua.msg.23
message/soundsupport/soundsupport_dialog_mangw.msg.23
message/soundsupport/soundsupport_dialog_manlc.msg.23
message/soundsupport/soundsupport_dialog_manlh.msg.23
message/soundsupport/soundsupport_dialog_manlm.msg.23
message/soundsupport/soundsupport_dialog_movie.msg.23
message/soundsupport/soundsupport_dialog_streetms.msg.23
message/soundsupport/soundsupport_dialog_underco.msg.23
message/soundsupport/soundsupport_dialog_underhb.msg.23
message/soundsupport/soundsupport_dialog_underlb.msg.23
message/soundsupport/soundsupport_enemy.msg.23
message/soundsupport/soundsupport_hotel2.msg.23
message/soundsupport/soundsupport_level_centba.msg.23
message/soundsupport/soundsupport_level_centce.msg.23
message/soundsupport/soundsupport_level_centhw.msg.23
message/soundsupport/soundsupport_level_centrb.msg.23
message/soundsupport/soundsupport_level_centuc.msg.23
message/soundsupport/soundsupport_level_ending.msg.23
message/soundsupport/soundsupport_level_ff2nd.msg.23
message/soundsupport/soundsupport_level_hotel3.msg.23
message/soundsupport/soundsupport_level_mange.msg.23
message/soundsupport/soundsupport_level_mangl.msg.23
message/soundsupport/soundsupport_level_mangm2.msg.23
message/soundsupport/soundsupport_level_mangm3.msg.23
message/soundsupport/soundsupport_level_mangu.msg.23
message/soundsupport/soundsupport_level_mangua.msg.23
message/soundsupport/soundsupport_level_mangw.msg.23
message/soundsupport/soundsupport_level_manlc.msg.23
message/soundsupport/soundsupport_level_manlh.msg.23
message/soundsupport/soundsupport_level_manlm.msg.23
message/soundsupport/soundsupport_level_streetms.msg.23
message/soundsupport/soundsupport_level_underco.msg.23
message/soundsupport/soundsupport_level_underhb.msg.23
message/soundsupport/soundsupport_level_underlb.msg.23
message/dialog/dialog_battlepl2.msg.23
""".split()

# --- hashing (identical to tools/build_pak.py) -------------------------------

SEED = 0xFFFFFFFF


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


# --- ciphers -----------------------------------------------------------------

# Entry-table key: RSA 129-byte modulus, exponent 0x10001, then XOR
# data[i] ^= i + key[i % 32] * key[i % 29]  (PakCipher.cs, cipher/pak.rs).
PAK_MODULUS = int.from_bytes(bytes.fromhex(
    "7D0BF8C17C23FD3BD47516D23321D81071F97CD13493BA7726FCAB2CEEDAD91C"
    "89E7297BDD8AAE5039B6016D21895DA5A13EA2C08C93133665EBE8DF06176796"
    "062BAC23ED8CB78B90ADEA71C440449D1C7BBAC4B62DD6D24B62D626FC742007"
    "ECE3599AE6AFB9A8358BE0E8D3CD4565B091C4951BF3231EC671CF3E352D6BE3"
    "00"), "little")
PAK_EXPONENT = 0x10001

# Per-resource encryption (attr >> 16 & 0xFF != 0): u64 size, then 128-byte
# blocks; block = key(64) | data(64); plain = data // pow(key, e, m), 8 bytes
# per block (ResourceCipher.cs, cipher/resource.rs).
RES_MODULUS = int.from_bytes(bytes.fromhex(
    "13D79C8988914810D7AA78AEF859DF7D3C43A0D0BB3677B5F05C02AF65D87703"
    "00"), "little")
RES_EXPONENT = int.from_bytes(bytes.fromhex(
    "C0C2771F5B346A01C7D4D7852E422B3B163A171316EA833030DF3FF425932001"
    "00"), "little")


def pak_key(raw_key: bytes) -> bytes:
    k = pow(int.from_bytes(raw_key, "little"), PAK_EXPONENT, PAK_MODULUS)
    return k.to_bytes(max(32, (k.bit_length() + 7) // 8), "little")


def pak_xor(data: bytes, raw_key: bytes) -> bytes:
    """Entry-table cipher. XOR is its own inverse, so this also encrypts."""
    key = pak_key(raw_key)
    # i & 0xFF, i % 32 and i % 29 repeat every 256 * 29 bytes.
    period = 256 * 29
    ks = bytes((i + key[i % 32] * key[i % 29]) & 0xFF for i in range(period))
    n = len(data)
    stream = (ks * (n // period + 1))[:n]
    x = int.from_bytes(data, "little") ^ int.from_bytes(stream, "little")
    return x.to_bytes(n, "little")


def resource_decrypt(buf: bytes) -> bytes:
    (size,) = struct.unpack_from("<Q", buf, 0)
    blocks = (len(buf) - 8) // 128
    out = bytearray(blocks * 8)
    for i in range(blocks):
        b = buf[8 + i * 128: 8 + (i + 1) * 128]
        mod = pow(int.from_bytes(b[:64], "little"), RES_EXPONENT, RES_MODULUS)
        if mod == 0:
            raise ValueError("invalid resource key")
        r = int.from_bytes(b[64:], "little") // mod
        out[i * 8:(i + 1) * 8] = (r & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "little")
    if size > len(out):
        raise ValueError(f"resource size {size} > decrypted {len(out)}")
    return bytes(out[:size])


# --- pak index ---------------------------------------------------------------

F_EXTRA_DATA, F_ENTRY_ENC, F_EXTRA_U32, F_CHUNKS, F_REMAP = 0x04, 0x08, 0x10, 0x20, 0x40
ATTR_CHUNK_INDEX = 1 << 24


def read_index(read_at):
    """Parse header + TOC (+ key, chunk table) of a pak via read_at(offset, n).

    Returns (header dict, list of (hash, offset, csize, dsize, attr, csum),
    chunk table (block_size, [(start, clen), ...]) or None).
    Section order after the TOC follows ree-pak-core read/mod.rs:
    EXTRA_U32, EXTRA_DATA (9 bytes), ENTRY_REMAP, ENTRY_ENCRYPTION key, CHUNK_TABLE.
    """
    magic, major, minor, feat, count, fp = struct.unpack("<IBBHII", read_at(0, 16))
    if magic != 0x414B504B:
        raise ValueError("not a KPKA pak")
    if major != 4:
        raise ValueError(f"unsupported pak version {major}.{minor}")
    hdr = dict(major=major, minor=minor, feature=feat, count=count, fingerprint=fp)
    toc_end = 16 + count * 48
    buf = read_at(16, count * 48 + 4096)  # TOC plus a guess at the sections after it
    toc, tail = buf[:count * 48], buf[count * 48:]
    if len(toc) != count * 48:
        raise ValueError("pak shorter than its entry table")
    pos = 0

    def take(n):
        nonlocal tail, pos
        if pos + n > len(tail):
            tail += read_at(toc_end + len(tail), pos + n - len(tail))
        if pos + n > len(tail):
            raise ValueError("pak ends inside its header sections")
        b = tail[pos:pos + n]
        pos += n
        return b

    if feat & F_EXTRA_U32:
        take(4)
    if feat & F_EXTRA_DATA:
        take(9)
    if feat & F_REMAP:
        (n,) = struct.unpack("<Q", take(8))
        take(16 * n)
    if feat & F_ENTRY_ENC:
        toc = pak_xor(toc, take(128))
    chunks = None
    if feat & F_CHUNKS:
        block, n = struct.unpack("<II", take(8))
        raw = take(8 * n)
        chunks = (block, [(lo | ((meta & 0x3FF) << 32), meta >> 10)
                          for lo, meta in struct.iter_unpack("<II", raw)])
    entries = list(struct.iter_unpack("<QqqqqQ", toc))
    return hdr, entries, chunks


def extract(read_at, entry, chunks):
    """Return (bytes, record). record['raw'] is True when bytes still need
    decompressing off the phone (zstd, or a compression this tool cannot undo)."""
    h, off, csize, dsize, attr, csum = entry
    comp, enc = attr & 0xF, (attr >> 16) & 0xFF
    rec = dict(compression=comp, encryption=enc, compSize=csize, decompSize=dsize,
               attr=attr, raw=False)
    if attr & ATTR_CHUNK_INDEX:
        if chunks is None:
            raise ValueError("chunk-index entry but pak has no chunk table")
        block, table = chunks
        total = dsize or csize
        n = -(-total // block)
        parts, lens = [], []
        for start, clen in table[off:off + n]:
            parts.append(read_at(start, clen))
            lens.append(clen)
        rec["chunks"] = dict(block_size=block, lens=lens)
        if len(lens) != n or sum(map(len, parts)) != sum(lens):
            raise ValueError("chunk table shorter than the entry")
        if all(c == block for c in lens):  # every chunk stored
            return b"".join(parts)[:total], rec
        rec["raw"] = True  # zstd chunks: merge_cz_ps5.py decompresses them
        return b"".join(parts), rec
    data = read_at(off, csize)
    if len(data) != csize:
        raise ValueError(f"entry runs past the end of the pak ({len(data)}/{csize} bytes)")
    if enc:
        if enc > 4:
            rec["raw"] = True
            return data, rec
        data = resource_decrypt(data)
        rec["encryption"] = 0
    if comp == 0:
        return data, rec
    if comp == 1:
        for wbits in (-15, 15):  # C# DeflateStream is raw deflate
            try:
                out = zlib.decompress(data, wbits)
                if len(out) == dsize:
                    rec["compression"] = 0
                    return out, rec
            except zlib.error:
                pass
    rec["raw"] = True
    return data, rec


# --- sources -----------------------------------------------------------------

class FtpSource:
    def __init__(self, host, ports=PORTS):
        self.host, self.port, self.ftp = host, None, None
        errors = []
        for port in ports:
            try:
                self._connect(port)
                self.port = port
                return
            except (OSError, EOFError, ftplib.Error) as e:
                errors.append(f"port {port}: {e}")
        raise SystemExit("Cannot reach the PS5 FTP server at " + host + " (" +
                         "; ".join(errors) + "). Is FTP on and is the phone on the same Wi-Fi?")

    def _connect(self, port):
        print(f"connecting to {self.host}:{port} ...")
        ftp = ftplib.FTP()
        ftp.connect(self.host, port, timeout=20)
        try:
            ftp.login()
        except ftplib.error_perm:
            pass  # some PS5 servers need no login
        ftp.set_pasv(True)
        ftp.voidcmd("TYPE I")
        self.ftp = ftp
        print(f"connected to {self.host}:{port}")

    def _reconnect(self):
        try:
            self.ftp.close()
        except Exception:
            pass
        self._connect(self.port)

    def listdir(self, path):
        try:
            names = self.ftp.nlst(path)
        except ftplib.error_perm:
            return []
        except (OSError, EOFError, ftplib.Error):
            self._reconnect()
            return []
        return [n.rstrip("/").rsplit("/", 1)[-1] for n in names]

    def read_at(self, path, offset, n):
        for attempt in (1, 2):
            try:
                return self._read_at(path, offset, n)
            except ftplib.error_perm as e:
                if "REST" in str(e).upper() or str(e).startswith(("500", "502", "504")):
                    raise SystemExit(f"The PS5 FTP server refused a partial download ({e}). "
                                     "Try the other FTP server (etaHEN 1337 / ftpsrv 2121).")
                raise
            except (OSError, EOFError, ftplib.Error):
                if attempt == 2:
                    raise
                self._reconnect()

    def _read_at(self, path, offset, n):
        self.ftp.voidcmd("TYPE I")  # nlst() leaves the session in ASCII mode
        conn = self.ftp.transfercmd("RETR " + path, rest=offset or None)
        buf = bytearray()
        try:
            while len(buf) < n:
                chunk = conn.recv(min(1 << 16, n - len(buf)))
                if not chunk:
                    break
                buf += chunk
        finally:
            conn.close()
        try:
            self.ftp.voidresp()  # 226, or 426 because we closed early
        except (ftplib.error_temp, ftplib.error_reply):
            pass
        except (OSError, EOFError, ftplib.Error):
            self._reconnect()
        return bytes(buf)  # shorter than n only at end of file; callers check


class LocalSource:
    """Same interface as FtpSource over a local directory (self-test)."""

    def __init__(self, root):
        self.root = root

    def _p(self, path):
        return os.path.join(self.root, path.lstrip("/"))

    def listdir(self, path):
        p = self._p(path)
        return sorted(os.listdir(p)) if os.path.isdir(p) else []

    def read_at(self, path, offset, n):
        with open(self._p(path), "rb") as fh:
            fh.seek(offset)
            return fh.read(n)


# --- fetch -------------------------------------------------------------------

def pak_order(names):
    """re_chunk_000.pak first, then patches by number."""
    found = []
    for name in names:
        m = PAK_RE.match(name)
        if m:
            found.append((-1 if m.group(1) is None else int(m.group(1)), name))
    return [n for _, n in sorted(found)]


def find_app0(src):
    for parent in APP0_PARENTS:
        names = [n for n in src.listdir(parent) if TITLE.lower() in n.lower()]
        names.sort(key=lambda n: (not n.lower().endswith("-app0"), n))
        for name in names:
            base = parent + name
            for cand in (base, base + "/app0"):
                if PAK_BASE in src.listdir(cand):
                    return cand
    return None


def fetch(src, out_zip):
    targets = {path_hash(PREFIX + rel): PREFIX + rel for rel in TARGETS}
    app0 = find_app0(src)
    if app0 is None:
        raise SystemExit("Could not find the game files (" + PAK_BASE + ") under " +
                         " or ".join(APP0_PARENTS) + ". Start Resident Evil Requiem on the "
                         "PS5, leave it running, and run this again.")
    print(f"game files: {app0}")
    paks = [(app0, app0 + "/" + n) for n in pak_order(src.listdir(app0))]
    paks += [(BACKPORT_DIR, BACKPORT_DIR + n) for n in pak_order(src.listdir(BACKPORT_DIR))]
    best = {}  # path -> (pak path, entry, chunks); later paks override earlier ones
    skipped = []
    for where, pak in paks:
        print(f"reading index of {pak} ...")
        try:
            hdr, entries, chunks = read_index(lambda o, n: src.read_at(pak, o, n))
        except (ValueError, struct.error) as e:
            print(f"  skipped: {e}")
            skipped.append(pak)
            continue
        hits = [e for e in entries if e[0] in targets]
        if where == BACKPORT_DIR and entries and len(hits) == len(entries):
            # Only message files: this is a translation mod (ours), not game data.
            print(f"  skipped: only message files, looks like a translation mod ({len(entries)} entries)")
            skipped.append(pak)
            continue
        print(f"  {len(entries)} entries, feature {hdr['feature']:#x}, {len(hits)} message files")
        for e in hits:
            best[targets[e[0]]] = (pak, e, chunks)
    if not best:
        raise SystemExit("None of the message files were found in the game paks.")
    manifest = dict(title=TITLE, app0=app0, paks=[p for _, p in paks], skipped_paks=skipped,
                    files=[], missing=sorted(p for p in targets.values() if p not in best))
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for i, path in enumerate(sorted(best), 1):
            pak, entry, chunks = best[path]
            data, rec = extract(lambda o, n: src.read_at(pak, o, n), entry, chunks)
            member = path + (".raw" if rec["raw"] else "")
            if not rec["raw"] and data[4:8] != b"GMSG":
                print(f"  warning: {path} does not start like an MSG file")
            rec.update(path=path, pak=pak, member=member)
            manifest["files"].append(rec)
            zf.writestr(member, data)
            state = "needs decompressing on PC" if rec["raw"] else "ok"
            print(f"[{i}/{len(best)}] {path} ({len(data)} bytes, {state})")
        zf.writestr("manifest.json", json.dumps(manifest, indent=1))
    print(f"{len(best)} files fetched, {len(manifest['missing'])} not in the game.")
    print(f"Done: {os.path.abspath(out_zip)}")
    return manifest


# --- self-test ---------------------------------------------------------------

def _make_pak(path, files, feature=0, chunk_block=0):
    """Write a fixture pak. files: list of (pak path, payload, attr, dsize).
    Entries with attr & ATTR_CHUNK_INDEX get payload split into stored chunks."""
    count = len(files)
    tail = b""  # sections after the TOC, in read_index() order
    if feature & F_EXTRA_DATA:
        tail += b"\x01\x02\x00\x57\x57\x00\x00\x00\x00"
    if feature & F_ENTRY_ENC:
        raw_key = bytes((i * 37 + 11) & 0xFF for i in range(128))
        tail += raw_key
    data_start = 16 + count * 48 + len(tail) + (8 + 8 * 64 if feature & F_CHUNKS else 0)
    toc, blobs, table, off = [], [], [], data_start
    for name, payload, attr, dsize in files:
        if attr & ATTR_CHUNK_INDEX:
            idx = len(table)
            padded = payload + b"\0" * (-len(payload) % chunk_block)
            for j in range(0, len(padded), chunk_block):
                table.append((off, chunk_block))
                blobs.append(padded[j:j + chunk_block])
                off += chunk_block
            toc.append((path_hash(name), idx, len(payload), dsize, attr, 0))
        else:
            toc.append((path_hash(name), off, len(payload), dsize, attr, 0))
            blobs.append(payload)
            off += len(payload)
    toc_bytes = b"".join(struct.pack("<QqqqqQ", *e) for e in sorted(toc))
    if feature & F_ENTRY_ENC:
        toc_bytes = pak_xor(toc_bytes, raw_key)
    if feature & F_CHUNKS:
        assert len(table) <= 64
        table += [(0, chunk_block)] * (64 - len(table))
        tail += struct.pack("<II", chunk_block, 64)
        tail += b"".join(struct.pack("<II", s & 0xFFFFFFFF, (c << 10) | (s >> 32)) for s, c in table)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<IBBHII", 0x414B504B, 4, 0, feature, count, 0xDEC0ADDE))
        fh.write(toc_bytes + tail + b"".join(blobs))


def _resource_encrypt(plain):
    out = bytearray(struct.pack("<Q", len(plain)))
    padded = plain + b"\0" * (-len(plain) % 8)
    for i in range(0, len(padded), 8):
        key = int.from_bytes(bytes(((i + j) * 53 + 7) & 0xFF for j in range(64)), "little")
        mod = pow(key, RES_EXPONENT, RES_MODULUS)
        data = int.from_bytes(padded[i:i + 8], "little") * mod
        out += key.to_bytes(64, "little") + data.to_bytes(64, "little")
    return bytes(out)


def self_test():
    # path hash: tests/T1_one_file.pak stores this hash for gui_common (verified offline)
    assert path_hash(PREFIX + "message/gui/gui_common.msg.23") == 0xD1609295A2BE5ACF
    assert path_hash("natives/PS5/Message/GUI/gui_common.msg.23") == 0xD1609295A2BE5ACF
    assert len(TARGETS) == 139 and len(set(TARGETS)) == 139
    # cipher round trip and key derivation
    blob = bytes(range(256)) * 40
    rk = bytes(range(128))
    assert pak_xor(pak_xor(blob, rk), rk) == blob and pak_xor(blob, rk) != blob
    key = pak_key(rk)
    assert pak_xor(blob[:100], rk) == bytes(b ^ ((i + key[i % 32] * key[i % 29]) & 0xFF)
                                            for i, b in enumerate(blob[:100]))
    msg = lambda tag: struct.pack("<I", 23) + b"GMSG" + tag
    gui, dlg, ec, zst = ("message/gui/gui_common.msg.23", "message/dialog/dialog_battlepl2.msg.23",
                         "message/ec/ec_0003.msg.23", "message/gamesystem/activity.msg.23")
    assert all(t in TARGETS for t in (gui, dlg, ec, zst))
    dlg_plain = msg(b"deflated " * 50)
    ec_plain = msg(b"resource-encrypted!")
    gui_v1 = msg(b"patch_001 chunked version " * 3)
    with tempfile.TemporaryDirectory() as tmp:
        app0 = os.path.join(tmp, "mnt/sandbox/pfsmnt", TITLE + "-app0")
        defl = zlib.compressobj(9, zlib.DEFLATED, -15)
        dlg_blob = defl.compress(dlg_plain) + defl.flush()
        ec_blob = _resource_encrypt(ec_plain)
        _make_pak(os.path.join(app0, PAK_BASE), [
            (PREFIX + gui, msg(b"base"), 0, 12),
            (PREFIX + dlg, dlg_blob, 1, len(dlg_plain)),
            (PREFIX + "message/ec/" + "x.bin", b"not a target", 0, 12),
            (PREFIX + zst, b"ZSTD-FAKE", 2, 99),
        ], feature=F_ENTRY_ENC)
        _make_pak(os.path.join(app0, PAK_BASE + ".patch_001.pak"), [
            (PREFIX + gui, gui_v1, ATTR_CHUNK_INDEX, len(gui_v1)),
            (PREFIX + "other/y.bin", b"y" * 40, 0, 40),
        ], feature=F_ENTRY_ENC | F_CHUNKS | F_EXTRA_DATA, chunk_block=32)
        os.makedirs(os.path.join(app0, "junk"))
        bp = os.path.join(tmp, BACKPORT_DIR.lstrip("/"))
        _make_pak(os.path.join(bp, PAK_BASE + ".patch_003.pak"), [
            (PREFIX + ec, ec_blob, 0x10000, len(ec_plain)),
            (PREFIX + "other/z.bin", b"z", 0, 1),
        ])
        _make_pak(os.path.join(bp, PAK_BASE + ".patch_004.pak"), [  # our Czech mod
            (PREFIX + gui, msg(b"czech mod"), 0, 17)])
        assert pak_order(os.listdir(bp)) == [PAK_BASE + ".patch_003.pak", PAK_BASE + ".patch_004.pak"]
        out = os.path.join(tmp, OUT_ZIP)
        saved, sys.stdout = sys.stdout, io.StringIO()
        try:
            man = fetch(LocalSource(tmp), out)
        finally:
            log, sys.stdout = sys.stdout.getvalue(), saved
        with zipfile.ZipFile(out) as zf:
            names = set(zf.namelist())
            assert names == {PREFIX + gui, PREFIX + dlg, PREFIX + ec, PREFIX + zst + ".raw",
                             "manifest.json"}, names
            assert zf.read(PREFIX + gui) == gui_v1  # patch_001 overrides base, mod pak skipped
            assert zf.read(PREFIX + dlg) == dlg_plain  # deflate undone
            assert zf.read(PREFIX + ec) == ec_plain  # resource cipher undone
            assert zf.read(PREFIX + zst + ".raw") == b"ZSTD-FAKE"
            assert json.loads(zf.read("manifest.json")) == man
        recs = {r["path"]: r for r in man["files"]}
        assert recs[PREFIX + zst]["raw"] and recs[PREFIX + zst]["compression"] == 2
        assert recs[PREFIX + zst]["decompSize"] == 99
        assert recs[PREFIX + gui]["chunks"]["block_size"] == 32
        assert recs[PREFIX + gui]["pak"].endswith("patch_001.pak")
        assert man["skipped_paks"] == ["/" + BACKPORT_DIR.lstrip("/") + PAK_BASE + ".patch_004.pak"]
        assert len(man["missing"]) == 135
        assert "looks like a translation mod" in log
    print("self-test OK")


def main(argv):
    if argv[:1] == ["--self-test"]:
        self_test()
        return
    host = argv[0] if argv else DEFAULT_HOST
    socket.setdefaulttimeout(30)
    src = FtpSource(host)
    fetch(src, OUT_ZIP)
    print("Send ps5_msg.zip back so the Czech text can be merged into these files.")


if __name__ == "__main__":
    main(sys.argv[1:])
