"""List first-party base modules from the two original Python 3.12 archives."""
from collections import defaultdict
import dis
import hashlib
import io
import marshal
from pathlib import Path
import re
import sys
import zlib

from archive_inspect import read_archive, read_pyz, unpack

HERE = Path(__file__).resolve().parent
ROLES = {"Teacher": "Учитель", "Student": "Ученик"}
PACKAGES = {"teacher_app", "student_app", "shared"}


def listing(data):
    stream = io.StringIO()
    dis.dis(marshal.loads(data), file=stream)
    # dis includes process-specific memory addresses in nested code object labels.
    return re.sub(r"(<code object [^\n]*?) at 0x[\da-fA-F]+, file ", r"\1, file ", stream.getvalue())


def export(inputs, out):
    out.mkdir(parents=True, exist_ok=True)
    modules = defaultdict(dict)
    headers = []
    libraries = []
    for role, filename in (("Teacher", "ClassroomTeacher (5).exe"), ("Student", "ClassroomStudent (1).exe")):
        raw, _, _, cookie, entries = read_archive(inputs / filename)
        if cookie[4] != 312:
            raise ValueError(f"{filename}: Python 3.12 required")
        headers.append(f"- `{filename}` · SHA-256 `{hashlib.sha256(raw).hexdigest()}`")
        modules[role + ".main"][role] = unpack(entries["main"])
        pyz = read_pyz(unpack(next(v for v in entries.values() if v[3] == b"z")))
        for name, (_, data) in pyz.items():
            if name.split(".")[0] in PACKAGES:
                modules[name][role] = zlib.decompress(data)
        packages = sorted({n.split(".")[0] for n in pyz} - PACKAGES)
        libraries.append(f"### {ROLES[role]}\n\n" + ", ".join(f"`{n}`" for n in packages))
    rows = []
    for name, roles in sorted(modules.items()):
        variants = defaultdict(list)
        for role, data in roles.items():
            variants[listing(data)].append(role)
        for content, owners in variants.items():
            parts = name.split(".")
            dest = Path(*parts[:-1], parts[-1] + (("-" + owners[0]) if len(variants) > 1 else "") + ".dis.txt")
            (out / dest).parent.mkdir(parents=True, exist_ok=True)
            (out / dest).write_text(content, encoding="utf-8", newline="\n")
            rows.append(f"| [{name}]({dest.as_posix()}) | {', '.join(ROLES[k] for k in owners)} |")
    text = [
        "# Из чего состоит базовая программа",
        "Здесь можно открыть содержимое каждого модуля базовых EXE в виде инструкций Python 3.12. "
        "Сохранились названия классов, функций и методов. Исходное оформление и комментарии в EXE отсутствуют. "
        "Редактируемые доработки Kanwo Edition находятся в [src](../src).",
        "В таблице указано, в какую роль входит модуль. Общий код приведён один раз, "
        "различающиеся варианты одного модуля перечислены отдельно.",
        "| Модуль | Входит в сборку |\n| --- | --- |\n" + "\n".join(rows),
        "## Среда выполнения", "Список верхнеуровневых модулей встроенного архива Python (PYZ) для каждой роли.",
        *libraries, "## Файлы для сверки", "\n".join(headers),
        "Чтобы повторить выгрузку, выполните `python inspect_base.py` под Python 3.12. "
        "Путь к папке с двумя базовыми EXE можно передать первым аргументом.",
    ]
    (out / "README.md").write_text("\n\n".join(text) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12 for these two archives.")
    export(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent, HERE / "base")
