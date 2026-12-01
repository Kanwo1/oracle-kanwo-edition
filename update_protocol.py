"""Shared format for signed student releases."""
import os
from pathlib import Path
import re
import struct
import sys


_UPDATE_STATUS = "ORACLE_UPDATE_STATUS"
_UPDATE_APPLY = "ORACLE_UPDATE_APPLY"
_UPDATE_ALIAS = "@oracle_update"
_UPDATE_EXT = ".oraupdate"
_UPDATE_PACKAGE = "OracleStudent" + _UPDATE_EXT
_UPDATE_TOKEN = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)
_UPDATE_MAX = 160 * 1024 * 1024 + 440
_UPDATE_HOME = Path(sys.executable).parent
_UPDATE_HELPER = _UPDATE_HOME / "OracleUpdate.exe"


def _update_version(path):
    with path.open("rb") as source:
        magic, version, size = struct.unpack("<8sqq", source.read(24))
        if magic != b"ORCLUPD1" or version < 1 or not 2**20 <= size <= _UPDATE_MAX - 440:
            raise ValueError("Неверный формат пакета обновления.")
        if os.fstat(source.fileno()).st_size != size + 440:
            raise ValueError("Неверный размер пакета обновления.")
    return version


def _update_ok(**data):
    return {"ok": True, "data": data}


def _update_error(message):
    return {"ok": False, "error": message}
