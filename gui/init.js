'use strict';

// Interrupt window half: Queue / Steer / Interrupt dropdown in composer.toolbar.
// The host rewrites the root element's key of a slot render, so the clickable
// trigger row (which carries the menu anchor key) sits inside an outer row.
//
// Two layers:
// - Global: Desktop's Settings > General > Follow-up behavior (steer | queue). While a
//   turn is busy the host exposes it as Composer.Delivery(); this half reports the live
//   value to the server half (RPC setFollowup), so no plugin option duplicates it.
// - Conversation: picking a mode in the dropdown stores an explicit override for this
//   session only. Untouched sessions keep following the live global value.

const plugin = require('@opencode/plugin');
const ui = require('@opencode/ui');

const LABELS = { queue: 'Queue', steer: 'Steer', interrupt: 'Interrupt' };
const isMode = (m) => typeof m === 'string' && Object.hasOwn(LABELS, m);
const isFollowup = (v) => v === 'steer' || v === 'queue';
const POLL_SECONDS = 0.4;

module.exports = plugin.defineWindow((ctx) => {
  const Server = ctx.GetService('Server');
  const Menu = ctx.GetService('Menu');
  const Composer = ctx.GetService('Composer');
  const Sessions = ctx.GetService('Sessions');

  // sid -> { mode, explicit }; explicit means the user picked it in the dropdown.
  const cache = {};
  const pending = new Set();
  const signal = ctx.CreateSignal();
  // Latest server location options seen in render; reused by signal and poll reports.
  let opts = {};
  // Last live global follow-up value read from the composer, and the last value the
  // server acknowledged. Kept apart so a failed report retries on the next sync.
  let liveFollowup = null;
  let reportedFollowup = null;
  let sending = false;
  let rendering = 0;
  let disposed = false;
  let pollHandle = null;

  function fallback() {
    return { mode: isFollowup(liveFollowup) ? liveFollowup : 'steer', explicit: false };
  }

  function reportOpts() {
    let directory = opts.directory;
    if (!directory) {
      try { directory = Composer.Directory() || undefined; } catch {}
    }
    return { server: opts.server || undefined, directory };
  }

  // Untouched entries follow the live global value; explicit picks stay pinned.
  function applyFollowup(value) {
    liveFollowup = value;
    let changed = false;
    for (const sid of Object.keys(cache)) {
      const entry = cache[sid];
      if (entry && !entry.explicit && entry.mode !== value) {
        cache[sid] = { mode: value, explicit: false };
        changed = true;
      }
    }
    if (changed && !rendering) signal.Fire();
  }

  // One report in flight at a time; after it succeeds, report again if the live value
  // moved while it was in flight. A failure is retried by the next signal or poll.
  function kickFollowup() {
    if (sending || disposed) return;
    sending = true;
    task.spawn(async () => {
      let ok = true;
      try {
        while (!disposed && isFollowup(liveFollowup) && liveFollowup !== reportedFollowup) {
          const value = liveFollowup;
          const res = await Server.RpcAsync('interrupt', 'setFollowup', { followup: value }, reportOpts()).catch(() => null);
          if (!res?.ok) {
            ok = false;
            break;
          }
          reportedFollowup = value;
          applyFollowup(liveFollowup);
        }
      } finally {
        sending = false;
      }
      if (ok && !disposed && isFollowup(liveFollowup) && liveFollowup !== reportedFollowup) kickFollowup();
    });
  }

  function syncFollowup() {
    let delivery;
    try { delivery = Composer.Delivery(); } catch { return; }
    if (!isFollowup(delivery)) return;
    applyFollowup(delivery);
    if (delivery !== reportedFollowup) kickFollowup();
  }

  function on(sig, fn) {
    try {
      if (sig && typeof sig.Connect === 'function') sig.Connect(fn);
    } catch {}
  }
  on(Composer.TextChanged, () => syncFollowup());
  on(Composer.FocusChanged, (focused) => { if (focused) syncFollowup(); });
  on(Composer.Submitted, () => syncFollowup());
  on(Sessions.Changed, () => syncFollowup());
  on(Sessions.RoutedChanged, () => syncFollowup());
  on(ctx.Disposing, () => {
    disposed = true;
    if (pollHandle && typeof pollHandle.cancel === 'function') {
      try { pollHandle.cancel(); } catch {}
    }
    pollHandle = null;
  });

  // Safety net for global-setting changes that fire no composer signal.
  function poll() {
    if (disposed) return;
    syncFollowup();
    if (!disposed) pollHandle = task.delay(POLL_SECONDS, poll);
  }
  pollHandle = task.delay(POLL_SECONDS, poll);

  async function fetchMode(sid, o) {
    try {
      const res = await Server.RpcAsync('interrupt', 'getMode', { sessionID: sid }, o);
      const out = res?.json?.output || res?.json;
      if (res?.ok && out && isMode(out.mode)) {
        const explicit = !!out.explicit;
        // An untouched session shows the freshest live global value, even if the
        // server has not recorded it yet.
        const next = { mode: explicit || !isFollowup(liveFollowup) ? out.mode : liveFollowup, explicit };
        cache[sid] = next;
        signal.Fire();
        return next;
      }
    } catch {}
    return cache[sid] || fallback();
  }

  ctx.AddSlot({
    id: 'interrupt-selector',
    at: 'composer.toolbar',
    render: (view, props = {}) => {
      const sid = props.sessionId || '';
      // Draft pages have no session yet; hide rather than silently dropping choices.
      if (!sid) return null;
      // The RPC is dispatched per location: without the workspace directory the
      // server can't find this project-local plugin instance (rpc.unavailable).
      opts = { server: props.server || undefined, directory: props.directory || undefined };
      const here = opts;
      rendering++;
      try {
        syncFollowup();
        const entry = cache[sid];
        const mode = entry && isMode(entry.mode) ? entry.mode : fallback().mode;
        const anchorKey = 'interrupt-btn-' + sid;

        if (!entry && !pending.has(sid)) {
          pending.add(sid);
          task.spawn(() => fetchMode(sid, here).finally(() => pending.delete(sid)));
        }

        // Metrics copied from the app's own Build picker trigger
        // (opencode-pickers/src/chrome.rs ghost_with + style.rs UI/BUTTON).
        const trigger = ui.row({
          key: anchorKey,
          h: 28,
          pl: 11,
          pr: 7,
          gap: 4,
          align: 'center',
          radius: 6,
          hover: 'surface-hover',
          press: 'surface-press',
          hoverTransition: 'instant',
          focusable: true,
          role: 'button',
          label: 'Delivery mode: ' + LABELS[mode],
          help: 'Per-chat delivery',
          helpSide: 'top',
          menuTrigger: true,
          onPress: view.Handler(async () => {
            const cur = await fetchMode(sid, here);
            const picked = await Menu.OpenAsync({
              anchorKey,
              label: 'Delivery mode',
              side: 'top',
              align: 'start',
              items: Object.entries(LABELS).map(([id, title]) => ({
              id,
              title,
              checked: id === cur.mode,
              ...(id === 'interrupt' ? { detail: 'stop the turn · discard unfinished reply' } : {}),
            })),
            });
            if (!isMode(picked)) return;
            const prev = cache[sid];
            cache[sid] = { mode: picked, explicit: true };
            signal.Fire();
            const res = await Server.RpcAsync('interrupt', 'setMode', { sessionID: sid, mode: picked }, here).catch(() => null);
            const out = res?.json?.output || res?.json;
            if (!res?.ok) {
              if (prev) cache[sid] = prev;
              else delete cache[sid];
              signal.Fire();
              await fetchMode(sid, here);
            } else if (out && isMode(out.mode)) {
              cache[sid] = { mode: out.mode, explicit: !!out.explicit };
              signal.Fire();
            }
          }),
        }, [
          ui.text(LABELS[mode], { size: 13, weight: 'regular', lineHeight: 20, tracking: -0.04, tabular: true, color: 'text-weak', noWrap: true }),
          ui.icon('chevron-down', { size: 16, color: 'icon-base' }),
        ]);

        return ui.row({ key: 'interrupt-wrap-' + sid, align: 'center' }, [trigger]);
      } finally {
        rendering--;
      }
    },
  });
});
