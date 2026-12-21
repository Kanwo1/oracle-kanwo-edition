"""Queue one specific catalog item for one paired desk. Only Chickxel RU has an offline recipe."""
import asyncio
import shutil
import tempfile
import uuid


def _course_catalog():
    folder = Path(os.environ.get("SystemDrive", "C:") + "\\Oracle") / "Installers"
    if not folder.is_dir() or folder.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return {}
    files = {}
    for path in folder.iterdir():
        if _course_name(path.name):
            try:
                files[path.name] = (path, _course_details(path))
            except (OSError, ValueError):
                continue
    return files


def _course_records(server):
    if not hasattr(server, "oracle_course_records"):
        server.oracle_course_records = {}
        server.oracle_course_slots = asyncio.Semaphore(2)
    return server.oracle_course_records


def _course_queue(server, session, source):
    room, label = _update_room(server), session.label.strip().casefold()
    records = _course_records(server)
    if (records.get((room, label)) or {}).get("running"):
        return False, "Дождитесь окончания предыдущей передачи."
    record = {"message": "В очереди", "running": True, "ok": True, "name": source.name}
    records[(room, label)] = record
    record["job"] = asyncio.create_task(_course_send(server, session, room, label, source, record))
    return True, f"{source.name} поставлен в очередь. Проверьте install_status."


async def _course_send(server, session, room, label, source, record):
    def connected():
        return (server.clients.get(session.client_id) is session and _update_room(server) == room
                and session.classroom_id.strip().casefold() == room and session.label.strip().casefold() == label)

    try:
        async with server.oracle_course_slots:
            if not connected():
                raise ValueError("ПК переподключился. Повторите отправку.")
            record["message"] = "Проверка установщика"
            with tempfile.TemporaryDirectory(prefix="OracleCourse-") as stage:
                item = Path(stage) / (uuid.uuid4().hex + source.suffix.lower())
                if (await asyncio.to_thread(_course_catalog)).get(source.name, (None,))[0] != source:
                    raise ValueError("Установщик недоступен.")
                await asyncio.to_thread(shutil.copyfile, source, item)
                digest = await asyncio.to_thread(_course_hash, item)
                if digest != await asyncio.to_thread(_course_hash, source):
                    raise ValueError("Файл изменился во время подготовки.")
                if not connected():
                    raise ValueError("Подключение к парте изменилось.")
                if digest == _COURSE_CHICKXEL:
                    check = await server.send_command(session.client_id, _COURSE_CHECK, {}, timeout=30)
                    if not check.get("ok"):
                        raise ValueError("ПК не подтвердил поддержку установки Chickxel. Проверьте версию Oracle.")
                    if (check.get("data") or {}).get("installed") is True:
                        record["message"] = "Уже установлен. " + check["data"]["message"]
                        return
                if not connected():
                    raise ValueError("Подключение к парте изменилось.")
                record["message"] = "Передача файла"
                sent = await server.send_file(session.client_id, item, dest_dir=_COURSE_ALIAS,
                                              overwrite=False, open_after=False, timeout=180)
                if not sent.get("ok"):
                    raise ValueError("Файл не доставлен. " + str(sent.get("error") or "Нет ответа."))
                if not connected():
                    raise ValueError("ПК переподключился после передачи.")
                record["message"] = "Проверка на парте и подготовка установки"
                reply = await server.send_command(session.client_id, _COURSE_OFFER, {
                    "item": item.name, "name": source.name, "sha256": digest
                }, timeout=150)
                data = reply.get("data") or {}
                if not reply.get("ok"):
                    raise ValueError(str(reply.get("error") or "ПК не подтвердил доставку."))
                if digest == _COURSE_CHICKXEL and data.get("installed") is not True:
                    raise ValueError("Не все файлы Chickxel прошли проверку.")
                record["message"] = data["message"]
    except ValueError as exc:
        record.update(ok=False, message=str(exc))
    except Exception:
        record.update(ok=False, message="Нет подтверждения от парты. Проверьте связь и доступ к файлу.")
    finally:
        record["running"] = False
        record.pop("job", None)
