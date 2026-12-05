# Из чего состоит базовая программа

Здесь можно открыть содержимое каждого модуля базовых EXE в виде инструкций Python 3.12. Сохранились названия классов, функций и методов. Исходное оформление и комментарии в EXE отсутствуют. Редактируемые доработки Kanwo Edition находятся в [src](../src).

В таблице указано, в какую роль входит модуль. Общий код приведён один раз, различающиеся варианты одного модуля перечислены отдельно.

| Модуль | Входит в сборку |
| --- | --- |
| [Student.main](Student/main.dis.txt) | Ученик |
| [Teacher.main](Teacher/main.dis.txt) | Учитель |
| [shared](shared.dis.txt) | Учитель, Ученик |
| [shared.config](shared/config.dis.txt) | Учитель, Ученик |
| [shared.logging_setup](shared/logging_setup.dis.txt) | Учитель, Ученик |
| [shared.protocol](shared/protocol.dis.txt) | Учитель, Ученик |
| [shared.security](shared/security.dis.txt) | Учитель, Ученик |
| [student_app](student_app.dis.txt) | Учитель, Ученик |
| [student_app.handlers](student_app/handlers.dis.txt) | Учитель, Ученик |
| [student_app.handlers.file_transfer](student_app/handlers/file_transfer.dis.txt) | Ученик |
| [student_app.handlers.remote_input](student_app/handlers/remote_input.dis.txt) | Ученик |
| [student_app.handlers.router](student_app/handlers/router.dis.txt) | Ученик |
| [student_app.handlers.screen_capture](student_app/handlers/screen_capture.dis.txt) | Учитель, Ученик |
| [student_app.handlers.system_ops](student_app/handlers/system_ops.dis.txt) | Ученик |
| [student_app.network](student_app/network.dis.txt) | Ученик |
| [student_app.network.client](student_app/network/client.dis.txt) | Ученик |
| [student_app.network.discovery](student_app/network/discovery.dis.txt) | Ученик |
| [student_app.ui](student_app/ui.dis.txt) | Ученик |
| [student_app.ui.demo_overlay](student_app/ui/demo_overlay.dis.txt) | Ученик |
| [student_app.ui.dialogs](student_app/ui/dialogs.dis.txt) | Ученик |
| [student_app.ui.hotkey](student_app/ui/hotkey.dis.txt) | Ученик |
| [student_app.ui.lock_overlay](student_app/ui/lock_overlay.dis.txt) | Ученик |
| [student_app.ui.tray_agent](student_app/ui/tray_agent.dis.txt) | Ученик |
| [teacher_app](teacher_app.dis.txt) | Учитель, Ученик |
| [teacher_app.network](teacher_app/network.dis.txt) | Учитель |
| [teacher_app.network.discovery](teacher_app/network/discovery.dis.txt) | Учитель |
| [teacher_app.network.mcp_server](teacher_app/network/mcp_server.dis.txt) | Учитель |
| [teacher_app.network.server](teacher_app/network/server.dis.txt) | Учитель |
| [teacher_app.ui](teacher_app/ui.dis.txt) | Учитель, Ученик |
| [teacher_app.ui.dialogs](teacher_app/ui/dialogs.dis.txt) | Учитель |
| [teacher_app.ui.file_transfer_dialog](teacher_app/ui/file_transfer_dialog.dis.txt) | Учитель |
| [teacher_app.ui.main_window](teacher_app/ui/main_window.dis.txt) | Учитель |
| [teacher_app.ui.remote_view](teacher_app/ui/remote_view.dis.txt) | Учитель |
| [teacher_app.ui.theme](teacher_app/ui/theme.dis.txt) | Учитель, Ученик |

## Среда выполнения

Список верхнеуровневых модулей встроенного архива Python (PYZ) для каждой роли.

### Учитель

`PIL`, `PySide6`, `__future__`, `_compat_pickle`, `_compression`, `_py_abc`, `_pydatetime`, `_pydecimal`, `_pyi_rth_utils`, `_strptime`, `_threading_local`, `argparse`, `ast`, `asyncio`, `base64`, `bisect`, `bz2`, `calendar`, `colorsys`, `concurrent`, `contextlib`, `contextvars`, `copy`, `cryptography`, `csv`, `ctypes`, `dataclasses`, `datetime`, `decimal`, `dis`, `email`, `fnmatch`, `fractions`, `ftplib`, `getopt`, `getpass`, `gettext`, `gzip`, `hashlib`, `hmac`, `http`, `importlib`, `inspect`, `ipaddress`, `json`, `logging`, `lzma`, `mimetypes`, `mss`, `multiprocessing`, `netrc`, `nturl2path`, `numbers`, `opcode`, `pathlib`, `pickle`, `pkgutil`, `platform`, `pprint`, `py_compile`, `qasync`, `queue`, `quopri`, `random`, `runpy`, `secrets`, `selectors`, `shiboken6`, `shlex`, `shutil`, `signal`, `smtplib`, `socket`, `ssl`, `statistics`, `string`, `stringprep`, `subprocess`, `tarfile`, `tempfile`, `textwrap`, `threading`, `token`, `tokenize`, `tracemalloc`, `typing`, `typing_extensions`, `urllib`, `uuid`, `xml`, `xmlrpc`, `zipfile`, `zipimport`

### Ученик

`PIL`, `PySide6`, `__future__`, `_compat_pickle`, `_compression`, `_py_abc`, `_pydatetime`, `_pydecimal`, `_pyi_rth_utils`, `_strptime`, `_threading_local`, `argparse`, `ast`, `asyncio`, `base64`, `bisect`, `bz2`, `calendar`, `colorsys`, `concurrent`, `contextlib`, `contextvars`, `copy`, `cryptography`, `csv`, `ctypes`, `dataclasses`, `datetime`, `decimal`, `dis`, `email`, `fnmatch`, `fractions`, `ftplib`, `getopt`, `getpass`, `gettext`, `gzip`, `hashlib`, `hmac`, `http`, `importlib`, `inspect`, `ipaddress`, `json`, `logging`, `lzma`, `mimetypes`, `mss`, `multiprocessing`, `netrc`, `nturl2path`, `numbers`, `opcode`, `pathlib`, `pickle`, `pkgutil`, `platform`, `pprint`, `py_compile`, `qasync`, `queue`, `quopri`, `random`, `runpy`, `secrets`, `selectors`, `shiboken6`, `shlex`, `shutil`, `signal`, `smtplib`, `socket`, `ssl`, `statistics`, `string`, `stringprep`, `subprocess`, `tarfile`, `tempfile`, `textwrap`, `threading`, `token`, `tokenize`, `tracemalloc`, `typing`, `typing_extensions`, `urllib`, `uuid`, `xml`, `xmlrpc`, `zipfile`, `zipimport`

## Файлы для сверки

- `ClassroomTeacher (5).exe` · SHA-256 `a1ab8d609cacdb5f190ae0e9df1c5d9f7e0c8327b7af9518cc08179b479b6ac3`
- `ClassroomStudent (1).exe` · SHA-256 `3529cee5c77a0e09d194eb5313c90298dce6fbbd6a10ee14217b55087e2d393f`

Чтобы повторить выгрузку, выполните `python inspect_base.py` под Python 3.12. Путь к папке с двумя базовыми EXE можно передать первым аргументом.
