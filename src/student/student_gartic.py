"""One dedicated game window for the paired classroom. Only fixed actions and room IDs."""
import asyncio
import os
import queue
import subprocess
import sys
import threading
import time as _gartic_time
from pathlib import Path


class _GarticView:
    def __init__(self):
        folder = Path(sys._MEIPASS) / "oracle-gartic"
        self.process = subprocess.Popen([str(folder / "OracleGartic.exe")], cwd=str(folder),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        self.responses = queue.Queue()
        self.pending = False
        self.state = "idle"
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            for line in self.process.stdout:
                answer = line.strip()
                self.state = {b"JOIN_OK": "joined", b"HOME_OK": "home"}.get(answer, "manual")
                self.responses.put(answer)
        finally:
            self.state = "closed"
            self.responses.put(b"ERROR")

    def navigate(self, room):
        self.state = "pending"
        desk = getattr(self, "desk", "")
        suffix = (" " + desk).encode("ascii") if re.fullmatch("[0-9]{1,3}",desk) else b""
        self.process.stdin.write(b"HOME\n" if room is None else b"JOIN "+room.encode("ascii")+suffix+b"\n")
        self.process.stdin.flush()
        try:
            answer = self.responses.get(timeout=9)
            if answer == b"MANUAL":
                return None
            return answer == (b"HOME_OK" if room is None else b"JOIN_OK")
        except queue.Empty:
            self.pending = True
            return None


def _gartic_navigate(client, room):
    view = getattr(client, "_gartic_window", None)
    if view is not None and view.pending and view.process.poll() is None:
        # A cold start can outlast the teacher's request. Drain its reply before sending JOIN.
        try:
            last_result = view.responses.get(timeout=2)
            view.pending = False
            if last_result == b"HOME_OK" and room is None:
                return True
        except queue.Empty:
            try:
                view.process.stdin.close()
            except OSError:
                pass
            view = None
    if view is None or view.process.poll() is not None:
        view = client._gartic_window = _GarticView()
    try:
        view.desk = getattr(client,"_gartic_desk","")
        result = view.navigate(room)
        if result is not False:
            return result
    except (OSError, queue.Empty, ValueError):
        pass
    try:
        view.process.stdin.close()
    except OSError:
        pass
    client._gartic_window = None
    return False


def _gartic_state(client):
    view = getattr(client, "_gartic_window", None)
    state = getattr(view,"state","closed") if view and view.process.poll() is None else "closed"
    messages = {"pending":"Ожидаем вход в лобби.", "joined":"Вход в лобби подтверждён.", "home":"Открыта главная страница.",
                "manual":"Вход не подтверждён. Проверьте окно игры.", "closed":"Окно игры закрыто."}
    return _update_ok(state=state, message=messages.get(state, "Игра запускается."))


async def _gartic_accept(client, params, home=False):
    if home:
        if params != {}:
            return _update_error("Открытие игры не принимает параметров.")
        room = None
    else:
        if not isinstance(params, dict) or set(params) not in ({"room"}, {"room","desk"}):
            return _update_error("Нужен код комнаты Gartic Phone.")
        desk = params.get("desk","")
        if not isinstance(desk,str) or not re.fullmatch("[0-9]{0,3}",desk):
            return _update_error("Неверный номер парты.")
        room = params["room"]
        if not isinstance(room, str) or not _GARTIC_CODE.fullmatch(room):
            return _update_error("Неверный код комнаты Gartic Phone.")
    if not hasattr(client, "_gartic_guard"):
        client._gartic_guard = asyncio.Lock()
    async with client._gartic_guard:
        now = _gartic_time.monotonic()
        last, previous = getattr(client, "_gartic_last", ("",-100.0))
        view = getattr(client, "_gartic_window", None)
        if last == room and now - previous < (2 if home else 12) and (view is None or view.process.poll() is None):
            return _gartic_state(client)
        if last and room and now - previous < 2:
            return _update_error("Подождите пару секунд перед следующим приглашением.")
        try:
            client._gartic_external = False
            client._gartic_desk = "" if home else desk
            loaded = await asyncio.to_thread(_gartic_navigate, client, room)
        except (RuntimeError, OSError, AttributeError):
            loaded = False
        if loaded is None:
            client._gartic_last = (room, now)
            return _gartic_state(client)
        if loaded:
            client._gartic_last = (room, now)
            return _gartic_state(client)
        try:
            if _gartic_launch(_GARTIC_HOME if home else _GARTIC_HOME + "/" + room):
                client._gartic_last = (room, now)
                client._gartic_external = True
                return _update_ok(state="manual", message="Адрес передан обычному браузеру. Нажмите «Войти» вручную.")
        except (RuntimeError, OSError):
            pass
        return _update_error("Проверьте интернет и браузер по умолчанию.")


async def _gartic_close_window(client, params):
    if params != {}:
        return _update_error("Команда закрытия игры не принимает параметров.")
    if not hasattr(client, "_gartic_guard"):
        client._gartic_guard = asyncio.Lock()
    async with client._gartic_guard:
        view = getattr(client, "_gartic_window", None)
        if getattr(client,"_gartic_external",False) and not view:
            return _update_error("Игра открыта в обычном браузере. Закройте вкладку вручную.")
        running = view is not None and view.process.poll() is None
        if running:
            # Only the dedicated WebView child receives EOF. Never close another browser.
            def close_game():
                try:
                    view.process.stdin.close()
                except OSError:
                    pass
                try:
                    view.process.wait(timeout=4)
                    return True
                except subprocess.TimeoutExpired:
                    return False
            if not await asyncio.to_thread(close_game):
                return _update_error("Окно игры ещё не закрылось. Повторите попытку.")
        client._gartic_window = None
        client._gartic_last = ("",-100.0)
        return _update_ok(state="closed", message="Игра закрыта." if running else "Игра уже закрыта.")
