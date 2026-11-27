from pathlib import Path
import dis
import io
import marshal
import struct
import sys
import types
import zlib

COOKIE = struct.Struct("!8sIIII64s")
TOC_HEADER = struct.Struct("!IIIIBc")
MAGIC = b"MEI\x0c\x0b\x0a\x0b\x0e"


def read_archive(exe):
    raw = Path(exe).read_bytes()
    where = raw.rfind(MAGIC)
    cookie = COOKIE.unpack_from(raw, where)
    start = where + COOKIE.size - cookie[1]
    pos = start + cookie[2]
    end = pos + cookie[3]
    entries = {}
    while pos < end:
        length, offset, size, expanded, compressed, tag = TOC_HEADER.unpack_from(raw, pos)
        name = raw[pos + TOC_HEADER.size:pos + length].rstrip(b"\0").decode()
        entries[name] = (raw[start + offset:start + offset + size], expanded, compressed, tag)
        pos += length
    return raw, start, where, cookie, entries


def unpack(entry):
    return zlib.decompress(entry[0]) if entry[2] else entry[0]


def read_pyz(raw):
    assert raw[:4] == b"PYZ\0"
    toc = dict(marshal.loads(raw[struct.unpack_from("!i", raw, 8)[0]:]))
    return {name: (tag, raw[offset:offset + length]) for name, (tag, offset, length) in toc.items()}


def walk(code):
    yield code
    for child in code.co_consts:
        if isinstance(child, types.CodeType):
            yield from walk(child)


def main():
    raw, start, where, cookie, entries = read_archive(sys.argv[1])
    print("PY", cookie[4], "archive start", start, "end padding", len(raw) - where - COOKIE.size)
    scripts = {name: marshal.loads(unpack(entry)) for name, entry in entries.items() if entry[3] == b"s"}
    print("scripts:", list(scripts))
    mods = read_pyz(unpack(entries[next(name for name, entry in entries.items() if entry[3] == b"z")]))
    for name, (tag, data) in mods.items():
        if not any(part in name.lower() for part in ("teacher", "classroom", "student", "common", "capture", "protocol", "ui")):
            continue
        if name.startswith(("PySide6", "PIL", "cryptography", "concurrent", "asyncio", "unittest", "email", "importlib", "collections", "encodings")):
            continue
        print("module:", name)
        if data:
            scripts[name] = marshal.loads(zlib.decompress(data))
    for name, root in scripts.items():
        if name.startswith(("pyi_", "pyiboot")):
            continue
        print(name, root.co_filename, [c.co_name for c in root.co_consts if isinstance(c, types.CodeType)])
        for code in walk(root):
            q = code.co_qualname
            relevant = [x for x in (*code.co_names, *code.co_consts) if isinstance(x, str) and "monitor" in x.lower() and len(x) < 100]
            if relevant or any(word in q.lower() for word in ("thumb", "monitor", "preview", "card", "live", "screen", "demo")):
                print(" ", q, code.co_firstlineno, relevant)
        if len(sys.argv) > 2:
            base = Path(sys.argv[2])
            base.mkdir(parents=True, exist_ok=True)
            with (base / (name.replace("/", "_") + ".dis.txt")).open("w", encoding="utf-8") as out:
                dis.dis(root, file=out)


if __name__ == "__main__":
    main()
