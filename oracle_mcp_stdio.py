"""Bridge Codex stdio to the signed-in Oracle teacher on loopback."""
import http.client
import json
import os
from pathlib import Path
import sys


def call_oracle(request):
    path = Path(os.environ["LOCALAPPDATA"]) / "ClassroomManager" / "teacher" / "config.json"
    settings = json.loads(path.read_text(encoding="utf-8-sig"))
    port, token = settings.get("mcp_port"), settings.get("mcp_token")
    if not isinstance(port, int) or not isinstance(token, str) or not token:
        raise ValueError("Oracle MCP is not configured")

    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    try:
        connection.request("POST", "/mcp", json.dumps(request).encode("utf-8"), {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        })
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Oracle did not accept the connection")
        return json.loads(response.read(256 * 1024))
    finally:
        connection.close()


def main():
    connected = False
    for line in sys.stdin.buffer:
        request = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                continue
            if "id" not in request:
                continue  # Oracle tool requests are stateless.
            if not connected and request.get("method") != "initialize":
                raise ValueError("Initialize the Oracle connection first")
            result = call_oracle(request)
            if request.get("method") == "initialize":
                connected = result.get("result", {}).get("serverInfo", {}).get("name") == "oracle-kanwo"
                if not connected:
                    raise ValueError("Unsupported Oracle MCP version")
        except (KeyError, OSError, ValueError, http.client.HTTPException):
            rpc_id = request.get("id") if isinstance(request, dict) else None
            result = {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32603, "message": "Не удалось подключиться к MCP Oracle. Откройте обновлённое учительское приложение и войдите."}}
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
