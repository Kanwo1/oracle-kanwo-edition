"""Deliver signed releases over Oracle's existing classroom connection."""
import asyncio
import shutil
import subprocess
import tempfile
import uuid

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout,
)


_UPDATE_RESULTS = {
    "failed": "Обновление не установилось. Предыдущая версия сохранена.",
    "recovery": "Не удалось восстановить Oracle. Требуется проверка на ПК.",
    "unconfirmed": "Запуск не подтверждён. Резервная копия сохранена.",
}


def _update_room(server):
    return server.config.classroom_id.strip().casefold()


def _update_records(server):
    if not hasattr(server, "oracle_update_records"):
        server.oracle_update_records = {}
    return server.oracle_update_records


def _default_update_package(server):
    selected = getattr(server, "oracle_update_package", None)
    if selected is not None:
        return selected
    installed = _UPDATE_HOME / _UPDATE_PACKAGE
    if installed.is_file():
        return installed
    return Path(os.environ.get("SystemDrive", "C:") + "\\Oracle") / _UPDATE_PACKAGE


def _verify_update_package(path):
    version = _update_version(path)
    check = subprocess.run([str(_UPDATE_HELPER), "verify", str(path)],
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
    if check.returncode:
        raise ValueError("Подпись пакета Oracle не прошла проверку.")
    return version


async def _update_one_student(server, room, client_id, label, record, package, token, version):
    def current_session():
        session = server.clients.get(client_id)
        if (session is not None and session.classroom_id.strip().casefold() == room
                and session.label.strip().casefold() == label.strip().casefold()):
            return session
        return None

    if _update_room(server) != room or current_session() is None:
        return "ПК отключился. Запусти обновление, когда он снова будет онлайн."
    response = await server.send_command(client_id, _UPDATE_STATUS, {}, timeout=8)
    data = response.get("data") or {}
    if not response.get("ok") or not data.get("ready"):
        return "Нужна разовая ручная установка Oracle с поддержкой обновлений."
    if data.get("version", 0) >= version:
        return "Уже установлена эта версия или новее."
    record["message"] = "Отправка пакета"
    response = await server.send_file(client_id, package, dest_dir=_UPDATE_ALIAS,
                                      overwrite=False, open_after=False, timeout=120)
    if not response.get("ok"):
        return "Пакет не доставлен. " + str(response.get("error") or "Проверь подключение.")
    if current_session() is None:
        return "Связь прервалась после доставки. Запусти обновление повторно."
    record["message"] = "Проверка пакета и перезапуск Oracle"
    # Even when the last reply is lost with the connection, the agent may have restarted.
    try:
        response = await server.send_command(client_id, _UPDATE_APPLY,
                                             {"token": token, "version": version}, timeout=65)
        if not response.get("ok") and current_session() is not None:
            error = response.get("error") or ""
            if error.startswith(("ПК ", "На этом ", "Версия ", "Компонент ", "Обновление доступно")):
                return error
    except (OSError, TimeoutError):
        pass
    for _ in range(40):
        await asyncio.sleep(2)
        if current_session() is None:
            continue
        try:
            response = await server.send_command(client_id, _UPDATE_STATUS, {"token": token}, timeout=5)
        except (OSError, TimeoutError):
            continue
        data = response.get("data") or {}
        if response.get("ok"):
            if data.get("version", 0) == version and data.get("state") == "installed":
                return "Обновлён. Oracle снова на связи."
            if data.get("state") in _UPDATE_RESULTS:
                return _UPDATE_RESULTS[data["state"]]
    return "Ответ после перезапуска не получен. Проверь состояние ПК."


def _queue_oracle_update(server, targets, source):
    room = _update_room(server)
    records = _update_records(server)
    queued = []
    for client_id, label in targets:
        key = (room, label.strip().casefold())
        if (records.get(key) or {}).get("running"):
            continue
        record = {"label": label, "running": True, "message": "Ожидает отправки"}
        records[key] = record
        queued.append((client_id, label, record))
    if queued:
        asyncio.get_running_loop().create_task(_run_oracle_updates(server, room, source, queued))
    return len(queued)


async def _run_oracle_updates(server, room, source, queued):
    if not hasattr(server, "oracle_update_slots"):
        server.oracle_update_slots = asyncio.Semaphore(2)
    try:
        with tempfile.TemporaryDirectory(prefix="OracleUpdate-") as folder:
            token = uuid.uuid4().hex
            package = Path(folder) / (token + _UPDATE_EXT)
            await asyncio.to_thread(_update_version, source)
            await asyncio.to_thread(shutil.copyfile, source, package)
            version = await asyncio.to_thread(_verify_update_package, package)

            async def run(client_id, label, record):
                try:
                    async with server.oracle_update_slots:
                        record["message"] = await _update_one_student(server, room, client_id, label,
                                                                      record, package, token, version)
                except (OSError, TimeoutError, RuntimeError, ValueError):
                    record["message"] = "Связь с ПК прервалась. Проверь подключение."
                finally:
                    record["running"] = False

            await asyncio.gather(*(run(*entry) for entry in queued))
    except (OSError, ValueError, struct.error, subprocess.SubprocessError):
        for _, _, record in queued:
            record.update(running=False, message="Не удалось проверить пакет Oracle. Выбери подписанный файл .oraupdate.")


def _show_update_dialog(window):
    server = window.server
    dialog = QDialog(window)
    dialog.setWindowTitle("Обновление ученических ПК")
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.resize(530, 450)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Отметь ПК и выбери подписанный файл обновления Oracle."))
    package = QLabel(_default_update_package(server).name)
    layout.addWidget(package)
    peers = QListWidget()
    room = _update_room(server)
    active = window._active_clients()
    online = sorted(active.items(), key=lambda item: workstation_order(item))
    entries = []
    for client_id, session in online:
        item = QListWidgetItem(session.label, peers)
        item.setCheckState(Qt.CheckState.Unchecked)
        entries.append((client_id, session.label, item))
    for (record_room, label), record in _update_records(server).copy().items():
        if record_room == room and all(label != name.strip().casefold() for _, name, _ in entries):
            entries.append((None, record["label"], QListWidgetItem(record["label"], peers)))
    layout.addWidget(peers)
    select_buttons = QHBoxLayout()
    all_button = QPushButton("Отметить онлайн")
    choose = QPushButton("Выбрать файл…")
    select_buttons.addWidget(all_button)
    select_buttons.addWidget(choose)
    layout.addLayout(select_buttons)
    actions = QHBoxLayout()
    close = QPushButton("Закрыть")
    launch = QPushButton("Обновить выбранные")
    actions.addWidget(close)
    actions.addWidget(launch)
    layout.addLayout(actions)
    close.clicked.connect(dialog.reject)

    def select_all():
        for client_id, _, item in entries:
            if client_id is not None:
                item.setCheckState(Qt.CheckState.Checked)

    def choose_file():
        file, _ = QFileDialog.getOpenFileName(dialog, "Подписанный файл Oracle",
                                              str(_default_update_package(server).parent),
                                              "Обновление Oracle (*.oraupdate)")
        if file:
            server.oracle_update_package = Path(file)
            package.setText(Path(file).name)
            package.setToolTip(file)

    def queue():
        targets = [(client_id, label) for client_id, label, item in entries
                   if client_id is not None and item.checkState() == Qt.CheckState.Checked]
        source = _default_update_package(server)
        if not source.is_file():
            QMessageBox.information(dialog, "Oracle", "Выбери подписанный файл .oraupdate.")
            return
        if not targets:
            QMessageBox.information(dialog, "Oracle", "Отметь хотя бы один подключённый ПК.")
            return
        _queue_oracle_update(server, targets, source)
        for client_id, _, item in entries:
            if client_id is not None:
                item.setCheckState(Qt.CheckState.Unchecked)
        refresh()

    def refresh():
        records = _update_records(server)
        for client_id, label, item in entries:
            record = records.get((room, label.strip().casefold()))
            message = record["message"] if record else ("Онлайн" if client_id in server.clients else "Офлайн")
            item.setText(f"{label} · {message}")

    all_button.clicked.connect(select_all)
    choose.clicked.connect(choose_file)
    launch.clicked.connect(queue)
    timer = QTimer(dialog)
    timer.timeout.connect(refresh)
    timer.start(500)
    refresh()
    dialog.open()


def _add_update_button(window):
    files = window.btn_files
    layout = files.parentWidget().layout()
    button = QPushButton("Обновить учеников", files.parentWidget())
    button.clicked.connect(lambda: _show_update_dialog(window))
    layout.insertWidget(layout.indexOf(files) + 1, button)
