"""Wire-level isolated E2E test for opencode-interrupt (server half + cross-location).

Isolation:
- Private `opencode serve` processes on random ports and a random password.
- Dedicated SQLite DB inside the temp lab dir via `OPENCODE_DB` (never touches the
  user's global `opencode.db`).
- Local mock OpenAI-compatible model server (no external model/account used).
- Also verifies at the end that the user's real global DB gained zero test rows.

Checks behavior on the wire (exact HTTP `messages` sent to the model), prompt
delivery responses, and stored session context - never internal plugin state.
"""
import base64
import json
import os
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

sys.stdout.reconfigure(encoding="utf-8")

PLUGIN_DIR = str(Path(__file__).resolve().parent.parent)
SHARED_DATA = Path.home() / ".local/share/opencode"
SHARED_DB = SHARED_DATA / "opencode.db"
SHARED_SNAPSHOT = SHARED_DATA / "snapshot"


def remove_tree(path: Path) -> None:
    """rmtree that clears Windows read-only flags on git loose objects."""
    for _ in range(10):
        if not path.exists():
            return
        try:
            shutil.rmtree(path, onerror=lambda f, p, e: (os.chmod(p, stat.S_IWRITE), f(p)))
        except OSError:
            time.sleep(0.5)


def snapshot_dirs() -> set:
    if not SHARED_SNAPSHOT.is_dir():
        return set()
    return {p.name for p in SHARED_SNAPSHOT.iterdir()}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def find_cli() -> str:
    if os.environ.get("OPENCODE_CLI"):
        return os.environ["OPENCODE_CLI"]
    base = Path.home() / "AppData/Roaming/rune-opencode.stable/cli"
    candidates = sorted(base.glob("*/opencode-cli.exe"), key=lambda p: p.stat().st_mtime, reverse=True)
    return str(candidates[0]) if candidates else "opencode-cli"


class MockState:
    def __init__(self, ws: str):
        self.ws = ws
        self.lock = threading.Lock()
        self.calls = []

    def add_call(self, body):
        msgs = body.get("messages") or []
        last_user = ""
        for m in reversed(msgs):
            if m.get("role") == "user":
                c = m.get("content")
                last_user = c if isinstance(c, str) else json.dumps(c, ensure_ascii=False)
                break
        entry = {"messages": msgs, "last_user": last_user, "ts": time.time()}
        with self.lock:
            self.calls.append(entry)
        return entry


def make_handler(state: MockState):
    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            self._json(200, {"object": "list", "data": [{"id": "mock-model", "object": "model"}]})

        def _json(self, code, obj):
            b = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            entry = state.add_call(body)
            last_user = entry["last_user"]
            last_msg = entry["messages"][-1] if entry["messages"] else {}
            last_tool_id = last_msg.get("tool_call_id") if last_msg.get("role") == "tool" else None

            m_file = re.search(r"file=([A-Za-z0-9_.-]+)", last_user)
            fname = m_file.group(1) if m_file else "default.txt"

            if "CMD_WRITE_THEN_SHELL" in last_user:
                fpath = os.path.join(state.ws, fname).replace("\\", "/")
                call_id = "call_w_" + fname.replace(".", "_")
                args = json.dumps({"path": fpath, "content": "STEP1"})
                self._tool(call_id, "write", args)
            elif last_tool_id and last_tool_id.startswith("call_w_"):
                fname2 = last_tool_id[len("call_w_"):]
                scid = "call_s_" + fname2
                args = json.dumps({"command": 'python -c "import time; time.sleep(15)"'})
                self._tool(scid, "shell", args)
            elif "CMD_SLEEP_TOOL" in last_user:
                self._tool("call_sleep_1", "shell", json.dumps({"command": 'python -c "import time; time.sleep(6)"'}))
            elif "CMD_PINEAPPLE" in last_user:
                self._text("PINEAPPLE")
            elif "CMD_ORANGE" in last_user:
                self._text("ORANGE")
            elif "CMD_SLOW_STORY" in last_user:
                self._text("DRAGON_HALF_TOKEN once upon a time in a distant kingdom ", chunks=140, delay=0.1)
            elif "CMD_FOREST" in last_user:
                self._text("FOREST_HALF_TOKEN deep in the emerald forest river flows ", chunks=140, delay=0.1)
            elif "CMD_MENTION_RED" in last_user:
                self._text("A bright red fox crossed the path.")
            else:
                self._text("MOCK_OK")

        def _sse_headers(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()

        def _send_sse(self, payload):
            self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode("utf-8"))
            self.wfile.flush()

        def _chunk(self, delta, finish=None):
            return {
                "id": "chatcmpl-mock", "object": "chat.completion.chunk", "created": int(time.time()),
                "model": "mock-model", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            }

        def _text(self, text, chunks=1, delay=0.0):
            self._sse_headers()
            try:
                if chunks <= 1:
                    self._send_sse(self._chunk({"role": "assistant", "content": text}))
                else:
                    for _ in range(chunks):
                        self._send_sse(self._chunk({"content": text}))
                        if delay:
                            time.sleep(delay)
                self._send_sse(self._chunk({}, "stop"))
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass

        def _tool(self, call_id, name, args_json):
            self._sse_headers()
            try:
                self._send_sse(self._chunk({"role": "assistant", "tool_calls": [
                    {"index": 0, "id": call_id, "type": "function", "function": {"name": name, "arguments": args_json}}
                ]}))
                self._send_sse(self._chunk({}, "tool_calls"))
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass

    return H


def pairing_ok(msgs):
    """Strict 1-to-1 tool pairing: assistant tool_calls immediately followed by exactly those tool results."""
    pending = []
    for m in msgs:
        role = m.get("role")
        if role == "tool":
            if not pending:
                return False, f"tool message with no open calls (id={m.get('tool_call_id')})"
            want = pending.pop(0)
            if m.get("tool_call_id") != want:
                return False, f"expected tool result {want}, got {m.get('tool_call_id')}"
        else:
            if pending:
                return False, f"{len(pending)} unanswered tool_calls before role={role}"
            if role == "assistant":
                ids = [tc.get("id") for tc in (m.get("tool_calls") or [])]
                if any(not x for x in ids) or len(ids) != len(set(ids)):
                    return False, f"bad or duplicate tool_call ids: {ids}"
                pending = ids
    return (False, f"dangling unanswered tool_calls at end: {pending}") if pending else (True, "ok")


def main() -> int:
    exe = find_cli()
    lab = Path(os.environ["LOCALAPPDATA"]) / "Temp/opencode" / f"tm-e2e-{int(time.time())}"
    ws = lab / "ws"
    ws2 = lab / "ws2"
    ws.mkdir(parents=True)
    ws2.mkdir(parents=True)
    for d in (ws, ws2):
        subprocess.run(["git", "init", "-q"], cwd=str(d), check=True)

    mock_port = free_port()
    state = MockState(str(ws))
    mock_srv = ThreadingHTTPServer(("127.0.0.1", mock_port), make_handler(state))
    threading.Thread(target=mock_srv.serve_forever, daemon=True).start()

    password = "tm-e2e-pw"
    db_path = lab / "iso.db"
    cfg = {
        "model": "mockprov/mock-model",
        "small_model": "mockprov/mock-model",
        "permission": "allow",
        "plugins": [PLUGIN_DIR],
        "provider": {
            "mockprov": {
                "npm": "@ai-sdk/openai-compatible",
                "name": "MockProv",
                "options": {"baseURL": f"http://127.0.0.1:{mock_port}/v1", "apiKey": "mock-key"},
                "models": {"mock-model": {"name": "Mock Model", "tool_call": True, "limit": {"context": 128000, "output": 8192}}},
            }
        },
    }
    env = dict(os.environ)
    env["OPENCODE_SERVER_PASSWORD"] = password
    env["OPENCODE_DB"] = str(db_path)
    env["XDG_DATA_HOME"] = str(lab / "xdg-data")
    env["XDG_CACHE_HOME"] = str(lab / "xdg-cache")
    env["XDG_STATE_HOME"] = str(lab / "xdg-state")
    env["OPENCODE_CONFIG_CONTENT"] = json.dumps(cfg)

    cur = {"port": free_port(), "proc": None, "out": None, "err": None}
    auth = "Basic " + base64.b64encode(f"opencode:{password}".encode()).decode()

    def raw_req(method, path, body=None, timeout=30, directory=None):
        if directory is not None:
            sep = "&" if "?" in path else "?"
            path = path + sep + "location[directory]=" + quote(str(directory), safe="")
        req = urllib.request.Request(
            f"http://127.0.0.1:{cur['port']}{path}",
            method=method,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            headers={"Authorization": auth, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode("utf-8")
            return json.loads(txt) if txt else {}

    def http(method, path, body=None, timeout=30, directory=None):
        obj = raw_req(method, path, body, timeout, directory)
        if isinstance(obj, dict) and "data" in obj and "location" in obj:
            return obj["data"]
        if isinstance(obj, dict) and "data" in obj and len(obj) == 1:
            return obj["data"]
        return obj

    def rpc(method, inp, directory=None):
        r = raw_req("POST", f"/api/rpc/interrupt/{method}", {"input": inp}, timeout=15, directory=directory)
        return r.get("output", r) if isinstance(r, dict) else r

    def start_server():
        cur["port"] = free_port()
        cur["out"] = open(lab / f"server-{cur['port']}.out", "w", encoding="utf-8")
        cur["err"] = open(lab / f"server-{cur['port']}.err", "w", encoding="utf-8")
        cur["proc"] = subprocess.Popen(
            [exe, "serve", "--hostname", "127.0.0.1", "--port", str(cur["port"])],
            cwd=str(ws), env=env, stdout=cur["out"], stderr=cur["err"],
        )
        for _ in range(120):
            try:
                raw_req("GET", "/api/info", timeout=2)
                break
            except Exception:
                time.sleep(0.5)
        for d in (ws, ws2):
            ok = False
            for _ in range(80):
                try:
                    pl = http("GET", "/api/plugin", timeout=10, directory=d)
                    for p in pl:
                        if p.get("id") == "interrupt":
                            st = p.get("state", {})
                            if st.get("status") == "active":
                                ok = True
                            elif st.get("status") == "failed":
                                raise RuntimeError(f"interrupt failed in {d}: {st}")
                    if ok:
                        break
                except Exception:
                    pass
                time.sleep(0.5)
            if not ok:
                raise RuntimeError(f"interrupt never became active in {d}")

    def stop_server():
        if cur["proc"] is not None:
            subprocess.run(["taskkill", "/PID", str(cur["proc"].pid), "/T", "/F"], capture_output=True)
            cur["proc"].wait(timeout=10)
            for f in (cur["out"], cur["err"]):
                if f:
                    f.close()
            cur["proc"] = None
        time.sleep(1)

    def new_session(tag, directory=None):
        return http("POST", "/api/session", {"title": f"tm-e2e-{tag}", "location": {"directory": str(directory or ws)}}, directory=directory)["id"]

    def wire_calls_since(i0):
        with state.lock:
            return state.calls[i0:]

    def wire_count():
        with state.lock:
            return len(state.calls)

    def wait_wire(since_idx, needle, timeout_s=20):
        for _ in range(int(timeout_s * 10)):
            for c in reversed(wire_calls_since(since_idx)):
                if needle in c["last_user"] and c["messages"] and c["messages"][-1].get("role") == "user":
                    return c
            time.sleep(0.1)
        return None

    def wait_file(path, timeout_s=15):
        for _ in range(int(timeout_s * 5)):
            if path.exists():
                return True
            time.sleep(0.2)
        return False

    def non_sys_roles(msgs):
        return [m.get("role") for m in msgs if m.get("role") != "system"]

    results = []

    def check(name, ok, detail=""):
        results.append(bool(ok))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {detail}", flush=True)

    # Plugin storage keys are namespaced `plugin:<utf-16-be hex of id>:<key>`.
    kv_prefix = "plugin:" + "interrupt".encode("utf-16-be").hex() + ":%"

    def shared_kv_keys():
        if not SHARED_DB.exists():
            return set()
        con = sqlite3.connect("file:" + str(SHARED_DB).replace("\\", "/") + "?mode=ro&immutable=1", uri=True)
        try:
            return {r[0] for r in con.execute("SELECT key FROM kv WHERE key LIKE ?", (kv_prefix,))}
        finally:
            con.close()

    sids = []
    snap_before = snapshot_dirs()
    # The live Desktop app may be using this plugin while the suite runs, so the shared DB
    # can legitimately hold or gain rows for its own sessions. Leakage means rows that
    # reference one of this run's isolated test sessions.
    shared_kv_before = shared_kv_keys()
    try:
        start_server()

        # A: RPC + opt-in default + input validation
        sidA = new_session("A"); sids.append(sidA)
        m0 = rpc("getMode", {"sessionID": sidA})
        m2 = rpc("setMode", {"sessionID": sidA, "mode": "interrupt"})
        bad_code = None
        bad_body = ""
        try:
            raw_req("POST", "/api/rpc/interrupt/getMode", {"input": {"sessionID": ""}}, timeout=10)
        except urllib.error.HTTPError as e:
            bad_code = e.code
            bad_body = e.read().decode("utf-8", errors="replace")
        check("A: RPC get/set + opt-in + empty sessionID rejected as 400",
              m0 == {"mode": "steer", "explicit": False} and m2 == {"mode": "interrupt", "explicit": True} and bad_code == 400 and "rpc.invalid_input" in bad_body,
              f"default={m0} set={m2} emptySidStatus={bad_code}")

        # B: untouched session stays native
        sidB = new_session("B"); sids.append(sidB)
        # First model call in a fresh isolated cache may install the provider SDK; allow a cold start.
        http("POST", f"/api/session/{sidB}/prompt", {"text": "CMD_SLOW_STORY tell me", "delivery": "steer"}, timeout=180)
        time.sleep(2.0)
        b_steer = http("POST", f"/api/session/{sidB}/prompt", {"text": "STOCK_SECOND_NOTE mention B", "delivery": "steer"}).get("delivery")
        b_queue = http("POST", f"/api/session/{sidB}/prompt", {"text": "STOCK_QUEUED_NOTE later B", "delivery": "queue"}).get("delivery")
        time.sleep(1.5)
        sb_aborted = [m for m in http("GET", f"/api/session/{sidB}/context") if m.get("type") == "assistant" and m.get("error")]
        check("B: untouched session keeps native delivery and is not interrupted",
              b_steer == "steer" and b_queue == "queue" and len(sb_aborted) == 0,
              f"steer->{b_steer} queue->{b_queue} aborted={len(sb_aborted)}")

        # C: Interrupt busy pure-text stream
        sidC = new_session("C"); sids.append(sidC)
        rpc("setMode", {"sessionID": sidC, "mode": "interrupt"})
        i_c = wire_count()
        http("POST", f"/api/session/{sidC}/prompt", {"text": "CMD_SLOW_STORY write dragons", "delivery": "steer"})
        time.sleep(2.0)
        t0 = time.time()
        http("POST", f"/api/session/{sidC}/prompt", {"text": "CMD_PINEAPPLE stop now", "delivery": "steer"})
        t_adm = time.time() - t0
        wc = wait_wire(i_c, "CMD_PINEAPPLE")
        wmsgs = wc["messages"] if wc else []
        wstr = json.dumps(wmsgs, ensure_ascii=False)
        ok_pair_c, pair_c = pairing_ok(wmsgs)
        check("C: Interrupt busy Enter drops partial story from wire context, keeps both user prompts",
              wc is not None and t_adm < 5 and "DRAGON_HALF_TOKEN" not in wstr and non_sys_roles(wmsgs) == ["user", "user"] and ok_pair_c,
              f"adm={t_adm:.2f}s roles={non_sys_roles(wmsgs)} leaked={'DRAGON_HALF_TOKEN' in wstr} pair={pair_c}")

        # D: Interrupt mid-tool (completed write + running shell)
        sidD = new_session("D"); sids.append(sidD)
        rpc("setMode", {"sessionID": sidD, "mode": "interrupt"})
        fD = ws / "d_step1.txt"
        http("POST", f"/api/session/{sidD}/prompt", {"text": "CMD_WRITE_THEN_SHELL file=d_step1.txt", "delivery": "steer"})
        assert wait_file(fD), "D: write file never appeared"
        time.sleep(2.5)
        i_d = wire_count()
        http("POST", f"/api/session/{sidD}/prompt", {"text": "CMD_ORANGE new order", "delivery": "steer"})
        wd = wait_wire(i_d, "CMD_ORANGE")
        dmsgs = wd["messages"] if wd else []
        dstr = json.dumps(dmsgs, ensure_ascii=False)
        ok_pair_d, pair_d = pairing_ok(dmsgs)
        check("D: Interrupt mid-tool drops AI tool calls/results from wire, strict pairing ok, file kept",
              wd is not None and non_sys_roles(dmsgs) == ["user", "user"] and "call_w_d_step1_txt" not in dstr and "call_s_d_step1_txt" not in dstr and ok_pair_d and fD.exists(),
              f"roles={non_sys_roles(dmsgs)} leakedWrite={'call_w_d_step1_txt' in dstr} pair={pair_d} fileKept={fD.exists()}")

        # E: Queue/Steer override & Ctrl+Enter swap without changing dropdown mode
        sidE = new_session("E"); sids.append(sidE)
        rpc("setMode", {"sessionID": sidE, "mode": "queue"})
        http("POST", f"/api/session/{sidE}/prompt", {"text": "CMD_SLEEP_TOOL", "delivery": "steer"})
        time.sleep(2.5)
        q1 = http("POST", f"/api/session/{sidE}/prompt", {"text": "Q enter", "delivery": "steer"}).get("delivery")
        q2 = http("POST", f"/api/session/{sidE}/prompt", {"text": "Q ctrl", "delivery": "queue"}).get("delivery")
        q_mode_after = rpc("getMode", {"sessionID": sidE})
        sidS = new_session("S"); sids.append(sidS)
        rpc("setMode", {"sessionID": sidS, "mode": "steer"})
        http("POST", f"/api/session/{sidS}/prompt", {"text": "CMD_SLEEP_TOOL", "delivery": "steer"})
        time.sleep(2.5)
        s1 = http("POST", f"/api/session/{sidS}/prompt", {"text": "S enter", "delivery": "steer"}).get("delivery")
        s2 = http("POST", f"/api/session/{sidS}/prompt", {"text": "S ctrl", "delivery": "queue"}).get("delivery")
        check("E: Queue/Steer override + Ctrl+Enter swap, dropdown mode unchanged",
              q1 == "queue" and q2 == "steer" and s1 == "steer" and s2 == "queue" and q_mode_after == {"mode": "queue", "explicit": True},
              f"Queue:{q1}/{q2}(mode={q_mode_after['mode']}) Steer:{s1}/{s2}")

        # F: Interrupt + Ctrl+Enter -> one-off Steer, story kept in subsequent wire request
        sidF = new_session("F"); sids.append(sidF)
        rpc("setMode", {"sessionID": sidF, "mode": "interrupt"})
        http("POST", f"/api/session/{sidF}/prompt", {"text": "CMD_FOREST write long forest story", "delivery": "steer"})
        time.sleep(2.0)
        t_ctrl = time.time()
        f_resp = http("POST", f"/api/session/{sidF}/prompt", {"text": "CMD_MENTION_RED add red", "delivery": "queue"})
        f_wire = None
        for _ in range(200):
            for c in wire_calls_since(0):
                if c["ts"] >= t_ctrl - 1 and "CMD_MENTION_RED" in c["last_user"]:
                    f_wire = c
            if f_wire:
                break
            time.sleep(0.1)
        time.sleep(1)
        fm = http("GET", f"/api/session/{sidF}/context")
        f_aborted = [m for m in fm if m.get("type") == "assistant" and m.get("error")]
        f_wstr = json.dumps(f_wire["messages"], ensure_ascii=False) if f_wire else ""
        f_pair, _ = pairing_ok(f_wire["messages"]) if f_wire else (False, "no wire")
        check("F: Interrupt + Ctrl+Enter steers once without interrupt and keeps story in model context",
              f_resp.get("delivery") == "steer" and not f_aborted and f_wire is not None and "FOREST_HALF_TOKEN" in f_wstr and f_pair and rpc("getMode", {"sessionID": sidF})["mode"] == "interrupt",
              f"delivery={f_resp.get('delivery')} aborted={len(f_aborted)} storyKeptInWire={'FOREST_HALF_TOKEN' in f_wstr} pair={f_pair}")

        # G: Interrupt on idle Enter keeps previous completed turn
        sidG = new_session("G"); sids.append(sidG)
        rpc("setMode", {"sessionID": sidG, "mode": "interrupt"})
        http("POST", f"/api/session/{sidG}/prompt", {"text": "CMD_PINEAPPLE first answer please", "delivery": "steer"})
        for _ in range(40):
            gm = http("GET", f"/api/session/{sidG}/context")
            if any(m.get("type") == "assistant" and not m.get("error") and "PINEAPPLE" in json.dumps(m.get("content") or []) for m in gm):
                break
            time.sleep(0.5)
        time.sleep(1)
        i_g = wire_count()
        http("POST", f"/api/session/{sidG}/prompt", {"text": "CMD_ORANGE second answer please", "delivery": "steer"})
        wg = wait_wire(i_g, "CMD_ORANGE second")
        gmsgs = wg["messages"] if wg else []
        gstr = json.dumps(gmsgs, ensure_ascii=False)
        check("G: Interrupt on idle Enter keeps previous completed turn, no interrupt",
              wg is not None and "PINEAPPLE" in gstr and "CMD_PINEAPPLE first answer please" in gstr and pairing_ok(gmsgs)[0],
              f"prevKept={'PINEAPPLE' in gstr} roles={non_sys_roles(gmsgs)}")

        # H: Esc/Stop first (resume=true AND resume=false variants), then plain Enter in Interrupt mode
        h_ok = []
        for variant, resume_flag in (("resume_true", "true"), ("resume_false", "false")):
            sidH = new_session("H_" + variant); sids.append(sidH)
            rpc("setMode", {"sessionID": sidH, "mode": "interrupt"})
            http("POST", f"/api/session/{sidH}/prompt", {"text": f"CMD_SLOW_STORY esc variant {variant}", "delivery": "steer"})
            time.sleep(2.5)
            http("POST", f"/api/session/{sidH}/interrupt?resume={resume_flag}", {})
            time.sleep(1.0)
            i_h = wire_count()
            marker_prompt = f"CMD_ORANGE after esc {variant}"
            http("POST", f"/api/session/{sidH}/prompt", {"text": marker_prompt, "delivery": "steer"})
            wh = wait_wire(i_h, marker_prompt, timeout_s=20)
            hmsgs = wh["messages"] if wh else []
            hstr = json.dumps(hmsgs, ensure_ascii=False)
            ok_h = wh is not None and "DRAGON_HALF_TOKEN" not in hstr and non_sys_roles(hmsgs) == ["user", "user"] and pairing_ok(hmsgs)[0]
            h_ok.append(ok_h)
            print(f"    H detail [{variant}]: ok={ok_h} leakedEscStory={'DRAGON_HALF_TOKEN' in hstr} roles={non_sys_roles(hmsgs)}", flush=True)
        check("H: Esc/Stop first then Interrupt Enter still hides aborted half answer (M2 regression)", all(h_ok), f"variants={h_ok}")

        # I: Multi-location isolation (no cross-directory clobber) + restart persistence on isolated DB
        sidSA = new_session("SA", directory=ws); sids.append(sidSA)
        rpc("setMode", {"sessionID": sidSA, "mode": "interrupt"}, directory=ws)
        fI = ws / "i_step1.txt"
        http("POST", f"/api/session/{sidSA}/prompt", {"text": "CMD_WRITE_THEN_SHELL file=i_step1.txt", "delivery": "steer"}, directory=ws)
        assert wait_file(fI), "I: write file never appeared"
        time.sleep(2.5)
        i_i = wire_count()
        http("POST", f"/api/session/{sidSA}/prompt", {"text": "CMD_ORANGE interrupt in I", "delivery": "steer"}, directory=ws)
        wi = wait_wire(i_i, "CMD_ORANGE interrupt in I")
        i_pre_clean = wi is not None and "call_w_i_step1_txt" not in json.dumps(wi["messages"]) and pairing_ok(wi["messages"])[0]

        # Second location sets a different session's mode via ws2 instance
        sidSB = new_session("SB", directory=ws2); sids.append(sidSB)
        rpc("setMode", {"sessionID": sidSB, "mode": "queue"}, directory=ws2)
        sa_from_ws = rpc("getMode", {"sessionID": sidSA}, directory=ws)
        sa_from_ws2 = rpc("getMode", {"sessionID": sidSA}, directory=ws2)
        check("I1: Multi-location setMode never clobbers another session's mode",
              i_pre_clean and sa_from_ws == {"mode": "interrupt", "explicit": True} and sa_from_ws2 == sa_from_ws and rpc("getMode", {"sessionID": sidSB}, directory=ws) == {"mode": "queue", "explicit": True},
              f"preClean={i_pre_clean} SA@ws={sa_from_ws} SA@ws2={sa_from_ws2}")

        stop_server()
        start_server()  # restart on SAME isolated DB (fresh state or rebuilt via API to prove restart works)
        sa_after_restart = rpc("getMode", {"sessionID": sidSA}, directory=ws)
        sb_after_restart = rpc("getMode", {"sessionID": sidSB}, directory=ws2)
        i_restart_wire = wire_count()
        http("POST", f"/api/session/{sidSA}/prompt", {"text": "CMD_ORANGE after restart", "delivery": "steer"}, directory=ws)
        wr = wait_wire(i_restart_wire, "CMD_ORANGE after restart", timeout_s=25)
        wr_msgs = wr["messages"] if wr else []
        wr_str = json.dumps(wr_msgs, ensure_ascii=False)
        check("I2: After server restart modes persist and previously discarded tool turn stays out of wire",
              sa_after_restart == {"mode": "interrupt", "explicit": True} and sb_after_restart == {"mode": "queue", "explicit": True}
              and wr is not None and "call_w_i_step1_txt" not in wr_str and "call_s_i_step1_txt" not in wr_str and "ORANGE" in wr_str
              and non_sys_roles(wr_msgs) == ["user", "user", "assistant", "user"] and pairing_ok(wr_msgs)[0],
              f"SA={sa_after_restart} SB={sb_after_restart} roles={non_sys_roles(wr_msgs)} leakedWriteCall={'call_w_i_step1_txt' in wr_str}")

        # J: session.move to another directory keeps mode and hooks follow
        sidM = new_session("M", directory=ws); sids.append(sidM)
        rpc("setMode", {"sessionID": sidM, "mode": "queue"}, directory=ws)
        moved = raw_req("POST", f"/api/session/{sidM}/move", {"directory": str(ws2)}, directory=ws)
        m_at_ws = rpc("getMode", {"sessionID": sidM}, directory=ws)
        m_at_ws2 = rpc("getMode", {"sessionID": sidM}, directory=ws2)
        http("POST", f"/api/session/{sidM}/prompt", {"text": "CMD_SLOW_STORY busy after move", "delivery": "steer"}, directory=ws2)
        time.sleep(2.5)
        m_followup = http("POST", f"/api/session/{sidM}/prompt", {"text": "queued after move", "delivery": "steer"}, directory=ws2).get("delivery")
        check("J: session.move keeps explicit mode across locations and hooks follow (M4 regression)",
              m_at_ws == {"mode": "queue", "explicit": True} and m_at_ws2 == m_at_ws and m_followup == "queue",
              f"M@ws={m_at_ws} M@ws2={m_at_ws2} busyFollowupDelivery={m_followup}")

        # K: Global follow-up layer: setFollowup drives untouched sessions; invalid input rejected
        sidK = new_session("K"); sids.append(sidK)
        k_initial = rpc("getMode", {"sessionID": sidK})
        k_set_q = rpc("setFollowup", {"followup": "queue"})
        k_after_q = rpc("getMode", {"sessionID": sidK})
        k_set_s = rpc("setFollowup", {"followup": "steer"})
        k_after_s = rpc("getMode", {"sessionID": sidK})
        bad_fu_code = None
        bad_fu_body = ""
        try:
            raw_req("POST", "/api/rpc/interrupt/setFollowup", {"input": {"followup": "interrupt"}}, timeout=10)
        except urllib.error.HTTPError as e:
            bad_fu_code = e.code
            bad_fu_body = e.read().decode("utf-8", errors="replace")
        check("K: setFollowup drives untouched getMode (queue/steer) and rejects invalid followup as 400",
              k_initial == {"mode": "steer", "explicit": False}
              and k_set_q == {"followup": "queue"} and k_after_q == {"mode": "queue", "explicit": False}
              and k_set_s == {"followup": "steer"} and k_after_s == {"mode": "steer", "explicit": False}
              and bad_fu_code == 400 and "rpc.invalid_input" in bad_fu_body,
              f"initial={k_initial} q={k_after_q} s={k_after_s} badStatus={bad_fu_code}")

        # L: Global follow-up = queue. Desktop sends delivery=queue on Enter and delivery=steer on
        # Ctrl+Enter while busy. Every mode keeps its meaning and never inverts.
        rpc("setFollowup", {"followup": "queue"})

        # L0: untouched session stays native while global is queue
        sidL0 = new_session("L0"); sids.append(sidL0)
        http("POST", f"/api/session/{sidL0}/prompt", {"text": "CMD_SLEEP_TOOL", "delivery": "steer"})
        time.sleep(2.5)
        l0_enter = http("POST", f"/api/session/{sidL0}/prompt", {"text": "L0 enter", "delivery": "queue"}).get("delivery")
        l0_ctrl = http("POST", f"/api/session/{sidL0}/prompt", {"text": "L0 ctrl", "delivery": "steer"}).get("delivery")
        check("L0: global=queue untouched session keeps native delivery (Enter queue, Ctrl steer)",
              l0_enter == "queue" and l0_ctrl == "steer",
              f"enter(queue)->{l0_enter} ctrl(steer)->{l0_ctrl}")

        # L1: explicit Interrupt + plain Enter (delivery=queue) interrupts and drops partial AI output
        sidL1 = new_session("L1"); sids.append(sidL1)
        rpc("setMode", {"sessionID": sidL1, "mode": "interrupt"})
        i_l1 = wire_count()
        http("POST", f"/api/session/{sidL1}/prompt", {"text": "CMD_SLOW_STORY write dragons", "delivery": "steer"})
        time.sleep(2.0)
        t0 = time.time()
        l1_resp = http("POST", f"/api/session/{sidL1}/prompt", {"text": "CMD_PINEAPPLE stop now", "delivery": "queue"})
        t_l1 = time.time() - t0
        wl1 = wait_wire(i_l1, "CMD_PINEAPPLE")
        l1_msgs = wl1["messages"] if wl1 else []
        l1_str = json.dumps(l1_msgs, ensure_ascii=False)
        ok_pair_l1, pair_l1 = pairing_ok(l1_msgs)
        check("L1: global=queue Interrupt Enter (delivery=queue) interrupts and drops partial story from wire",
              wl1 is not None and t_l1 < 5 and l1_resp.get("delivery") == "steer"
              and "DRAGON_HALF_TOKEN" not in l1_str and non_sys_roles(l1_msgs) == ["user", "user"] and ok_pair_l1,
              f"delivery={l1_resp.get('delivery')} adm={t_l1:.2f}s roles={non_sys_roles(l1_msgs)} leaked={'DRAGON_HALF_TOKEN' in l1_str} pair={pair_l1}")

        # L2: explicit Interrupt + Ctrl+Enter (delivery=steer) steers once without interrupt/discard
        sidL2 = new_session("L2"); sids.append(sidL2)
        rpc("setMode", {"sessionID": sidL2, "mode": "interrupt"})
        http("POST", f"/api/session/{sidL2}/prompt", {"text": "CMD_FOREST write long forest story", "delivery": "steer"})
        time.sleep(2.0)
        t_ctrl2 = time.time()
        l2_resp = http("POST", f"/api/session/{sidL2}/prompt", {"text": "CMD_MENTION_RED add red", "delivery": "steer"})
        l2_wire = None
        for _ in range(200):
            for c in wire_calls_since(0):
                if c["ts"] >= t_ctrl2 - 1 and "CMD_MENTION_RED" in c["last_user"]:
                    l2_wire = c
            if l2_wire:
                break
            time.sleep(0.1)
        time.sleep(1)
        l2_ctx = http("GET", f"/api/session/{sidL2}/context")
        l2_aborted = [m for m in l2_ctx if m.get("type") == "assistant" and m.get("error")]
        l2_str = json.dumps(l2_wire["messages"], ensure_ascii=False) if l2_wire else ""
        l2_pair = pairing_ok(l2_wire["messages"])[0] if l2_wire else False
        check("L2: global=queue Interrupt Ctrl+Enter (delivery=steer) steers once without interrupt, keeps story",
              l2_resp.get("delivery") == "steer" and not l2_aborted and l2_wire is not None
              and "FOREST_HALF_TOKEN" in l2_str and l2_pair
              and rpc("getMode", {"sessionID": sidL2}) == {"mode": "interrupt", "explicit": True},
              f"delivery={l2_resp.get('delivery')} aborted={len(l2_aborted)} storyKept={'FOREST_HALF_TOKEN' in l2_str} pair={l2_pair}")

        # L3: Queue mode with global=queue: Enter(queue)->queue, Ctrl(steer)->steer
        sidL3 = new_session("L3"); sids.append(sidL3)
        rpc("setMode", {"sessionID": sidL3, "mode": "queue"})
        http("POST", f"/api/session/{sidL3}/prompt", {"text": "CMD_SLEEP_TOOL", "delivery": "steer"})
        time.sleep(2.5)
        l3_enter = http("POST", f"/api/session/{sidL3}/prompt", {"text": "L3 enter", "delivery": "queue"}).get("delivery")
        l3_ctrl = http("POST", f"/api/session/{sidL3}/prompt", {"text": "L3 ctrl", "delivery": "steer"}).get("delivery")
        l3_mode = rpc("getMode", {"sessionID": sidL3})
        check("L3: global=queue Queue mode keeps Enter queue and Ctrl+Enter steer once",
              l3_enter == "queue" and l3_ctrl == "steer" and l3_mode == {"mode": "queue", "explicit": True},
              f"enter(queue)->{l3_enter} ctrl(steer)->{l3_ctrl} mode={l3_mode}")

        # L4: Steer mode with global=queue: Enter(queue)->steer, Ctrl(steer)->queue
        sidL4 = new_session("L4"); sids.append(sidL4)
        rpc("setMode", {"sessionID": sidL4, "mode": "steer"})
        http("POST", f"/api/session/{sidL4}/prompt", {"text": "CMD_SLEEP_TOOL", "delivery": "steer"})
        time.sleep(2.5)
        l4_enter = http("POST", f"/api/session/{sidL4}/prompt", {"text": "L4 enter", "delivery": "queue"}).get("delivery")
        l4_ctrl = http("POST", f"/api/session/{sidL4}/prompt", {"text": "L4 ctrl", "delivery": "steer"}).get("delivery")
        l4_mode = rpc("getMode", {"sessionID": sidL4})
        check("L4: global=queue Steer mode keeps Enter steer and Ctrl+Enter queue once",
              l4_enter == "steer" and l4_ctrl == "queue" and l4_mode == {"mode": "steer", "explicit": True},
              f"enter(queue)->{l4_enter} ctrl(steer)->{l4_ctrl} mode={l4_mode}")

        # M: explicit picks stay pinned when global changes; untouched + new sessions follow global
        rpc("setFollowup", {"followup": "steer"})
        sidM1 = new_session("M_untouched"); sids.append(sidM1)
        sidM2 = new_session("M_pinned"); sids.append(sidM2)
        rpc("setMode", {"sessionID": sidM2, "mode": "steer"})
        m1_s = rpc("getMode", {"sessionID": sidM1})
        m2_s = rpc("getMode", {"sessionID": sidM2})
        rpc("setFollowup", {"followup": "queue"})
        sidM3 = new_session("M_new"); sids.append(sidM3)
        m1_q = rpc("getMode", {"sessionID": sidM1})
        m2_q = rpc("getMode", {"sessionID": sidM2})
        m3_q = rpc("getMode", {"sessionID": sidM3})
        rpc("setFollowup", {"followup": "steer"})
        m1_s2 = rpc("getMode", {"sessionID": sidM1})
        m2_s2 = rpc("getMode", {"sessionID": sidM2})
        check("M: explicit pick stays pinned across global changes; untouched and new sessions follow global",
              m1_s == {"mode": "steer", "explicit": False} and m2_s == {"mode": "steer", "explicit": True}
              and m1_q == {"mode": "queue", "explicit": False} and m2_q == {"mode": "steer", "explicit": True}
              and m3_q == {"mode": "queue", "explicit": False}
              and m1_s2 == {"mode": "steer", "explicit": False} and m2_s2 == {"mode": "steer", "explicit": True},
              f"steer: M1={m1_s} M2={m2_s}; queue: M1={m1_q} M2={m2_q} M3new={m3_q}; back: M1={m1_s2} M2={m2_s2}")

        # N: global followup persists across server restart (KV); restore steer at the end
        rpc("setFollowup", {"followup": "queue"})
        stop_server()
        start_server()
        n_untouched = rpc("getMode", {"sessionID": sidM1})
        n_pinned = rpc("getMode", {"sessionID": sidM2})
        n_restore = rpc("setFollowup", {"followup": "steer"})
        n_after = rpc("getMode", {"sessionID": sidM1})
        check("N: global followup persists across server restart and restores to steer",
              n_untouched == {"mode": "queue", "explicit": False} and n_pinned == {"mode": "steer", "explicit": True}
              and n_restore == {"followup": "steer"} and n_after == {"mode": "steer", "explicit": False},
              f"afterRestart untouched={n_untouched} pinned={n_pinned} restored={n_after}")
    finally:
        for sid in sids:
            try:
                http("POST", f"/api/session/{sid}/interrupt?resume=false", {}, timeout=4, directory=ws)
            except Exception:
                pass
        time.sleep(0.5)
        for sid in sids:
            try:
                http("DELETE", f"/api/session/{sid}", timeout=6, directory=ws)
            except Exception:
                pass
        stop_server()
        mock_srv.shutdown()
        remove_tree(lab)
        print("lab dir removed:", not lab.exists())

        # Verify the test run left no residue in the user's shared global DB
        if SHARED_DB.exists():
            con = sqlite3.connect("file:" + str(SHARED_DB).replace("\\", "/") + "?mode=ro&immutable=1", uri=True)
            shared_kv_after = {r[0] for r in con.execute("SELECT key FROM kv WHERE key LIKE ?", (kv_prefix,))}
            s_cnt = 0
            for sid in sids:
                s_cnt += con.execute("SELECT COUNT(*) FROM session WHERE id = ?", (sid,)).fetchone()[0]
            con.close()
            leaked_kv = sorted(k for k in shared_kv_after if any(sid in k for sid in sids))
            new_snaps = snapshot_dirs() - snap_before
            print(
                f"shared residue check: plugin kv rows before={len(shared_kv_before)} after={len(shared_kv_after)} "
                f"new={len(shared_kv_after - shared_kv_before)} referencing test sessions={len(leaked_kv)} (want 0), "
                f"test sessions={s_cnt} (want 0), new snapshot dirs={len(new_snaps)} (want 0)"
            )
            results.append(not leaked_kv and s_cnt == 0 and not new_snaps)

    print(f"SUMMARY: {sum(results)}/{len(results)} passed")
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
