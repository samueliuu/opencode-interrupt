import { rpcDefinition } from './rpc.js';

// Interrupt: per-session Queue / Steer / Interrupt delivery modes.
// Only sessions explicitly set via dropdown/RPC are touched; all others stay stock.
// State lives in global KV under per-session keys so it never diverges across
// per-directory plugin instances and follows a session if it moves directories.

const MODES = new Set(['queue', 'steer', 'interrupt']);
const SWAP = { queue: 'steer', steer: 'queue' };
const MAX_DISCARD = 500;

const modeKey = (sid) => `mode/${sid}`;
const discardKey = (sid) => `discard/${sid}`;

// Drop selected assistant messages plus any tool results left without their call.
function withoutDiscarded(messages, dropIds) {
  const kept = messages.filter((m) => !(m.role === 'assistant' && dropIds.has(m.id)));
  const callIds = new Set();
  for (const m of kept) {
    if (m.role !== 'assistant') continue;
    for (const p of m.content) if (p.type === 'tool-call') callIds.add(p.id);
  }
  const out = [];
  for (const m of kept) {
    if (m.role !== 'tool') {
      out.push(m);
      continue;
    }
    const parts = m.content.filter((p) => p.type !== 'tool-result' || callIds.has(p.id));
    if (parts.length) out.push(parts.length === m.content.length ? m : { ...m, content: parts });
  }
  return out;
}

export default {
  id: 'interrupt',
  async setup(ctx) {
    const followup = ctx.options?.followup === 'queue' ? 'queue' : 'steer';

    async function getMode(sessionID) {
      const m = await ctx.storage.get(modeKey(sessionID)).catch(() => undefined);
      return MODES.has(m) ? m : undefined;
    }

    async function storedItems(sessionID) {
      const r = await ctx.session.context({ sessionID }).catch(() => null);
      return Array.isArray(r) ? r : (r?.data ?? []);
    }

    const promptHook = await ctx.session.hook('prompt', async (event) => {
      const { sessionID } = event;
      const mode = sessionID && event.prompt ? await getMode(sessionID) : undefined;
      if (!mode) return;

      // Desktop sends followup on plain Enter and its opposite on Ctrl+Enter while busy.
      const alternate = (event.delivery === 'queue' ? 'queue' : 'steer') !== followup;

      if (mode !== 'interrupt') {
        event.delivery = alternate ? SWAP[mode] : mode;
        return;
      }

      // Interrupt mode always delivers the new prompt as steer. Ctrl+Enter only steers once;
      // plain Enter first stops the running turn and marks its AI output to hide from the model.
      event.delivery = 'steer';
      if (alternate) return;

      const ir = await ctx.session.interrupt({ sessionID, resume: false }).catch(() => null);
      if (!ir?.interrupted) return;

      const items = await storedItems(sessionID);
      const lastUser = items.findLastIndex((m) => m?.type === 'user');
      const prev = await ctx.storage.get(discardKey(sessionID)).catch(() => null);
      const ids = Array.isArray(prev) ? prev.slice() : [];
      for (const m of items.slice(lastUser + 1)) {
        if (m?.type === 'assistant' && m.id && !ids.includes(m.id)) ids.push(m.id);
      }
      await ctx.storage.set(discardKey(sessionID), ids.slice(-MAX_DISCARD)).catch(() => {});
    });

    const contextHook = await ctx.session.hook('context', async (event) => {
      const { sessionID } = event;
      if (!sessionID || !Array.isArray(event.messages)) return;

      const [mode, prev] = await Promise.all([
        getMode(sessionID),
        ctx.storage.get(discardKey(sessionID)).catch(() => null),
      ]);
      const dropIds = new Set(Array.isArray(prev) ? prev : []);

      // Interrupt mode also hides turns the user stopped with Esc / Stop before pressing Enter:
      // in hook messages those arrive as ordinary assistant messages, so check stored `error`.
      if (mode === 'interrupt') {
        for (const m of await storedItems(sessionID)) {
          if (m?.type === 'assistant' && m.error?.type === 'aborted' && m.id) dropIds.add(m.id);
        }
      }
      if (dropIds.size) event.messages = withoutDiscarded(event.messages, dropIds);
    });

    const rpc = await ctx.rpc.register(rpcDefinition, {
      getMode: async ({ sessionID }) => {
        const m = await getMode(String(sessionID));
        return { mode: m ?? followup, explicit: m !== undefined };
      },
      setMode: async ({ sessionID, mode }) => {
        if (!sessionID || !MODES.has(mode)) throw new Error('Invalid sessionID or mode');
        await ctx.storage.set(modeKey(sessionID), mode);
        return { mode, explicit: true };
      },
    });

    return () => {
      for (const reg of [promptHook, contextHook, rpc]) reg.dispose();
    };
  },
};
