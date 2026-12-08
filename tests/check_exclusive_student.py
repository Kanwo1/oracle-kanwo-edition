"""Packaged student protocol tests; every native injection/hook is replaced."""
if "--oracle-exclusive-check" in sys.argv:
    async def _oi_check_student():
        class NoHooks:
            def __init__(self,*args): pass
            def start(self): pass
            def stop(self): pass

        globals()["_OracleHookThread"] = NoHooks
        globals()["_oi_clear_existing_input"] = lambda:None
        injected, legacy = [], []
        globals()["oracle_inject_key"] = lambda packet: injected.append(dict(packet))
        globals()["oracle_inject_text"] = lambda text: injected.append(text)
        globals()["_oi_send"] = lambda *events: injected.extend(events)
        globals()["_oi_previous_remote"] = lambda packet: legacy.append(packet)
        gate = OracleInputGate()
        client = SimpleNamespace(oracle_input_gate=gate)
        context = _live_connection.set(client)
        token, wrong = "a"*32,"b"*32
        try:
            assert not (await _oi_control_request(client,_OI_START,{"token":"bad"}))["ok"]
            assert (await _oi_control_request(client,_OI_START,{"token":token}))["data"]["active"]
            assert not (await _oi_control_request(client,_OI_CHECK,{}))["ok"]
            assert not (await _oi_control_request(client,_OI_SHORTCUTS,{}))["ok"]
            packet = {"event":"key_down","vk":0xA3,"scan":0x1D,"extended":True}
            _oi_student_input(packet)
            _oi_student_input(dict(packet,control_token=wrong))
            assert not injected
            _oi_student_input(dict(packet,control_token=token))
            assert len(injected)==1 and len(gate.keys)==1
            assert not (await _oi_control_request(client,_OI_STOP,{"token":wrong}))["ok"]
            assert gate.active
            assert (await _oi_control_request(client,_OI_KEEP,{"token":token}))["ok"]
            assert (await _oi_control_request(client,_OI_STOP,{"token":token}))["ok"]
            assert not gate.active and injected[-1]["event"]=="key_up"
            count = len(injected)
            _oi_student_input(dict(packet,control_token=token))
            assert len(injected)==count, "Late input after STOP must not reach Windows"
            assert not (await _oi_control_request(client,_OI_KEEP,{"token":token}))["ok"]
            assert not (await _oi_control_request(client,_OI_STATUS,{"token":token}))["ok"]
            assert not (await _oi_control_request(client,_OI_STATUS,{}))["data"]["active"]

            # Rejected Windows injection cancels ownership immediately.
            gate.start(token)
            def rejected(packet):
                raise OSError("QA injection rejected")
            globals()["oracle_inject_key"] = rejected
            _oi_student_input(dict(packet,control_token=token))
            assert not gate.active
            globals()["oracle_inject_key"] = lambda packet: injected.append(dict(packet))

            # Existing mouse SendInput records receive the trusted marker, too.
            events=[]
            globals()["_oi_previous_send"] = lambda *items: events.extend(items)
            event=SimpleNamespace(type=0,union=SimpleNamespace(mi=SimpleNamespace(dwExtraInfo=0)))
            _oi_marked_send(event)
            assert events[0].union.mi.dwExtraInfo==_OI_TAG

            async def disconnected(active_client,*args,**kwargs):
                active_client.oracle_input_gate.start(token)
                raise ConnectionError("QA disconnect")
            globals()["_oi_previous_connection"]=disconnected
            try:
                await _oi_student_connection(client)
            except ConnectionError:
                pass
            else:
                raise AssertionError("Expected simulated disconnect")
            assert not client.oracle_input_gate.active and client.oracle_input_gate.token is None
        finally:
            gate.stop()
            _live_connection.reset(context)

    report=Path(sys.argv[-1])
    try:
        asyncio.run(_oi_check_student())
        report.write_text("PASS: token validation, owned input, wrong-owner rejection, renewal, held-key release, late-packet rejection, mouse tagging and disconnect release")
    except Exception:
        report.write_text(traceback.format_exc(),encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
