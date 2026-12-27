"""Exercise deployment without opening a socket."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import manage


class Deployment(unittest.TestCase):
    """Model the observed device and its independent restart requirement."""

    def setUp(self):
        """Substitute private state and all network operations."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.enterContext(patch.multiple(manage, PRIVATE=root, BACKUP=root / "backup",
                                         SLOT=root / "slot", rpc=self.rpc,
                                         TARGET="shellyplugmg3-test"))
        self.enterContext(patch("manage.time.sleep"))
        self.cfg = dict(cloud=dict(enable=True), matter=dict(enable=True),
                        wifi=dict(ap=dict(enable=False)), ble=dict(rpc=dict(enable=False)),
                        mqtt=dict(enable=False), knx=dict(enable=False), ws=dict(enable=False),
                        plugs_ui=dict(controls={"switch:0": dict(in_mode="momentary")}))
        self.cfg["switch:0"] = dict(initial_state="off", auto_on=False, auto_off=False,
                                    auto_off_delay=60, reverse=False, power_limit=3000,
                                    current_limit=13, voltage_limit=280,
                                    autorecover_voltage_errors=False)
        self.original = copy.deepcopy(self.cfg)
        self.script = None
        self.running = False
        self.code = ""
        self.on = False
        self.restart = False

    def rpc(self, method, **args):
        """Reject unexpected RPCs, any relay write, and writes before backup."""
        component, action = method.split(".")
        status = {"switch:0": dict(output=self.on), "sys": dict(restart_required=False),
                  "matter": dict(num_fabrics=0)}
        reads = {"Shelly.GetDeviceInfo": dict(id="shellyplugmg3-test", model="S3PL-30110EU",
                                               ver="2.1.99-plugmg3prod1"),
                 "Shelly.GetConfig": self.cfg, "Shelly.GetStatus": status,
                 "Script.List": dict(scripts=[self.script] if self.script else []),
                 "Schedule.List": dict(jobs=[]), "Webhook.List": dict(hooks=[]),
                 "Switch.GetStatus": status["switch:0"], "Sys.GetStatus": status["sys"]}
        if method in reads:
            return copy.deepcopy(reads[method])
        self.assertEqual(json.loads(manage.BACKUP.read_text())["config"], self.original)
        if component != "Script":
            key = {"Switch": "switch:0", "Matter": "matter", "Cloud": "cloud"}[component]
            if action == "GetConfig":
                return self.cfg[key]
            self.assertEqual(action, "SetConfig")
            self.cfg[key].update(args["config"])
            return dict(restart_required=self.restart)
        if action == "Create":
            self.script = dict(name=args["name"], enable=False)
            return dict(id=3)
        self.assertEqual(args["id"], 3)
        if action == "PutCode":
            self.assertEqual(args["append"], bool(self.code))
            self.code += args["code"]
        elif action == "GetCode":
            pos = args["offset"]
            return dict(data=self.code[pos:pos+800], left=max(0, len(self.code)-pos-800))
        elif action == "SetConfig":
            self.script.update(args["config"])
        elif action == "GetConfig":
            return self.script
        elif action == "GetStatus":
            return dict(running=self.running)
        elif action in ("Start", "Stop"):
            self.running = action == "Start"
        elif action == "Delete":
            self.script = None
        else:
            self.fail(method)

    def test_roundtrip(self):
        """Resume after a reboot, preserve original settings and restore them."""
        self.restart = True
        with self.assertRaises(SystemExit):
            manage.run(["install", "--confirm-empty-outlet"])
        self.assertIsNone(self.script)
        self.restart = False
        manage.run(["install", "--confirm-empty-outlet"])
        self.assertTrue(self.running and self.script["enable"])
        self.assertEqual(self.cfg["switch:0"]["auto_off_delay"], 480)
        self.assertTrue(self.cfg["switch:0"]["auto_off"])
        self.assertFalse(self.cfg["cloud"]["enable"] or self.cfg["matter"]["enable"])
        manage.run(["uninstall", "--confirm-empty-outlet"])
        self.assertEqual(self.cfg, self.original)
        self.assertIsNone(self.script)

    def test_target(self):
        """Missing or mismatched identities must block installation."""
        for target in (None, "shellyplugmg3-other"):
            with patch.object(manage, "TARGET", target), self.assertRaises(RuntimeError):
                manage.run(["install", "--confirm-empty-outlet"])
        self.assertFalse(manage.BACKUP.exists())

    def test_guards(self):
        """Refuse unconfirmed, occupied and conflicting deployments."""
        with self.assertRaises(RuntimeError):
            manage.run(["install"])
        self.on = True
        with self.assertRaises(RuntimeError):
            manage.run(["install", "--confirm-empty-outlet"])
        self.on = False
        self.script = dict(name="other")
        with self.assertRaises(RuntimeError):
            manage.run(["install", "--confirm-empty-outlet"])
        self.assertFalse(manage.BACKUP.exists())
