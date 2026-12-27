// Shelly Plug M Gen3. The native momentary button owns relay activation.
let START_W = 100;
let STOP_W = 5;
let ARM_MS = 30000;
let LOW_MS = 2000;
let MAX_MS = 480000;
let STALE_MS = 1500;
let ENERGY_MS = 15000;
let POLL_MS = 250;

let state = "OFF";
let ready = false;
let started = 0;
let last = 0;
let low = -1;
let energy = 0;
let progressed = 0;
let generation = 0;
let reading = false;
let stopping = false;
let lastReason = "";

/** Record each decision with a monotonic timestamp for offline diagnosis. */
function transition(next, reason) {
  lastReason = reason;
  print(JSON.stringify({ms: Shelly.getUptimeMs(), from: state, to: next, reason: reason}));
  state = next;
}

/** A successful command still requires independent OFF readback. */
function stopped(result, error) {
  stopping = false;
  if (error !== 0) print("ERROR Switch.Set OFF", error);
}

/** Invalidate outstanding samples so a cancelled cycle cannot resume. */
function shutdown(reason) {
  transition("OFF", reason);
  ready = false;
  generation++;
  reading = false;
  if (!stopping) {
    stopping = true;
    Shelly.call("Switch.Set", {id: 0, on: false}, stopped);
  }
}

/** Reject missing, nonnumeric, negative and nonfinite values. */
function valid(value) {
  return typeof value === "number" && value >= 0 && value < 1e15;
}

/** Verify the firmware timer and reject changes of command origin. */
function protectedOn(s) {
  return s && s.output === true && s.source === "button" &&
    valid(s.timer_duration) && s.timer_duration > 0 && s.timer_duration <= 480 &&
    (s.timer_type === undefined || s.timer_type === "auto_off") &&
    (!s.errors || s.errors.length === 0);
}

/** Enforce deadlines before accepting a new sample or a late heat start. */
function expired(now) {
  if (now < last || now - last >= STALE_MS) return "stale measurement";
  if (now - started >= MAX_MS) return "runtime limit";
  if (state === "ARMED" && now - started >= ARM_MS) return "no heat";
  return "";
}

/** Evaluate only current-cycle replies. A frozen high load should advance Wh. */
function sample(s, error, errorMessage, token) {
  // Shelly.call supplies error text third and the cycle ID fourth.
  if (token !== generation || state === "OFF") return;
  reading = false;
  let now = Shelly.getUptimeMs();
  let reason = expired(now);
  if (reason) return shutdown(reason);
  if (error !== 0 || !protectedOn(s) || !valid(s.apower) || s.apower > 3000 ||
      !s.aenergy || !valid(s.aenergy.total)) return shutdown("invalid status or power");
  last = now;
  if (state === "ARMED") {
    if (s.apower <= START_W) return;
    transition("HEATING", "heat detected");
    energy = s.aenergy.total;
    progressed = now;
  }
  if (s.aenergy.total < energy) return shutdown("energy reset");
  if (s.aenergy.total > energy) {
    energy = s.aenergy.total;
    progressed = now;
  }
  if (s.apower < STOP_W) {
    if (low < 0) low = now;
    if (now - low >= LOW_MS) return shutdown("heat ended");
  } else {
    low = -1;
  }
  if (now - progressed >= ENERGY_MS) shutdown("stalled energy meter");
}

/** Accept only an observed rising edge after confirmed OFF, never a snapshot. */
function changed(event) {
  if (event.component !== "switch:0") return;
  let d = event.delta;
  if (d.output === false) {
    if (state !== "OFF") {
      transition("OFF", d.source === "button" ? "manual cancel" : "relay disconnected");
      generation++;
      reading = false;
      ready = false;
    }
    return;
  }
  if (d.output === true) {
    let s = Shelly.getComponentStatus("switch", 0);
    if (!ready || state !== "OFF" || d.source !== "button" || !protectedOn(s)) {
      return shutdown("unapproved activation");
    }
    ready = false;
    generation++;
    started = Shelly.getUptimeMs();
    last = started;
    low = -1;
    transition("ARMED", "button");
  }
  if (state !== "OFF") {
    if (d.source !== undefined && d.source !== "button") return shutdown("source changed");
    if (d.apower !== undefined) {
      if (!valid(d.apower) || d.apower > 3000) return shutdown("invalid power event");
      if (d.apower >= STOP_W) low = -1;
    }
  }
}

/** Catch missed events, hung status requests and unsuccessful OFF commands. */
function tick() {
  let s = Shelly.getComponentStatus("switch", 0);
  if (state === "OFF") {
    if (stopping) return;
    if (!s || s.output !== false) return shutdown("OFF verification");
    ready = true;
    return;
  }
  let reason = expired(Shelly.getUptimeMs());
  if (reason) return shutdown(reason);
  if (!protectedOn(s)) return shutdown("relay or timer changed");
  if (!reading) {
    reading = true;
    Shelly.call("Switch.GetStatus", {id: 0}, sample, generation);
  }
}

shutdown("initialize");
Shelly.addStatusHandler(changed);
Timer.set(POLL_MS, true, tick);
