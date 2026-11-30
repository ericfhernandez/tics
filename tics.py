#!/usr/bin/env python3
"""tics: find your model's verbal tics in your own Claude Code transcripts, and ban them with a Stop hook."""
import argparse, glob, json, os, re, sys, time
from collections import Counter

STOP = set("""a about above after again all also am an and any are aren't as at be because been before being below between both
but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each few for from further had
hadn't has hasn't have haven't having he her here hers him his how i i'd i'll i'm i've if in into is isn't it it's its just
let let's like me more most my no nor not now of off on once only or other our out over own same she should so some such
than that that's the their them then there there's these they this those through to too under until up us very was wasn't
we we'll we're we've were what when where which while who whom why will with won't would you you'd you'll you're you've
your yours one two get got make use used using need needs want new""".split())

KNOWN = """load-bearing|you're absolutely right|great question|smoking gun|belt and suspenders|it's worth noting|the key insight
here's the thing|delve|seamless|seamlessly|robust|let me know if|i hope this helps|happy to help|perfect!|honest|honestly
genuinely|crucial|comprehensive|you're right|great catch|good catch|excellent question|that's a great point|i apologize
certainly!|absolutely!|let's dive in|dive into|deep dive|it's important to note|worth noting|at the end of the day
the real issue|the real problem|the root cause|here's what|here's why|in essence|essentially|fundamentally|leverage
streamline|elevate|unlock|game-changer|game changer|tapestry|testament to|navigate the|landscape|moving forward
rock solid|battle-tested|bulletproof|surgical|surgically|clean and simple|the cleanest|elegant|nuanced|straightforward
without further ado|to be clear|to be honest|candidly|i should note|key takeaway|the bottom line|the short version|tl;dr""".replace("\n", "|").split("|")

FENCE = re.compile(r"```.*?(?:```|$)", re.S)
INLINE = re.compile(r"`[^`\n]*`")
URL = re.compile(r"\w+://\S+|www\.\S+")
PATH = re.compile(r"(?<!\w)~?\.{0,2}/[\w.\-/@]+|\b[\w\-]+(?:/[\w.\-]+)+|\b[\w\-]+\.(?:py|js|ts|tsx|md|json|txt|sh|yml|yaml|jsonl|html|css)\b")
NUM = re.compile(r"\b\d[\d.,:%]*\w*")


def norm(t):
    return t.replace("’", "'").replace("‘", "'").lower()


def clean(t, deep=True):
    t = INLINE.sub(" ", FENCE.sub(" ", t))
    return norm(NUM.sub(" ", PATH.sub(" ", URL.sub(" ", t))) if deep else t)


def transcripts(days, project, root=None):
    root = root or os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "projects")
    cutoff = time.time() - days * 86400
    return sorted(f for f in glob.glob(os.path.join(root, "*", "*.jsonl"))
                  if (not project or project in os.path.basename(os.path.dirname(f))) and os.path.getmtime(f) >= cutoff)


def entries(path):
    with open(path, errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and isinstance(e.get("message"), dict):
                yield e


def blocks(e):
    c = e["message"].get("content")
    return [{"type": "text", "text": c}] if isinstance(c, str) else [b for b in c or [] if isinstance(b, dict)]


def reply_text(e):
    return "\n".join(b.get("text") or "" for b in blocks(e) if b.get("type") == "text")


def pat(phrase):
    return re.compile(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in norm(phrase).split()) + r"(?!\w)")


def ngrams(text):
    out = set()
    for seg in re.split(r"[.!?;:,()\[\]\n\"—–]+", text):
        w = re.findall(r"[a-z]+(?:['-][a-z]+)*", seg)
        for i in range(len(w)):
            if w[i] in STOP:
                continue
            for n in range(2, 5):  # one-word tics come from KNOWN: lone words are mostly topic words
                if i + n > len(w):
                    break
                if w[i + n - 1] not in STOP:
                    out.add(" ".join(w[i:i + n]))
    return out


def analyze(files, min_sessions, want_text=False, min_prompts=2):
    known = {k: pat(k) for k in KNOWN}
    sess, reps, days, texts = Counter(), Counter(), set(), []
    n_rep = n_sess = 0
    for f in files:
        seen, hit, echo, prompts, reps_here = Counter(), 0, set(), 0, 0
        for e in entries(f):
            if e.get("type") == "user":  # words the user (or a scripted prompt) fed in are not the model's tics
                u = clean(reply_text(e))
                echo |= ngrams(u)
                prompts += bool(u.strip())
            if e.get("type") != "assistant":
                continue
            t = clean(reply_text(e))
            if not t.strip():
                continue
            reps_here += 1
            hit = 1
            days.add((e.get("timestamp") or "")[:10])
            if want_text:
                texts.append(t)
            for g in ngrams(t) | {k for k, p in known.items() if p.search(t)}:
                seen[g] += 1
        if prompts < min_prompts:  # one-prompt sessions are mostly scripts repeating their own wording
            continue
        n_rep += reps_here
        n_sess += hit
        for g, c in seen.items():
            if g in echo and g not in known:
                continue
            sess[g] += 1
            reps[g] += c
    rows = [{"phrase": g, "sessions": s, "per_1k": round(1000 * reps[g] / max(n_rep, 1), 1), "known": g in known}
            for g, s in sess.items() if s >= min_sessions or g in known]
    rows.sort(key=lambda r: (-r["sessions"], -r["per_1k"], r["phrase"]))
    return n_rep, n_sess, len(days - {""}), rows, texts


def prune(rows, top):
    """Drop a phrase when a longer kept phrase contains it with nearly the same session count."""
    n = max(top * 8, 200)
    head = rows[:n] + [r for r in rows[n:] if r["known"]]
    kept = [r for r in head if r["known"] or not any(
        r is not q and len(q["phrase"]) > len(r["phrase"]) and (" " + r["phrase"] + " ") in (" " + q["phrase"] + " ")
        and q["sessions"] >= 0.8 * r["sessions"] for q in head)]
    return kept[:top] + [r for r in kept[top:] if r["known"]]


def cmd_report(a):
    files = transcripts(a.days, a.project, a.root)
    n, m, d, rows, texts = analyze(files, a.min_sessions, a.examples, a.min_prompts)
    rows = prune(rows, a.top)
    if a.examples:
        for r in rows:
            p = pat(r["phrase"])
            r["example"] = next((t[max(0, x.start() - 40):x.end() + 40].strip() for t in texts for x in [p.search(t)] if x), "")
    if a.json:
        print(json.dumps({"replies": n, "sessions": m, "days": d, "phrases": rows}, indent=2))
        return
    print("%d replies in %d sessions, %d days\n" % (n, m, d))
    w = max([len(r["phrase"]) for r in rows] + [6])
    print("%-*s  %8s  %7s" % (w + 2, "phrase", "sessions", "per 1k"))
    for r in rows:
        print("%-*s  %8d  %7.1f%s" % (w + 2, r["phrase"] + (" *" if r["known"] else ""), r["sessions"], r["per_1k"],
                                       ("\n    ..." + r["example"] + "...") if a.examples and r.get("example") else ""))
    print("\n* = known LLM tic.\nBan one: tics.py ban \"phrase\"")


def banfile():
    return os.environ.get("TICS_BANLIST") or os.path.expanduser("~/.claude/tics-ban.txt")


def banned():
    try:
        with open(banfile()) as fh:
            return [x.strip() for x in fh if x.strip() and not x.startswith("#")]
    except OSError:
        return []


def save(items):
    os.makedirs(os.path.dirname(os.path.abspath(banfile())), exist_ok=True)
    with open(banfile(), "w") as fh:
        fh.write("".join(x + "\n" for x in items))


def cmd_ban(a):
    items = banned()
    for p in a.phrases:
        if norm(p) not in map(norm, items):
            items.append(p.strip())
    save(items)


def cmd_unban(a):
    drop = {norm(p.strip()) for p in a.phrases}
    save([x for x in banned() if norm(x) not in drop])


def cmd_list(a):
    print("\n".join(banned()))


def last_reply(path):
    texts = []
    for e in entries(path):
        if e.get("type") == "user" and not e.get("isMeta") and any(b.get("type") != "tool_result" for b in blocks(e)):
            texts = []
        elif e.get("type") == "assistant":
            texts.append(reply_text(e))
    return "\n".join(texts)


def cmd_hook(a):
    try:
        p = json.loads(sys.stdin.read())
        if p.get("stop_hook_active"):
            return
        text = p.get("last_assistant_message")
        text = clean(text if isinstance(text, str) else last_reply(p["transcript_path"]), deep=False)
        hits = [b for b in banned() if pat(b).search(text)]
        if hits:
            print(json.dumps({"decision": "block", "reason": "Your last reply used: %s. Rewrite the reply without these phrases. "
                              "Keep everything else the same." % ", ".join('"%s"' % h for h in hits)}))
    except Exception:
        pass  # fail open: a broken hook must never trap the session


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tics", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report", help="rank repeated phrases in your assistant replies")
    r.add_argument("--days", type=int, default=30)
    r.add_argument("--project", help="only project dirs containing this text")
    r.add_argument("--root", help="transcripts dir (default ~/.claude/projects)")
    r.add_argument("--top", type=int, default=25)
    r.add_argument("--min-sessions", type=int, default=3)
    r.add_argument("--min-prompts", type=int, default=2, help="skip sessions with fewer typed prompts (scripted runs)")
    r.add_argument("--json", action="store_true")
    r.add_argument("--examples", action="store_true", help="show a short excerpt per phrase (private data)")
    r.set_defaults(f=cmd_report)
    for name, f in (("ban", cmd_ban), ("unban", cmd_unban)):
        s = sub.add_parser(name)
        s.add_argument("phrases", nargs="+", metavar="PHRASE")
        s.set_defaults(f=f)
    sub.add_parser("list").set_defaults(f=cmd_list)
    sub.add_parser("hook", help="Claude Code Stop hook").set_defaults(f=cmd_hook)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    try:
        main()
    except (BrokenPipeError, KeyboardInterrupt):
        pass
