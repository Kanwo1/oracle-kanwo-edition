"""Transfer the real package via an isolated loopback classroom and sandboxed test client."""
async def _course_qa_pair(folder, installer):
    from shared.config import StudentConfig, save_config
    config = TeacherConfig(classroom_id="CourseQA", class_secret=secrets.token_hex(16),
                           bind_host="127.0.0.1", tcp_port=0, discovery_enabled=False)
    server = TeacherServer(config, folder / "test-server")
    await server.start()
    ctl = ClassroomMCPServer(server, 0, secrets.token_hex(16))
    try:
        profile = folder / "client"
        path = profile / "student" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        save_config(path, StudentConfig(initialized=True, admin_password_hash="qa-only",
                    classroom_id=config.classroom_id, class_secret=config.class_secret,
                    discovery_enabled=False, manual_host="127.0.0.1", manual_port=server.bound_port,
                    pinned_fingerprint=server.cert_fingerprint, display_name="CourseQA"))
        env = {k:v for k,v in os.environ.items() if not k.startswith("_PYI_")}
        env.update(CLASSROOM_DATA_DIR=str(profile), PYINSTALLER_RESET_ENVIRONMENT="1", QT_QPA_PLATFORM="offscreen")
        assert _course_hash(installer) == _COURSE_CHICKXEL
        fixture = folder / "Example.msi"
        fixture.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1")+b"test only"*16)
        globals()["_course_catalog"] = lambda: {p.name:(p,_course_details(p)) for p in (installer,fixture)}
        argv = [str(Path(sys.executable).with_name("OracleStudent.exe")), "--cursor-test-client", "--course-sandbox"]
        child = subprocess.Popen(argv, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
        async def call(name, args):
            result = (await ctl._dispatch_rpc({"id":1, "method":"tools/call", "params":{"name":name, "arguments":args}}))["result"]
            assert not result["isError"], result
            return result["content"][0]["text"]
        async def send(file):
            await call("install_software", {"pc":"CourseQA","installer":file.name})
            for _ in range(150):
                status = await call("install_status", {"pc":"CourseQA"})
                if status.startswith("Готово"):
                    return status
                await asyncio.sleep(.2)
            raise AssertionError(status)
        for _ in range(100):
            if server.clients:
                break
            await asyncio.sleep(.15)
        assert len(server.clients) == 1
        assert installer.name in await call("list_installers",{})
        assert "не установлен" in await call("chickxel_status",{"pc":"CourseQA"})
        assert "оба ярлыка" in await send(installer)
        assert "оба ярлыка" in await call("chickxel_status",{"pc":"CourseQA"})
        assert "Уже установлен" in await send(installer)
        assert "запуск учеником" in await send(fixture)
        copy, = (profile / "downloads").rglob("Example.msi")
        assert copy.read_bytes() == fixture.read_bytes()
        assert "ZoneId=3" in Path(str(copy)+":Zone.Identifier").read_text()
        assert (profile / "bin" / "Chickxel.exe").stat().st_size==218206519
    finally:
        await server.stop()
        if 'child' in locals():
            await asyncio.to_thread(child.wait, timeout=15)


if "--course-pair" in sys.argv:
    report = Path(sys.argv[-1])
    try:
        with tempfile.TemporaryDirectory(prefix="pair-", dir=report.parent) as temp:
            asyncio.run(_course_qa_pair(Path(temp), Path(sys.argv[-2])))
        report.write_text("PASS: paired MCP catalog, installer transfer, Russian activation, status, idempotency, manual MSI delivery")
    except Exception:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise SystemExit(1)
    raise SystemExit(0)
