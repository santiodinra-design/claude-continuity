"""End-to-end tests for continuity.py in an isolated HOME / state / vault. Run: python3 test_continuity.py <script>"""
import json, os, re, subprocess, sys, tempfile, importlib.util
from pathlib import Path

SCRIPT = sys.argv[1]
T = Path(tempfile.mkdtemp())
HOME = T / "home"; VAULT = T / "vault"; PROJ = T / "proj"
for d in (HOME / ".claude/projects", VAULT / ".obsidian", PROJ): d.mkdir(parents=True)
ENV = dict(os.environ, HOME=str(HOME), CONTINUITY_STATE=str(T / "state"), CONTINUITY_CONF=str(T / "conf"))
ENV.pop("CONTINUITY_TOKENS", None); ENV.pop("CONTINUITY_OFF", None)
TRDIR = HOME / ".claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(PROJ)); TRDIR.mkdir(parents=True)
fails = []


def ok(cond, name, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  -> {extra}" if not cond and extra else ""))
    if not cond: fails.append(name)


def run(*args, stdin=""):
    r = subprocess.run([sys.executable, SCRIPT, *args, "--cwd", str(PROJ)], input=stdin, capture_output=True, text=True, env=ENV)
    return r.stdout.strip(), r.stderr.strip(), r.returncode


def transcript(sid, tokens, title=None, msgs=()):
    f = TRDIR / f"{sid}.jsonl"
    lines = []
    if title: lines.append({"type": "custom-title", "customTitle": title})
    for role, text in msgs: lines.append({"type": role, "message": {"role": role, "content": text}, "timestamp": "t"})
    lines.append({"type": "assistant", "message": {"usage": {"input_tokens": tokens}}})
    f.write_text("\n".join(json.dumps(l) for l in lines) + "\n"); return str(f)


def hook(ev, sid, tokens=None, cmd="ls", prompt="hi", tool="Bash", **kw):
    tr = str(TRDIR / f"{sid}.jsonl")
    if tokens is not None: tr = transcript(sid, tokens, kw.pop("title", None))
    p = {"session_id": sid, "cwd": str(PROJ), "transcript_path": tr, "tool_name": tool,
         "tool_input": {"command": cmd}, "prompt": prompt, **kw}
    out, err, rc = run("hook", ev, stdin=json.dumps(p))
    objs = [json.loads(l) for l in out.splitlines() if l.strip()]
    ok(len(objs) <= 1 and rc == 0, f"hook {ev} {sid}: one JSON object max, rc 0", f"{out!r} {err!r}")
    return objs[0] if objs else None


ctx = lambda o: (o or {}).get("hookSpecificOutput", {}).get("additionalContext", "")

# ---------- regexes
spec = importlib.util.spec_from_file_location("c", SCRIPT); c = importlib.util.module_from_spec(spec); sys.argv = ["x"]; spec.loader.exec_module(c)
for t in ["help me debug this", "plan the architecture", "what are the trade-offs", "find the root cause", "why does it crash on load",
          "architectural review", "debugging session", "we planned this"]:
    ok(bool(c.LITE_RE.search(t)), f"lite yes: {t}")
for t in ["render the planet", "add a plane mesh", "plant trees", "fix typo", "rename var", "explanation"]:
    ok(not c.LITE_RE.search(t), f"lite no: {t}")
for t in ["git commit -m x", "cd a && git commit -am x", "git add . && git commit -m 'y'", "git -C /p commit -m z",
          "git -c user.name=x commit -m z", "(git commit -m q)"]:
    ok(bool(getattr(c, "COMMIT_RE", re.compile(r"\bgit\b[^|;&]*\bcommit\b")).search(t)), f"commit yes: {t}")
for t in ["git log --grep commit", "echo git commit", "git commit-tree abc", "git show commit", "rg 'git commit' file"]:
    ok(not getattr(c, "COMMIT_RE", re.compile(r"\bgit\b[^|;&]*\bcommit\b")).search(t), f"commit no: {t}")

# ---------- unbound behaviour + bind
o = hook("SessionStart", "u0", source="startup"); ok("Token rules" in ctx(o), "SessionStart unbound: rules injected")
out, err, rc = run("note", "show"); ok(rc != 0 and "not bound" in err, "note on unbound project refused")
out, err, rc = run("bind", "--vault", str(T / "nope"), "--folder", "p"); ok(rc != 0, "bind rejects non-vault")
out, err, rc = run("bind", "--vault", str(VAULT), "--folder", "proj notes"); ok(rc == 0 and "bound" in out, "bind ok", err)
PD = VAULT / "proj notes"

# ---------- notes / offload
run("note", "set", "--section", "Changed files", "--text", "a.py")
run("note", "set", "--section", "Changed files", "--append", "--text", "b.py")
run("note", "set", "--section", "Next", "--text", "ship it")
out, err, rc = run("note", "set", "--section", "Objective", "--text", "x"); ok(rc != 0, "note rejects unknown section")
out, err, rc = run("note", "set", "--section", "Next", "--text", "api_key=abcdef123456"); n = (PD / "current-state.md").read_text()
ok("[REDACTED]" in n and "abcdef123456" not in n, "note redacts secrets")
run("note", "set", "--section", "Next", "--text", "ship it")
n = (PD / "current-state.md").read_text(); ok("a.py\nb.py" in n and "ship it" in n, "note set/append", n)
run("offload", "--title", "Render Pipeline", "--text", "Use EEVEE.")
run("offload", "--title", "Render Pipeline", "--text", "Then Cycles.")
d = (PD / "decisions/render-pipeline.md").read_text(); n = (PD / "current-state.md").read_text()
ok(d.count("# Render Pipeline") == 1 and "EEVEE" in d and "Cycles" in d, "offload appends to one decision file")
ok(n.count("[[proj notes/decisions/render-pipeline]]") == 1, "offload links once", n)
ok("a.py" in n and "ship it" in n, "offload keeps other sections")

# ---------- SessionStart variants
o = hook("SessionStart", "s0", source="startup"); ok("Token rules" in ctx(o) and "ship it" in ctx(o), "startup: rules + state note")
o = hook("SessionStart", "s0", source="compact"); ok("Token rules" in ctx(o), "compact: rules re-injected")
o = hook("SessionStart", "s0", source="resume"); ok(o is None, "resume: silent")

# ---------- trigger logic
o = hook("UserPromptSubmit", "a", 103_000); ok(o is None, "103k prompt: nothing")
o = hook("UserPromptSubmit", "a", 120_000, prompt="debug this race condition"); ok("lite" in ctx(o) and "rollover" not in ctx(o), "lite note under limit")
o = hook("PostToolUse", "a", 210_000, cmd="git log --grep commit"); ok(o is None, "210k fake commit: nothing")
o = hook("PostToolUse", "a", 210_000, cmd="git commit -m x"); ok(o is None, "210k real commit mid-turn: deferred, silent")
o = hook("PostToolUse", "a", 260_000); ok(o is None, "260k tool mid-turn: silent")
o = hook("Stop", "a"); ok((o or {}).get("decision") == "block" and "do not skip" in o.get("reason", ""), "Stop: block with at-stop text", o)
o = hook("Stop", "a", stop_hook_active=True); ok(o is None, "Stop again (active): silent")
o = hook("UserPromptSubmit", "a", 262_000); ok("still pending" in ctx(o), "next prompt still over: reminder")
o = hook("UserPromptSubmit", "a", 262_000, prompt="plan it"); ok("still pending" in ctx(o) and "lite" in ctx(o), "reminder + lite in one object")
o = hook("PostToolUse", "a", 90_000); o = hook("UserPromptSubmit", "a", 90_000); ok(o is None, "after compact to 90k: reset, silent")
o = hook("UserPromptSubmit", "b", 255_000); ok("automatic rollover" in ctx(o), "new prompt over limit: immediate rollover")
o = hook("Stop", "b"); ok(o is None, "Stop when already requested: no block")
o = hook("PostToolUse", "c", 260_000); o = hook("UserPromptSubmit", "c", 261_000); ok("automatic rollover" in ctx(o), "deferred + interrupted turn: next prompt rolls over")

# ---------- disabled
run("disable"); o = hook("UserPromptSubmit", "d", 300_000); ok(o is None, "disabled: silent"); run("enable")

# ---------- chain over 4 rollovers
def roll(sid, title, child):
    run("handoff", "--sid", sid, "--title", title, stdin="word " * 160)
    j = json.loads(run("launch", "--sid", sid)[0]); nt = j["desktop_app"]["title"]
    ok(j["rename_self"] == title.replace("\u2721 ", ""), "rename_self = previous title unstarred", (j["rename_self"], title))
    out = run("chain", "--sid", sid, "--child", child)[0]
    o = hook("SessionStart", "S_" + child, source="startup")  # successor starts and claims
    ok(("still wears" in ctx(o)) == ("\u2721" in title), "successor told to unstar previous only when it has a star", ctx(o)[:300])
    return nt, out

transcript("S_root", 1000, "Big Task")
t1, a1 = roll("S_root", "Big Task", "L1")
t2, a2 = roll("S_L1", t1, "L2")
t3, a3 = roll("S_L2", t2, "L3")
t4, a4 = roll("S_L3", t3, "L4")
ok([t1, t2, t3, t4] == ["\u2721 Big Task (1)", "\u2721 Big Task (2)", "\u2721 Big Task (3)", "\u2721 Big Task (4)"], "titles numbered 1-4 with star", [t1, t2, t3, t4])
ok(a1.startswith("ARCHIVE none") and a2.startswith("ARCHIVE none"), "root never archived", [a1, a2])
ok(a3 == "ARCHIVE L1" and a4 == "ARCHIVE L2", "grandparent archived", [a3, a4])
ns = [json.loads((T / "state/sessions" / f"S_L{i}.json").read_text()).get("n") for i in range(1, 5)]
ok(ns == [1, 2, 3, 4], "session state holds rollover number n", ns)

# ---------- idempotency
out = run("handoff", "--sid", "S_L4", "--title", t4, stdin="word " * 160)[0]
ok(run("handoff", "--sid", "S_L4", "--title", t4, stdin="word " * 160)[0].startswith("EXISTS"), "handoff twice: EXISTS")
run("launch", "--sid", "S_L4"); ok("ALREADY_LAUNCHED" in run("launch", "--sid", "S_L4")[0], "launch twice: ALREADY_LAUNCHED")
hook("SessionStart", "S_L5", source="startup"); ok("ALREADY_CLAIMED" in run("launch", "--sid", "S_L4")[0], "launch after claim: ALREADY_CLAIMED")
out, err, rc = run("handoff", "--sid", "S_x", "--title", "t", stdin="too short"); ok(rc != 0, "short handoff rejected")
ok(run("launch", "--sid", "S_nobody")[2] != 0, "launch without handoff refused")

# ---------- denied start_session: typed checkpoint clears stale launch
transcript("S_den", 1000, "Denied")
run("handoff", "--sid", "S_den", "--title", "Denied", stdin="word " * 160); run("launch", "--sid", "S_den")
ok("ALREADY_LAUNCHED" in run("launch", "--sid", "S_den")[0], "launch marked before denial")
run("checkpoint", "--sid", "S_den"); ok('"desktop_app"' in run("launch", "--sid", "S_den")[0], "checkpoint resets launched -> relaunch works")
hook("SessionStart", "S_den2", source="startup"); run("checkpoint", "--sid", "S_den")
ok("ALREADY_CLAIMED" in run("launch", "--sid", "S_den")[0], "checkpoint keeps claimed")

# ---------- transcript archive + checkpoint
transcript("arch", 5000, "Arch Test", [("user", "hello there"), ("assistant", "token=supersecret999 done")])
hook("Stop", "arch")
f = next((PD / "transcripts").glob("arch-test--arch*.md"), None); body = f.read_text() if f else ""
ok("hello there" in body and "supersecret999" not in body, "Stop archives transcript, redacted", body[-200:])
hook("Stop", "arch"); ok((f.read_text() if f else "").count("hello there") == 1, "archive is incremental (no duplicates)")
out = run("checkpoint", "--sid", "arch")[0]; ok("5,000 tokens" in out, "checkpoint finds transcript by sid", out[:80])
out = run("find", "EEVEE")[0]; ok("render-pipeline" in out, "find searches decisions", out)

print(f"\n{len(fails)} failed" + (": " + ", ".join(fails) if fails else ""))
sys.exit(1 if fails else 0)
