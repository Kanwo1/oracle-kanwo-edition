"""Install the two pinned Chickxel resources as data in the current Windows profile."""
import ctypes as _chickxel_ct
import hashlib as _chickxel_hashlib
import io as _chickxel_io
import json as _chickxel_json
import stat as _chickxel_stat
import threading as _chickxel_threading
import time as _chickxel_time
import uuid as _chickxel_uuid
import zipfile as _chickxel_zip
from pathlib import Path as _chickxel_Path
from PySide6.QtCore import QFile as _chickxel_File, QFileInfo as _chickxel_Info


_chickxel_package_hash = "cd19689e153620b66719bef4e4777a67c759fe11e5555f767b70853c120c9a34"
_chickxel_app_hash = "b66644156363cfb0a16f3cdc043824cbb3afdb4c38c67df10de9a409e1254851"
_chickxel_ru_hash = "22b48dbcd59c949a21f292765e79e476b1df478d17f2bec7f0dca89bdcb64699"
_chickxel_lock = _chickxel_threading.Lock()
_chickxel_changed = "Файлы изменились во время установки. Закройте Chickxel и повторите попытку."


def _chickxel_folder(csidl):
    buffer = _chickxel_ct.create_unicode_buffer(260)
    if _chickxel_ct.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buffer) or not buffer.value:
        raise RuntimeError("Недоступна папка профиля Windows.")
    return _chickxel_Path(buffer.value)


def _chickxel_paths(targets):
    if targets is None:
        targets = (_chickxel_folder(28) / "Programs" / "Chickxel",
                   _chickxel_folder(26) / "Chickxel", _chickxel_folder(16), _chickxel_folder(2))
    app, profile, desktop, menu = map(_chickxel_Path, targets)
    return (app / "Chickxel.exe", profile / "Languages" / "ru.csv",
            profile / "settings.json", desktop, menu)


def _chickxel_file(path):
    """Validate ancestors before reading or writing. Never traverse junctions."""
    if not path.is_absolute() or len(path.drive) != 2 or ".." in path.parts:
        raise RuntimeError("Нужна локальная папка Windows.")
    for candidate in (*reversed(path.parents), path):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            return None
        if info.st_file_attributes & _chickxel_stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise RuntimeError("В папке Chickxel обнаружена ссылка. Файлы не изменены.")
        if candidate == path:
            if not _chickxel_stat.S_ISREG(info.st_mode):
                raise RuntimeError("Вместо файла Chickxel обнаружена папка.")
            return info
        if not _chickxel_stat.S_ISDIR(info.st_mode):
            raise RuntimeError("Папка Chickxel недоступна.")


def _chickxel_match(path, size, digest):
    info = _chickxel_file(path)
    if info is None or info.st_size != size:
        return False
    with path.open("rb") as stream:
        return _chickxel_hashlib.file_digest(stream, "sha256").hexdigest() == digest


def _chickxel_settings(path):
    info = _chickxel_file(path)
    if info is None:
        return None
    if info.st_size > 32 * 1024 * 1024:
        raise RuntimeError("Файл настроек Chickxel слишком велик.")
    return path.read_bytes()


def _chickxel_russian(before):
    """Use raw JSON spans to preserve whitespace, BOM, nested keys and numeric precision."""
    try:
        text = (before or b"").decode("utf-8-sig")
        bom = b"\xef\xbb\xbf" if before and before.startswith(b"\xef\xbb\xbf") else b""
        if not text.strip():
            return bom + b'{\r\n  "Language": "ru"\r\n}\r\n'
        decoder = _chickxel_json.JSONDecoder()
        if not isinstance(decoder.decode(text), dict):
            raise ValueError()

        def skip(pos):
            while pos < len(text) and text[pos] in " \t\r\n":
                pos += 1
            return pos

        first = skip(0) + 1
        pos = skip(first)
        span = None
        while text[pos] != "}":
            key, end = decoder.raw_decode(text, pos)
            start = skip(skip(end) + 1)
            value, end = decoder.raw_decode(text, start)
            if key == "Language":
                if span or (value is not None and not isinstance(value, str)):
                    raise ValueError()
                span = start, end
            pos = skip(end)
            if text[pos] == ",":
                pos = skip(pos + 1)
        if span:
            text = text[:span[0]] + '"ru"' + text[span[1]:]
        else:
            comma = "" if text[skip(first)] == "}" else ","
            text = text[:first] + '\r\n  "Language": "ru"' + comma + text[first:]
        return bom + text.encode("utf-8")
    except (ValueError, RecursionError, IndexError) as error:
        raise RuntimeError("Не удалось прочитать settings.json. Настройки оставлены без изменений.") from error


def _chickxel_check_closed():
    ct = _chickxel_ct
    kernel = ct.WinDLL("kernel32", use_last_error=True)

    class ProcessEntry(ct.Structure):
        _fields_ = [("size", ct.c_ulong), ("usage", ct.c_ulong), ("pid", ct.c_ulong),
                    ("heap", ct.c_size_t), ("module", ct.c_ulong), ("threads", ct.c_ulong),
                    ("parent", ct.c_ulong), ("priority", ct.c_long), ("flags", ct.c_ulong),
                    ("name", ct.c_wchar * 260)]

    kernel.CreateToolhelp32Snapshot.restype = ct.c_void_p
    handle = ct.c_void_p(kernel.CreateToolhelp32Snapshot(2, 0))
    if handle.value == ct.c_void_p(-1).value:
        raise RuntimeError("Не удалось проверить, закрыт ли Chickxel.")
    try:
        entry = ProcessEntry(size=ct.sizeof(ProcessEntry))
        found = kernel.Process32FirstW(handle, ct.byref(entry))
        while found:
            if entry.name.casefold() == "chickxel.exe":
                raise RuntimeError("Сохраните работу и закройте Chickxel перед установкой.")
            found = kernel.Process32NextW(handle, ct.byref(entry))
        if ct.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise RuntimeError("Не удалось проверить, закрыт ли Chickxel.")
    finally:
        kernel.CloseHandle(handle)


def _chickxel_points_to(path, exe, create=False):
    # This runs in a thread-pool worker. Windows Shell links use COM.
    ole = _chickxel_ct.WinDLL("ole32")
    initialized = ole.CoInitializeEx(None, 2)
    try:
        if create and not _chickxel_File.link(str(exe), str(path)):
            return False
        # Verify the Shell Link header and reject shortcuts with command-line arguments.
        with path.open("rb") as stream:
            header = stream.read(76)
        if len(header) != 76 or header[:4] != b"L\0\0\0" or header[20] & 0x20:
            return False
        target = _chickxel_Info(str(path)).symLinkTarget()
        return bool(target) and _chickxel_Path(target) == exe
    finally:
        if initialized >= 0:
            ole.CoUninitialize()


def _chickxel_shortcut(directory, exe):
    available = None
    for name in ("Chickxel.lnk", "Chickxel (Русский).lnk", "Chickxel 1.14.159.lnk"):
        path = directory / name
        if _chickxel_file(path) is None:
            available = available or path
        elif _chickxel_points_to(path, exe):
            return True, path
    return False, available


def _chickxel_status(targets=None):
    state = dict(exe=False, ru=False, language=False, desktop=False, menu=False, installed=False)
    try:
        exe, ru, prefs, desktop, menu = _chickxel_paths(targets)
        state["exe"] = _chickxel_match(exe, 218206519, _chickxel_app_hash)
        state["ru"] = _chickxel_match(ru, 930717, _chickxel_ru_hash)
        state["desktop"] = _chickxel_shortcut(desktop, exe)[0]
        state["menu"] = _chickxel_shortcut(menu, exe)[0]
        before = _chickxel_settings(prefs)
        state["language"] = before is not None and _chickxel_russian(before) == before
        state["installed"] = all(state[key] for key in ("exe", "ru", "language", "desktop", "menu"))
        if state["installed"]:
            state["message"] = "Chickxel 1.14.159 установлен. Русский язык и оба ярлыка проверены."
        elif not state["exe"] and _chickxel_file(exe):
            state["message"] = "В папке установки уже есть другая версия Chickxel."
        else:
            state["message"] = "Установка Chickxel неполная." if any(state.values()) else "Chickxel не установлен."
    except RuntimeError as error:
        state["message"] = str(error)
    except OSError:
        state["message"] = "Не удалось проверить файлы Chickxel. Проверьте права доступа."
    return state


def _chickxel_resources(package):
    # The setup is only a container. Hash the exact bytes that will be unpacked.
    if not (info := _chickxel_file(package)) or info.st_size != 104654336:
        raise RuntimeError("Неверный размер пакета Chickxel. Передайте его заново.")
    digest = _chickxel_hashlib.sha256()
    with package.open("rb") as stream:
        digest.update(stream.read(10836))
        archive = stream.read(103691941)
        digest.update(archive)
        digest.update(stream.read(103702788 - stream.tell()))
        russian = stream.read(930717)
        digest.update(russian)
        digest.update(stream.read())
    if digest.hexdigest() != _chickxel_package_hash:
        raise RuntimeError("Контрольная сумма пакета Chickxel не совпала. Передайте его заново.")
    return archive, russian


def _chickxel_extract(archive, path):
    with _chickxel_zip.ZipFile(_chickxel_io.BytesIO(archive)) as bundle:
        entry = bundle.getinfo("Chickxel-windows-x64/Chickxel.exe")
        if entry.file_size != 218206519:
            raise RuntimeError("Неверный размер Chickxel.exe.")
        with bundle.open(entry) as source, path.open("xb") as output:
            while chunk := source.read(512 * 1024):
                output.write(chunk)
    if not _chickxel_match(path, 218206519, _chickxel_app_hash):
        raise RuntimeError("Не удалось проверить распакованный Chickxel.exe.")


def _chickxel_transaction(package, targets):
    exe, ru, prefs, desktop, menu = _chickxel_paths(targets)
    _chickxel_check_closed()
    before = _chickxel_settings(prefs)
    ready = _chickxel_russian(before)
    existing = _chickxel_file(exe)
    if existing and not _chickxel_match(exe, 218206519, _chickxel_app_hash):
        raise RuntimeError("Обнаружена другая версия Chickxel. Она оставлена без изменений.")
    archive, russian = _chickxel_resources(package)
    pending = []
    applied = []

    def stage(dest):
        previous = _chickxel_file(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        suffix = ".lnk" if dest.suffix == ".lnk" else ".tmp"
        temp = dest.with_name("Chickxel-" + _chickxel_uuid.uuid4().hex + suffix)
        pending.append((dest, temp, previous))
        return temp

    def commit():
        while pending:
            dest, temp, previous = pending[0]
            now = _chickxel_file(dest)
            if now != previous or (now and now.st_mtime_ns != previous.st_mtime_ns):
                raise RuntimeError(_chickxel_changed)
            backup = None
            if previous:
                stamp = _chickxel_time.strftime("%Y%m%d-%H%M%S")
                backup = dest.with_name(f"{dest.name}.before-ru-{stamp}-{_chickxel_uuid.uuid4().hex[:8]}.bak")
                if not _chickxel_ct.windll.kernel32.ReplaceFileW(str(dest), str(temp), str(backup), 0, None, None):
                    raise RuntimeError("Не удалось заменить файл Chickxel. Проверьте права доступа.")
            else:
                temp.rename(dest)  # On Windows, never overwrites a file added concurrently.
            applied.append((dest, backup))
            pending.pop(0)

    try:
        if not existing:
            _chickxel_extract(archive, stage(exe))
        del archive
        if not _chickxel_match(ru, 930717, _chickxel_ru_hash):
            temp = stage(ru)
            with temp.open("xb") as output:
                output.write(russian)
            if not _chickxel_match(temp, 930717, _chickxel_ru_hash):
                raise RuntimeError("Не удалось проверить русский перевод Chickxel.")
        if before != ready:
            with stage(prefs).open("xb") as output:
                output.write(ready)
        _chickxel_check_closed()
        if _chickxel_settings(prefs) != before:
            raise RuntimeError(_chickxel_changed)
        commit()  # QFile.link needs an existing target.
        for directory in (desktop, menu):
            present, dest = _chickxel_shortcut(directory, exe)
            if present:
                continue
            if not dest:
                raise RuntimeError("В папке уже есть ярлыки Chickxel для другой версии.")
            temp = stage(dest)
            if not _chickxel_points_to(temp, exe, create=True):
                raise RuntimeError("Не удалось создать ярлык Chickxel.")
            commit()
        state = _chickxel_status(targets)
        if not state["installed"] or _chickxel_settings(prefs) != ready:
            raise RuntimeError("Не удалось проверить установленные файлы Chickxel.")
        return state
    except Exception as error:
        failed = False
        for dest, backup in reversed(applied):
            try:
                _chickxel_file(dest)
                if backup is None:
                    dest.unlink(missing_ok=True)
                else:
                    backup.replace(dest)
            except (OSError, RuntimeError):
                failed = True
        if failed:
            raise RuntimeError("Откат выполнен не полностью. Проверьте файлы Chickxel и копии .bak.") from error
        raise
    finally:
        for _, temp, _ in pending:
            try:
                if _chickxel_file(temp):
                    temp.unlink()
            except (OSError, RuntimeError):
                pass


def _chickxel_install(package: _chickxel_Path, targets=None):
    if not _chickxel_lock.acquire(blocking=False):
        raise RuntimeError("Установка Chickxel уже выполняется.")
    try:
        return _chickxel_transaction(_chickxel_Path(package), targets)
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError("Не удалось установить Chickxel. Проверьте доступ к файлам и свободное место.") from error
    finally:
        _chickxel_lock.release()
