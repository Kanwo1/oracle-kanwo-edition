"""Leased classroom input ownership and Win32 keyboard transport."""
import ctypes as _oi_c
from ctypes import wintypes as _oi_w
import threading as _oi_threads
import time as _oi_time

# Keep the marker in 32 bits: an intermediate x86 hook can truncate extra-info.
_OI_TAG = 0x4F520001
_OI_BAD_TAG = 0x4F520002
_OI_LEASE = 5.0
_OI_START = "ORACLE_CONTROL_START"
_OI_KEEP = "ORACLE_CONTROL_KEEP"
_OI_STOP = "ORACLE_CONTROL_STOP"
_OI_STATUS = "ORACLE_CONTROL_STATUS"
_OI_CHECK = "ORACLE_INPUT_CHECK"
_OI_SHORTCUTS = "ORACLE_SHORTCUT_CHECK"
_OI_COMMANDS = (_OI_START, _OI_KEEP, _OI_STOP, _OI_STATUS, _OI_CHECK, _OI_SHORTCUTS)
_oi_u = _oi_c.WinDLL("user32", use_last_error=True)
_oi_k = _oi_c.WinDLL("kernel32", use_last_error=True)
_OI_PROC = _oi_c.WINFUNCTYPE(_oi_c.c_ssize_t, _oi_c.c_int, _oi_w.WPARAM, _oi_w.LPARAM)


class _OIKeyboard(_oi_c.Structure):
    _fields_ = [("vk", _oi_w.DWORD), ("scan", _oi_w.DWORD), ("flags", _oi_w.DWORD),
                ("time", _oi_w.DWORD), ("extra", _oi_c.c_size_t)]


class _OIMouse(_oi_c.Structure):
    _fields_ = [("point", _oi_w.POINT), ("data", _oi_w.DWORD), ("flags", _oi_w.DWORD),
                ("time", _oi_w.DWORD), ("extra", _oi_c.c_size_t)]


class _OIKeyInput(_oi_c.Structure):
    _fields_ = [("vk", _oi_w.WORD), ("scan", _oi_w.WORD), ("flags", _oi_w.DWORD),
                ("time", _oi_w.DWORD), ("extra", _oi_c.c_size_t)]


class _OIMouseInput(_oi_c.Structure):
    _fields_ = [("dx", _oi_w.LONG), ("dy", _oi_w.LONG), ("data", _oi_w.DWORD),
                ("flags", _oi_w.DWORD), ("time", _oi_w.DWORD), ("extra", _oi_c.c_size_t)]


class _OIUnion(_oi_c.Union):
    _fields_ = [("ki", _OIKeyInput), ("mi", _OIMouseInput)]


class _OIInput(_oi_c.Structure):
    _fields_ = [("type", _oi_w.DWORD), ("value", _OIUnion)]


_oi_u.SetWindowsHookExW.argtypes = [_oi_c.c_int, _OI_PROC, _oi_w.HINSTANCE, _oi_w.DWORD]
_oi_u.SetWindowsHookExW.restype = _oi_w.HANDLE
_oi_u.CallNextHookEx.argtypes = [_oi_w.HANDLE, _oi_c.c_int, _oi_w.WPARAM, _oi_w.LPARAM]
_oi_u.CallNextHookEx.restype = _oi_c.c_ssize_t
_oi_u.UnhookWindowsHookEx.argtypes = [_oi_w.HANDLE]
_oi_u.GetMessageW.argtypes = [_oi_c.POINTER(_oi_w.MSG), _oi_w.HWND, _oi_w.UINT, _oi_w.UINT]
_oi_u.GetMessageW.restype = _oi_c.c_int
_oi_u.PostThreadMessageW.argtypes = [_oi_w.DWORD, _oi_w.UINT, _oi_w.WPARAM, _oi_w.LPARAM]
_oi_u.SetTimer.argtypes = [_oi_w.HWND, _oi_c.c_size_t, _oi_w.UINT, _oi_c.c_void_p]
_oi_u.SetTimer.restype = _oi_c.c_size_t
_oi_u.KillTimer.argtypes = [_oi_w.HWND, _oi_c.c_size_t]
_oi_u.SendInput.argtypes = [_oi_w.UINT, _oi_c.POINTER(_OIInput), _oi_c.c_int]
_oi_u.SendInput.restype = _oi_w.UINT
_oi_u.MapVirtualKeyW.argtypes = [_oi_w.UINT, _oi_w.UINT]
_oi_u.GetForegroundWindow.restype = _oi_w.HWND
_oi_u.GetAsyncKeyState.argtypes = [_oi_c.c_int]
_oi_u.GetAsyncKeyState.restype = _oi_w.SHORT
_oi_k.GetModuleHandleW.argtypes = [_oi_w.LPCWSTR]
_oi_k.GetModuleHandleW.restype = _oi_w.HMODULE
_oi_k.GetCurrentThreadId.restype = _oi_w.DWORD


def _oi_send(*events):
    if events:
        sent = _oi_u.SendInput(len(events), (_OIInput * len(events))(*events), _oi_c.sizeof(_OIInput))
        if sent != len(events):
            raise OSError(_oi_c.get_last_error(), "Windows rejected remote input")


def oracle_key_packet(vk, scan=0, extended=False, pressed=True):
    if type(vk) is not int or not 1 <= vk <= 254 or vk == 0xE7:
        raise ValueError("Invalid physical virtual key")
    if type(scan) is not int or not 0 <= scan <= 0xFFFF or type(extended) is not bool:
        raise ValueError("Invalid scan code")
    extended = extended or bool(scan & 0x100) or (scan >> 8) == 0xE0
    result = {"event": "key_down" if pressed else "key_up", "vk": vk}
    if scan:
        result.update(scan=scan & 0xFF, extended=extended)
    elif extended:
        result["extended"] = True
    return result


def _oi_key_event(packet, tag=_OI_TAG):
    packet = oracle_key_packet(packet["vk"], packet.get("scan", 0),
                               packet.get("extended", False), packet["event"] == "key_down")
    vk, scan = packet["vk"], packet.get("scan", 0)
    # Pause has an E1 sequence. Preserve virtual keys for shell Windows keys,
    # as in Microsoft's SendInput example, while still sending their scan/extended flag.
    use_scan = bool(scan) and vk not in (0x13, 0x2C, 0x5B, 0x5C)
    flags = (8 if use_scan else 0) | (1 if packet.get("extended") and vk != 0x13 else 0)
    flags |= 2 if packet["event"] == "key_up" else 0
    return _OIInput(1, _OIUnion(ki=_OIKeyInput(0 if use_scan else vk, scan, flags, 0, tag)))


def oracle_inject_key(packet):
    _oi_send(_oi_key_event(packet))


def oracle_inject_text(text):
    if not isinstance(text, str) or len(text) > 1024:
        raise ValueError("Invalid Unicode input")
    raw = text.encode("utf-16-le", errors="strict")
    events = []
    for offset in range(0, len(raw), 2):
        unit = int.from_bytes(raw[offset:offset+2], "little")
        events.extend(_OIInput(1, _OIUnion(ki=_OIKeyInput(0, unit, flags, 0, _OI_TAG)))
                      for flags in (4, 6))
    _oi_send(*events)


def _oi_clear_existing_input():
    # Key-up events from the pupil are blocked during a lease. Release keys
    # already held when ownership changes, or modifiers can remain stuck.
    events=[]
    mouse={1:(4,0),2:(16,0),4:(64,0),5:(0x100,1),6:(0x100,2)}
    for vk in range(1,255):
        if vk==0xE7 or not (_oi_u.GetAsyncKeyState(vk)&0x8000):
            continue
        if vk in mouse:
            flags,data=mouse[vk]
            events.append(_OIInput(0,_OIUnion(mi=_OIMouseInput(0,0,data,flags,0,_OI_TAG))))
        else:
            scan=int(_oi_u.MapVirtualKeyW(vk,4))
            events.append(_oi_key_event(oracle_key_packet(vk,scan,(scan>>8)==0xE0,False)))
    _oi_send(*events)


class _OracleHookThread:
    """Hooks live on their own Windows message thread, never the Qt/UI thread."""
    def __init__(self, keyboard, mouse=None, tick=None):
        self.keyboard, self.mouse, self.tick = keyboard, mouse, tick
        self.ready = _oi_threads.Event()
        self.finished = _oi_threads.Event()
        self.error = None
        self.thread_id = 0
        self.thread = None

    def start(self):
        self.thread = _oi_threads.Thread(target=self._run, name="OracleInput", daemon=True)
        self.thread.start()
        if not self.ready.wait(2) or self.error:
            self.stop()
            raise OSError(str(self.error or "Windows input hook did not start"))

    def _run(self):
        hooks, callbacks, timer = [], [], 0
        try:
            self.thread_id = _oi_k.GetCurrentThreadId()
            for kind, handler in ((13, self.keyboard), (14, self.mouse)):
                if handler is None:
                    continue
                def callback(code, message, pointer, handler=handler):
                    if code >= 0:
                        try:
                            if handler(int(message), pointer):
                                return 1
                        except Exception:
                            # A callback failure must never leave the pupil blocked.
                            return _oi_u.CallNextHookEx(None, code, message, pointer)
                    return _oi_u.CallNextHookEx(None, code, message, pointer)
                proc = _OI_PROC(callback)
                callbacks.append(proc)
                hook = _oi_u.SetWindowsHookExW(kind, proc, _oi_k.GetModuleHandleW(None), 0)
                if not hook:
                    raise _oi_c.WinError(_oi_c.get_last_error())
                hooks.append(hook)
            timer = _oi_u.SetTimer(None, 0, 100, None)
            if not timer:
                raise _oi_c.WinError(_oi_c.get_last_error())
            self.ready.set()
            message = _oi_w.MSG()
            while True:
                result = _oi_u.GetMessageW(_oi_c.byref(message), None, 0, 0)
                if result <= 0:
                    break
                if message.message == 0x113 and self.tick:
                    self.tick()
        except Exception as exc:
            self.error = exc
            self.ready.set()
        finally:
            if timer:
                _oi_u.KillTimer(None, timer)
            for hook in reversed(hooks):
                _oi_u.UnhookWindowsHookEx(hook)
            self.finished.set()

    def stop(self):
        if self.thread_id and not self.finished.is_set():
            _oi_u.PostThreadMessageW(self.thread_id, 0x12, 0, 0)
        if self.thread and self.thread is not _oi_threads.current_thread():
            self.thread.join(1)


class OracleKeyboardCapture:
    def __init__(self, active, receive):
        self.active, self.receive = active, receive
        self.hooks = None

    def _keyboard(self, message, pointer):
        receive = self.receive
        key = _oi_c.cast(pointer, _oi_c.POINTER(_OIKeyboard)).contents
        if not self.active() or key.vk == 0xE7:
            return False
        if message not in (0x100, 0x101, 0x104, 0x105):
            return False
        receive(oracle_key_packet(int(key.vk), int(key.scan), bool(key.flags & 1),
                                 message in (0x100, 0x104)))
        return True

    def start(self):
        if self.hooks is None:
            hooks = _OracleHookThread(self._keyboard)
            hooks.start()
            self.hooks = hooks

    def stop(self):
        hooks, self.hooks = self.hooks, None
        if hooks:
            hooks.stop()


class OracleInputGate:
    """Only this paired controller's marked SendInput events pass during a lease."""
    def __init__(self):
        self.token = None
        self.deadline = 0.0
        self.hooks = None
        self.keys = {}
        self.buttons = set()
        self.input_rejected = False
        self.lock = _oi_threads.RLock()

    @property
    def active(self):
        return self.token is not None and _oi_time.monotonic() < self.deadline

    def _keyboard(self, message, pointer):
        key = _oi_c.cast(pointer, _oi_c.POINTER(_OIKeyboard)).contents
        return self.active and not (key.flags & 0x10 and key.extra == _OI_TAG)

    def _mouse(self, message, pointer):
        mouse = _oi_c.cast(pointer, _oi_c.POINTER(_OIMouse)).contents
        return self.active and not (mouse.flags & 1 and mouse.extra == _OI_TAG)

    def _tick(self):
        token = self.token
        if token is not None and not self.active:
            self.stop(token)

    def start(self, token, clear_existing=True):
        if not isinstance(token, str) or len(token) != 32 or any(c not in "0123456789abcdef" for c in token):
            raise ValueError("Invalid control token")
        with self.lock:
            self.stop()
            hooks = _OracleHookThread(self._keyboard, self._mouse, self._tick)
            hooks.start()
            self.hooks = hooks
            self.token, self.deadline = token, _oi_time.monotonic() + _OI_LEASE
            if clear_existing:
                try:
                    _oi_clear_existing_input()
                except OSError:
                    self.stop(token)
                    raise

    def keep(self, token):
        with self.lock:
            if not self.active or token != self.token:
                return False
            self.deadline = _oi_time.monotonic() + _OI_LEASE
            return True

    def track(self, payload):
        kind = payload.get("event")
        if kind in ("key_down", "key_up"):
            identity = (payload.get("scan", 0), payload.get("vk"), payload.get("extended", False))
            if kind == "key_down":
                self.keys[identity] = dict(payload)
            else:
                self.keys.pop(identity, None)
        elif kind == "mouse_down":
            self.buttons.add(payload.get("button"))
        elif kind == "mouse_up":
            self.buttons.discard(payload.get("button"))

    def stop(self, token=None):
        with self.lock:
            if token is not None and token != self.token:
                return False
            self.deadline, self.token = 0.0, None
            self.input_rejected = False
            hooks, self.hooks = self.hooks, None
            keys, self.keys = self.keys, {}
            buttons, self.buttons = self.buttons, set()
            try:
                for packet in reversed(tuple(keys.values())):
                    try:
                        oracle_inject_key(dict(packet, event="key_up"))
                    except (OSError, ValueError):
                        pass
                for button in buttons:
                    flags = {"left":4, "right":16, "middle":64}.get(button)
                    if flags:
                        try:
                            _oi_send(_OIInput(0, _OIUnion(mi=_OIMouseInput(0,0,0,flags,0,_OI_TAG))))
                        except OSError:
                            pass
            finally:
                if hooks:
                    hooks.stop()
            return True


def oracle_input_self_test(remote_input=None):
    """Exercise the real hook chain; a lower hook consumes every diagnostic event."""
    seen_keys, seen_mouse = [], []
    def keyboard(message, pointer):
        value = _oi_c.cast(pointer, _oi_c.POINTER(_OIKeyboard)).contents
        if value.extra in (_OI_TAG, _OI_BAD_TAG):
            seen_keys.append((message, int(value.vk), int(value.scan), int(value.flags), int(value.extra)))
            return True
        return False
    def mouse(message, pointer):
        value = _oi_c.cast(pointer, _oi_c.POINTER(_OIMouse)).contents
        if value.extra in (_OI_TAG, _OI_BAD_TAG):
            seen_mouse.append((message, int(value.extra)))
            return True
        return False
    observer, gate = _OracleHookThread(keyboard, mouse), OracleInputGate()
    observer.start()
    try:
        gate.start("0" * 32, clear_existing=False)
        cases = list(range(0x30,0x3A)) + list(range(0x41,0x5B)) + list(range(0x60,0x88))
        cases += [8,9,13,16,17,18,19,20,27,32,33,34,35,36,37,38,39,40,44,45,46,
                  0x5B,0x5C,0x5D,0x90,0x91,*range(0xA0,0xA6),*range(0xBA,0xC1),
                  *range(0xDB,0xDF),0xE2]
        cases = sorted(set(cases))
        def inject(packet, tag):
            _oi_send(_oi_key_event(packet, tag))
        def wait_for(check, phase):
            end = _oi_time.monotonic() + 1
            while not check() and _oi_time.monotonic() < end:
                _oi_time.sleep(.005)
            if not check():
                raise AssertionError(f"Input check timed out at {phase}: keys={len(seen_keys)}, mouse={len(seen_mouse)}")
        bad = oracle_key_packet(0x41)
        inject(bad, _OI_BAD_TAG)
        for flags in (2, 4, 8, 16):
            _oi_send(_OIInput(0, _OIUnion(mi=_OIMouseInput(0, 0, 0, flags, 0, _OI_BAD_TAG))))
        _oi_time.sleep(.03)
        assert not seen_keys and not seen_mouse, "Unmarked input passed the pupil gate"
        for vk in cases:
            count = len(seen_keys)
            scan = int(_oi_u.MapVirtualKeyW(vk,4))
            packet = oracle_key_packet(vk, scan, (scan >> 8)==0xE0)
            inject(packet, _OI_TAG)
            inject(dict(packet,event="key_up"), _OI_TAG)
            wait_for(lambda: len(seen_keys) >= count+2, f"VK 0x{vk:02X}")
        # Main and numeric Enter must reach Windows with different extended flags.
        for extended in (False,True):
            packet = oracle_key_packet(13,0x1C,extended)
            inject(packet,_OI_TAG);inject(dict(packet,event="key_up"),_OI_TAG)
        _oi_send(_OIInput(0, _OIUnion(mi=_OIMouseInput(0,0,0,2,0,_OI_TAG))))
        wait_for(lambda: len(seen_keys) >= len(cases)*2+4 and len(seen_mouse)==1, "trusted input")
        enters = [e for e in seen_keys[-4:] if e[1]==13]
        assert len(enters)==4 and not (enters[0][3]&1) and enters[2][3]&1
        if remote_input is not None:
            remote_input({"event":"mouse_move","x":.5,"y":.5,"monitor":1})
            for button in ("left","right","middle"):
                for event in ("mouse_down","mouse_up"):
                    remote_input({"event":event,"button":button,"x":.5,"y":.5,"monitor":1})
            remote_input({"event":"mouse_wheel","delta":120})
            expected = {0x200,0x201,0x202,0x204,0x205,0x207,0x208,0x20A}
            wait_for(lambda: expected <= {event[0] for event in seen_mouse}, "Oracle mouse move/buttons/wheel")
            count=len(seen_keys)
            remote_input({"event":"key_text","text":"Ж😀"})
            wait_for(lambda: len(seen_keys)>=count+6,"Unicode")
            assert [event[2] for event in seen_keys[count:count+6:2]] == [0x416,0xD83D,0xDE00]
        gate.stop()
        inject(bad,_OI_BAD_TAG)
        wait_for(lambda: any(e[-1]==_OI_BAD_TAG for e in seen_keys), "explicit release")
        gate.start("1" * 32, clear_existing=False)
        gate.deadline = _oi_time.monotonic() + .12
        wait_for(lambda: gate.token is None, "lease release")
        return {"keys":len(cases),"events":len(seen_keys),"mouse":True,
                "mouse_pipeline":remote_input is not None,
                "unmarked_blocked":True,"explicit_release":True,"lease_release":True,
                "active":False,"desktop_input_consumed_by_test_observer":True}
    finally:
        gate.stop()
        observer.stop()
