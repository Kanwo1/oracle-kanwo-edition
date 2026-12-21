"""Course catalog for the paired classroom. No shell, arguments, URLs or destination input."""
import hashlib
import os
import re
import stat
from pathlib import Path

_COURSE_OFFER = "ORACLE_COURSE_OFFER"
_COURSE_CHECK = "ORACLE_CHICKXEL_CHECK"
_COURSE_ALIAS = "@oracle_course"
_COURSE_MAX = 2 * 1024 ** 3
_COURSE_CHICKXEL = "cd19689e153620b66719bef4e4777a67c759fe11e5555f767b70853c120c9a34"
_COURSE_SUFFIX = re.compile(r"[0-9a-f]{32}\.(exe|msi)\Z")
_COURSE_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def _course_name(name):
    if (not isinstance(name, str) or not 5 <= len(name) <= 144
            or name.startswith((".", " ")) or name[-4:].lower() not in (".exe", ".msi")
            or Path(name).is_reserved() or any(not (ch.isalnum() or ch in "._- ()+,[]&") for ch in name)):
        return False
    return True


def _course_details(path):
    item = path.lstat()
    if (item.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or not stat.S_ISREG(item.st_mode)
            or not 64 <= item.st_size <= _COURSE_MAX):
        raise ValueError("Недопустимый файл или размер установщика.")
    return item.st_size


def _course_hash(path):
    size = _course_details(path)
    with path.open("rb") as stream:
        head = stream.read(8)
        if path.suffix.lower() == ".exe" and head[:2] != b"MZ" or (
                path.suffix.lower() == ".msi" and head != bytes.fromhex("d0cf11e0a1b11ae1")):
            raise ValueError("Содержимое файла не соответствует его расширению.")
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if _course_details(path) != size:
        raise ValueError("Размер установщика изменился.")
    return digest
