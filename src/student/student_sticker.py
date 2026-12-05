"""Persistent, click-through teacher sticker on the student's desktop."""
import json
from pathlib import Path

from PySide6.QtCore import QByteArray, QIODevice, QObject, QRect, QSaveFile, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QMovie, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget


_STICKER_WRAP = int(Qt.TextFlag.TextWordWrap | Qt.TextFlag.TextWrapAnywhere)


class StudentStickerWindow(QWidget):
    def __init__(self):
        flags = Qt.WindowType
        super().__init__(None, flags.Tool | flags.FramelessWindowHint | flags.WindowStaysOnTopHint
                         | flags.WindowTransparentForInput | flags.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("Oracle · Заметка учителя")
        self.text = ""
        self.asset = None
        self.image = None
        self.movie = None
        self.body_font = QFont(self.font())
        self.body_font.setPointSize(11)
        self.heading_font = QFont(self.body_font)
        self.heading_font.setBold(True)

    def set_text(self, text, available_width):
        if self.asset is not None:
            self._stop_movie()
            self.asset = self.image = None
        self.text = text
        width = min(300, available_width)
        body = QFontMetrics(self.body_font).boundingRect(QRect(0, 0, width - 28, 1000), _STICKER_WRAP, text)
        self.resize(width, body.height() + 52)
        self.update()

    def set_asset(self, asset, available):
        if self.asset != asset:
            self._stop_movie()
            self.asset = asset
            path = str(_sticker_path(asset))
            self.image = QPixmap(path)
            if _STICKER_ASSETS[asset][1]:
                self.movie = QMovie(path, QByteArray(b"webp"), self)
                self.movie.frameChanged.connect(lambda _: self.update())
        target = QSize(min(200, available.width()), min(200, available.height()))
        size = self.image.size().scaled(target, Qt.AspectRatioMode.KeepAspectRatio)
        if self.movie is not None and size != self.movie.scaledSize():
            self.movie.setScaledSize(size)
        self.resize(size)
        if self.isVisible():
            self._play_movie()
        self.update()

    def _stop_movie(self):
        if self.movie is not None:
            self.movie.stop()
            self.movie.deleteLater()
            self.movie = None

    def _play_movie(self):
        if self.movie is not None:
            if self.movie.state() == QMovie.MovieState.Paused:
                self.movie.setPaused(False)
            elif self.movie.state() == QMovie.MovieState.NotRunning:
                self.movie.start()

    def showEvent(self, event):
        super().showEvent(event)
        self._play_movie()

    def hideEvent(self, event):
        if self.movie is not None:
            self.movie.setPaused(True)
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        if self.asset is not None:
            frame = self.movie.currentPixmap() if self.movie is not None else self.image
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(self.rect(), self.image if frame.isNull() else frame)
            painter.end()
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(_STICKER_COLORS[0]))
        painter.drawRoundedRect(self.rect(), 12, 12)
        painter.setPen(QColor(_STICKER_COLORS[1]))
        painter.setFont(self.heading_font)
        painter.drawText(14, 24, "Учитель")
        painter.setFont(self.body_font)
        painter.drawText(QRect(14, 34, self.width() - 28, self.height() - 46), _STICKER_WRAP, self.text)
        painter.end()


class StudentSticker(QObject):
    def __init__(self, client):
        super().__init__(QApplication.instance())
        self.client = client
        self.path = Path(client.config_path).with_name("teacher-sticker.json")
        self.windows = {}
        self.assets = [asset for asset in _STICKER_ASSETS if _sticker_path(asset).is_file()]
        app = QApplication.instance()
        for screen in app.screens():
            self._watch(screen)
        app.screenAdded.connect(self._screen_added)
        app.screenRemoved.connect(self.render)
        app.primaryScreenChanged.connect(self.render)
        app.aboutToQuit.connect(self.hide)

    def _room(self):
        return self.client.config.classroom_id.strip().casefold()

    def _read(self):
        try:
            with self.path.open("rb") as file:
                saved = json.loads(file.read(16 * 1024))
        except (OSError, ValueError):
            return []
        if isinstance(saved, dict) and saved.get("room") == self._room() and _valid_stickers(saved.get("notes")):
            return saved["notes"]
        return []

    def command(self, action, args):
        notes = self._read()
        if action == _STICKER_STATUS:
            return _update_ok(notes=notes, assets=self.assets)
        try:
            if action == _STICKER_DELETE:
                expected = args.get("id")
                if not _valid_sticker_id(expected):
                    return _update_error("Не удалось определить, что удалить.")
                notes = [note for note in notes if note["id"] != expected]
            else:
                proposed = args.get("note")
                if not _valid_sticker(proposed):
                    return _update_error("Проверьте содержимое и место прикрепления.")
                if "asset" in proposed and proposed["asset"] not in self.assets:
                    return _update_error("Этого стикера нет в ученическом Oracle.")
                match = next((index for index, note in enumerate(notes) if note["id"] == proposed["id"]), None)
                if args.get("move") is True:
                    if match is None:
                        return _update_error("Этот объект уже удалён.")
                    notes[match] = {**notes[match], "monitor": proposed["monitor"], "position": proposed["position"]}
                elif match is None:
                    if len(notes) >= _STICKER_MAX_COUNT:
                        return _update_error("Уберите одну из заметок или стикеров, чтобы освободить место.")
                    notes.append(proposed)
            saved = json.dumps({"room": self._room(), "notes": notes}, ensure_ascii=False).encode("utf-8")
            output = QSaveFile(str(self.path))
            if not output.open(QIODevice.OpenModeFlag.WriteOnly) or output.write(saved) != len(saved) or not output.commit():
                return _update_error("Windows не сохранила заметки и стикеры.")
        except OSError:
            return _update_error("Не удалось сохранить изменения.")
        self.render()
        return _update_ok(notes=notes, assets=self.assets)

    def hide(self):
        for window in self.windows.values():
            window.hide()

    def _watch(self, screen):
        screen.geometryChanged.connect(self.render)
        screen.availableGeometryChanged.connect(self.render)

    def _screen_added(self, screen):
        self._watch(screen)
        self.render()

    def _target(self, note):
        x, y = note["position"]
        target = QApplication.primaryScreen()
        screens = {(screen.geometry().x(), screen.geometry().y()): screen for screen in QApplication.screens()}
        entries = list_monitors()
        if not note["monitor"]:
            left, top, width, height = get_monitor_rect(0)
            native_x = left + x * max(0, width - 1)
            native_y = top + y * max(0, height - 1)
            for entry in entries:
                ex, ey, ew, eh = (entry[key] for key in ("left", "top", "width", "height"))
                if ex <= native_x < ex + ew and ey <= native_y < ey + eh:
                    return screens.get((ex, ey), target), (native_x - ex) / ew, (native_y - ey) / eh
        else:
            for entry in entries:
                if entry["index"] == note["monitor"]:
                    return screens.get((entry["left"], entry["top"]), target), x, y
        return target, x, y

    def render(self, *_):
        notes = self._read()
        active_ids = {note["id"] for note in notes}
        for note_id in self.windows.keys() - active_ids:
            window = self.windows.pop(note_id)
            window.hide()
            window.deleteLater()
        if not QApplication.primaryScreen():
            self.hide()
            return
        for note in notes:
            self._place(note)

    def _place(self, note):
        screen, x, y = self._target(note)
        window = self.windows.get(note["id"])
        if window is None:
            window = self.windows[note["id"]] = StudentStickerWindow()
            window.winId()
        if window.windowHandle().screen() != screen:
            window.windowHandle().setScreen(screen)
        geometry, available = screen.geometry(), screen.availableGeometry()
        if "asset" in note:
            window.set_asset(note["asset"], available)
        else:
            window.set_text(note["text"], available.width())
        left = min(available.x() + available.width() - window.width(), round(geometry.x() + x * geometry.width()))
        top = min(available.y() + available.height() - window.height(), round(geometry.y() + y * geometry.height()))
        window.move(max(available.x(), left), max(available.y(), top))
        if not window.isVisible():
            window.show()
