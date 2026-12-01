"""Carry Windows system cursor IDs with live frames using a JPEG comment."""
import ctypes
from ctypes import wintypes
from functools import cache


_SYSTEM_CURSOR_IDS = (32512, 32513, 32514, 32515, 32516, 32642, 32643,
                      32644, 32645, 32646, 32648, 32649, 32650, 32651)
_CURSOR_COMMENT = b"\xff\xfe\x00\x10OracleCursor"
_JPEG_END = b"\xff\xd9"


class _CursorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("cursor", wintypes.HANDLE), ("position", wintypes.POINT)]


@cache
def _cursor_api():
    user32 = ctypes.WinDLL("user32")
    load = user32.LoadCursorW
    load.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    load.restype = wintypes.HANDLE
    info = user32.GetCursorInfo
    info.argtypes = [ctypes.POINTER(_CursorInfo)]
    info.restype = wintypes.BOOL
    handles = {handle: number for number in _SYSTEM_CURSOR_IDS
               if (handle := load(None, number))}
    return info, handles


def system_cursor_id():
    info, handles = _cursor_api()
    cursor = _CursorInfo(size=ctypes.sizeof(_CursorInfo))
    if info(ctypes.byref(cursor)) and cursor.flags & 1:  # CURSOR_SHOWING
        return handles.get(cursor.cursor, 32512)
    return None


def with_frame_cursor(jpeg, cursor_id):
    if cursor_id is None or not jpeg.endswith(_JPEG_END):
        return jpeg
    return jpeg[:-2] + _CURSOR_COMMENT + cursor_id.to_bytes(2, "big") + _JPEG_END


def frame_cursor_id(jpeg):
    end = len(jpeg) - 4
    if end >= len(_CURSOR_COMMENT) and jpeg.endswith(_JPEG_END) and jpeg.endswith(_CURSOR_COMMENT, 0, end):
        return int.from_bytes(jpeg[end:end + 2], "big")
    return None
