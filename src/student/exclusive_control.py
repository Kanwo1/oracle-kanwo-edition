"""Bind exclusive input to the authenticated teacher connection and its lease."""
from functools import wraps
from student_app.handlers import remote_input as _oi_remote

_oi_previous_remote = _student_client.handle_remote_input
_oi_previous_connection = StudentClient._connect_and_serve
_oi_previous_request = StudentClient._handle_cmd_request


def _oi_marked_send(*events):
    marked = []
    for event in events:
        # The bundled mouse handler uses the same Win32 INPUT layout, but
        # its sender discards the number of events accepted by Windows.
        native = _OIInput.from_buffer_copy(event)
        if native.type == 0:
            native.value.mi.extra = _OI_TAG
        elif native.type == 1:
            native.value.ki.extra = _OI_TAG
        marked.append(native)
    _oi_send(*marked)


def _oi_student_input(payload):
    if not isinstance(payload, dict):
        return
    if payload.get("event") == _POINTER_EVENT:
        return _oi_previous_remote(payload)
    client = _live_connection.get()
    gate = getattr(client, "oracle_input_gate", None)
    token = payload.get("control_token")
    if token is not None and gate is None:
        return
    def apply():
        if payload.get("event") in ("key_down", "key_up"):
            oracle_inject_key(payload)
        elif payload.get("event") == "key_text":
            oracle_inject_text(payload.get("text"))
        else:
            _oi_previous_remote(payload)
    try:
        if gate is not None:
            with gate.lock:
                active_token = gate.token if gate.active else None
                if token != active_token:
                    return
                try:
                    apply()
                except OSError:
                    if active_token is not None and gate.active:
                        if not gate.input_rejected:
                            _student_client.logger.warning("Windows rejected input during Oracle control")
                        gate.input_rejected = True
                    return
                if active_token is not None and gate.active:
                    if payload.get("event") != "mouse_move":
                        gate.input_rejected = False
                    gate.track(payload)
        else:
            apply()
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        _student_client.logger.warning("Remote keyboard input rejected: %s", type(exc).__name__)


@wraps(_oi_previous_connection)
async def _oi_student_connection(client, *args, **kwargs):
    gate = OracleInputGate()
    client.oracle_input_gate = gate
    try:
        return await _oi_previous_connection(client, *args, **kwargs)
    finally:
        # This runs on both reconnect and orderly shutdown, even with no stop packet.
        await asyncio.to_thread(gate.stop)


async def _oi_control_request(client, action, params):
    gate = getattr(client, "oracle_input_gate", None)
    if gate is None:
        return _update_error("Соединение управления закрыто.")
    if action in (_OI_STATUS, _OI_CHECK, _OI_SHORTCUTS):
        if params != {}:
            return _update_error("Проверка ввода не принимает параметры.")
        if action in (_OI_CHECK, _OI_SHORTCUTS):
            if gate.active:
                return _update_error("Сначала выключите управление этим ПК.")
            try:
                if action == _OI_SHORTCUTS:
                    data = await oracle_shortcut_self_test(client, _oi_student_input)
                    data["active"] = gate.active
                else:
                    data = await asyncio.to_thread(oracle_input_self_test, _oi_student_input)
                return {"ok":True,"data":data}
            except Exception as exc:
                return _update_error("Проверка ввода не пройдена: " + str(exc))
        return {"ok":True,"data":{"active":gate.active,"protocol":1}}
    if not isinstance(params, dict) or params.keys() != {"token"}:
        return _update_error("Неизвестные параметры управления.")
    token = params["token"]
    if not isinstance(token, str) or len(token) != 32 or any(c not in "0123456789abcdef" for c in token):
        return _update_error("Неизвестный сеанс управления.")
    try:
        if action == _OI_START:
            await asyncio.to_thread(gate.start, token)
        elif action == _OI_KEEP:
            if not gate.keep(token):
                return _update_error("Сеанс управления уже завершён.")
        elif action == _OI_STOP:
            if gate.active and gate.token != token:
                return _update_error("Этот сеанс больше не владеет управлением.")
            await asyncio.to_thread(gate.stop, token if gate.token else None)
    except (OSError, ValueError) as exc:
        return _update_error("Windows не включила блокировку ввода: " + str(exc))
    return {"ok": True, "data": {"active": gate.active, "protocol": 1,
                                 "input_rejected": gate.input_rejected}}


@wraps(_oi_previous_request)
async def _oi_student_request(client, writer, write_lock, req):
    action = str(req.get("command", "")).strip().upper()
    if action not in _OI_COMMANDS:
        return await _oi_previous_request(client, writer, write_lock, req)
    if not _private_teacher(writer):
        response = _update_error("Управление доступно только учителю локального кабинета.")
    else:
        response = await _oi_control_request(client, action, req.get("params", {}))
    async with write_lock:
        await send_json(writer, MessageType.CMD_RESPONSE, {
            "request_id":str(req.get("request_id", "")), "ok":response["ok"],
            "data":response.get("data", {}), "error":response.get("error", "")})


_oi_remote._send_input = _oi_marked_send
_student_client.handle_remote_input = _oi_student_input
StudentClient._connect_and_serve = _oi_student_connection
StudentClient._handle_cmd_request = _oi_student_request
