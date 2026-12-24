import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest


@pytest.fixture
def grafana():
    """Serve only loopback requests from the real mcp-grafana subprocess."""
    requests = []
    datasource = {"id": 1, "uid": "logs-dev", "name": "Dev", "type": "loki", "isDefault": True}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            path = urlsplit(self.path).path
            status = 200
            if self.headers.get("Authorization") != "Basic ZGV2OnRlc3Q=":
                status, data = 401, {"message": "Unauthorized"}
            elif path == "/api/datasources":
                data = [datasource]
            elif path == "/api/datasources/uid/logs-dev":
                data = datasource
            elif path == "/api/frontend/settings":
                data = {}
            elif path.endswith("/loki/api/v1/labels"):
                data = {"status": "success", "data": ["app", "env"]}
            elif path.endswith("/loki/api/v1/label/app/values"):
                data = {"status": "success", "data": ["api", "orders"]}
            elif path == "/api/ds/query":
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(payload)
                millis = int(payload["to"]) - 1000
                frame = {
                    "schema": {
                        "refId": "A",
                        "meta": {"preferredVisualisationType": "logs", "type": "log-lines"},
                        "fields": [
                            {
                                "name": "labels",
                                "type": "other",
                                "typeInfo": {"frame": "json.RawMessage"},
                            },
                            {"name": "Time", "type": "time", "typeInfo": {"frame": "time.Time"}},
                            {"name": "tsNs", "type": "string", "typeInfo": {"frame": "string"}},
                            {"name": "Line", "type": "string", "typeInfo": {"frame": "string"}},
                        ],
                    },
                    "data": {
                        "values": [
                            [{"app": "api"}],
                            [millis],
                            [str(millis) + "123456"],
                            ["error: 测试"],
                        ]
                    },
                }
                data = {"results": {"A": {"status": 200, "frames": [frame]}}}
            else:
                status, data = 404, {"message": "Not found"}
            body = json.dumps(data, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_POST = do_GET

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests
        finally:
            server.shutdown()
            thread.join()
