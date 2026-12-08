"""Measure distinct painted frames at a paired local student while the teacher screen moves."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import traceback


async def _demo_benchmark(folder):
    from shared.config import StudentConfig, TeacherConfig, save_config
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPainter
    from PySide6.QtWidgets import QApplication, QWidget
    from student_app.handlers.screen_capture import list_monitors
    app = QApplication.instance() or QApplication(["Local demo QA"])
    class Motion(QWidget):
        tick = 0
        def paintEvent(self, _):
            p = QPainter(self)
            p.fillRect(self.rect(), QColor("#183656"))
            for k in range(24):
                x = (k * 53 + self.tick * 9) % self.width()
                p.fillRect(x, k * 11, 48, 10, QColor("#e6bc46"))
            p.end()
    monitors = list_monitors()
    entry = next((e for e in monitors if (e["width"],e["height"]) == (1920,1080)), monitors[0])
    screen = next((s for s in app.screens() if (s.geometry().x(), s.geometry().y()) ==
                  (entry["left"],entry["top"])), app.primaryScreen())
    anim = Motion(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                  Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
    anim.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    anim.resize(440,275)
    anim.move(screen.geometry().topLeft())
    config = TeacherConfig(classroom_id="DemoQA",class_secret=secrets.token_hex(16),
                           bind_host="127.0.0.1",tcp_port=0,discovery_enabled=False)
    server = TeacherServer(config, folder / "teacher")
    await server.start()
    profile = folder / "profile"
    path = profile / "student" / "config.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    save_config(path,StudentConfig(initialized=True,admin_password_hash="qa-only",classroom_id=config.classroom_id,
                class_secret=config.class_secret, discovery_enabled=False, manual_host="127.0.0.1",
                manual_port=server.bound_port,pinned_fingerprint=server.cert_fingerprint,display_name="DemoQA"))
    env = {k:v for k,v in os.environ.items() if not k.startswith("_PYI_")}
    env.update(CLASSROOM_DATA_DIR=str(profile),PYINSTALLER_RESET_ENVIRONMENT="1",QT_QPA_PLATFORM="offscreen")
    child = subprocess.Popen([str(Path(sys.executable).with_name("OracleStudent.exe")),"--demo-fps-client"],
                             env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for i in range(150):
            if server.clients:
                break
            await asyncio.sleep(.1)
        assert len(server.clients)==1
        anim.show()
        app.processEvents()
        await server.start_demo_broadcast(monitor=entry["index"])
        clock = asyncio.get_running_loop()
        start = clock.time()
        while clock.time()-start < 7:
            anim.tick = int((clock.time()-start)*60)
            anim.update()
            app.processEvents()
            await asyncio.sleep(.006)
        await server.stop_demo_broadcast()
        for i in range(40):
            if (profile/"paints.json").exists():
                break
            await asyncio.sleep(.1)
        result = json.loads((profile/"paints.json").read_text())
        paints = result["paints"]
        assert len(paints)>10 and result["size"][0] == min(entry["width"],1920),result["size"]
        middle = [v for v in paints if paints[0][0]+1<=v[0]<=paints[-1][0]-.25]
        assert len(set(v[1] for v in middle))>5
        fps = (len(middle)-1)/(middle[-1][0]-middle[0][0])
        return f'{result["size"]}, distinct painted frames {len(middle)}, {fps:.2f} fps'
    finally:
        anim.close()
        await server.stop()
        try:
            await asyncio.to_thread(child.wait,4)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill","/PID",str(child.pid),"/T","/F"],capture_output=True)


async def _check_slow_receiver():
    from types import SimpleNamespace
    class Wire:
        def __init__(self, blocked):
            self.blocked = blocked
            self.count = 0
            self.gate = asyncio.Event()
        def write(self, data):
            pass
        async def drain(self):
            self.count += 1
            if self.blocked:
                await self.gate.wait()

    peers = {i: SimpleNamespace(writer=Wire(i==0),write_lock=asyncio.Lock()) for i in range(10)}
    server=SimpleNamespace(_running=True,_demo_active=True,clients=peers)
    task=asyncio.create_task(_broadcast_hd(server,30,1920,88,1))
    try:
        for i in range(120):
            await asyncio.sleep(.025)
            if peers[9].writer.count >= 12:
                break
        assert peers[0].writer.count == 1
        assert min(peers[i].writer.count for i in range(1,10)) >= 12
        old=peers[0]
        peers[0]=SimpleNamespace(writer=Wire(False),write_lock=asyncio.Lock())
        for i in range(80):
            await asyncio.sleep(.025)
            if peers[0].writer.count:
                break
        assert peers[0].writer.count and not old.write_lock.locked()
    finally:
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)


if "--demo-fps-check" in sys.argv:
    path=Path(sys.argv[-1])
    try:
        measured = asyncio.run(_demo_benchmark(path.parent))
        if "--slow-peer" in sys.argv:
            asyncio.run(_check_slow_receiver())
        path.write_text(measured)
    except Exception:
        path.write_text(traceback.format_exc(),encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
