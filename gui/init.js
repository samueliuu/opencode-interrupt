'use strict';

// Interrupt window half: Queue / Steer / Interrupt dropdown in composer.toolbar.
// The host rewrites the root element's key of a slot render, so the clickable
// trigger row (which carries the menu anchor key) sits inside an outer row.

const plugin = require('@opencode/plugin');
const ui = require('@opencode/ui');

const LABELS = { queue: 'Queue', steer: 'Steer', interrupt: 'Interrupt' };
const isMode = (m) => typeof m === 'string' && Object.hasOwn(LABELS, m);

module.exports = plugin.defineWindow((ctx) => {
  const Server = ctx.GetService('Server');
  const Menu = ctx.GetService('Menu');
  const cache = {};
  const pending = new Set();
  const signal = ctx.CreateSignal();

  async function fetchMode(sid, opts) {
    try {
      const res = await Server.RpcAsync('interrupt', 'getMode', { sessionID: sid }, opts);
      const out = res?.json?.output || res?.json;
      if (res?.ok && out && isMode(out.mode)) {
        cache[sid] = out.mode;
        signal.Fire();
        return out.mode;
      }
    } catch {}
    return cache[sid] || 'steer';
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
      const opts = { server: props.server || undefined, directory: props.directory || undefined };
      const mode = isMode(cache[sid]) ? cache[sid] : 'steer';
      const anchorKey = 'interrupt-btn-' + sid;

      if (!cache[sid] && !pending.has(sid)) {
        pending.add(sid);
        task.spawn(() => fetchMode(sid, opts).finally(() => pending.delete(sid)));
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
        menuTrigger: true,
        onPress: view.Handler(async () => {
          const cur = await fetchMode(sid, opts);
          const picked = await Menu.OpenAsync({
            anchorKey,
            label: 'Delivery mode',
            side: 'top',
            align: 'start',
            items: Object.entries(LABELS).map(([id, title]) => ({ id, title, checked: id === cur })),
          });
          if (!isMode(picked)) return;
          cache[sid] = picked;
          signal.Fire();
          const res = await Server.RpcAsync('interrupt', 'setMode', { sessionID: sid, mode: picked }, opts).catch(() => null);
          if (!res?.ok) {
            cache[sid] = cur;
            signal.Fire();
            await fetchMode(sid, opts);
          }
        }),
      }, [
        ui.text(LABELS[mode], { size: 13, weight: 'regular', lineHeight: 20, tracking: -0.04, tabular: true, color: 'text-weak', noWrap: true }),
        ui.icon('chevron-down', { size: 16, color: 'icon-base' }),
      ]);

      return ui.row({ key: 'interrupt-wrap-' + sid, align: 'center' }, [trigger]);
    },
  });
});
