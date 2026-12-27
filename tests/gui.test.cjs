'use strict';

// Window-half unit tests for opencode-interrupt (gui/init.js).
// Loads gui/init.js with mocked @opencode/plugin, @opencode/ui, host services and a
// fake task scheduler, then asserts what the host and user can observe: the label
// shown in the toolbar, the RPCs sent (method, input, location options), signal
// subscriptions, and the polling lifecycle. Run with: node --test tests/gui.test.cjs

const test = require('node:test');
const assert = require('node:assert/strict');
const Module = require('node:module');
const path = require('node:path');

const INIT = path.join(__dirname, '..', 'gui', 'init.js');
const flush = () => new Promise((resolve) => setImmediate(resolve));

function deferred() {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
}

function makeSignal() {
  const listeners = [];
  return {
    listeners,
    Connect(fn) {
      listeners.push(fn);
      return {
        Connected: true,
        Disconnect() {
          const i = listeners.indexOf(fn);
          if (i >= 0) listeners.splice(i, 1);
        },
      };
    },
    fire(...args) {
      for (const fn of [...listeners]) fn(...args);
    },
  };
}

function makeScriptSignal() {
  const s = makeSignal();
  let version = 0;
  s.Fire = (...args) => { version++; s.fire(...args); };
  s.Version = () => version;
  return s;
}

function makeTask() {
  let now = 0;
  let seq = 0;
  const delays = new Map();
  return {
    spawn(cb, ...args) {
      let out;
      try { out = cb(...args); } catch (err) { out = Promise.reject(err); }
      if (out && typeof out.then === 'function') out.catch(() => {});
      return { cancel() {} };
    },
    delay(seconds, cb, ...args) {
      const id = ++seq;
      const entry = { id, at: now + seconds, cb, args, cancelled: false };
      delays.set(id, entry);
      return {
        cancel() {
          entry.cancelled = true;
          delays.delete(id);
        },
      };
    },
    pending() {
      return [...delays.values()].filter((d) => !d.cancelled);
    },
    tick(seconds) {
      now += seconds;
      for (;;) {
        const due = [...delays.values()]
          .filter((d) => !d.cancelled && d.at <= now)
          .sort((a, b) => a.at - b.at || a.id - b.id);
        if (!due.length) return;
        const d = due[0];
        delays.delete(d.id);
        d.cb(...d.args);
      }
    },
  };
}

const uiMock = {
  row: (props, children) => ({ type: 'row', props, children: children || [] }),
  col: (props, children) => ({ type: 'col', props, children: children || [] }),
  text: (content, props) => ({ type: 'text', content, props }),
  icon: (name, props) => ({ type: 'icon', name, props }),
};

const view = { Handler: (fn) => fn };
const triggerOf = (node) => node.children[0];
const labelOf = (node) => triggerOf(node).children[0].content;
const popRow = (h, label) => {
  const calls = h.popover.openCalls;
  const data = calls[calls.length - 1].data;
  return h.renderPopover(data).children.find((r) => r.props.label === label);
};

function createHarness(overrides = {}) {
  const task = makeTask();
  const calls = [];
  const handlers = {
    getMode: async () => ({ ok: true, json: { output: { mode: 'steer', explicit: false } } }),
    setMode: async (input) => ({ ok: true, json: { output: { mode: input.mode, explicit: true } } }),
    setFollowup: async (input) => ({ ok: true, json: { output: { followup: input.followup } } }),
    ...(overrides.handlers || {}),
  };
  const Server = {
    async RpcAsync(rpcId, method, input, o) {
      calls.push({ rpcId, method, input, opts: o });
      const handler = handlers[method];
      if (!handler) return { ok: false, status: 404, json: { error: 'rpc.method_not_found' } };
      return handler(input, o);
    },
  };
  const popover = {
    openCalls: [],
    closeCalls: 0,
    open: false,
    Open(spec) {
      popover.openCalls.push(spec);
      popover.open = true;
    },
    Close() {
      popover.closeCalls++;
      popover.open = false;
    },
    IsOpen() {
      return popover.open;
    },
  };
  const composer = {
    delivery: overrides.delivery ?? 'send',
    directory: overrides.directory ?? '',
    deliveryReads: 0,
    Delivery() {
      composer.deliveryReads++;
      return composer.delivery;
    },
    Directory() {
      return composer.directory;
    },
  };
  const signals = {
    textChanged: makeSignal(),
    focusChanged: makeSignal(),
    submitted: makeSignal(),
    sessionsChanged: makeSignal(),
    sessionsRoutedChanged: makeSignal(),
    disposing: makeSignal(),
  };
  const Composer = {
    Delivery: () => composer.Delivery(),
    Directory: () => composer.Directory(),
    TextChanged: signals.textChanged,
    FocusChanged: signals.focusChanged,
    Submitted: signals.submitted,
  };
  const Sessions = {
    Changed: signals.sessionsChanged,
    RoutedChanged: signals.sessionsRoutedChanged,
  };
  let slot = null;
  let popoverSpec = null;
  const ctx = {
    Disposing: signals.disposing,
    CreateSignal: makeScriptSignal,
    GetService(name) {
      return { Server, Popover: popover, Composer, Sessions }[name];
    },
    AddSlot(spec) {
      slot = spec;
    },
    AddPopover(spec) {
      popoverSpec = spec;
    },
  };

  const origTask = globalThis.task;
  const origLoad = Module._load;
  globalThis.task = task;
  Module._load = function (request, parent, isMain) {
    if (request === '@opencode/plugin') return { defineWindow: (setup) => ({ setup }) };
    if (request === '@opencode/ui') return uiMock;
    return origLoad.call(this, request, parent, isMain);
  };
  let half;
  try {
    delete require.cache[require.resolve(INIT)];
    half = require(INIT);
  } finally {
    Module._load = origLoad;
  }
  half.setup(ctx);

  return {
    task,
    calls,
    handlers,
    popover,
    popoverSpec,
    renderPopover(data) {
      return popoverSpec.render(view, { data });
    },
    composer,
    signals,
    slot,
    render(props) {
      return slot.render(view, props);
    },
    rpc(method) {
      return calls.filter((c) => c.method === method);
    },
    restore() {
      globalThis.task = origTask;
    },
  };
}

test('untouched label follows live global follow-up from steer to queue', async () => {
  const h = createHarness({ delivery: 'steer' });
  try {
    const props = { sessionId: 's1', server: 'local', directory: 'C:/ws' };
    let node = h.render(props);
    assert.equal(labelOf(node), 'Steer');
    await flush();
    assert.equal(labelOf(h.render(props)), 'Steer');

    const reports = h.rpc('setFollowup');
    assert.equal(reports.length, 1);
    assert.deepEqual(reports[0].input, { followup: 'steer' });
    assert.deepEqual(reports[0].opts, { server: 'local', directory: 'C:/ws' });
    assert.equal(reports[0].rpcId, 'interrupt');

    // Desktop's global setting changes to queue; the next poll observes it.
    h.composer.delivery = 'queue';
    h.task.tick(0.4);
    await flush();
    node = h.render(props);
    assert.equal(labelOf(node), 'Queue');
    const after = h.rpc('setFollowup');
    assert.equal(after.length, 2);
    assert.deepEqual(after[1].input, { followup: 'queue' });
    assert.deepEqual(after[1].opts, { server: 'local', directory: 'C:/ws' });

    // Dedupe: no further report while the value is unchanged.
    h.task.tick(0.4);
    h.task.tick(0.4);
    await flush();
    assert.equal(h.rpc('setFollowup').length, 2);
  } finally {
    h.restore();
  }
});

test('explicit pick is optimistic, sends server+directory, and rolls back on failure', async () => {
  const serverModes = {
    s1: { mode: 'steer', explicit: false },
    s2: { mode: 'steer', explicit: false },
  };
  let failGetFor = null;
  const h = createHarness({ delivery: 'steer' });
  h.handlers.getMode = async (input) => {
    if (input.sessionID === failGetFor) return { ok: false, status: 500 };
    return { ok: true, json: { output: { ...serverModes[input.sessionID] } } };
  };
  try {
    const p1 = { sessionId: 's1', server: 'local', directory: 'C:/ws' };
    h.render(p1);
    await flush();

    // Successful pick: label updates before the RPC settles.
    const setGate = deferred();
    h.handlers.setMode = (input) => {
      if (input.sessionID === 's1' && input.mode === 'interrupt') {
        return setGate.promise;
      }
      return Promise.resolve({ ok: true, json: { output: { mode: input.mode, explicit: true } } });
    };
    await triggerOf(h.render(p1)).props.onPress();
    const pickInterrupt = popRow(h, 'Interrupt').props.onPress();
    await flush();
    assert.equal(labelOf(h.render(p1)), 'Interrupt');
    const setCalls = h.rpc('setMode');
    assert.equal(setCalls.length, 1);
    assert.deepEqual(setCalls[0].input, { sessionID: 's1', mode: 'interrupt' });
    assert.deepEqual(setCalls[0].opts, { server: 'local', directory: 'C:/ws' });

    serverModes.s1 = { mode: 'interrupt', explicit: true };
    setGate.resolve({ ok: true, json: { output: { mode: 'interrupt', explicit: true } } });
    await pickInterrupt;
    assert.equal(labelOf(h.render(p1)), 'Interrupt');

    // Failed pick restores the previous explicit mode and refetches.
    const failGate = deferred();
    h.handlers.setMode = () => failGate.promise;
    const getBefore = h.rpc('getMode').length;
    await triggerOf(h.render(p1)).props.onPress();
    const press2 = popRow(h, 'Queue').props.onPress();
    await flush();
    assert.equal(labelOf(h.render(p1)), 'Queue');
    failGate.resolve({ ok: false, status: 500, json: { error: 'boom' } });
    await press2;
    assert.equal(labelOf(h.render(p1)), 'Interrupt');
    assert.ok(h.rpc('getMode').length > getBefore);

    // Failed pick on an untouched session drops the optimistic entry and stays untouched:
    // a later global change still moves its label.
    const p2 = { sessionId: 's2', server: 'local', directory: 'C:/ws' };
    h.render(p2);
    await flush();
    const failGate2 = deferred();
    h.handlers.setMode = () => failGate2.promise;
    await triggerOf(h.render(p2)).props.onPress();
    const press3 = popRow(h, 'Queue').props.onPress();
    await flush();
    assert.equal(labelOf(h.render(p2)), 'Queue');
    failGetFor = 's2';
    failGate2.resolve({ ok: false, status: 500 });
    await press3;
    assert.equal(labelOf(h.render(p2)), 'Steer');
    h.composer.delivery = 'queue';
    h.task.tick(0.4);
    await flush();
    assert.equal(labelOf(h.render(p2)), 'Queue');
    assert.equal(labelOf(h.render(p1)), 'Interrupt');
  } finally {
    h.restore();
  }
});

test('Composer.Delivery() queue is reported once and retried after a failed RPC', async () => {
  let fail = true;
  const h = createHarness({
    delivery: 'queue',
    handlers: {
      setFollowup: async (input) => (
        fail ? { ok: false, status: 500 } : { ok: true, json: { output: { followup: input.followup } } }
      ),
    },
  });
  try {
    const props = { sessionId: 's1', server: 'local', directory: 'C:/ws' };
    h.render(props);
    await flush();
    assert.equal(h.rpc('setFollowup').length, 1);
    assert.deepEqual(h.rpc('setFollowup')[0].input, { followup: 'queue' });

    // A failed report is not retried in a tight loop, only on the next poll/signal.
    await flush();
    assert.equal(h.rpc('setFollowup').length, 1);

    fail = false;
    h.task.tick(0.4);
    await flush();
    assert.equal(h.rpc('setFollowup').length, 2);
    assert.deepEqual(h.rpc('setFollowup')[1].input, { followup: 'queue' });

    // Acknowledged: later polls do not repeat it.
    h.task.tick(0.4);
    h.task.tick(0.4);
    await flush();
    assert.equal(h.rpc('setFollowup').length, 2);
  } finally {
    h.restore();
  }
});

test('subscriptions use Signal.Connect and signal-driven sync reports with last render opts', async () => {
  const h = createHarness({ delivery: 'send', directory: 'C:/from-composer' });
  try {
    for (const key of ['textChanged', 'focusChanged', 'submitted', 'sessionsChanged', 'sessionsRoutedChanged', 'disposing']) {
      assert.equal(h.signals[key].listeners.length, 1, key + ' connected once');
    }
    // No directory prop: report falls back to Composer.Directory().
    const props = { sessionId: 's1', server: 'local' };
    h.render(props);
    await flush();
    assert.equal(h.rpc('setFollowup').length, 0); // idle delivery is 'send'

    h.composer.delivery = 'queue';
    h.signals.focusChanged.fire(false);
    await flush();
    assert.equal(h.rpc('setFollowup').length, 0);

    h.signals.textChanged.fire('hello');
    await flush();
    const reports = h.rpc('setFollowup');
    assert.equal(reports.length, 1);
    assert.deepEqual(reports[0].input, { followup: 'queue' });
    assert.deepEqual(reports[0].opts, { server: 'local', directory: 'C:/from-composer' });
    assert.equal(labelOf(h.render(props)), 'Queue');
  } finally {
    h.restore();
  }
});

test('poll runs on task.delay and stops on ctx.Disposing', async () => {
  const h = createHarness({ delivery: 'send' });
  try {
    const props = { sessionId: 's1', server: 'local', directory: 'C:/ws' };
    h.render(props);
    await flush();
    assert.equal(h.task.pending().length, 1);
    assert.equal(h.rpc('setFollowup').length, 0);

    // Global changes while no signal fires: the poll picks it up.
    h.composer.delivery = 'queue';
    h.task.tick(0.4);
    await flush();
    assert.equal(h.rpc('setFollowup').length, 1);
    assert.equal(labelOf(h.render(props)), 'Queue');
    assert.equal(h.task.pending().length, 1);

    h.signals.disposing.fire('window-close');
    assert.equal(h.task.pending().length, 0);
    const readsAfterDispose = h.composer.deliveryReads;
    h.composer.delivery = 'steer';
    h.task.tick(2);
    await flush();
    assert.equal(h.composer.deliveryReads, readsAfterDispose);
    assert.equal(h.task.pending().length, 0);
    assert.equal(h.rpc('setFollowup').length, 1);
  } finally {
    h.restore();
  }
});

test('menu lists three labels with the effective mode checked; explicit stays pinned while untouched follows global', async () => {
  const modes = {
    s1: { mode: 'steer', explicit: false },
    s2: { mode: 'steer', explicit: false },
  };
  const h = createHarness({ delivery: 'steer' });
  h.handlers.getMode = async (input) => ({ ok: true, json: { output: { ...modes[input.sessionID] } } });
  h.handlers.setMode = async (input) => {
    modes[input.sessionID] = { mode: input.mode, explicit: true };
    return { ok: true, json: { output: { ...modes[input.sessionID] } } };
  };
  try {
    // Draft pages have no session id and hide the dropdown.
    assert.equal(h.render({}), null);
    assert.equal(h.render({ sessionId: '' }), null);
    assert.equal(h.calls.length, 0);

    const p1 = { sessionId: 's1', server: 'local', directory: 'C:/ws' };
    const p2 = { sessionId: 's2', server: 'local', directory: 'C:/ws' };
    h.render(p1);
    h.render(p2);
    await flush();

    await triggerOf(h.render(p1)).props.onPress();
    const spec = h.popover.openCalls[0];
    assert.equal(spec.id, 'interrupt-menu');
    assert.equal(spec.anchorKey, 'interrupt-btn-s1');
    assert.equal(spec.side, 'top');
    const root1 = h.renderPopover(spec.data);
    assert.deepEqual(root1.children.map((r) => r.props.label), ['Queue', 'Steer', 'Interrupt']);
    assert.deepEqual(root1.children.map((r) => r.children.some((c) => c.type === 'icon')), [false, true, false]);
    assert.deepEqual(root1.children.map((r) => r.props.help), [undefined, undefined, 'stop the turn · discard unfinished reply']);
    assert.deepEqual(root1.children.map((r) => r.props.detail), [undefined, undefined, undefined]);
    const triggerProps = triggerOf(h.render(p1)).props;
    assert.equal(triggerProps.help, 'Per-chat delivery');
    assert.equal(triggerProps.helpSide, 'top');
    await popRow(h, 'Interrupt').props.onPress();
    assert.equal(h.popover.IsOpen(), false);
    assert.equal(labelOf(h.render(p1)), 'Interrupt');

    // Global changes to queue: untouched s2 follows, explicit s1 stays pinned.
    h.composer.delivery = 'queue';
    h.task.tick(0.4);
    await flush();
    assert.equal(labelOf(h.render(p1)), 'Interrupt');
    assert.equal(labelOf(h.render(p2)), 'Queue');

    // The menu checks the effective mode for untouched s2 (global queue).
    await triggerOf(h.render(p2)).props.onPress();
    const spec2 = h.popover.openCalls[1];
    const root2 = h.renderPopover(spec2.data);
    assert.deepEqual(root2.children.map((r) => r.children.some((c) => c.type === 'icon')), [true, false, false]);
    assert.equal(labelOf(h.render(p2)), 'Queue');
  } finally {
    h.restore();
  }
});

test('pending guard: repeated renders issue one getMode RPC per session', async () => {
  const gate = deferred();
  let getCalls = 0;
  const h = createHarness({ delivery: 'steer' });
  h.handlers.getMode = () => {
    getCalls++;
    return gate.promise;
  };
  try {
    const props = { sessionId: 's1', server: 'local', directory: 'C:/ws' };
    h.render(props);
    h.render(props);
    h.render(props);
    assert.equal(getCalls, 1);
    gate.resolve({ ok: true, json: { output: { mode: 'steer', explicit: false } } });
    await flush();
    h.render(props);
    assert.equal(getCalls, 1);
  } finally {
    h.restore();
  }
});
