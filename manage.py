"""Local, device-specific deployment. Never send an ON command."""
import ipaddress
import json
import os
from pathlib import Path
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT / "private"
BACKUP = PRIVATE / "original.json"
SLOT = PRIVATE / "slot.json"
NAME = "KettleOneCycle"
TARGET = os.environ.get("SHELLY_ID")
SAFE = dict(initial_state="off", auto_on=False, auto_off=True, auto_off_delay=480)
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def require(condition, message):
    """Abort immediately on any deployment mismatch."""
    if not condition:
        raise RuntimeError(message)


def rpc(method, **params):
    """Use direct LAN RPC without proxy or retry of uncertain writes."""
    print(json.dumps(dict(level="info", method=method)), flush=True)
    body = json.dumps(dict(id=1, method=method, params=params)).encode()
    host = ipaddress.IPv4Address(os.environ["SHELLY_IP"])
    request = urllib.request.Request(f"http://{host}/rpc", body,
                                     {"Content-Type": "application/json"})
    with HTTP.open(request, timeout=6) as response:
        reply = json.load(response)
    require("result" in reply and "error" not in reply, str(reply.get("error")))
    return reply["result"]


def save(path, data):
    """Durably create a private snapshot without overwriting an earlier one."""
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    with path.open("x") as stream:
        json.dump(data, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())


def inspect():
    """Pin the inspected hardware and firmware before any writes."""
    require(TARGET and TARGET.startswith("shellyplugmg3-"), "Set SHELLY_ID to the plug ID")
    info = rpc("Shelly.GetDeviceInfo")
    require(info["id"] == TARGET and info["model"] == "S3PL-30110EU"
            and info["ver"] == "2.1.99-plugmg3prod1", "Unexpected device or firmware")
    return dict(info=info, config=rpc("Shelly.GetConfig"), status=rpc("Shelly.GetStatus"),
                scripts=rpc("Script.List")["scripts"], jobs=rpc("Schedule.List")["jobs"],
                hooks=rpc("Webhook.List")["hooks"])


def configure(original, restore):
    """Patch only owned fields. Batch expected reboot requests for the operator."""
    targets = {"Switch": SAFE.copy(), "Cloud": {"enable": False}, "Matter": {"enable": False}}
    if restore:
        # Restore the independent timer last, while the outlet is still empty.
        targets = dict(reversed(list(targets.items())))
    reboot = False
    for component, values in targets.items():
        key = "switch:0" if component == "Switch" else component.lower()
        args = {"id": 0} if component == "Switch" else {}
        if restore:
            values = {k: original[key][k] for k in values}
        current = rpc(component + ".GetConfig", **args)
        if any(current[k] != v for k, v in values.items()):
            result = rpc(component + ".SetConfig", config=values, **args)
            reboot = reboot or result["restart_required"]
        actual = rpc(component + ".GetConfig", **args)
        require(all(actual[k] == v for k, v in values.items()), key + " readback mismatch")
    return reboot or rpc("Sys.GetStatus")["restart_required"]


def upload():
    """Create a fresh slot, record ownership and compare complete source."""
    code = (ROOT / "kettle-controller.js").read_text(encoding="ascii")
    sid = rpc("Script.Create", name=NAME)["id"]
    save(SLOT, sid)
    for pos in range(0, len(code), 1024):
        rpc("Script.PutCode", id=sid, code=code[pos:pos + 1024], append=pos > 0)
    actual = ""
    while True:
        part = rpc("Script.GetCode", id=sid, offset=len(actual))
        require(part["data"], "Empty script chunk")
        actual += part["data"]
        if part["left"] == 0:
            break
    require(actual == code, "Script readback mismatch")
    rpc("Script.SetConfig", id=sid, config={"enable": True})
    require(rpc("Script.GetConfig", id=sid)["enable"], "Autostart disabled")
    if not rpc("Script.GetStatus", id=sid)["running"]:
        rpc("Script.Start", id=sid)
    time.sleep(2)
    status = rpc("Script.GetStatus", id=sid)
    require(status["running"] and not status.get("errors"), "Script startup failed")


def run(args):
    """Gate all writes on explicit confirmation and a fresh settings backup."""
    os.umask(0o077)
    require(args in (["backup"], ["install", "--confirm-empty-outlet"],
                     ["uninstall", "--confirm-empty-outlet"]), "See README for confirmation")
    live = inspect()
    if args == ["backup"]:
        save(PRIVATE / "inspection.json", live)
        return
    restore = args[0] == "uninstall"
    status = live["status"]
    require(status["switch:0"]["output"] is False, "Outlet must already be OFF")
    require(not status["sys"]["restart_required"], "Pending device restart")
    if restore:
        original = json.loads(BACKUP.read_text())
        require(original["info"]["id"] == TARGET, "Wrong backup")
        if SLOT.exists():
            sid = json.loads(SLOT.read_text())
            config = rpc("Script.GetConfig", id=sid)
            require(config["name"] == NAME, "Slot ownership changed")
            rpc("Script.SetConfig", id=sid, config={"enable": False})
            if rpc("Script.GetStatus", id=sid)["running"]:
                rpc("Script.Stop", id=sid)
            rpc("Script.Delete", id=sid)
            SLOT.unlink()
        reboot = configure(original["config"], True)
    else:
        cfg = live["config"]
        require(not SLOT.exists() and not live["scripts"] and not live["jobs"]
                and not live["hooks"], "Existing automation or installation")
        require(cfg["plugs_ui"]["controls"]["switch:0"]["in_mode"] == "momentary"
                and not status["matter"]["num_fabrics"], "Unexpected button or Matter setup")
        require(not any(cfg[k]["enable"] for k in ("mqtt", "knx", "ws"))
                and not cfg["ble"]["rpc"]["enable"] and not cfg["wifi"]["ap"]["enable"],
                "Unexpected remote controls")
        sw = cfg["switch:0"]
        require(sw["initial_state"] == "off" and not sw["auto_on"]
                and not sw["autorecover_voltage_errors"] and not sw["reverse"]
                and (sw["power_limit"], sw["current_limit"], sw["voltage_limit"])
                == (3000, 13, 280), "Unexpected switch configuration")
        if BACKUP.exists():
            original = json.loads(BACKUP.read_text())
            require(original["info"]["id"] == TARGET, "Wrong backup")
            for key, fields in (("switch:0", SAFE), ("matter", {"enable": False}),
                                ("cloud", {"enable": False})):
                for field, value in fields.items():
                    require(cfg[key][field] in (value, original["config"][key][field]),
                            "Settings changed since backup")
        else:
            save(BACKUP, live)
        reboot = configure(cfg, False)
        if not reboot:
            upload()
    require(rpc("Switch.GetStatus", id=0)["output"] is False, "Outlet was activated")
    if reboot:
        raise SystemExit("Settings saved. Keep empty, power cycle, then rerun the same command.")
    if restore:
        BACKUP.rename(PRIVATE / ("restored-" + str(time.time_ns()) + ".json"))
    print(json.dumps(dict(level="info", completed=args[0], output=False)))


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except Exception as exc:
        print(json.dumps(dict(level="error", reason=str(exc))), file=sys.stderr)
        raise
