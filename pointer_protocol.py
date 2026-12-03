"""Bounded, normalized annotation data on the existing classroom connection."""
import re
from pathlib import Path
import sys

_POINTER_EVENT = "oracle_teacher_pointer"
_POINTER_STATUS = "ORACLE_POINTER_STATUS"
_MODE_NOTICE = "ORACLE_MODE_NOTICE"
_POINTER_VERSION = 1
_MAX_POINTER_MARKS = 8
_MAX_POINTER_PATHS = 4
_MAX_POINTER_POINTS = 96
_STICKER_STATUS = "ORACLE_STICKER_STATUS"
_STICKER_SET = "ORACLE_STICKER_SET"
_STICKER_DELETE = "ORACLE_STICKER_DELETE"
_STICKER_COMMANDS = (_STICKER_STATUS, _STICKER_SET, _STICKER_DELETE)
_STICKER_ID = re.compile(r"[0-9a-f]{32}\Z", re.ASCII)
_STICKER_MAX_TEXT = 240
_STICKER_MAX_LINES = 4
_STICKER_MAX_COUNT = 6
_STICKER_COLORS = ("#ffe680", "#30250e")
_STICKER_ASSETS = {
    "red-grin": ("Красный смайл", False),
    "yellow-face": ("Жёлтый смайл", False),
    "green-face": ("Зелёная мордочка", False),
    "cat-closeup": ("Кот крупным планом · анимация", True),
    "cat-wave": ("Кот машет · анимация", True),
}


def _sticker_path(asset):
    directory = (Path(sys._MEIPASS) / "oracle-stickers" if hasattr(sys, "_MEIPASS")
                 else Path(__file__).with_name("stickers"))
    return directory / (asset + ".webp")


def _valid_pointer_point(point):
    return (isinstance(point, (list, tuple)) and len(point) == 2
            and all(type(value) in (int, float) and 0 <= value <= 1 for value in point))


def _valid_pointer_points(points, maximum):
    return (isinstance(points, list) and len(points) <= maximum
            and all(_valid_pointer_point(point) for point in points))


def _valid_pointer_snapshot(payload):
    monitor = payload.get("monitor")
    position = payload.get("position")
    paths = payload.get("paths")
    return (type(monitor) is int and 0 <= monitor <= 32
            and (position is None or _valid_pointer_point(position))
            and _valid_pointer_points(payload.get("marks"), _MAX_POINTER_MARKS)
            and isinstance(paths, list) and len(paths) <= _MAX_POINTER_PATHS
            and all(_valid_pointer_points(path, _MAX_POINTER_POINTS) and len(path) > 1 for path in paths))


def _valid_sticker_text(text):
    return (isinstance(text, str) and 0 < len(text) <= _STICKER_MAX_TEXT and text.strip() == text
            and text.count("\n") < _STICKER_MAX_LINES
            and all(char == "\n" or ord(char) >= 32 and char != "\x7f"
                    and not 0xd800 <= ord(char) <= 0xdfff for char in text))


def _valid_sticker_id(value):
    return isinstance(value, str) and _STICKER_ID.fullmatch(value) is not None


def _valid_sticker(note):
    if not isinstance(note, dict) or not (note.keys() in (
            {"id", "monitor", "position", "text"}, {"id", "monitor", "position", "asset"})):
        return False
    if (not _valid_sticker_id(note["id"]) or type(note["monitor"]) is not int
            or not 0 <= note["monitor"] <= 32 or not _valid_pointer_point(note["position"])):
        return False
    if "text" in note:
        return _valid_sticker_text(note["text"])
    return isinstance(note["asset"], str) and note["asset"] in _STICKER_ASSETS


def _valid_stickers(notes):
    return (isinstance(notes, list) and len(notes) <= _STICKER_MAX_COUNT
            and all(_valid_sticker(note) for note in notes)
            and len({note["id"] for note in notes}) == len(notes))
