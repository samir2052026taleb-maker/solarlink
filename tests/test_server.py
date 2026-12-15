import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from solarlink import server
from solarlink.simulator import SimDevice, serve
from tests.test_core import free_port


@pytest.fixture()
def app(tmp_path):
    sim_port = free_port()
    sim = SimDevice("deye_hybrid")
    sim_srv = serve(sim, "rtu_tcp", "127.0.0.1", sim_port)
    server.Handler.app = server.App(str(tmp_path))
    port = free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}", sim_port, sim
    httpd.shutdown()
    server.Handler.app.poller.stop()
    sim_srv.shutdown()


def get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.loads(r.read())


def post(url, body, header=True, host=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **({"X-SolarLink": "1"} if header else {})})
    if host:
        req.add_header("Host", host)
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def test_full_flow(app):
    base, sim_port, sim = app
    assert any(m["id"] == "felicity_ivgm_3p" for m in get(base + "/api/models"))
    dev = {"name": "Inverter 1", "model": "deye_hybrid", "interval": 1,
           "connection": {"type": "rtu_tcp", "host": "127.0.0.1", "port": sim_port}}
    assert post(base + "/api/test", dev)["ok"]
    assert post(base + "/api/config", {"devices": [dev]})["ok"]
    deadline = time.time() + 10
    while time.time() < deadline:
        ov = get(base + "/api/overview")
        if ov and ov[0].get("ok"):
            break
        time.sleep(0.2)
    assert ov[0]["ok"] and ov[0]["summary"]["soc"]["value"] == 76
    d = get(base + "/api/device/Inverter%201")
    assert len(d["items"]) > 100
    r = post(base + "/api/device/Inverter%201/write", {"key": "battery_max_charging_current", "value": 70, "confirm": True})
    assert r["ok"] and r["readback"] == 70
    assert get(base + "/api/changes")[0]["new"] == 70


def test_post_without_app_header_is_refused(app):
    base, *_ = app
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base + "/api/config", {"devices": []}, header=False)
    assert e.value.code == 403


def test_foreign_host_header_is_refused(app):
    base, *_ = app
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base + "/api/config", {"devices": []}, host="evil.example")
    assert e.value.code == 403


def test_duplicate_names_rejected(app):
    base, sim_port, _ = app
    dev = {"name": "A", "model": "deye_hybrid", "connection": {"type": "rtu_tcp", "host": "127.0.0.1", "port": sim_port}}
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base + "/api/config", {"devices": [dev, dev]})
    assert e.value.code == 400
