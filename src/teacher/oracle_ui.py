"""Oracle branding and numeric ordering for the classroom grid."""
import re
from functools import wraps
from types import CodeType, FunctionType

from teacher_app.ui.dialogs import (
    AddClassroomDialog, TeacherLoginDialog, TeacherSettingsDialog, TeacherSetupWizardDialog,
)
from teacher_app.ui.main_window import TeacherMainWindow


NUMBERED_PC = re.compile(r"(?:пк|pc|компьютер)?[ _-]*№?\s*(\d+)", re.IGNORECASE)


def workstation_order(item):
    client_id, session = item
    label = session.label.strip().casefold()
    number = NUMBERED_PC.fullmatch(label)
    if number:
        return 0, int(number.group(1)), session.hostname.casefold(), client_id
    pieces = re.split(r"(\d+)", label)
    natural_name = tuple(int(piece) if i % 2 else piece for i, piece in enumerate(pieces))
    return 1, natural_name, session.hostname.casefold(), client_id


def display_text(value):
    if value == "CLASSROOM":
        return "Oracle"
    if value == "Добро пожаловать в Classroom":
        return "Добро пожаловать в Oracle"
    if value == "Вход в панель учителя":
        return "Вход в Oracle"
    if value == "Открыть PowerShell для этого ПК":
        return "Управление этим ПК"
    return value.replace("Classroom Manager", "Oracle").replace(" — Панель учителя", " — Oracle")


def brand_code(code):
    values = tuple(
        brand_code(value) if isinstance(value, CodeType)
        else display_text(value) if isinstance(value, str)
        else value
        for value in code.co_consts
    )
    if values == code.co_consts:
        return code
    return code.replace(co_consts=values)


def install_oracle_ui():
    for widget in (
        TeacherMainWindow, AddClassroomDialog, TeacherLoginDialog,
        TeacherSettingsDialog, TeacherSetupWizardDialog,
    ):
        for method in vars(widget).values():
            if isinstance(method, FunctionType):
                updated = brand_code(method.__code__)
                if updated is not method.__code__:
                    method.__code__ = updated

    original_active_clients = TeacherMainWindow._active_clients

    @wraps(original_active_clients)
    def active_clients(window):
        clients = original_active_clients(window)
        return dict(sorted(clients.items(), key=workstation_order))

    TeacherMainWindow._active_clients = active_clients
    from teacher_app.ui.main_window import StudentCardWidget
    StudentCardWidget.contextMenuEvent.__code__ = brand_code(StudentCardWidget.contextMenuEvent.__code__)


install_oracle_ui()
