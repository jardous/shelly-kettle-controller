# One-cycle kettle controller for Shelly Plug M Gen3

Native Shelly JavaScript for a single, manually started heating cycle. Runs
locally on the original firmware, without Wi-Fi, cloud services or a hub.

**Experimental.** Empty-outlet hardware tests passed for button activation,
manual cancellation, no-load timeout, script restart, post-reboot state,
remote ON rejection and independent native Auto-Off. Remote ON can briefly
energize the outlet. Heating under load and offline operation have only been
simulated. See the [verification record](CHECKLIST.md) before use.

**Supplementary protection only.** Keep the kettle's thermostat, boil-dry
protection and automatic shutoff intact. Stay present. A welded relay, failed
meter, software fault or loss of control can leave mains live. OFF is a
commanded relay state, never proof of safe isolation. Unplug before handling.

## Device and design

Initial inspection: Shelly Plug M Gen3 S3PL-30110EU,
firmware `2.1.99-plugmg3prod1`. Relay OFF,
0 W, last command source `button`, `plugs_ui` momentary, no `input:0`.
Scripts available, none installed. No schedules or webhooks. Cloud connected,
Matter enabled with zero fabrics, MQTT, outbound WS, BLE RPC, AP and KNX
disabled. Local HTTP RPC unauthenticated. Native startup OFF, Auto-On and
Auto-Off initially disabled. Observed 3000 W, 13 A and 280 V limits and
disabled voltage error recovery remain untouched. No firmware or thermal
protection changes. Use the lower of all applicable appliance, plug and circuit
ratings. The measured configuration does not establish a safe load rating.

The native momentary button toggles the relay even without a running script.
The controller **never sends ON**. On initialization it commands OFF and waits
for OFF readback. Only a new `switch:0` output-true notification with source
`button`, matching status and a bounded timer can arm. Missing fields or a
missed edge cause rejection. A second press switches off directly. Wait for
the next OFF readback before pressing again. No automatic retries of ON.

| State | Action |
|---|---|
| OFF | Reject unexpected ON, retry failed OFF after callback and readback. |
| ARMED | Start heating only above 100 W before 30 s. Otherwise shut off. |
| HEATING | Below 5 W for 2 consecutive sampled seconds shuts off. At 5 W or above the low interval resets. |
| Both active states | Shut off at 480 s total, on faults, lost timer, changed source or stale data. |

Edit the constants at the top of `kettle-controller.js` before deployment.
Keep `0 < STOP_W < START_W < 3000`, positive timeouts, `ARM_MS < MAX_MS <=
480000`, `POLL_MS < STALE_MS < LOW_MS < ENERGY_MS`. The independent native
Auto-Off stays at 480 s even if the script limit is shortened. The script uses
monotonic uptime, local RPC, status events and a 250 ms timer. It needs no
network or clock synchronization. Timing includes sampling, meter reporting,
event scheduling and relay latency. Brief changes between samples can be missed.
See the Shelly script console for transition and reason logs; logs are volatile.

### Limits that affect safety

* The plug documents momentary and detached modes. There is no documented
  independent physical input event for this model in the inspected configuration.
  `button` was observed on an OFF snapshot. Confirm the live event and timer
  fields before use. Source is a last-command label, not authentication.
* Native RPC can energize the outlet **before** JavaScript rejects it. A client
  could also stop the script, change the timer or replace settings. Disable
  access from untrusted clients on both IPv4 and IPv6, including peers on the
  same LAN. Prefer disconnecting the plug from the network after verification.
  This installer keeps Wi-Fi for management and rollback, leaves authentication
  unchanged, and disables Cloud and unpaired Matter to reduce remote access.
  It does not establish whether Matter must be disabled for scripting.
  Do not use this design where any transient remote energization is unacceptable.
* A missing/invalid reply, meter error, decreasing Wh, or 1.5 s without a
  timely reply triggers OFF while the script runs. During heating, accumulated
  energy must advance within 15 s. Verify the meter cadence with a safe load.
  `apower` lacks a per-sample timestamp. Fresh RPC replies can contain cached
  samples. Constant readings are legitimate, especially while armed. A frozen
  power value with advancing Wh cannot be reliably detected. A stalled VM
  cannot enforce deadlines. Native Auto-Off shares firmware and hardware with
  the script and can be overridden. If the script stops, the button can still
  energize the outlet and only native protections remain.
* The plug cannot distinguish a kettle switch from a thermostat. A kettle that
  automatically restarts within the low interval could resume heating. Never
  rely on this controller to make an unattended appliance safe.

## Local checks and deployment

Use Python 3.11+ and Node.js 20+ for tests. The installer uses only Python's
standard library and POSIX sh. All paths below are relative to this directory.

```sh
node --test controller.test.js
python3 -m unittest -v
```

Tests execute the actual JS in a simulated VM and exercise mock deployment,
including backup, reboot, chunked readback and uninstall. They cannot validate
the Shelly interpreter, relay, meter, Wi-Fi behavior or native timer.

The installer supports only the model and firmware above, using local HTTP
RPC without authentication on an isolated LAN. Use a separate checkout per
device. Set both variables in the same shell for backup, install and removal.
Replace the example address with the plug's LAN IPv4 address. Confirm the
identity against the physical device before copying the returned `id`.

```sh
export SHELLY_IP=192.0.2.10
curl --noproxy '*' -fsS "http://$SHELLY_IP/rpc/Shelly.GetDeviceInfo"
export SHELLY_ID=shellyplugmg3-xxxxxxxxxxxx
python3 manage.py backup
```

The read-only backup creates `private/inspection.json` once. Keep
`private/` confidential and retain it for rollback. RPC may redact secrets.
These snapshots cover exposed settings, status and automation inventories,
not firmware images or credentials. No credentials are changed.

**Only after explicit approval and physically removing every load**, confirm
the device identity and OFF indication, isolate the LAN and run:

```sh
./install.sh --confirm-empty-outlet
```

The installer pins identity and version, refuses conflicting automation,
saves `private/original.json` before writes, sets native startup OFF, Auto-On
false and Auto-Off 480 s, and disables Cloud and Matter. If a restart is
requested it exits before upload. Power cycle the empty plug, confirm OFF,
then repeat the command. No automatic reboot. It creates a new script slot,
records its ID in `private/slot.json`, uploads 1024-byte chunks, checks
readback, enables autostart, starts and checks running and OFF status.
Verify using [the checklist](CHECKLIST.md) before connecting a kettle.

To remove, first disconnect the load and confirm OFF. With explicit approval:

```sh
./uninstall.sh --confirm-empty-outlet
```

This removes the recorded script after checking its name and restores only
the changed fields, including the previous Cloud, Matter and Auto-Off settings.
If prompted, power cycle empty and repeat. The original snapshot is archived
on completion. Recheck OFF and the previous settings. Uninstall before editing
and redeploying. Avoid unrelated configuration changes during deployment.

RPC operations are not transactional. On any unexpected error stop, keep
the outlet empty and inspect the last logged method, live state and backup.
Do not blindly rerun after a lost response. An interrupted create/delete can
leave an unrecorded slot or obsolete slot ID requiring manual reconciliation.
The installer never overwrites an existing script or automatically rolls back.

## Official references

[Plug M Gen3](https://shelly-api-docs.shelly.cloud/gen2/Devices/Gen3/ShellyPlugMG3/),
[Switch](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Switch/),
[Script RPC](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Script/),
[Shelly JS](https://shelly-api-docs.shelly.cloud/gen2/Scripts/APIs/Shelly/),
[Timer](https://shelly-api-docs.shelly.cloud/gen2/Scripts/APIs/Timer/),
[language limits](https://shelly-api-docs.shelly.cloud/gen2/Scripts/LanguageReference/),
[Matter](https://shelly-api-docs.shelly.cloud/gen2/ComponentsAndServices/Matter/).
These are rolling references. Listed RPC methods were inspected on the plug;
runtime field availability and event ordering still need hardware verification.
