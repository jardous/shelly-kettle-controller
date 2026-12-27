const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const code = fs.readFileSync(__dirname + "/kettle-controller.js", "utf8");

/** Drive the deployed source with deterministic local time and no network API. */
function rig() {
  let now = 0, tick, changed, context;
  const s = {output:false, source:"init", timer_duration:480, apower:0, aenergy:{total:0}};
  const r = {s, logs:[], writes:[], hold:false};
  /** Simulate a clean script VM even when the outlet is already live. */
  r.boot = function () {
    context = vm.createContext({
      print: (...args) => r.logs.push(args.join(" ")),
      Timer:{set:(period, repeat, cb) => {
        assert.equal(period, 250);
        assert.equal(repeat, true);
        tick = cb;
      }},
      Shelly:{
        getUptimeMs:() => now,
        addStatusHandler:cb => { changed = cb; },
        getComponentStatus:() => s,
        call:(method, params, cb, token) => {
          if (method === "Switch.Set") {
            assert.equal(params.on, false);
            r.writes.push(now);
            if (!r.failOff) s.output = false;
            cb({}, r.failOff ? -1 : 0, r.failOff ? "failed" : "", token);
          } else {
            assert.equal(method, "Switch.GetStatus");
            if (r.hold) r.reply = () => cb(s, 0, "", token);
            else cb(r.error ? undefined : s, r.error || 0, r.error ? "failed" : "", token);
          }
        }
      }
    });
    vm.runInContext(code, context);
    tick();
  };
  r.state = () => vm.runInContext("state", context);
  r.reason = () => vm.runInContext("lastReason", context);
  /** Model the native button changing the relay before JS runs. */
  r.press = function (source="button") {
    s.output = !s.output;
    s.source = source;
    changed({component:"switch:0", delta:{output:s.output, source}});
  };
  /** Integrate simulated watt hours unless the meter is frozen. */
  r.run = function (ms, watts) {
    s.apower = watts;
    for (let t=0; t<ms; t+=250) {
      now += 250;
      if (s.output && !r.freeze && s.aenergy && Number.isFinite(watts))
        s.aenergy.total += watts / 14400;
      tick();
    }
  };
  r.boot();
  return r;
}

test("fourth callback argument carries cycle ID across the stale deadline", () => {
  const r = rig();
  r.press();
  r.run(3000,0);
  assert.equal(r.state(),"ARMED");
  assert.equal(r.s.output,true);
  r.run(27000,0);
  assert.equal(r.reason(),"no heat");
  assert.equal(r.s.output,false);
});
test("strict thresholds, interrupted low interval and no reactivation", () => {
  const r = rig();
  r.press();
  r.run(500,100);
  assert.equal(r.state(),"ARMED");
  r.run(250,101);
  assert.equal(r.state(),"HEATING");
  r.run(2000,0);
  r.run(250,5);
  r.run(2000,4);
  assert.equal(r.s.output,true);
  r.run(250,4);
  assert.equal(r.s.output,false);
  r.run(5000,2000);
  assert.equal(r.state(),"OFF");
  assert.match(r.logs.at(-1),/heat ended/);
});
test("arm timeout wins over late heating", () => {
  const r = rig();
  r.press();
  r.run(29750,0);
  assert.equal(r.s.output,true);
  r.run(250,2000);
  assert.equal(r.s.output,false);
  assert.match(r.logs.at(-1),/no heat/);
});
test("continuous heating offline, total limit includes armed time", () => {
  const r = rig();
  r.press();
  r.run(20000,0);
  r.run(459750,2000);
  assert.equal(r.state(),"HEATING");
  r.run(250,2000);
  assert.equal(r.s.output,false);
  assert.match(r.logs.at(-1),/runtime limit/);
});
for (const power of [0,2000]) {
  test("manual cancellation at " + power + " W invalidates late replies", () => {
    const r = rig();
    r.press();
    r.run(500,power);
    r.hold = true;
    r.run(250,power);
    r.press();
    r.run(250,0);
    assert.equal(r.s.output,false);
    r.press();
    r.reply();
    assert.equal(r.state(),"ARMED");
  });
}
for (const value of [undefined,null,NaN,Infinity,-1,"100",3001]) {
  test("invalid power " + value, () => {
    const r = rig();
    r.press();
    r.run(250,value);
    assert.equal(r.s.output,false);
  });
}
test("no start on remote, unobserved, or unprotected ON", () => {
  const r = rig();
  r.press("http");
  assert.equal(r.s.output,false);
  r.run(250,0);
  r.s.output = true;
  r.s.source = "button";
  r.run(250,0);
  assert.equal(r.s.output,false);
  r.run(250,0);
  delete r.s.timer_duration;
  r.press();
  assert.equal(r.s.output,false);
});
test("lost Wi-Fi during heating does not change local control", () => {
  const r = rig();
  r.press();
  r.run(1000,1800);
  r.s.wifi = {status:"disconnected"};
  r.run(9000,1800);
  assert.equal(r.state(),"HEATING");
  r.run(2250,0);
  assert.equal(r.s.output,false);
});
test("script restart and power restoration both initialize OFF", () => {
  const r = rig();
  for (const powerLoss of [false,true]) {
    r.press();
    r.run(500,1500);
    if (powerLoss) r.s.output = false;
    r.boot();
    assert.equal(r.s.output,false);
    assert.equal(r.state(),"OFF");
  }
});
test("hung, failed and frozen readings", () => {
  for (const fault of ["hold","error","freeze"]) {
    const r = rig();
    r.press();
    r.run(250,1500);
    r[fault] = true;
    r.run({hold:1500,error:250,freeze:15000}[fault],1500);
    assert.equal(r.s.output,false);
  }
});
test("failed OFF is retried and source changes abort", () => {
  const r = rig();
  r.press();
  r.s.source = "WS_in";
  r.failOff = true;
  r.run(250,1000);
  assert.equal(r.state(),"OFF");
  r.failOff = false;
  r.run(250,1000);
  assert.equal(r.s.output,false);
});
