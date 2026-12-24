"""Read game files by file data id straight from Blizzard's CDN, cached on disk.

Only what the arena renderer needs: the current build's root, encoding and archive indexes. Missing files, and ones
encrypted with a key nobody has published, come back as None, so one unreleased texture can't stop a render.
"""

from __future__ import annotations

import hashlib
import struct
import threading
import urllib.error
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

HOSTS = ("http://level3.blizzard.com/tpr/wow", "http://us.cdn.blizzard.com/tpr/wow")
VERSIONS = "http://us.patch.battle.net:1119/{product}/versions"
KEYS = "https://raw.githubusercontent.com/wowdev/TACTKeys/master/WoW.txt"
CACHE = Path.home() / ".cache" / "sidequest-arenas"
ENUS = 0x2
LOW_VIOLENCE = 0x80
NO_NAMES = 0x10000000


def _get(url: str, span: tuple[int, int] | None = None) -> bytes:
    headers = {"User-Agent": "sidequest-guild-arenas"}
    if span:
        headers["Range"] = f"bytes={span[0]}-{span[0] + span[1] - 1}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
        return response.read()


def _cdn(kind: str, key: str, span: tuple[int, int] | None = None) -> bytes:
    path = f"{kind}/{key[:2]}/{key[2:4]}/{key}"
    for host in HOSTS * 2:
        try:
            return _get(f"{host}/{path}", span)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            failed = error
    raise failed


def _salsa20(data: bytes, key: bytes, nonce: bytes) -> bytes:
    """Salsa20 with a 16-byte key, every block at once."""
    blocks = -(-len(data) // 64)
    words = np.frombuffer(b"expand 16-byte k", "<u4")
    k, n = np.frombuffer(key, "<u4"), np.frombuffer(nonce, "<u4")
    start = np.zeros((16, blocks), "u4")
    start[[0, 5, 10, 15]] = words[:, None]
    start[1:5] = start[11:15] = k[:, None]
    start[6:8] = n[:, None]
    start[8] = np.arange(blocks)
    x = start.copy()
    columns = [(0, 4, 8, 12), (5, 9, 13, 1), (10, 14, 2, 6), (15, 3, 7, 11)]
    rows = [(0, 1, 2, 3), (5, 6, 7, 4), (10, 11, 8, 9), (15, 12, 13, 14)]
    for _ in range(10):
        for a, b, c, d in columns + rows:
            for to, one, two, turn in ((b, a, d, 7), (c, b, a, 9), (d, c, b, 13), (a, d, c, 18)):
                total = x[one] + x[two]
                x[to] ^= total << np.uint32(turn) | total >> np.uint32(32 - turn)
    stream = (x + start).T.astype("<u4").tobytes()
    return (np.frombuffer(data, "u1") ^ np.frombuffer(stream, "u1", len(data))).tobytes()


def _decrypt(chunk: bytes, number: int, keys: dict[bytes, bytes]) -> bytes | None:
    name = chunk[2:10]
    size = chunk[10]
    nonce, method = bytearray(chunk[11 : 11 + size].ljust(8, b"\0")), chunk[11 + size : 12 + size]
    if name not in keys or method != b"S":
        return None
    for i, byte in enumerate(number.to_bytes(4, "little")):
        nonce[i] ^= byte
    return _salsa20(chunk[12 + size :], keys[name], bytes(nonce))


def _blte(data: bytes, keys: dict[bytes, bytes] | None = None) -> bytes | None:
    if data[:4] != b"BLTE":
        raise ValueError(data[:4])
    header = struct.unpack_from(">I", data, 4)[0]
    chunks = []
    if header == 0:
        chunks.append(data[8:])
    else:
        count = int.from_bytes(data[9:12], "big")
        offset = header
        for i in range(count):
            size = struct.unpack_from(">I", data, 12 + i * 24)[0]
            chunks.append(data[offset : offset + size])
            offset += size
    out = []
    for number, chunk in enumerate(chunks):
        if chunk[:1] == b"E":
            opened = _decrypt(chunk, number, keys or {})
            if not opened:
                return None
            chunk = opened  # noqa: PLW2901
        match chunk[:1]:
            case b"N":
                out.append(chunk[1:])
            case b"Z":
                out.append(zlib.decompress(chunk[1:]))
            case b"F":
                out.append(_blte(chunk[1:]) or b"")
            case _:
                return None
    return b"".join(out)


def _config(key: str) -> dict[str, list[str]]:
    lines = _cached(f"config-{key}", lambda: _cdn("config", key)).decode().splitlines()
    return {k: v.split() for k, _, v in (line.partition(" = ") for line in lines) if v}


def _cached(name: str, load: Callable[[], bytes]) -> bytes:
    path = CACHE / name
    if path.exists():
        return path.read_bytes()
    data = load()
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.{threading.get_ident()}.part")
    partial.write_bytes(data)
    partial.replace(path)
    return data


class Casc:
    def __init__(self, product: str = "wowf") -> None:
        table = _get(VERSIONS.format(product=product)).decode().splitlines()
        columns = [column.split("!")[0] for column in table[0].split("|")]
        row = next(dict(zip(columns, line.split("|"), strict=True)) for line in table[1:] if line.startswith("us|"))
        self.version = row["VersionsName"]
        listed = _cached(f"keys-{row['BuildConfig']}", lambda: _get(KEYS)).decode().split()
        self.keys = {bytes.fromhex(n)[::-1]: bytes.fromhex(k) for n, k in zip(listed[::2], listed[1::2], strict=True)}
        build = _config(row["BuildConfig"])
        self._indexes(_config(row["CDNConfig"])["archives"], row["CDNConfig"])
        encoding = _blte(_cached(f"encoding-{build['encoding'][1]}", lambda: self._raw(build["encoding"][1])))
        assert encoding
        self._encoding(encoding)
        root = _blte(self._raw(self._ekey(bytes.fromhex(build["root"][0]))))
        assert root
        self.root = self._root(root)

    def _indexes(self, archives: list[str], key: str) -> None:
        path = CACHE / f"index-{key}.npz"
        if not path.exists():
            with ThreadPoolExecutor(24) as pool:
                blobs = list(pool.map(lambda a: _cached(f"indexes/{a}", lambda: _cdn("data", f"{a}.index")), archives))
            entry = np.dtype([("key", "V16"), ("size", ">u4"), ("offset", ">u4")])
            parts = []
            for number, blob in enumerate(blobs):
                count = struct.unpack_from("<I", blob, len(blob) - 12)[0]
                pages = -(-count // 170)
                rows = np.concatenate(
                    [np.frombuffer(blob, entry, 170, page * 4096) for page in range(pages)] or [np.empty(0, entry)]
                )[:count]
                part = np.empty(len(rows), [("key", ">u8"), ("archive", "u4"), ("size", "u4"), ("offset", "u4")])
                part["key"] = np.frombuffer(rows["key"].tobytes(), ">u8")[::2]
                part["archive"], part["size"], part["offset"] = number, rows["size"], rows["offset"]
                parts.append(part)
            table = np.concatenate(parts)
            table = table[np.argsort(table["key"].astype("u8"))]
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(path, table=table)
        self.archives = archives
        self.index = np.load(path)["table"]
        self.index_keys = self.index["key"].astype("u8")

    def _raw(self, ekey: str) -> bytes:
        """One encoded file: a slice of an archive, or a loose file for the big ones."""
        key = int(ekey[:16], 16)
        at = int(np.searchsorted(self.index_keys, np.uint64(key)))
        if at < len(self.index) and int(self.index_keys[at]) == key:
            row = self.index[at]
            return _cdn("data", self.archives[row["archive"]], (int(row["offset"]), int(row["size"])))
        return _cdn("data", ekey)

    def _encoding(self, data: bytes) -> None:
        page_size = struct.unpack_from(">H", data, 5)[0] * 1024
        pages = struct.unpack_from(">I", data, 9)[0]
        espec = struct.unpack_from(">I", data, 18)[0]
        start = 22 + espec + pages * 32
        self.ekeys: dict[bytes, bytes] = {}
        for page in range(pages):
            at = start + page * page_size
            end = at + page_size
            while at + 22 < end and (keys := data[at]):
                self.ekeys[data[at + 6 : at + 22]] = data[at + 22 : at + 38]
                at += 22 + keys * 16

    def _ekey(self, ckey: bytes) -> str:
        return self.ekeys[ckey].hex()

    @staticmethod
    def _root(data: bytes) -> dict[int, bytes]:
        assert data[:4] == b"TSFM", data[:4]
        header, version, total, named = struct.unpack_from("<4I", data, 4)
        if header == 0x18:
            at = 0x18
        else:
            total, named, version, at = header, version, 0, 12
        files: dict[int, bytes] = {}
        while at < len(data):
            count = struct.unpack_from("<I", data, at)[0]
            if version >= 2:
                locale, low, high, top = struct.unpack_from("<3IB", data, at + 4)
                content = low | high | top << 17
                at += 17
            else:
                content, locale = struct.unpack_from("<2I", data, at + 4)
                at += 12
            ids = np.cumsum(np.frombuffer(data, "<i4", count, at).astype("i8") + 1) - 1
            at += count * 4
            if locale & ENUS and not content & LOW_VIOLENCE:
                for i, fdid in enumerate(ids.tolist()):
                    files.setdefault(fdid, data[at + i * 16 : at + i * 16 + 16])
            at += count * 16
            if not (content & NO_NAMES and total != named):
                at += count * 8
        return files

    def read(self, fdid: int) -> bytes | None:
        ckey = self.root.get(fdid)
        if not ckey or ckey not in self.ekeys:
            return None
        path = f"files/{ckey.hex()}"
        if (CACHE / path).exists():
            return (CACHE / path).read_bytes()
        data = _blte(self._raw(self._ekey(ckey)), self.keys)
        if not data:
            return None
        if hashlib.md5(data, usedforsecurity=False).digest() != ckey:
            raise ValueError(fdid)  # the CDN sent a damaged file
        return _cached(path, lambda: data)

    def read_all(self, fdids: Iterable[int]) -> dict[int, bytes | None]:
        wanted = sorted({fdid for fdid in fdids if fdid})
        with ThreadPoolExecutor(24) as pool:
            return dict(zip(wanted, pool.map(self.read, wanted), strict=True))
