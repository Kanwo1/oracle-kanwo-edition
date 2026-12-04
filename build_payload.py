"""Build portable role programs from the supplied Windows distributions."""
from pathlib import Path
import marshal
import sys
import time
from types import CodeType
import zlib

from archive_inspect import COOKIE, TOC_HEADER, read_archive, unpack

HERE = Path(__file__).parent
PROJECT = HERE.parent


def packed(code):
    raw = marshal.dumps(code)
    return zlib.compress(raw, 9), len(raw), 1, b"s"


def app_name(code):
    rename = {"ClassroomManager Teacher", "ClassroomManager Student"}
    constants = tuple(
        app_name(value) if isinstance(value, CodeType)
        else "Oracle · Kanwo Edition" if isinstance(value, str) and value in rename
        else value
        for value in code.co_consts
    )
    return code.replace(co_consts=constants)


def build(original, output, scripts, release=None):
    raw, start, where, cookie, entries = read_archive(original)
    assert cookie[4] == 312 and len(raw) == where + COOKIE.size
    body = bytearray()
    toc = bytearray()

    def write(name, entry):
        payload, size, compressed, tag = entry
        label = name.encode() + b"\0"
        record_size = (TOC_HEADER.size + len(label) + 15) // 16 * 16
        toc.extend(TOC_HEADER.pack(record_size, len(body), len(payload), size, compressed, tag))
        toc.extend(label.ljust(record_size - TOC_HEADER.size, b"\0"))
        body.extend(payload)

    for name, entry in entries.items():
        if name == "main":
            if release is not None:
                write("oracle_release", packed(compile(f"_ORACLE_RELEASE = {release}\n", "oracle_release.py", "exec")))
            if "pointer_protocol" in scripts:
                for asset in sorted((HERE / "stickers").glob("*.webp")):
                    data = asset.read_bytes()
                    write(f"oracle-stickers\\{asset.name}", (data, len(data), 0, b"x"))
            for script in scripts:
                source = HERE / f"{script}.py"
                write(script, packed(compile(source.read_text(encoding="utf-8"), source.name, "exec")))
            entry = packed(app_name(marshal.loads(unpack(entry))))
        write(name, entry)
    trailer = COOKIE.pack(cookie[0], len(body) + len(toc) + COOKIE.size,
                          len(body), len(toc), cookie[4], cookie[5])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(raw[:start] + body + toc + trailer)
    _, _, _, _, actual = read_archive(output)
    assert all(actual[k] == v for k, v in entries.items() if k != "main")
    assert all(list(actual).index(s) < list(actual).index("main") for s in scripts)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Python 3.12 is required to match the supplied role executables.")
    test = "--check" in sys.argv
    release = int(sys.argv[sys.argv.index("--release-version") + 1]) if "--release-version" in sys.argv else time.time_ns() // 1_000_000
    if not 0 < release < 2**63:
        raise SystemExit("Invalid Oracle release number.")
    folder = HERE / ("check" if test else "payload")
    build(PROJECT / "ClassroomTeacher (5).exe", folder / "OracleTeacher.exe",
          ["monitor_switch", "remote_cursor", "remote_control", "pointer_protocol", "pointer_hand", "teacher_sticker", "teacher_pointer", "oracle_ui", "update_protocol", "wallpaper_protocol", "teacher_update", "teacher_kanwo",
           "control_panel", "oracle_mcp", "teacher_demo"] + (["check_kanwo_teacher"] if test else []))
    build(PROJECT / "ClassroomStudent (1).exe", folder / "OracleStudent.exe",
          ["remote_cursor", "pointer_protocol", "pointer_hand", "student_pointer", "update_protocol", "student_update", "wallpaper_protocol", "student_wallpaper", "student_sticker", "student_kanwo", "student_demo"] + (["check_kanwo_student"] if test else []), release)
