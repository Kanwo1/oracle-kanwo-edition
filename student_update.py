"""Stage only signed Oracle releases and restart the current student role."""
import asyncio
import os
import stat
import subprocess
from PySide6.QtCore import QCoreApplication, QTimer
from student_app.handlers import file_transfer as _update_transfer
from student_app.network.client import StudentClient


_update_inbox = _UPDATE_HOME / "Updates"
_update_transfer_start = _update_transfer.FileTransferReceiver.start_transfer
_update_resolve = _update_transfer.resolve_destination_dir
_update_client_start = StudentClient.start
_update_pending = False
_startup_archive_error = ""


def _resolve_update_destination(folder):
    if folder != _UPDATE_ALIAS:
        return _update_resolve(folder)
    _update_inbox.mkdir(exist_ok=True)
    if _update_inbox.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Недоступна папка обновлений Oracle.")
    return _update_inbox


def _start_update_transfer(receiver, meta):
    if meta.get("dest_dir") == _UPDATE_ALIAS:
        filename = meta.get("filename")
        size = meta.get("size")
        if (not _UPDATE_HELPER.is_file() or not isinstance(filename, str)
                or not filename.endswith(_UPDATE_EXT) or not _UPDATE_TOKEN.fullmatch(filename[:-len(_UPDATE_EXT)])
                or type(size) is not int or not 440 < size <= _UPDATE_MAX
                or meta.get("overwrite") is not False or meta.get("open_after") is not False):
            return {"transfer_id": str(meta.get("transfer_id", "")), **_update_error("Недопустимый пакет обновления.")}
    return _update_transfer_start(receiver, meta)


def _student_update_status(params):
    token = params.get("token", "")
    result = {"version": _ORACLE_RELEASE, "ready": _UPDATE_HELPER.is_file()}
    if isinstance(token, str) and _UPDATE_TOKEN.fullmatch(token):
        try:
            result["state"] = (_update_inbox / (token + ".status")).read_text(encoding="ascii")
        except (OSError, ValueError):
            pass
    return _update_ok(**result)


async def _prepare_student_update(params):
    global _update_pending
    token, version = params.get("token"), params.get("version")
    if (not isinstance(token, str) or not _UPDATE_TOKEN.fullmatch(token)
            or type(version) is not int or not _ORACLE_RELEASE < version < 2**63):
        return _update_error("Версия пакета должна быть новее установленной.")
    if _update_pending:
        return _update_error("На этом ПК уже запущено обновление.")
    try:
        worker = subprocess.Popen(
            [str(_UPDATE_HELPER), "apply", token, str(_ORACLE_RELEASE), str(version), str(os.getpid())],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    except OSError:
        return _update_error("Компонент обновления отсутствует. Установите новую сборку вручную.")
    _update_pending = True
    ready = False
    try:
        state_file = _update_inbox / (token + ".status")
        for _ in range(300):
            if worker.poll() is not None:
                return _update_error("ПК отклонил пакет. Проверьте подпись и версию.")
            try:
                ready = state_file.read_text(encoding="ascii") == "ready"
            except (OSError, ValueError):
                pass
            if ready:
                return _update_ok(version=version)
            await asyncio.sleep(.2)
        return _update_error("ПК не успел проверить пакет.")
    finally:
        if not ready:
            _update_pending = False


def _report_student_startup(client):
    global _startup_archive_error
    _update_client_start(client)
    request = os.environ.pop("ORACLE_UPDATE_HEALTH", "")
    token, _, release = request.partition(":")
    if _UPDATE_TOKEN.fullmatch(token) and release == str(_ORACLE_RELEASE):
        try:
            _archive_legacy_shortcut(_startup_folder(7), _STARTUP_ARCHIVE)
        except OSError as error:
            _startup_archive_error = str(error)
        def report():
            try:
                with (_update_inbox / (token + ".health")).open("x", encoding="ascii") as file:
                    file.write(release)
            except OSError:
                pass
        QTimer.singleShot(0, report)


_update_transfer.FileTransferReceiver.start_transfer = _start_update_transfer
_update_transfer.resolve_destination_dir = _resolve_update_destination
StudentClient.start = _report_student_startup
