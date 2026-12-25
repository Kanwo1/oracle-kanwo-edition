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
            if "src/shared/pointer_protocol" in scripts:
                for asset in sorted((HERE / "src/shared/stickers").glob("*.webp")):
                    data = asset.read_bytes()
                    write(f"oracle-stickers\\{asset.name}", (data, len(data), 0, b"x"))
            if "src/shared/gartic_protocol" in scripts:
                for asset_name in ("OracleGartic.exe","Microsoft.Web.WebView2.WinForms.dll","Microsoft.Web.WebView2.Core.dll",
                             "WebView2Loader.dll","LICENSE.txt","NOTICE.txt"):
                    data = (HERE / "payload/Gartic" / asset_name).read_bytes()
                    write("oracle-gartic\\"+asset_name,(data,len(data),0,b"x"))
            for script in scripts:
                source = HERE / f"{script}.py"
                write(source.stem, packed(compile(source.read_text(encoding="utf-8"), source.name, "exec")))
            entry = packed(app_name(marshal.loads(unpack(entry))))
        write(name, entry)
    trailer = COOKIE.pack(cookie[0], len(body) + len(toc) + COOKIE.size,
                          len(body), len(toc), cookie[4], cookie[5])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(raw[:start] + body + toc + trailer)
    _, _, _, _, actual = read_archive(output)
    assert all(actual[k] == v for k, v in entries.items() if k != "main")
    assert all(list(actual).index(Path(s).name) < list(actual).index("main") for s in scripts)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Python 3.12 is required to match the supplied role executables.")
    test = "--check" in sys.argv
    release = int(sys.argv[sys.argv.index("--release-version") + 1]) if "--release-version" in sys.argv else time.time_ns() // 1_000_000
    if not 0 < release < 2**63:
        raise SystemExit("Invalid Oracle release number.")
    folder = HERE / ("check" if test else "payload")
    teacher = [
        "src/teacher/monitor_switch", "src/shared/remote_cursor", "src/shared/exclusive_input", "src/teacher/remote_control",
        "src/shared/pointer_protocol", "src/shared/pointer_hand", "src/teacher/teacher_sticker",
        "src/teacher/teacher_pointer", "src/teacher/oracle_ui", "src/shared/update_protocol",
        "src/shared/wallpaper_protocol", "src/teacher/teacher_update", "src/teacher/teacher_kanwo",
        "src/shared/screen_grab", "src/shared/gartic_protocol", "src/teacher/control_panel", "src/shared/course_protocol", "src/teacher/teacher_course", "src/teacher/oracle_mcp", "src/teacher/teacher_demo",
        "src/teacher/exclusive_control", "src/teacher/glass_ui",
    ]
    student = [
        "src/shared/remote_cursor", "src/shared/exclusive_input", "src/shared/pointer_protocol", "src/shared/pointer_hand",
        "src/student/student_pointer", "src/shared/update_protocol", "src/student/student_update",
        "src/shared/wallpaper_protocol", "src/student/student_wallpaper", "src/student/student_sticker",
        "src/shared/course_protocol", "src/student/student_chickxel", "src/student/student_course",
        "src/shared/screen_grab", "src/shared/gartic_protocol", "src/student/student_gartic", "src/student/student_kanwo", "src/student/student_demo", "src/student/shortcut_check", "src/student/exclusive_control",
    ]
    if test:
        teacher.extend(("tests/check_kanwo_teacher", "tests/check_course_pair", "tests/check_demo_sender", "tests/check_exclusive_teacher"))
        student.extend(("tests/check_course_student", "tests/check_kanwo_student", "tests/check_demo_receiver", "tests/check_exclusive_student"))
    build(PROJECT / "ClassroomTeacher (5).exe", folder / "OracleTeacher.exe", teacher)
    build(PROJECT / "ClassroomStudent (1).exe", folder / "OracleStudent.exe", student, release)
