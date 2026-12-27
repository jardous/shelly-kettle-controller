# Supervised hardware acceptance record

Checked items describe one development plug. Repeat all checks on each new
installation. Never assume another unit has passed because a box is checked.

Partially verified. Record date, observer, firmware, script ID, measured times, sources,
power, accumulated Wh and pass/fail for each item. Obtain approval before
changing settings or operating the relay. Keep a safe means of disconnecting
mains within reach. Stop on any unexpected behavior. Do not rely on the power
LED alone to establish that the outlet is dead.

## A. Empty outlet only

- [ ] Remove the kettle and all other loads. Verify plug identity and ratings,
  internal temperature, OFF state and absence of faults. Save original settings.
- [ ] After approved installation, read `Switch.GetConfig?id=0`,
  `Script.List`, `Cloud.GetConfig` and `Matter.GetConfig` under `/rpc/`.
  Confirm OFF startup, no Auto-On, 480 s Auto-Off, unchanged protection
  settings, script enabled and running, Cloud and Matter disabled.
- [x] Observe script logs and switch status notifications using the local UI
  or a local RPC WebSocket monitor. Short press once. Record `switch:0`
  `output:true`, `source:"button"` in the delta and status, active
  `timer_duration:480` and `timer_type:"auto_off"` if present. Confirm ARMED,
  then OFF after 30 s with no load. Verify it stays OFF.
  2026-12-27, user observation and local RPC, firmware 2.1.99-plugmg3prod1,
  script 1. First attempt failed at 1.808 s. After correcting the callback
  argument order, button ON with 480 s timer to loopback OFF took 30.251 s
  between notifications. At readback: OFF, ready, `no heat`, 0 W, 0 Wh.
- [x] Repeat and press again while ARMED. Confirm immediate native OFF,
  log the cancellation source and verify no restart. Avoid long presses.
  2026-12-27, same device and script. Button ON to button OFF: 6.056 s.
  User confirmed a third press 12.737 s later. This new cycle ended after
  30.185 s with `no heat`. Readback: OFF, ready, 0 W, 0 Wh.
- [x] Authorized local HTTP RPC ON with outlet empty, 2026-12-27. ON count
  rose from 6 to 7. First readback 239 ms after sending: OFF, `loopback`.
  Still OFF at follow-up, `unapproved activation`, `started` remained 0.
  Incoming source label and actual energized duration were not captured.
- [ ] Verify LAN isolation separately.
- [x] Restart the script while ARMED. Verified 2026-12-27: button ON,
  ARMED at 0 W with 480 s timer. Readback 1.20 s after initiating restart:
  relay OFF, source `loopback`, 0 W. Script 1 enabled, running, OFF and
  ready, reason `initialize`, no cycle resumed.
- [x] Power restoration after user-reported interruption while ARMED.
  2026-12-27, at 22 s uptime: switch OFF, 0 W, startup OFF, Auto-On disabled,
  Auto-Off 480 s. Script 1 enabled and running, OFF and ready, reason
  `initialize`, no cycle started since boot. RPC did not monitor the instant
  of power loss or the interval before network recovery.
- [x] Independent native Auto-Off, 2026-12-27. Stopped script 1 while ARMED
  with a 480 s timer and empty outlet. Relative to first observed ON, last
  ON at 479.436 s and first OFF at 479.718 s, source `timer`. Script still
  stopped at cutoff. Restarted and verified enabled, running, OFF, ready,
  reason `initialize`, 0 W. Polling began after the physical press.
- [ ] Disconnect Wi-Fi at the access point. Verify button operation, manual
  cancellation and no-load timeout offline. Restore connectivity and verify
  no activation. Do not reset the plug or erase network settings.

## B. Supervised substitute load, only after A passes

Use a properly rated, commercially enclosed, independently switched resistive
test load above 100 W rated for continuous use. No improvised mains wiring.

- [ ] Confirm HEATING above 100 W and advancing Wh within 15 s. Switch the
  test load off independently. Verify OFF after two sampled seconds below
  5 W, allowing for reporting latency. Confirm no automatic reactivation.
- [ ] Cancel during HEATING with the plug button. Confirm immediate OFF.
- [ ] Run continuously under observation. Confirm shutdown within the native
  480 s limit including time spent ARMED. Stop manually if overdue.
- [ ] Repeat a normal cycle offline. Test script restart and mains interruption
  during HEATING with the test load. Verify no restart after power returns.
- [ ] Review simulated missing, invalid, stalled and late measurement cases.
  Do not damage, disconnect or bypass sensors to induce hardware faults.
  Record that physical sensor failure remains unverified.

## C. Kettle, only after approval and all applicable checks pass

- [ ] Verify kettle rating, fill level, intact thermostat and boil-dry
  protection. Supervise one ordinary boil. Record power drop, OFF time and
  continued OFF state. Never run dry or defeat the kettle's automatic cutoff.
