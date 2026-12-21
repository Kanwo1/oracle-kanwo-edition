"""Receive an installer as data. Only the exact pinned Chickxel package can be unpacked automatically."""
import asyncio
import shutil
import uuid
from PySide6.QtCore import QObject, QStandardPaths, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox
from student_app.handlers import file_transfer as _course_transfer

_course_base_dest = _course_transfer.resolve_destination_dir
_course_base_start = _course_transfer.FileTransferReceiver.start_transfer
_course_busy = False


def _course_dir(path):
    path.mkdir(exist_ok=True)
    if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Папка установщиков недоступна.")
    return path


def _course_dest(folder):
    if folder == _COURSE_ALIAS:
        return _course_dir(_UPDATE_HOME / "CourseInbox")
    return _course_base_dest(folder)


def _course_start(receiver, meta):
    if meta.get("dest_dir") == _COURSE_ALIAS:
        filename, size = meta.get("filename"), meta.get("size")
        if (not isinstance(filename, str) or not _COURSE_SUFFIX.fullmatch(filename)
                or type(size) is not int or not 64 <= size <= _COURSE_MAX
                or meta.get("overwrite") is not False or meta.get("open_after") is not False):
            return {"transfer_id": str(meta.get("transfer_id", "")), **_update_error("Недопустимый установщик.")}
    return _course_base_start(receiver, meta)


_course_transfer.FileTransferReceiver.start_transfer = _course_start
_course_transfer.resolve_destination_dir = _course_dest


class _CourseNotice(QObject):
    notice = Signal(str, str)

    def __init__(self):
        super().__init__(QApplication.instance())
        self.dialogs = set()
        self.notice.connect(self.show_notice)

    @Slot(str, str)
    def show_notice(self, message, folder):
        box = QMessageBox()
        box.setWindowTitle("Oracle · Учебные программы")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(message)
        box.setIcon(QMessageBox.Icon.Information)
        if folder:
            show = box.addButton("Открыть папку", QMessageBox.ButtonRole.ActionRole)
            show.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder)))
        close = box.addButton("Закрыть", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(close)
        self.dialogs.add(box)
        box.finished.connect(lambda: self.dialogs.discard(box))
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        box.show()
        if not folder:
            QTimer.singleShot(8000, box.close)


def _course_save_received(package, name, digest, downloads):
    if not downloads or not Path(downloads).is_absolute() or not Path(downloads).is_dir():
        raise ValueError("Недоступна папка «Загрузки».")
    base = _course_dir(Path(downloads) / "Oracle")
    folder = base / uuid.uuid4().hex[:12]
    folder.mkdir()
    target = folder / name
    # Retain Windows' normal downloaded-file checks. Leave running setup to the person at this desk.
    try:
        with package.open("rb") as src, target.open("xb") as dst:
            with open(str(target) + ":Zone.Identifier", "w", encoding="ascii") as zone:
                zone.write("[ZoneTransfer]\nZoneId=3\n")
            shutil.copyfileobj(src, dst, 1024 * 1024)
        if _course_hash(target) != digest:
            raise ValueError("Ошибка проверки сохранённого файла.")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return folder


def _course_prepare(params, downloads):
    item, name, digest = params.get("item"), params.get("name"), params.get("sha256")
    if (params.keys() != {"item", "name", "sha256"} or not isinstance(item, str)
            or not _COURSE_SUFFIX.fullmatch(item) or not _course_name(name)
            or name[-4:].lower() != item[-4:] or not isinstance(digest, str)
            or not _COURSE_DIGEST.fullmatch(digest)):
        raise ValueError("Недопустимые параметры установщика.")
    package = _course_dest(_COURSE_ALIAS) / item
    _course_details(package)
    try:
        if _course_hash(package) != digest:
            raise ValueError("Не совпадает контрольная сумма установщика.")
        if digest == _COURSE_CHICKXEL:
            data = _chickxel_install(package)
            if data.get("installed") is not True:
                raise ValueError("Не удалось подтвердить установку Chickxel.")
            return data, "Chickxel 1.14.159 установлен. Русский язык включён. Ярлык на рабочем столе.", ""
        folder = _course_save_received(package, name, digest, downloads)
        return ({"message": f"Файл {name} доставлен и проверен. Требуется запуск учеником из папки «Загрузки»."},
                f"Учитель передал установщик\n{name}\n\nДля установки откройте папку и дважды нажмите на файл."
                f"\nЗагрузки  /  Oracle  /  {folder.name}\n\nSHA-256\n{digest}", str(folder))
    finally:
        package.unlink(missing_ok=True)


async def _course_action(client, action, params):
    global _course_busy
    if not isinstance(params, dict):
        return _update_error("Недопустимые параметры.")
    if _course_busy:
        return _update_error("Идёт установка. Повторите проверку позже.")
    _course_busy = True
    try:
        if action == _COURSE_CHECK:
            if params:
                return _update_error("Проверка Chickxel не принимает параметров.")
            return _update_ok(**(await asyncio.to_thread(_chickxel_status)))
        downloads = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        data, message, folder = await asyncio.to_thread(_course_prepare, params, downloads)
        client.oracle_course.notice.emit(message, folder)
        return _update_ok(**data)
    except (ValueError, RuntimeError) as exc:
        return _update_error(str(exc)[:280])
    except OSError as exc:
        return _update_error(f"Не удалось обработать установщик. Проверьте свободное место и права пользователя. Код {exc.errno}.")
    except Exception:
        return _update_error("Установка не подтверждена. Проверьте файлы на парте.")
    finally:
        _course_busy = False
