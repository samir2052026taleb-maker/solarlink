"""The program's window: a small web server on this computer only, opened in the browser.

python -m solarlink.server            (or SolarLink.exe)
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from . import definitions as D
from .device import Device, DeviceConfig
from .poller import Poller, load_config, save_config
from .summary import summarize

HOST, PORT = "127.0.0.1", 8765
MAX_DEVICES = 8


def resource_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.join(sys._MEIPASS, "solarlink", "web")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def data_dir() -> str:
    root = os.environ.get("SOLARLINK_DATA") or (
        os.path.join(os.environ["APPDATA"], "SolarLink") if os.environ.get("APPDATA") else os.path.join(os.getcwd(), "data"))
    os.makedirs(root, exist_ok=True)
    return root


DEYE_TITLES = {
    "deye_hybrid": ("Hybrid single phase", ["SUN-3.6/5/6/8/10/12/16K-SG03LP1", "SG04LP1", "SG05LP1"]),
    "deye_p3": ("Hybrid three phase", ["SUN-5..25K-SG04LP3 / SG05LP3", "SUN-5..50K-SG01HP3 / SG02HP3"]),
    "deye_string": ("On-grid string", ["SUN-xK-G"]),
    "deye_micro": ("Microinverter", ["SUN-M60/80/100G", "SUN-M130..225G"]),
}


def model_catalog() -> list[dict]:
    out = []
    for n in D.list_definitions():
        d = D.load(n)
        title, models = DEYE_TITLES.get(n, (d.info.get("model") if isinstance(d.info.get("model"), str) else n,
                                            d.info.get("models") or []))
        out.append({"id": n, "manufacturer": d.manufacturer, "title": title,
                    "models": models, "connection": d.info.get("connection", "RS485 Modbus RTU, 9600 8N1, address 1 — or the Solarman logger stick (port 8899 + logger serial)"),
                    "values": len(d.items), "settings": len(d.writable),
                    "variants": ["LP3 (low-voltage battery)", "HP3 (high-voltage battery)"] if n == "deye_p3" else []})
    return out


class App:
    def __init__(self, data: str):
        self.data = data
        self.config_path = os.path.join(data, "devices.json")
        self.lock = threading.RLock()
        self.poller: Poller | None = None
        self.state: dict[str, dict] = {}
        self.configs: list[DeviceConfig] = load_config(self.config_path) if os.path.exists(self.config_path) else []
        self.restart()

    def restart(self) -> None:
        with self.lock:
            if self.poller:
                self.poller.stop()
            self.state = {c.name: {"ok": None, "error": "", "time": None} for c in self.configs}
            self.poller = Poller(self.configs, self.data)
            self.poller.on_update(self._update)
            self.poller.start()

    def _update(self, name: str, reading) -> None:
        dev = self.poller.devices.get(name)
        self.state[name] = {"ok": reading.ok, "error": reading.error, "time": reading.time,
                            "summary": summarize(dev.definition, reading.values) if dev else {}}

    def overview(self) -> list[dict]:
        out = []
        for c in self.configs:
            s = self.state.get(c.name, {})
            out.append({"name": c.name, "model": c.model, "enabled": c.enabled, "read_only": c.read_only,
                        "connection": c.connection, **s})
        return out

    def device(self, name: str) -> Device:
        dev = self.poller.devices.get(name) if self.poller else None
        if dev is None:
            raise KeyError(name)
        return dev

    def set_configs(self, items: list[dict]) -> None:
        cfgs = [DeviceConfig.from_dict(d) for d in items][:MAX_DEVICES]
        names = [c.name for c in cfgs]
        if len(set(names)) != len(names) or any(not n.strip() for n in names):
            raise ValueError("every device needs a different name")
        for c in cfgs:
            D.load(c.model, c.mod, c.mppt, c.phase, c.pack)
        with self.lock:
            self.configs = cfgs
            save_config(self.config_path, cfgs)
            self.restart()


def test_connection(cfg: dict) -> dict:
    c = DeviceConfig.from_dict({"name": "test", **cfg})
    c.connection = {**c.connection, "timeout": 3, "retries": 0}
    dev = Device(c)
    try:
        r = dev.poll(force=True)
        return {"ok": r.ok, "error": r.error, "count": len(r.values), "summary": summarize(dev.definition, r.values)}
    finally:
        dev.close()


class Handler(BaseHTTPRequestHandler):
    app: App = None  # set in main()
    server_version = f"SolarLink/{__version__}"

    def log_message(self, *args):
        pass

    def _send(self, code: int, body, ctype="application/json; charset=utf-8", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json_body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def _local_only(self) -> bool:
        # Refuse requests that a web page on another site could make to this computer.
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            self._send(403, {"error": "forbidden"})
            return False
        return True

    def do_GET(self):
        if not self._local_only():
            return
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        parts = [unquote(p) for p in u.path.strip("/").split("/") if p]
        app = self.app
        try:
            if parts in (["favicon.ico"], ["icon.png"]):
                name = "icon.ico" if parts[0] == "favicon.ico" else "icon.png"
                with open(os.path.join(resource_dir(), name), "rb") as f:
                    return self._send(200, f.read(), "image/x-icon" if name.endswith("ico") else "image/png")
            if not parts or parts == ["index.html"]:
                with open(os.path.join(resource_dir(), "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if parts[0] != "api":
                return self._send(404, {"error": "not found"})
            if parts[1:] == ["models"]:
                return self._send(200, model_catalog())
            if parts[1:] == ["config"]:
                return self._send(200, [c.to_dict() for c in app.configs])
            if parts[1:] == ["overview"]:
                return self._send(200, app.overview())
            if parts[1] == "device" and len(parts) == 3:
                dev = app.device(parts[2])
                last = dev.last
                return self._send(200, {"name": dev.name, "model": dev.cfg.model, "read_only": dev.cfg.read_only,
                                        "ok": last.ok if last else None, "error": last.error if last else "",
                                        "time": last.time if last else None, "items": dev.snapshot()})
            if parts[1:] == ["history"]:
                since = time.time() - float(q.get("hours", 24)) * 3600
                return self._send(200, app.poller.history.series(q["device"], q["key"], since))
            if parts[1:] == ["changes"]:
                return self._send(200, app.poller.audit.entries(q.get("device"))[::-1])
            if parts[1:] == ["export.csv"]:
                path = os.path.join(app.data, "export.csv")
                since = time.time() - float(q.get("hours", 24 * 7)) * 3600
                app.poller.history.export_csv(path, q.get("device") or None, since)
                with open(path, "rb") as f:
                    name = (q.get("device") or "all").replace(" ", "_")
                    return self._send(200, f.read(), "text/csv; charset=utf-8",
                                      {"Content-Disposition": f'attachment; filename="solarlink_{name}.csv"'})
            return self._send(404, {"error": "not found"})
        except KeyError as e:
            return self._send(404, {"error": f"unknown {e}"})
        except Exception as e:  # pragma: no cover
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        if not self._local_only():
            return
        if self.headers.get("X-SolarLink") != "1":
            return self._send(403, {"error": "forbidden"})
        parts = [unquote(p) for p in urlparse(self.path).path.strip("/").split("/") if p]
        app = self.app
        try:
            body = self._json_body()
            if parts == ["api", "config"]:
                app.set_configs(body.get("devices", []))
                return self._send(200, {"ok": True})
            if parts == ["api", "test"]:
                return self._send(200, test_connection(body))
            if len(parts) == 4 and parts[:2] == ["api", "device"] and parts[3] == "write":
                dev = app.device(parts[2])
                res = dev.write(body["key"], body["value"], confirm=bool(body.get("confirm")))
                return self._send(200, res.__dict__)
            return self._send(404, {"error": "not found"})
        except (KeyError, ValueError) as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:  # pragma: no cover
            return self._send(500, {"error": str(e)})


def start(port: int = PORT) -> tuple[ThreadingHTTPServer, str]:
    """Start the local server in a background thread and return it with its address."""
    Handler.app = App(data_dir())
    srv = ThreadingHTTPServer((HOST, port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True, name="http").start()
    return srv, f"http://{HOST}:{port}/"


def stop(srv: ThreadingHTTPServer) -> None:
    srv.shutdown()
    if Handler.app and Handler.app.poller:
        Handler.app.poller.stop()


def main(argv=None) -> None:
    """Browser mode (python -m solarlink.server). The .exe uses launcher.py, which opens its own window."""
    port = int(argv[0]) if argv and argv[0].isdigit() else PORT
    srv, url = start(port)
    print(f"SolarLink {__version__} running at {url}  (data: {Handler.app.data})")
    if not os.environ.get("SOLARLINK_NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        stop(srv)


if __name__ == "__main__":
    main(sys.argv[1:])
