"""Exercise the offline Chickxel installer inside a disposable Windows profile."""
import sys as _course_qa_sys


def _course_qa_check(package, report):
    from hashlib import file_digest
    import json
    from pathlib import Path
    from shutil import copyfile
    from tempfile import TemporaryDirectory
    from PySide6.QtCore import QFileInfo
    from PySide6.QtWidgets import QApplication

    def digest(path):
        with path.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest()

    def flip_byte(path):
        # Keep the size and executable header intact to exercise content checks.
        with path.open("r+b") as stream:
            stream.seek(-1, 2)
            byte = stream.read(1)[0]
            stream.seek(-1, 2)
            stream.write(bytes([byte ^ 1]))

    app = QApplication.instance() or QApplication(["Oracle course check"])
    with TemporaryDirectory(prefix="course-qa-", dir=report.parent.resolve()) as folder:
        root = Path(folder)
        targets = root / "bin", root / "profile", root / "desktop", root / "menu"
        binary, profile, desktop, menu = targets
        exe = binary / "Chickxel.exe"
        ru = profile / "Languages" / "ru.csv"
        settings = profile / "settings.json"
        local = copyfile(package, root / "Chickxel RU.exe")
        fields = ("exe", "ru", "language", "desktop", "menu")

        def check_status(*ready):
            state = _chickxel_status(targets=targets)
            for key in fields:
                assert state[key] is (key in ready), (key, state)
            assert state["installed"] is (set(ready) == set(fields)), state
            assert any("а" <= c <= "я" for c in state["message"].lower()), state
            return state

        def expect_rejection(reason):
            try:
                _chickxel_install(local, targets=targets)
            except RuntimeError as error:
                assert reason in str(error).lower(), str(error)
            else:
                raise AssertionError(f"Expected rejection for {reason}")

        def install_and_check():
            result = _chickxel_install(local, targets=targets)
            assert result == check_status(*fields), result
            assert digest(exe) == "b66644156363cfb0a16f3cdc043824cbb3afdb4c38c67df10de9a409e1254851"
            assert digest(ru) == "22b48dbcd59c949a21f292765e79e476b1df478d17f2bec7f0dca89bdcb64699"
            assert json.loads(settings.read_text(encoding="utf-8-sig"))["Language"] == "ru"
            for directory in (desktop, menu):
                link, = directory.glob("*.lnk")
                assert Path(QFileInfo(str(link)).symLinkTarget()) == exe, link

        check_status()
        flip_byte(local)
        expect_rejection("контрольная сумма")
        check_status()
        assert not any(path.is_file() for target in targets for path in target.rglob("*"))

        flip_byte(local)
        install_and_check()

        # Only the top-level language may change, even with a BOM and nested preferences.
        before = ('{\r\n  "Language": "en",\r\n  "Theme": "Тёмная", '
                  '"Zoom": 1.2500, "Other": {"Language": "de"}\r\n}\r\n').encode("utf-8-sig")
        settings.write_bytes(before)
        check_status("exe", "ru", "desktop", "menu")
        install_and_check()
        assert settings.read_bytes() == before.replace(b'"en"', b'"ru"')
        backup, = profile.glob("settings.json.*.bak")
        assert backup.read_bytes() == before

        flip_byte(exe)
        changed = digest(exe)
        settings.write_bytes(before)
        check_status("ru", "desktop", "menu")
        expect_rejection("другая версия")
        assert digest(exe) == changed
        assert settings.read_bytes() == before


if "--course-check" in _course_qa_sys.argv:
    from pathlib import Path as _course_qa_Path
    import traceback as _course_qa_traceback

    _course_qa_args = _course_qa_sys.argv[_course_qa_sys.argv.index("--course-check") + 1:]
    if len(_course_qa_args) != 2:
        _course_qa_sys.exit(2)
    _course_qa_package, _course_qa_report = map(_course_qa_Path, _course_qa_args)
    if (_course_qa_package.exists() and _course_qa_report.exists()
            and _course_qa_report.samefile(_course_qa_package)):
        _course_qa_sys.exit(2)
    try:
        # A running copy in a real profile has no bearing on the isolated test.
        _course_qa_guard = _chickxel_check_closed
        try:
            _chickxel_check_closed = lambda: None
            _course_qa_check(_course_qa_package, _course_qa_report)
        finally:
            _chickxel_check_closed = _course_qa_guard
        _course_qa_report.write_text(
            "PASS: offline extraction, file hashes, Russian language, both shortcuts, "
            "preserved preferences and backup, damaged package rejection and existing executable protection",
            encoding="utf-8",
        )
    except Exception:
        _course_qa_report.write_text(_course_qa_traceback.format_exc(), encoding="utf-8")
        _course_qa_sys.exit(1)
    _course_qa_sys.exit(0)

if "--course-sandbox" in _course_qa_sys.argv:
    assert os.environ["QT_QPA_PLATFORM"] == "offscreen"
    _course_qa_base = Path(os.environ["CLASSROOM_DATA_DIR"])
    _UPDATE_HOME = _course_qa_base
    _course_qa_paths = _chickxel_paths
    def _chickxel_paths(targets):
        return _course_qa_paths(tuple(_course_qa_base / key for key in ("bin","profile","desktop","menu")))
    _course_qa_save = _course_save_received
    def _course_save_received(package, name, digest, downloads):
        location = _course_qa_base / "downloads"
        location.mkdir(exist_ok=True)
        return _course_qa_save(package, name, digest, str(location))
