"""Explicit classroom actions for the signed-in teacher console."""
import asyncio
import os
import sys
from functools import wraps

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QLabel, QMessageBox, QVBoxLayout
from teacher_app.ui import main_window as _teacher_ui
from teacher_app.network.server import TeacherServer


_ACTIONS = (
    ("ORACLE_CLOSE_BROWSERS", "Закрыть браузеры"),
    ("ORACLE_PAUSE_INTERNET", "Приостановить интернет на 10 мин"),
    ("ORACLE_RESUME_INTERNET", "Вернуть интернет"),
)


async def _send_class_action(window, command, name, targets):
    async def one(client_id, label):
        try:
            reply = await window.server.send_command(client_id, command, {}, timeout=14)
            if reply.get("ok"):
                details = reply.get("data") or {}
                return f"{label} — {details.get('message', 'готово')}"
            return f"{label} — {reply.get('error', 'действие не выполнено')}"
        except Exception:
            return f"{label} — связь с ПК прервалась"

    lines = await asyncio.gather(*(one(client_id, label) for client_id, label in targets))
    message = QMessageBox(window)
    message.setWindowTitle("Oracle · Kanwo Edition")
    message.setText(name)
    message.setInformativeText("\n".join(lines))
    message.exec()


def _confirm_class_action(window, command, name, all_pcs):
    active = window._active_clients()
    if not all_pcs:
        active = {cid: session for cid, session in active.items() if cid == window.selected_client_id}
    targets = [(cid, session.label) for cid, session in active.items()]
    if not targets:
        QMessageBox.information(window, "Oracle", "Выберите подключённый ПК.")
        return
    detail = f"{name}?\n\nПК: {', '.join(label for _, label in targets)}"
    if command == "ORACLE_CLOSE_BROWSERS":
        detail += "\n\nБраузеры получат обычную команду закрытия. Если появится запрос о сохранении, его можно обработать на ученическом ПК."
    if QMessageBox.question(
        window, "Oracle · Kanwo Edition", detail,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    ) == QMessageBox.StandardButton.Yes:
        _teacher_ui._spawn_task(_send_class_action(window, command, name, targets))


_original_menu = _teacher_ui.TeacherMainWindow._build_power_menu
_original_main = _teacher_ui.TeacherMainWindow.__init__
_original_sort = _teacher_ui.sort_sessions


def _kanwo_sort(sessions, mode, custom_order=None):
    if mode in ("natural_asc", "natural_desc"):
        from_key = lambda session: workstation_order((session.client_id, session))
        numbered = [session for session in sessions if from_key(session)[0] == 0]
        other = [session for session in sessions if from_key(session)[0] == 1]
        return sorted(numbered, key=from_key, reverse=mode == "natural_desc") + sorted(other, key=from_key)
    return _original_sort(sessions, mode, custom_order)


@wraps(_original_menu)
def kanwo_menu(window):
    menu = _original_menu(window)
    menu.addSeparator()
    for label, whole_class in (("Выбранный ПК", False), ("Текущий кабинет", True)):
        section = menu.addMenu(label)
        for command, name in _ACTIONS:
            action = section.addAction(name)
            action.triggered.connect(
                lambda _checked=False, c=command, n=name, a=whole_class:
                    _confirm_class_action(window, c, n, a)
            )
    return menu


@wraps(_original_main)
def kanwo_main(window, config, *args, **kwargs):
    if not config.grid_sort_mode:
        config.grid_sort_mode = "natural_asc"
    _original_main(window, config, *args, **kwargs)
    title = window.findChild(QLabel, "BrandTitle")
    if title is not None:
        title.setText("Oracle")
    subtitle = getattr(window, "room_sub_lbl", None)
    if subtitle is not None:
        subtitle.setToolTip("Kanwo Edition")
    icon_path = os.path.join(os.path.dirname(sys.executable), "Oracle Kanwo Edition.ico")
    if os.path.isfile(icon_path):
        window.setWindowIcon(QIcon(icon_path))
        logo = getattr(window, "brand_logo_lbl", None)
        if logo is not None:
            logo.setPixmap(QIcon(icon_path).pixmap(40, 40))
    if title is not None:
        edition = QLabel("KANWO EDITION", title.parentWidget())
        edition.setObjectName("BrandSub")
        for nested in title.parentWidget().findChildren(QVBoxLayout):
            if nested.indexOf(title) >= 0:
                nested.insertWidget(nested.indexOf(title) + 1, edition)
                break
    window.btn_power.setText("Действия")
    _add_update_button(window)
    _add_attention_button(window)
    window.nav_commands.hide()
    for button in (window.btn_mcp_toggle, window.btn_mcp_copy_cfg, window.btn_mcp_regen_token):
        button.setEnabled(False)


async def _fixed_actions_only(server, *args, **kwargs):
    return {"ok": False, "error": "Выберите готовое действие в разделе «Управление ПК»."}


_teacher_ui.TeacherMainWindow._build_power_menu = kanwo_menu
_teacher_ui.TeacherMainWindow.__init__ = kanwo_main
_teacher_ui.sort_sessions = _kanwo_sort
TeacherServer.run_powershell = _fixed_actions_only
