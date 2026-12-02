"""Use the existing student screen stream from a monitor button on each card."""
import asyncio
from functools import wraps
from time import monotonic

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QComboBox, QMessageBox, QPushButton

from shared.config import save_config
from shared.protocol import ScreenMode
from teacher_app.network.server import StudentSession, TeacherServer
from teacher_app.ui.main_window import StudentCardWidget, TeacherMainWindow, _spawn_task


_PREVIEW_WIDTHS = (("Эконом", 320), ("Стандарт", 480), ("Чётко", 800))
_BACKGROUND_FPS = 0.5


def sync_preview_quality(window):
    picker = window.preview_quality
    width = window.config.thumb_width
    with QSignalBlocker(picker):
        if picker.count() > len(_PREVIEW_WIDTHS):
            picker.removeItem(len(_PREVIEW_WIDTHS))
        index = picker.findData(width)
        if index < 0:
            picker.addItem(f"Превью: {width} пикс.", width)
            index = picker.count() - 1
        picker.setCurrentIndex(index)


def change_preview_width(window, width):
    config = window.config
    previous = config.thumb_width
    if width == previous:
        return
    config.thumb_width = width
    try:
        save_config(window.config_path, config)
    except OSError:
        config.thumb_width = previous
        sync_preview_quality(window)
        QMessageBox.warning(window, "Oracle", "Не удалось сохранить качество превью.")
        return

    refresh_thumbnails(window.server)


def refresh_thumbnails(server, exclude=None):
    for session in server.clients.values():
        if session is not exclude and session.screen_mode == ScreenMode.THUMB:
            _spawn_task(refresh_thumbnail(server, session))


async def refresh_thumbnail(server, session):
    if server.clients.get(session.client_id) is not session or session.screen_mode != ScreenMode.THUMB:
        return
    await switch_thumbnail(server, session, session.active_monitor)


def set_stream_priority(server, session, next_mode):
    other_live = any(peer.screen_mode == ScreenMode.LIVE
                     for peer in server.clients.values() if peer is not session)
    active = next_mode == ScreenMode.LIVE or other_live
    if active != getattr(server, "_oracle_live_priority", False):
        server._oracle_live_priority = active
        refresh_thumbnails(server, exclude=session)
    return active


class LatestScreenFrames:
    """Coalesce before the network loop hands JPEGs to the Qt event queue."""

    def __init__(self, server, deliver):
        self.server = server
        self.deliver = deliver
        self.pending = {}
        self.scheduled = False

    def offer(self, client_id, width, height, mode, jpeg):
        session = self.server.clients.get(client_id)
        if session is None or session.screen_mode != mode or mode == ScreenMode.OFF:
            return
        self.pending[client_id] = (session, width, height, mode, jpeg)
        if not self.scheduled:
            self.scheduled = True
            asyncio.get_running_loop().call_soon(self.flush)

    def flush(self):
        self.scheduled = False
        frames, self.pending = self.pending, {}
        # Present open screens first when several PCs arrive in the same network burst.
        for client_id, (session, width, height, mode, jpeg) in sorted(
            frames.items(), key=lambda item: item[1][3] != ScreenMode.LIVE
        ):
            if self.server.clients.get(client_id) is session and session.screen_mode == mode:
                self.deliver(client_id, width, height, mode, jpeg)


def show_screen_frame(window, client_id, width, height, mode, jpeg):
    card = window.cards.get(client_id)
    if mode == ScreenMode.LIVE:
        dialog = window.remote_dialogs.get(client_id)
        if dialog is not None and dialog.isVisible():
            dialog.on_frame(jpeg)
        if card is not None:
            now = monotonic()
            if now < getattr(card, "_oracle_next_live_preview", 0):
                return
            card._oracle_next_live_preview = now + 1 / _BACKGROUND_FPS
    if card is not None:
        card.update_thumbnail(jpeg)


def add_preview_quality(window):
    toolbar = window.grid_toolbar_widget
    picker = QComboBox(toolbar)
    picker.setAccessibleName("Качество предпросмотра экранов класса")
    picker.setToolTip("Качество превью в общем списке. Прямое управление имеет отдельные настройки.")
    for label, width in _PREVIEW_WIDTHS:
        picker.addItem(f"Превью: {label.lower()}", width)
        picker.setItemData(picker.count() - 1, f"Ширина превью {width} пикс.", Qt.ItemDataRole.ToolTipRole)
    window.preview_quality = picker
    sync_preview_quality(window)
    toolbar.layout().insertWidget(toolbar.layout().indexOf(window.btn_ping) + 1, picker)
    picker.activated.connect(lambda index: change_preview_width(window, picker.itemData(index)))


def monitor_numbers(session):
    return sorted({
        number
        for entry in session.monitors
        if isinstance(entry, dict)
        and type(number := entry.get("index")) is int
        and number > 0
    })


def next_monitor(session, monitors):
    current = session.active_monitor
    if current in monitors:
        return monitors[(monitors.index(current) + 1) % len(monitors)]
    return 2 if 2 in monitors else monitors[0]


def refresh_monitor_button(card, session):
    button = card.mon_lbl
    monitors = monitor_numbers(session)
    switchable = len(monitors) > 1
    button.setVisible(switchable)
    button.setEnabled(switchable)
    if not switchable:
        return
    current = session.active_monitor
    target = next_monitor(session, monitors)
    label = f"Мон. {current}" if current else "Все мон."
    button.setText(label)
    button.setAccessibleName(f"{label}. Переключить на монитор {target}")
    button.setToolTip(f"Показать монитор {target}")


async def switch_thumbnail(server, session, target):
    if server.clients.get(session.client_id) is not session:
        return
    config = server.config
    mode = ScreenMode.THUMB if config.thumb_fps > 0 else ScreenMode.OFF
    await server.set_screen_mode(
        session.client_id, mode, fps=config.thumb_fps if mode == ScreenMode.THUMB else 0.5,
        width=config.thumb_width, quality=72, monitor=target,
    )


def switch_from_card(card):
    window = card.window()
    server = getattr(window, "server", None)
    if server is None:
        return
    session = server.clients.get(card.client_id)
    if session is None:
        return
    monitors = monitor_numbers(session)
    if len(monitors) < 2:
        return
    target = next_monitor(session, monitors)
    dialog = window.remote_dialogs.get(card.client_id)
    if dialog is not None and dialog.isVisible():
        index = dialog.monitor_combo.findData(target)
        if index >= 0:
            dialog.monitor_combo.setCurrentIndex(index)
    else:
        _spawn_task(switch_thumbnail(server, session, target))


def install():
    original_session_init = StudentSession.__init__
    original_set_screen_mode = TeacherServer.set_screen_mode
    original_cleanup = TeacherServer._cleanup_session
    original_connect_signals = TeacherMainWindow._connect_signals
    original_card_init = StudentCardWidget.__init__
    original_update_session = StudentCardWidget.update_session
    original_build_ui = TeacherMainWindow._build_ui
    original_open_settings = TeacherMainWindow._open_settings

    @wraps(original_build_ui)
    def build_ui(window):
        original_build_ui(window)
        add_preview_quality(window)

    @wraps(original_open_settings)
    def open_settings(window):
        previous = window.config.thumb_width
        original_open_settings(window)
        sync_preview_quality(window)
        if window.config.thumb_width != previous:
            refresh_thumbnails(window.server)

    @wraps(original_session_init)
    def session_init(session, *args, **kwargs):
        original_session_init(session, *args, **kwargs)
        if 2 in monitor_numbers(session):
            session.active_monitor = 2

    @wraps(original_set_screen_mode)
    async def set_screen_mode(server, client_id, mode, fps, width, quality=85, monitor=None):
        session = server.clients.get(client_id)
        if session is None:
            return
        old = session.active_monitor
        if set_stream_priority(server, session, mode) and mode == ScreenMode.THUMB:
            fps = min(fps, _BACKGROUND_FPS)
        result = await original_set_screen_mode(server, client_id, mode, fps, width, quality, monitor)
        if (session is not None and server.clients.get(client_id) is session
                and session.active_monitor != old and server.on_client_updated):
            server.on_client_updated(session)
        return result

    @wraps(original_cleanup)
    async def cleanup(server, session):
        if server.clients.get(session.client_id) is session:
            set_stream_priority(server, session, ScreenMode.OFF)
        return await original_cleanup(server, session)

    @wraps(original_connect_signals)
    def connect_signals(window):
        original_connect_signals(window)
        server = window.server
        server.on_screen_frame = LatestScreenFrames(server, server.on_screen_frame).offer

    @wraps(original_update_session)
    def update_session(card, session):
        original_update_session(card, session)
        if isinstance(card.mon_lbl, QPushButton):
            refresh_monitor_button(card, session)

    @wraps(original_card_init)
    def card_init(card, session, *args, **kwargs):
        original_card_init(card, session, *args, **kwargs)
        badge = card.mon_lbl
        button = QPushButton(card)
        button.setObjectName("MonitorSwitch")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(26)
        button.setMinimumWidth(67)
        button.setStyleSheet(
            "QPushButton#MonitorSwitch { padding: 2px 7px; font-size: 11px; font-weight: 700; }"
        )
        top = card.layout().itemAt(0).layout()
        top.replaceWidget(badge, button)
        badge.hide()
        badge.deleteLater()
        card.mon_lbl = button
        button.clicked.connect(lambda _checked=False: switch_from_card(card))
        refresh_monitor_button(card, session)

    StudentSession.__init__ = session_init
    TeacherServer.set_screen_mode = set_screen_mode
    TeacherServer._cleanup_session = cleanup
    TeacherMainWindow._connect_signals = connect_signals
    TeacherMainWindow._on_screen_frame = show_screen_frame
    StudentCardWidget.update_session = update_session
    StudentCardWidget.__init__ = card_init
    TeacherMainWindow._build_ui = build_ui
    TeacherMainWindow._open_settings = open_settings


install()
