"""Pin text from the teacher pointer's context menu and manage active notes."""
import asyncio
import uuid

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QMenu,
    QPlainTextEdit, QPushButton, QVBoxLayout,
)


def _note_summary(text):
    line = " ".join(text.split())
    return line if len(line) <= 64 else line[:61] + "…"


def _pin_title(pin):
    return _note_summary(pin["text"]) if "text" in pin else _STICKER_ASSETS[pin["asset"]][0]


class TeacherSticker(QObject):
    def __init__(self, pointer):
        super().__init__(pointer)
        self.pointer = pointer
        self.dialog = pointer.dialog
        self.notes = []
        self.available = False
        self.icons = {asset: QIcon(str(_sticker_path(asset))) for asset in _STICKER_ASSETS}
        self.assets = []
        self.task = None
        self.closed = False
        self.menu = None

        self.row = QFrame(self.dialog)
        self.row.setObjectName("TeacherPinnedNotes")
        self.row.setStyleSheet(
            "QFrame#TeacherPinnedNotes { background: #ffe680; border: 0; border-radius: 8px; }"
            "QFrame#TeacherPinnedNotes QLabel { color: #30250e; background: transparent; font-weight: 600; }"
            "QFrame#TeacherPinnedNotes QPushButton { color: #30250e; background: #fff2b6; border: 0; border-radius: 5px; }"
            "QFrame#TeacherPinnedNotes QPushButton:hover { background: #ffcd54; }"
        )
        bar = QHBoxLayout(self.row)
        bar.setContentsMargins(10, 4, 8, 4)
        bar.addWidget(QLabel("На экране ученика"))
        self.selected = QComboBox(self.row)
        self.selected.setAccessibleName("Прикреплённые заметки и стикеры ученика")
        bar.addWidget(self.selected, 1)
        self.delete_button = QPushButton("×", self.row)
        self.delete_button.setFixedSize(30, 27)
        self.delete_button.setAccessibleName("Убрать выбранный объект с экрана ученика")
        self.delete_button.setToolTip(self.delete_button.accessibleName())
        self.delete_button.clicked.connect(self.remove_selected)
        bar.addWidget(self.delete_button)
        layout = self.dialog.layout()
        layout.insertWidget(layout.indexOf(self.dialog.canvas), self.row)
        self.row.hide()
        self.dialog.finished.connect(self.close)
        QTimer.singleShot(0, self.refresh)

    def close(self, *_):
        self.closed = True
        if self.task is not None:
            self.task.cancel()

    def refresh(self):
        self.run(_STICKER_STATUS, {})

    def _display(self, notes, target_id=None):
        current = target_id or self.selected.currentData()
        self.notes = notes
        self.selected.clear()
        for note in self.notes:
            title = _pin_title(note)
            self.selected.addItem(self.icons.get(note.get("asset"), QIcon()), title, note["id"])
            self.selected.setItemData(self.selected.count() - 1, note.get("text", title), Qt.ItemDataRole.ToolTipRole)
        index = self.selected.findData(current)
        if index >= 0:
            self.selected.setCurrentIndex(index)
        self.row.setVisible(bool(notes))

    def run(self, action, args):
        if self.closed or self.task is not None:
            return
        self.delete_button.setEnabled(False)
        self.task = asyncio.create_task(self._request(action, args))

    async def _request(self, action, args):
        try:
            try:
                reply = await self.pointer.server.send_command(self.pointer.client_id, action, args, timeout=5)
            except (OSError, RuntimeError):
                reply = {}
            data = reply.get("data") or {}
            notes = data.get("notes")
            if reply.get("ok") and _valid_stickers(notes):
                self.available = True
                assets = data.get("assets")
                self.assets = [asset for asset in self.icons if isinstance(assets, list) and asset in assets]
                target = args.get("note", {}).get("id")
                self._display(notes, target)
            elif action == _STICKER_STATUS:
                self.available = False
            else:
                self.dialog.info_label.setText(str(reply.get("error") or "Ученический Oracle не подтвердил изменение."))
        finally:
            self.task = None
            if not self.closed:
                self.delete_button.setEnabled(True)

    def remove_selected(self):
        note_id = self.selected.currentData()
        if _valid_sticker_id(note_id):
            self.run(_STICKER_DELETE, {"id": note_id})

    def show_menu(self, global_position, monitor, position):
        if self.menu is not None:
            self.menu.close()
        menu = QMenu(self.dialog)
        menu.setToolTipsVisible(True)
        can_add = self.available and self.task is None and len(self.notes) < _STICKER_MAX_COUNT
        note = menu.addAction("Заметка")
        note.setEnabled(can_add)
        if not self.available:
            note.setToolTip("Для заметок обновите ученический Oracle.")
        elif len(self.notes) >= _STICKER_MAX_COUNT:
            note.setToolTip("Уберите одну из заметок или стикеров, чтобы освободить место.")
        note.triggered.connect(lambda: self.compose(monitor, position))
        sticker = menu.addMenu("Стикер")
        sticker.setEnabled(can_add and bool(self.assets))
        if not self.assets:
            sticker.menuAction().setToolTip("Для этого набора стикеров обновите ученический Oracle.")
        for asset in self.assets:
            item = sticker.addAction(self.icons[asset], _STICKER_ASSETS[asset][0])
            item.triggered.connect(lambda _checked=False, entry=asset: self.add_asset(entry, monitor, position))
        if self.notes:
            move = menu.addMenu("Перенести сюда")
            move.setEnabled(self.task is None)
            for active in self.notes:
                item = move.addAction(self.icons.get(active.get("asset"), QIcon()), _pin_title(active))
                item.triggered.connect(lambda _checked=False, entry=active: self.move(entry, monitor, position))
        self.menu = menu
        menu.aboutToHide.connect(lambda: self._close_menu(menu))
        menu.popup(global_position)

    def _close_menu(self, menu):
        if self.menu is menu:
            self.menu = None
        menu.deleteLater()

    def compose(self, monitor, position):
        editor = QDialog(self.dialog)
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        editor.setWindowTitle("Заметка ученику")
        editor.resize(410, 230)
        layout = QVBoxLayout(editor)
        field = QPlainTextEdit(editor)
        field.setAccessibleName("Текст заметки")
        field.setPlaceholderText("Напишите короткую подсказку…")
        field.setTabChangesFocus(True)
        field.setStyleSheet("QPlainTextEdit { background: #ffe680; color: #30250e; padding: 8px; border-radius: 8px; }")
        layout.addWidget(field)
        actions = QHBoxLayout()
        counter = QLabel(editor)
        actions.addWidget(counter, 1)
        cancel = QPushButton("Отмена", editor)
        add = QPushButton("Прикрепить", editor)
        actions.addWidget(cancel)
        actions.addWidget(add)
        layout.addLayout(actions)
        cancel.clicked.connect(editor.reject)

        def refresh():
            text = field.toPlainText().strip()
            counter.setText(f"{len(text)} / {_STICKER_MAX_TEXT} · до {_STICKER_MAX_LINES} строк")
            add.setEnabled(_valid_sticker_text(text))

        def submit():
            text = field.toPlainText().strip()
            if _valid_sticker_text(text) and self.pointer._active and self.pointer._monitor == monitor:
                self.add(text, monitor, position)
                editor.accept()

        field.textChanged.connect(refresh)
        add.clicked.connect(submit)
        refresh()
        editor.open()
        field.setFocus()

    def add(self, text, monitor, position):
        self.attach({"text": text}, monitor, position)

    def add_asset(self, asset, monitor, position):
        if self.pointer._active and self.pointer._monitor == monitor and asset in self.assets:
            self.attach({"asset": asset}, monitor, position)

    def attach(self, content, monitor, position):
        self.run(_STICKER_SET, {"note": {**content, "id": uuid.uuid4().hex,
                                       "monitor": monitor, "position": list(position)}})

    def move(self, note, monitor, position):
        self.run(_STICKER_SET, {"note": {**note, "monitor": monitor, "position": list(position)}, "move": True})
