"""Apply a PNG background through the paired classroom console."""
import ctypes
import hashlib
import stat
import uuid
import zlib
from ctypes import wintypes

from PySide6.QtGui import QImage
from student_app.handlers import file_transfer as _wallpaper_transfer


_WALLPAPER_HOME = _UPDATE_HOME / "Wallpapers"
_WALLPAPER_FILE = re.compile(r"Moon_New_Year_4K_PC_(0[1-9]|10)-([0-9a-f]{64})(-portrait)?\.png\Z")
_PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
_PORTRAIT_CHUNK = b"orAW"
_wallpaper_original_start = _wallpaper_transfer.FileTransferReceiver.start_transfer
_wallpaper_original_dest = _wallpaper_transfer.resolve_destination_dir


def _wallpaper_folder():
    _WALLPAPER_HOME.mkdir(exist_ok=True)
    if _WALLPAPER_HOME.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Папка обоев Oracle недоступна.")
    return _WALLPAPER_HOME


def _wallpaper_destination(folder):
    return _wallpaper_folder() if folder == _WALLPAPER_ALIAS else _wallpaper_original_dest(folder)


def _receive_wallpaper(receiver, meta):
    if meta.get("dest_dir") == _WALLPAPER_ALIAS:
        filename, size = meta.get("filename"), meta.get("size")
        if (not isinstance(filename, str) or not filename.endswith(".png")
                or not _UPDATE_TOKEN.fullmatch(filename[:-4]) or type(size) is not int
                or not 32 < size <= _WALLPAPER_LIMIT or meta.get("overwrite") is not False
                or meta.get("open_after") is not False):
            return {"transfer_id": str(meta.get("transfer_id", "")), **_update_error("Допустим только PNG-файл обоев.")}
    return _wallpaper_original_start(receiver, meta)


def _desktop_wallpaper(paths=None):
    ole = ctypes.WinDLL("ole32")
    ole.CoInitializeEx.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    ole.CoCreateInstance.argtypes = (ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                    ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    ole.CoTaskMemFree.argtypes = (ctypes.c_void_p,)
    ole.CoTaskMemFree.restype = None
    ole.CoUninitialize.restype = None
    if ole.CoInitializeEx(None, 2) < 0:
        raise OSError("Не удалось подключиться к рабочему столу Windows.")
    clsid = ctypes.create_string_buffer(uuid.UUID("c2cf3110-460e-4fc1-b9d0-8a1c0c9cc4bd").bytes_le)
    iid = ctypes.create_string_buffer(uuid.UUID("b92b56a9-8b55-4e14-9a89-0199bbb6f93b").bytes_le)
    desktop = ctypes.c_void_p()
    try:
        if ole.CoCreateInstance(clsid, None, 5, iid, ctypes.byref(desktop)) < 0:
            raise OSError("Служба обоев Windows недоступна.")
        table = ctypes.cast(desktop, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(table[2])
        try:
            return _wallpaper_monitors(ole, desktop, table, paths)
        finally:
            release(desktop)
    finally:
        ole.CoUninitialize()


def _wallpaper_monitors(ole, desktop, table, paths):
    string_out = ctypes.POINTER(ctypes.c_void_p)
    setter = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR)(table[3])
    getter = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR, string_out)(table[4])
    device_at = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.UINT, string_out)(table[5])
    device_count = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT))(table[6])
    rectangle = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(wintypes.RECT))(table[7])

    def read_string(method, argument):
        value = ctypes.c_void_p()
        try:
            if method(desktop, argument, ctypes.byref(value)) < 0:
                raise OSError("Windows не подтвердила состояние монитора.")
            return ctypes.wstring_at(value) if value.value else ""
        finally:
            if value.value:
                ole.CoTaskMemFree(value)

    count = wintypes.UINT()
    if device_count(desktop, ctypes.byref(count)) < 0:
        raise OSError("Windows не вернула список мониторов.")
    monitors = []
    for index in range(count.value):
        monitor = read_string(device_at, index)
        rect = wintypes.RECT()
        code = rectangle(desktop, monitor, ctypes.byref(rect))
        if code == 1:  # Detached display retained in the wallpaper settings.
            continue
        if code < 0:
            raise OSError("Не удалось определить размер монитора.")
        portrait = rect.bottom - rect.top > rect.right - rect.left
        monitors.append((monitor, portrait, read_string(getter, monitor)))
    if not monitors:
        raise OSError("Нет подключённых мониторов.")
    if paths is None:
        return [(portrait, Path(old)) for _, portrait, old in monitors]

    changed = []
    try:
        active = []
        for monitor, portrait, old in monitors:
            expected = paths[portrait]
            if setter(desktop, monitor, str(expected)) < 0:
                raise OSError("Windows отклонила смену обоев.")
            changed.append((monitor, old))
            if Path(read_string(getter, monitor)) != expected:
                raise OSError("Windows не подтвердила обои на одном из мониторов.")
            active.append((portrait, expected))
        return active
    except OSError:
        for monitor, old in changed:
            setter(desktop, monitor, old)
        raise


def _wallpaper_status():
    try:
        active = _desktop_wallpaper()
        versions = set()
        for _, path in active:
            match = _WALLPAPER_FILE.fullmatch(path.name) if path.parent == _WALLPAPER_HOME else None
            if not match:
                return _update_ok(number=None, monitors=len(active))
            versions.add((match[1], match[2]))
        number = int(next(iter(versions))[0]) if len(versions) == 1 else None
        return _update_ok(number=number, monitors=len(active))
    except OSError as error:
        return _update_error(str(error))


def _wallpaper_png(data, size):
    return (len(data) >= 33 and data.startswith(_PNG_HEADER)
            and struct.unpack_from(">II", data, 16) == size and not QImage.fromData(data, "PNG").isNull())


def _wallpaper_images(data):
    # A private, ancillary PNG chunk can carry the separate portrait composition.
    offset = 8
    while offset + 12 <= len(data):
        length, tag = struct.unpack_from(">I4s", data, offset)
        end = offset + 12 + length
        if end > len(data):
            break
        if tag == b"IEND":
            return data, None
        if tag == _PORTRAIT_CHUNK:
            portrait = data[offset + 8:end - 4]
            if (zlib.crc32(tag + portrait) != struct.unpack_from(">I", data, end - 4)[0]
                    or not _wallpaper_png(portrait, (1440, 2560))):
                raise ValueError("Повреждён вертикальный вариант обоев.")
            return data[:offset] + data[end:], portrait
        offset = end
    raise ValueError("Некорректный PNG-файл обоев.")


def _save_wallpaper(directory, name, data):
    destination = directory / (name + ".png")
    if destination.is_file() and destination.read_bytes() == data:
        return destination
    temporary = directory / (uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as output:
            output.write(data)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def _wallpaper_apply(params):
    token, number, digest = (params.get(key) for key in ("token", "number", "sha256"))
    if (not isinstance(token, str) or not _UPDATE_TOKEN.fullmatch(token)
            or type(number) is not int or not 1 <= number <= 10
            or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        return _update_error("Неверный номер или файл обоев.")
    try:
        directory = _wallpaper_folder()
        incoming = directory / (token + ".png")
        if incoming.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return _update_error("Файл обоев недоступен.")
        with incoming.open("rb") as source:
            data = source.read(_WALLPAPER_LIMIT + 1)
        incoming.unlink()
        if len(data) > _WALLPAPER_LIMIT or hashlib.sha256(data).hexdigest() != digest:
            return _update_error("Получен повреждённый PNG-файл обоев.")
        landscape, portrait = _wallpaper_images(data)
        if not _wallpaper_png(landscape, (4096, 2560)):
            return _update_error("Повреждён горизонтальный вариант обоев.")
        name = f"Moon_New_Year_4K_PC_{number:02d}-{digest}"
        primary = _save_wallpaper(directory, name, landscape)
        secondary = _save_wallpaper(directory, name + "-portrait", portrait) if portrait else primary
        monitors = _desktop_wallpaper({False: primary, True: secondary})
        return _update_ok(number=number, monitors=len(monitors))
    except ValueError as error:
        return _update_error(str(error))
    except OSError:
        return _update_error("Не удалось сохранить или применить обои Windows.")


_wallpaper_transfer.FileTransferReceiver.start_transfer = _receive_wallpaper
_wallpaper_transfer.resolve_destination_dir = _wallpaper_destination
