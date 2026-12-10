"""Exercise the packaged Qt controller without installing a desktop hook."""
if "--oracle-exclusive-check" in sys.argv:
    from tempfile import TemporaryDirectory

    async def _oi_check_native_shortcuts(app):
        # A lower guard consumes diagnostic events even if capture fails. Physical
        # keyboard input passes both hooks, so the teacher desktop is unaffected.
        tag = 0x4F520003
        messages, escaped = [], []
        canvas = RemoteScreenCanvas(messages.append)
        canvas._control_enabled = True
        canvas._owns_focus = True
        capture = OracleKeyboardCapture(lambda:True,
            lambda packet: canvas._native_keys.received.emit((canvas._capture_epoch, packet)))
        def guarded(message, pointer):
            value = _oi_c.cast(pointer,_oi_c.POINTER(_OIKeyboard)).contents
            if value.extra == tag:
                escaped.append(int(value.vk))
                return True
            return False
        def forward(message, pointer):
            value = _oi_c.cast(pointer,_oi_c.POINTER(_OIKeyboard)).contents
            return capture._keyboard(message,pointer) if value.extra == tag else False
        guard, hook = _OracleHookThread(guarded), _OracleHookThread(forward)
        guard.start()
        try:
            hook.start()
            sequences = [((0xA2,0x1D,False),(0x43,0x2E,False)),
                         ((0xA2,0x1D,False),(0x56,0x2F,False)),
                         ((0xA4,0x38,False),(9,0x0F,False)),
                         ((0x5B,0x5B,True),),((0x5C,0x5C,True),)]
            expected=[]
            for sequence in sequences:
                for pressed, keys in ((True,sequence),(False,reversed(sequence))):
                    for vk,scan,extended in keys:
                        packet=oracle_key_packet(vk,scan,extended,pressed)
                        expected.append(packet)
                        _oi_send(_oi_key_event(packet,tag))
            end=asyncio.get_running_loop().time()+2
            while len(messages)<len(expected) and asyncio.get_running_loop().time()<end:
                app.processEvents()
                await asyncio.sleep(.01)
            assert messages==expected,(messages,expected)
            assert not escaped,"A system shortcut escaped the teacher capture hook"
        finally:
            hook.stop()
            guard.stop()
            canvas._control_enabled=False
            canvas._pressed_keys.clear()
            canvas.close()
            canvas.deleteLater()

    async def _oi_check_teacher():
        app = QApplication.instance() or QApplication(["Oracle input QA"])
        await _oi_check_native_shortcuts(app)
        OracleKeyboardCapture.start = lambda self: None
        OracleKeyboardCapture.stop = lambda self: None
        with TemporaryDirectory(prefix="oracle-input-qa-") as directory:
            folder = Path(directory)
            window = TeacherMainWindow(TeacherConfig(classroom_id="QA"), folder / "config.json", folder, ServerSignals())
            session = StudentSession("3", "host", "3", "user", "Windows", "127.0.0.1", 1920, 1080, None,
                                     classroom_id="QA", monitors=[{"index":1}])
            window.server.clients["3"] = session
            acknowledgements = []
            commands, inputs = [], []
            renew_ok = True
            input_rejected = False

            async def command(client_id, action, params, timeout):
                commands.append((action, dict(params)))
                if action == _OI_START:
                    future = asyncio.get_running_loop().create_future()
                    acknowledgements.append(future)
                    return await future
                if action == _OI_KEEP:
                    return {"ok":renew_ok, "data":{"active":renew_ok, "input_rejected":input_rejected}}
                return {"ok":True, "data":{"active":False}}

            async def remote(client_id, payload):
                inputs.append(payload)

            async def settle():
                for _ in range(6):
                    await asyncio.sleep(0)

            window.server.send_command = command
            window.server.send_remote_input = remote
            # Attention flashes are optional; exclusive ownership is mandatory.
            window.server.attention_button.setChecked(False)
            dialog = RemoteControlDialog(window.server, session, window)
            control = dialog.oracle_control
            try:
                dialog.control_btn.setChecked(True)
                await settle()
                assert not dialog.canvas._control_enabled and not control.ready
                control.send({"event":"key_down", "vk":65})
                await settle()
                assert not inputs
                acknowledgements[-1].set_result({"ok":True,"data":{"active":True,"protocol":1}})
                await control.task
                assert control.ready and dialog.canvas._control_enabled and control.timer.isActive()
                token = control.token
                control.send({"event":"key_down", "vk":65, "scan":30})
                await settle()
                assert inputs[-1]["control_token"] == token

                dialog.show()
                QApplication.setActiveWindow(dialog)
                for fullscreen in (True, False):
                    dialog.fullscreen_btn.setFocus()
                    assert dialog.fullscreen_btn.hasFocus()
                    dialog.fullscreen_btn.click()
                    app.processEvents()
                    await settle()
                    assert dialog.isFullScreen() == fullscreen
                    assert control.ready and control.token == token
                    assert dialog.canvas.hasFocus() and dialog.canvas._owns_focus
                    assert dialog.canvas._capture_window == int(dialog.winId())

                    expected = []
                    for sequence in (
                        ((0xA2, 0x1D, False), (0x43, 0x2E, False)),
                        ((0xA4, 0x38, False), (9, 0x0F, False)),
                        ((0x5B, 0x5B, True),),
                        ((0x7B, 0x58, False),),
                        ((0x0D, 0x1C, True),),
                    ):
                        for pressed, keys in ((True, sequence), (False, reversed(sequence))):
                            for vk, scan, extended in keys:
                                packet = oracle_key_packet(vk, scan, extended, pressed)
                                dialog.canvas._receive_native_key((dialog.canvas._capture_epoch, packet))
                                expected.append(dict(packet, control_token=token))
                    await settle()
                    assert inputs[-len(expected):] == expected

                input_rejected = True
                control.renew()
                await control.task
                assert control.ready and "Windows отклонила" in dialog.info_label.text()
                input_rejected = False
                control.renew()
                await control.task
                assert dialog.info_label.text() == _OI_ACTIVE_LABEL

                renew_ok = False
                control.renew()
                await control.task
                await settle()
                assert not control.ready and not dialog.canvas._control_enabled and not dialog.control_btn.isChecked()
                assert (_OI_STOP,{"token":token}) in commands

                # Disable while START is in flight; its later acknowledgement cannot reacquire control.
                dialog.control_btn.setChecked(True)
                await settle()
                start_task = control.task
                stale_token = control.token
                dialog.control_btn.setChecked(False)
                acknowledgements[-1].set_result({"ok":True,"data":{"active":True,"protocol":1}})
                await start_task
                await settle()
                assert not control.ready and not dialog.canvas._control_enabled
                assert (_OI_STOP,{"token":stale_token}) in commands

                # A legacy student must never look as though exclusive control succeeded.
                dialog.control_btn.setChecked(True)
                await settle()
                acknowledgements[-1].set_result({"ok":False,"error":"Update required"})
                await control.task
                assert not control.ready and not dialog.control_btn.isChecked()

                # Repeated toggles before the event loop runs only start the current generation.
                before = len(acknowledgements)
                dialog.control_btn.setChecked(True)
                dialog.control_btn.setChecked(False)
                dialog.control_btn.setChecked(True)
                await settle()
                assert len(acknowledgements) == before + 1
                acknowledgements[-1].set_result({"ok":True,"data":{"active":True,"protocol":1}})
                await control.task
                assert control.ready
                dialog.close()
                await settle()
                assert not control.ready and not control.timer.isActive()

                # The existing canvas tests cover Qt shortcuts, Unicode, focus loss and mouse batching.
                _check_remote_canvas(app)
                await _check_mcp(window)
            finally:
                dialog.close()
                await settle()
                dialog.deleteLater()
                window.deleteLater()
                QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
                app.processEvents()

    report = Path(sys.argv[-1])
    try:
        asyncio.run(_oi_check_teacher())
        report.write_text("PASS: fullscreen entry and exit preserve focus and exclusive ownership; Ctrl+C, Alt+Tab, Win, F12 and numpad Enter forwarded in both modes; native shortcut capture, lease expiry and close release")
    except Exception:
        report.write_text(traceback.format_exc(),encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
