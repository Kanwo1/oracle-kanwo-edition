"""Expose named, single-PC Oracle tools on the existing authenticated loopback server."""
import hashlib
from teacher_app.network.mcp_server import ClassroomMCPServer


_ORACLE_MCP_TOOLS = {
    "gartic_test": ("TEST_LOBBY", "Создать тестовое лобби учителя и пригласить только один указанный ПК после входа учителя", False),
    "gartic_status": (_GARTIC_STATUS, "Проверить последний вход Gartic Phone одной парты и результат теста учителя", True),
    "gartic_open": (_GARTIC_OPEN, "Открыть русскую страницу Gartic Phone на одной парте и дождаться ответа", False),
    "list_installers": (None, "Файлы EXE и MSI в каталоге установщиков учителя", True),
    "install_software": (_COURSE_OFFER, "Передать на один ПК установщик из списка list_installers. Chickxel RU ставится автоматически, прочие запускает ученик.", False),
    "install_status": ("COURSE_PROGRESS", "Проверить отправку последнего установщика на одну парту", True),
    "chickxel_status": (_COURSE_CHECK, "Заново проверить оба файла Chickxel, русский язык и два ярлыка на одной парте", True),
    "list_pcs": (None, "Показать подключённые ПК кабинета", True),
    "ping_pc": ("PING", "Проверить связь с ПК", True),
    "pc_info": ("GET_SYSTEM_INFO", "Посмотреть версию Windows и число мониторов ПК", True),
    "startup_status": ("ORACLE_STARTUP_STATUS", "Проверить путь запуска Oracle и файлы .bak в папках автозагрузки одного ПК", True),
    "network_status": ("ORACLE_NETWORK_STATUS", "Проверить, действует ли пауза интернета Oracle", True),
    "pause_internet": ("ORACLE_PAUSE_INTERNET", "Приостановить интернет одного ПК на 10 минут", False),
    "restore_internet": ("ORACLE_RESUME_INTERNET", "Снять правило паузы интернета Oracle для одного ПК", False),
    "close_browsers": ("ORACLE_CLOSE_BROWSERS", "Закрыть открытые окна браузеров одного ПК", False),
    "lock_screen": ("LOCK_SCREEN", "Заблокировать экран одного ПК средствами Oracle", False),
    "unlock_screen": ("UNLOCK_SCREEN", "Разблокировать экран одного ПК средствами Oracle", False),
    "update_student": (_UPDATE_APPLY, "Запустить обновление одного указанного ПК из подписанного пакета учителя", False),
    "update_status": (_UPDATE_STATUS, "Показать ход обновления или версию Oracle одного ПК", True),
    "set_wallpaper": (_WALLPAPER_APPLY, "Поставить одному указанному ПК его номерные обои из комплекта кабинета", False),
    "wallpaper_status": (_WALLPAPER_STATUS, "Проверить номер установленных обоев одного ПК", True),
    "input_status": (_OI_STATUS, "Проверить, заблокирован ли ввод ученика на одном ПК", True),
    "check_input": (_OI_CHECK, "Коротко проверить клавиши и исключительное управление одного ПК без ввода в приложения", False),
    "check_shortcuts": (_OI_SHORTCUTS, "Проверить действия Ctrl+C, Ctrl+V, Alt+Tab и доставку Windows в тестовых окнах одного ПК; восстановить буфер обмена и фокус", False),
}
_oracle_original_rpc = ClassroomMCPServer._dispatch_rpc


def _oracle_tool_list():
    pc_field = {"type": "string", "description": "Точная подпись ПК в текущем кабинете", "minLength": 1, "maxLength": 80}
    file_field = {"type": "string", "description": "Имя файла из list_installers без пути и параметров", "minLength": 5, "maxLength": 144}
    return [
        {
            "name": name,
            "description": description,
            "inputSchema": {
                "type": "object",
                "properties": {"pc": pc_field, "installer": file_field} if name == "install_software" else ({"pc": pc_field} if command else {}),
                "required": ["pc", "installer"] if name == "install_software" else (["pc"] if command else []),
                "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": read_only, "destructiveHint": name in {"close_browsers", "pause_internet", "lock_screen", "update_student", "install_software"}},
        }
        for name, (command, description, read_only) in _ORACLE_MCP_TOOLS.items()
    ]


async def _oracle_tool_call(mcp, params):
    if not isinstance(params, dict):
        return False, "Укажите инструмент и один ПК."
    name, arguments = params.get("name"), params.get("arguments", {})
    if not isinstance(name, str) or name not in _ORACLE_MCP_TOOLS:
        return False, "Неизвестный инструмент Oracle."
    server = mcp.teacher_server
    room = server.config.classroom_id.strip().casefold()
    online = [session for session in server.clients.values() if session.classroom_id.strip().casefold() == room]
    if name == "list_pcs":
        if arguments != {}:
            return False, "Список ПК не принимает параметров."
        return True, ", ".join(sorted(session.label for session in online)) or "В кабинете пока нет подключённых ПК."
    if name == "list_installers":
        if arguments != {}:
            return False, "Каталог не принимает параметры."
        try:
            files = await asyncio.to_thread(_course_catalog)
        except OSError:
            return False, "Невозможно прочитать каталог установщиков."
        return True, "\n".join(f"{n} ({size} байт)" for n, (_, size) in sorted(files.items())) or "В каталоге Oracle / Installers пока нет файлов EXE и MSI."
    required = {"pc", "installer"} if name == "install_software" else {"pc"}
    if not isinstance(arguments, dict) or arguments.keys() != required:
        return False, "Укажите точную подпись одного ПК в поле pc."
    label = arguments["pc"]
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 80:
        return False, "Подпись ПК должна содержать от 1 до 80 символов."
    if name == "install_status":
        record = _course_records(server).get((room, label.strip().casefold()))
        if record:
            state = "В работе" if record["running"] else ("Готово" if record["ok"] else "Ошибка")
            return record["ok"], f"{state} · {record['name']} · {record['message']}"
        return True, "Установщики на эту парту ещё не отправлялись."
    if name == "update_status":
        record = _update_records(server).get((room, label.strip().casefold()))
        if record:
            return True, record["message"]
    matches = [session for session in online if session.label.strip().casefold() == label.strip().casefold()]
    if len(matches) != 1:
        return False, "В текущем кабинете должен быть подключён ровно один ПК с этой подписью."
    session = matches[0]
    if name == "install_software":
        installer = arguments["installer"]
        if not _course_name(installer):
            return False, "Укажите только имя EXE или MSI из каталога."
        try:
            entry = (await asyncio.to_thread(_course_catalog)).get(installer)
        except OSError:
            entry = None
        if entry is None:
            return False, "Файл не найден. Проверьте list_installers."
        return _course_queue(server, session, entry[0])
    if name == "update_student":
        package = _default_update_package(server)
        if not package.is_file():
            return False, "Выберите подписанный пакет в учительском Oracle, в разделе «Обновить учеников»."
        queued = _queue_oracle_update(server, [(session.client_id, session.label)], package)
        return True, "Обновление поставлено в очередь. Проверьте update_status." if queued else "Обновление уже запущено."
    panel = getattr(server,"_gartic_panel",None)
    if name == "gartic_test":
        if panel is None or not panel._gartic_begin(((session.client_id,session.label),),trial=True):
            return False, "Панель занята."
        return True,"Открыто окно проверки учителя. Ожидается создание лобби."
    command = _ORACLE_MCP_TOOLS[name][0]
    try:
        if name == "lock_screen":
            response = await server.lock_screen(session.client_id, "Экран заблокирован учителем.")
        elif name == "unlock_screen":
            response = await server.unlock_screen(session.client_id)
        elif name == "set_wallpaper":
            return await _send_numbered_wallpaper(server, session)
        else:
            response = await server.send_command(session.client_id, command, {}, timeout=14)
    except (OSError, TimeoutError):
        return False, "Агент ПК не ответил."
    if not response.get("ok"):
        return False, str(response.get("error") or "Oracle не подтвердил выполнение.")
    data = response.get("data") or {}
    if name == "update_status":
        if not data.get("ready"):
            return True, "Нужна разовая установка Oracle с поддержкой обновлений."
        return True, f"Oracle на связи. Версия {data['version']}."
    if name=="gartic_status":
        trial=getattr(panel,"gartic_trial",None)
        prefix=trial[2]+" " if trial and trial[:2]==((session.client_id,session.label),_update_room(server)) else ""
        return True, prefix + str(data.get("message","Статус неизвестен."))
    if name == "wallpaper_status":
        number = data.get("number")
        return True, f"Активны обои №{number}." if number else "Номерные обои Oracle сейчас не активны."
    if name == "pc_info":
        return True, f"{data.get('os', 'Windows')} · мониторов: {len(data.get('monitors') or [])}"
    if name == "input_status":
        return True, "Ввод ученика заблокирован управлением учителя." if data.get("active") else "Ввод ученика свободен."
    if name == "check_shortcuts":
        valid = all(data.get(key) is True for key in ("ctrl_c","ctrl_v","alt_tab","windows","clipboard_restored")) and data.get("active") is False
        return valid, ("На ученическом ПК выполнены Ctrl+C, Ctrl+V и Alt+Tab, подтверждена доставка Windows. Открытие Пуска проверьте визуально. Буфер обмена восстановлен, ввод ученика свободен."
                       if valid else "Проверка сочетаний не подтвердила все действия или очистку после проверки.")
    if name == "check_input":
        valid = all(data.get(key) for key in ("unmarked_blocked", "explicit_release", "lease_release", "mouse")) and data.get("active") is False
        return valid, (f"Проверено клавиш: {data.get('keys', 0)}. Блокировка ученика, ввод учителя, обычный/цифровой Enter и снятие блокировки проверены. Ввод ученика свободен."
                       if valid else "Проверка ввода не подтвердила все условия.")
    message = {"ping_pc": "Агент отвечает.", "lock_screen": "Экран заблокирован.", "unlock_screen": "Экран разблокирован."}.get(name) or data.get("message")
    return bool(message), str(message or "Ответ агента не содержит результата.")


async def _send_numbered_wallpaper(server, session):
    match = NUMBERED_PC.fullmatch(session.label.strip())
    if not match or not 1 <= int(match[1]) <= 10:
        return False, "В комплекте есть только номера ПК от 1 до 10."
    number = int(match[1])
    folder = Path(os.environ.get("SystemDrive", "C:") + "\\Oracle") / "Wallpapers"
    source = folder / f"Moon_New_Year_4K_PC_{number:02d}.png"
    token = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(prefix="OracleWallpaper-") as staging:
        image = Path(staging) / (token + ".png")
        try:
            with source.open("rb") as handle:
                data = handle.read(_WALLPAPER_LIMIT + 1)
            if not 32 < len(data) <= _WALLPAPER_LIMIT:
                return False, "Размер файла обоев недопустим."
            image.write_bytes(data)
        except OSError:
            return False, f"Файл обоев №{number} не найден или недоступен."
        result = await server.send_file(session.client_id, image, dest_dir=_WALLPAPER_ALIAS,
                                        overwrite=False, open_after=False, timeout=8)
        if not result.get("ok"):
            return False, str(result.get("error") or "Передача обоев не удалась.")
        result = await server.send_command(session.client_id, _WALLPAPER_APPLY,
                                          {"token": token, "number": number, "sha256": hashlib.sha256(data).hexdigest()}, timeout=9)
    if not result.get("ok") or (result.get("data") or {}).get("number") != number:
        return False, str(result.get("error") or "Ученический ПК не подтвердил номер обоев.")
    return True, f"Windows подтвердила обои №{number}."


async def _oracle_mcp_dispatch(mcp, request):
    method = request.get("method")
    if method in ("initialize", "ping") or isinstance(method, str) and method.startswith("notifications/"):
        result = await _oracle_original_rpc(mcp, request)
        if method == "initialize":
            result["result"]["serverInfo"] = {"name": "oracle-kanwo", "version": "1.3"}
            result["result"]["instructions"] = "Используй изменяющие команды только по явной просьбе пользователя с указанным номером ПК. После проверки паузы сразу сними её и проверь статус."
        return result
    reply = {"jsonrpc": "2.0", "id": request.get("id")}
    if method == "tools/list":
        reply["result"] = {"tools": _oracle_tool_list()}
    elif method == "tools/call":
        ok, message = await _oracle_tool_call(mcp, request.get("params"))
        reply["result"] = {"content": [{"type": "text", "text": message}], "isError": not ok}
    else:
        reply["error"] = {"code": -32601, "message": "Метод MCP недоступен."}
    return reply


ClassroomMCPServer._dispatch_rpc = _oracle_mcp_dispatch
