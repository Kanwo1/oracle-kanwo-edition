import asyncio
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback
from types import SimpleNamespace

from student_app.handlers.router import CommandRouter


async def _check():
    router = CommandRouter()
    assert _private_teacher(SimpleNamespace(get_extra_info=lambda _: ("192.168.0.10", 45455)))
    assert not _private_teacher(SimpleNamespace(get_extra_info=lambda _: ("8.8.8.8", 45455)))
    assert (await router.dispatch("PING", {}))["ok"]
    assert not (await router.dispatch("powershell", {}))["ok"]
    raw_close = _close_browsers
    try:
        globals()["_close_browsers"] = lambda: 2
        result = await router.dispatch("ORACLE_CLOSE_BROWSERS", {})
        assert result["ok"] and "2" in result["data"]["message"]
    finally:
        globals()["_close_browsers"] = raw_close
    pause, resume = "ORACLE_PAUSE_INTERNET", "ORACLE_RESUME_INTERNET"
    with TemporaryDirectory(prefix="kanwo-qa-") as folder:
        root = Path(folder)
        globals()["_NETWORK_FOLDER"] = root
        assert not (await router.dispatch(pause, {}))["ok"]
        status = await router.dispatch("ORACLE_NETWORK_STATUS", {})
        assert status["ok"] and "не настроена" in status["data"]["message"]
        (root / "OracleNetwork.exe").touch()
        state_file = root / "status.txt"
        state_file.write_text("ready", encoding="ascii")
        requests = []

        def run_task(argv, **kwargs):
            requests.append(argv)
            expected = dict(_TASKS.values())[argv[-1]]
            state_file.write_text(expected, encoding="ascii")
            return SimpleNamespace(returncode=0)

        run = subprocess.run
        try:
            subprocess.run = run_task
            assert (await router.dispatch(pause, {}))["ok"]
            status = await router.dispatch("ORACLE_NETWORK_STATUS", {})
            assert "действует" in status["data"]["message"]
            assert (await router.dispatch(resume, {}))["ok"]
            status = await router.dispatch("ORACLE_NETWORK_STATUS", {})
            assert "выключена" in status["data"]["message"]
        finally:
            subprocess.run = run
        assert [argv[1:] for argv in requests] == [["/Run", "/TN", _TASKS[command][0]] for command in (pause, resume)]


if "--oracle-check" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        asyncio.run(_check())
        report.write_text("PASS student: ping, browser action, pause/status/resume on simulated Windows policy and unavailable helper handling")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
