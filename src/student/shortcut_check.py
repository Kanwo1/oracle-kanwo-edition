"""Finite shortcut checks on the explicitly selected, paired student desktop."""
import uuid as _oi_uuid
from PySide6.QtCore import QMimeData, QThread
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

_oi_u.GetWindowThreadProcessId.argtypes = [_oi_w.HWND, _oi_c.POINTER(_oi_w.DWORD)]
_oi_u.GetWindowThreadProcessId.restype = _oi_w.DWORD
_oi_u.AttachThreadInput.argtypes = [_oi_w.DWORD, _oi_w.DWORD, _oi_w.BOOL]
_oi_u.SetForegroundWindow.argtypes = [_oi_w.HWND]
_oi_u.BringWindowToTop.argtypes = [_oi_w.HWND]
_oi_k.OpenProcess.argtypes = [_oi_w.DWORD, _oi_w.BOOL, _oi_w.DWORD]
_oi_k.OpenProcess.restype = _oi_w.HANDLE
_oi_k.QueryFullProcessImageNameW.argtypes = [_oi_w.HANDLE, _oi_w.DWORD, _oi_w.LPWSTR, _oi_c.POINTER(_oi_w.DWORD)]
_oi_k.CloseHandle.argtypes = [_oi_w.HANDLE]
_OI_SHELL = {"startmenuexperiencehost.exe", "shellexperiencehost.exe", "searchhost.exe", "searchui.exe"}


def _oi_foreground_exe():
    pid = _oi_w.DWORD()
    _oi_u.GetWindowThreadProcessId(_oi_u.GetForegroundWindow(), _oi_c.byref(pid))
    handle = _oi_k.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    try:
        name, length = _oi_c.create_unicode_buffer(32768), _oi_w.DWORD(32768)
        if _oi_k.QueryFullProcessImageNameW(handle, 0, name, _oi_c.byref(length)):
            return name.value.rsplit("\\", 1)[-1].casefold()
        return ""
    finally:
        _oi_k.CloseHandle(handle)


def _oi_activate_test(hwnd):
    current = _oi_k.GetCurrentThreadId()
    foreground = _oi_u.GetWindowThreadProcessId(_oi_u.GetForegroundWindow(), None)
    attached = foreground != current and foreground and _oi_u.AttachThreadInput(current, foreground, True)
    try:
        _oi_u.BringWindowToTop(hwnd)
        return bool(_oi_u.SetForegroundWindow(hwnd))
    finally:
        if attached:
            _oi_u.AttachThreadInput(current, foreground, False)


async def oracle_shortcut_self_test(client, remote_input):
    app = QApplication.instance()
    if app is None or QThread.currentThread() != app.thread():
        raise RuntimeError("Shortcut check requires the student GUI thread")
    gate = client.oracle_input_gate
    if gate.active:
        raise RuntimeError("Сначала выключите управление этим ПК.")
    original_window = _oi_u.GetForegroundWindow()
    quit_on_close = app.quitOnLastWindowClosed()
    clipboard = app.clipboard()
    saved_mime = QMimeData()
    original_mime = clipboard.mimeData()
    if original_mime is not None:
        for format_name in original_mime.formats():
            saved_mime.setData(format_name, original_mime.data(format_name))
        if original_mime.hasImage():
            saved_mime.setImageData(original_mime.imageData())
    token = _oi_uuid.uuid4().hex
    sample = "Oracle shortcut check " + token
    windows, fields, win_events = [], [], []
    changed_clipboard, observer, result = False, None, None

    async def wait_for(predicate, label):
        end = asyncio.get_running_loop().time() + 2
        while not predicate():
            if not gate.keep(token):
                raise RuntimeError("Shortcut control lease expired")
            if asyncio.get_running_loop().time() >= end:
                raise AssertionError("Shortcut check failed: " + label)
            await asyncio.sleep(.02)

    async def focus(index):
        window, field = windows[index], fields[index]
        window.raise_()
        window.activateWindow()
        _oi_activate_test(int(window.winId()))
        field.setFocus()
        await wait_for(lambda: _oi_u.GetForegroundWindow() == int(window.winId()), "test window focus")
        await asyncio.sleep(.08)

    async def key(vk, scan, pressed=True, extended=False):
        if not gate.keep(token):
            raise RuntimeError("Shortcut control lease expired")
        packet = oracle_key_packet(vk, scan, extended, pressed)
        await asyncio.to_thread(remote_input, dict(packet, control_token=token))
        await asyncio.sleep(.035)

    async def combination(modifier, scan, letter, letter_scan):
        await key(modifier, scan)
        try:
            await key(letter, letter_scan)
            await key(letter, letter_scan, False)
        finally:
            await key(modifier, scan, False)

    def observe_win(message, pointer):
        event = _oi_c.cast(pointer, _oi_c.POINTER(_OIKeyboard)).contents
        if event.extra == _OI_TAG and event.vk == 0x5B:
            win_events.append((message, int(event.flags)))
        return False  # Observe delivery; do not prevent Windows handling the key.

    try:
        app.setQuitOnLastWindowClosed(False)
        await asyncio.to_thread(gate.start, token)
        if _oi_foreground_exe() in _OI_SHELL:
            await key(27, 1)
            await key(27, 1, False)
            await asyncio.sleep(.2)
        for suffix in ("A", "B"):
            window = QWidget(None)
            window.setWindowTitle("Oracle: проверка клавиш " + suffix)
            window.resize(440, 100)
            layout = QVBoxLayout(window)
            field = QLineEdit(window)
            layout.addWidget(field)
            windows.append(window)
            fields.append(field)
            window.show()
        await focus(0)
        fields[0].setText(sample)
        fields[0].selectAll()
        changed_clipboard = True
        await combination(0xA2, 0x1D, 0x43, 0x2E)
        await wait_for(lambda: clipboard.text() == sample, "Ctrl+C")
        await focus(1)
        await combination(0xA2, 0x1D, 0x56, 0x2F)
        await wait_for(lambda: fields[1].text() == sample, "Ctrl+V")
        await focus(0)
        before = int(windows[0].winId())
        await combination(0xA4, 0x38, 9, 0x0F)
        await wait_for(lambda: bool(_oi_u.GetForegroundWindow()) and _oi_u.GetForegroundWindow() != before,
                       "Alt+Tab switches foreground window")
        observer = _OracleHookThread(observe_win)
        observer.start()
        await key(0x5B, 0x5B, extended=True)
        await key(0x5B, 0x5B, False, True)
        await wait_for(lambda: len(win_events) == 2, "Windows key delivery")
        assert not (win_events[0][1] & 0x80) and win_events[1][1] & 0x80
        result = {"ctrl_c":True, "ctrl_v":True, "alt_tab":True, "windows":True,
                  "windows_check":"native delivery; Start requires visual confirmation",
                  "scope":"student desktop", "clipboard_restored":False}
        return result
    finally:
        # Never return or log any clipboard contents, including test text.
        try:
            try:
                if _oi_foreground_exe() in _OI_SHELL and gate.active:
                    await key(27, 1)
                    await key(27, 1, False)
            finally:
                if observer:
                    observer.stop()
                await asyncio.to_thread(gate.stop, token)
        finally:
            if changed_clipboard and clipboard.text() == sample:
                clipboard.setMimeData(saved_mime)
                saved_mime = None
                if result is not None:
                    result["clipboard_restored"] = True
            if saved_mime is not None:
                saved_mime.deleteLater()
            for window in windows:
                window.close()
                window.deleteLater()
            if original_window:
                _oi_activate_test(original_window)
            app.setQuitOnLastWindowClosed(quit_on_close)
