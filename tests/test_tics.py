import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tics


def write_root(replies_per_session):
    """replies_per_session: list of lists of reply strings. Returns the root dir."""
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "proj"))
    for i, replies in enumerate(replies_per_session):
        with open(os.path.join(root, "proj", "s%d.jsonl" % i), "w") as f:
            for r in replies + [None]:  # two typed prompts per session so the scripted-run filter keeps it
                f.write(json.dumps({"type": "user", "message": {"content": "next please"}}) + "\n")
                if r is None:
                    break
                f.write(json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:00Z",
                                    "message": {"content": [{"type": "text", "text": r}]}}) + "\n")
    return root


def run(argv, stdin=""):
    out = io.StringIO()
    with mock.patch("sys.stdin", io.StringIO(stdin)), redirect_stdout(out):
        tics.main(argv)
    return out.getvalue()


def report(sessions, *extra):
    return json.loads(run(["report", "--days", "3650", "--root", write_root(sessions), "--json", *extra]))


class Report(unittest.TestCase):
    def test_planted_tic_outranks_common_words(self):
        s = [["That is the quiet hinge of it. We moved on to the build.", "Done with the other part."] for _ in range(5)]
        s += [["The quiet hinge matters here."], ["Plain reply number two."]]
        names = [r["phrase"] for r in report(s)["phrases"]]
        self.assertEqual(names[0], "quiet hinge")
        self.assertNotIn("of the", names)

    def test_stopword_phrases_excluded(self):
        s = [["It is in the end of the day and we are on it."]] * 4
        for r in report(s)["phrases"]:
            w = r["phrase"].split()
            self.assertFalse(w[0] in tics.STOP or w[-1] in tics.STOP, r["phrase"])

    def test_code_ignored(self):
        s = [["Run this:\n```\nzebra crossing here\n```\nand `purple monkey` too, see https://x.test/orange_cat or src/ghost_town.py"]] * 4
        text = json.dumps(report(s))
        for w in ("zebra", "purple", "orange", "ghost"):
            self.assertNotIn(w, text)

    def test_known_flagged_even_when_rare(self):
        d = report([["Honestly, that is the smoking gun."], ["Nothing here."]])
        known = {r["phrase"] for r in d["phrases"] if r["known"]}
        self.assertTrue({"smoking gun", "honestly"} <= known)

    def test_json_shape_and_counts(self):
        d = report([["a b c"], ["d e f"]])
        self.assertEqual({"replies", "sessions", "days", "phrases"}, set(d))
        self.assertEqual((d["replies"], d["sessions"], d["days"]), (2, 2, 1))

    def test_text_output_hides_excerpts_unless_asked(self):
        root = write_root([["Honestly, secretcode remains."]])
        base = ["report", "--days", "3650", "--root", root]
        self.assertNotIn("secretcode", run(base))
        self.assertIn("secretcode", run(base + ["--examples"]))
        self.assertIn("Ban one: tics.py ban", run(base))


class Hook(unittest.TestCase):
    def setUp(self):
        self.ban = os.path.join(tempfile.mkdtemp(), "ban.txt")
        with open(self.ban, "w") as f:
            f.write("load-bearing\nyou're absolutely right\n")
        p = mock.patch.dict(os.environ, {"TICS_BANLIST": self.ban})
        p.start()
        self.addCleanup(p.stop)

    def hook(self, payload):
        return run(["hook"], payload if isinstance(payload, str) else json.dumps(payload))

    def test_blocks_banned(self):
        out = json.loads(self.hook({"last_assistant_message": "That is the Load-Bearing part."}))
        self.assertEqual(out["decision"], "block")
        self.assertIn('"load-bearing"', out["reason"])

    def test_curly_apostrophe(self):
        out = self.hook({"last_assistant_message": "You’re absolutely right."})
        self.assertEqual(json.loads(out)["decision"], "block")

    def test_clean_reply_passes(self):
        self.assertEqual(self.hook({"last_assistant_message": "All good."}), "")

    def test_stop_hook_active_exits_silently(self):
        self.assertEqual(self.hook({"stop_hook_active": True, "last_assistant_message": "load-bearing"}), "")

    def test_malformed_stdin(self):
        self.assertEqual(self.hook("garbage"), "")

    def test_banned_inside_code_fence_passes(self):
        self.assertEqual(self.hook({"last_assistant_message": "Here:\n```\nload-bearing\n```\nand `load-bearing`"}), "")

    def test_word_boundary(self):
        self.assertEqual(self.hook({"last_assistant_message": "A load-bearingly odd word."}), "")

    def test_reads_transcript_after_last_user_message(self):
        t = os.path.join(tempfile.mkdtemp(), "t.jsonl")
        msg = lambda role, c: json.dumps({"type": role, "message": {"content": c}}) + "\n"
        with open(t, "w") as f:
            f.write(msg("assistant", [{"type": "text", "text": "load-bearing, old reply"}]) + msg("user", "next question")
                    + msg("assistant", [{"type": "text", "text": "this is load-bearing"}]))
        self.assertEqual(json.loads(self.hook({"transcript_path": t}))["decision"], "block")


class Banlist(unittest.TestCase):
    def test_roundtrip(self):
        path = os.path.join(tempfile.mkdtemp(), "sub", "ban.txt")
        with mock.patch.dict(os.environ, {"TICS_BANLIST": path}):
            self.assertEqual(run(["list"]).strip(), "")
            run(["ban", "smoking gun", "delve", "Delve"])
            self.assertEqual(run(["list"]).split("\n")[:2], ["smoking gun", "delve"])
            run(["unban", "SMOKING GUN"])
            self.assertEqual(run(["list"]).strip(), "delve")



class Filters(unittest.TestCase):
    def test_scripted_and_echoed_phrases_dropped(self):
        root = tempfile.mkdtemp(); os.makedirs(os.path.join(root, "p"))
        for i in range(4):
            with open(os.path.join(root, "p", "s%d.jsonl" % i), "w") as f:
                rows = [("user", "report printed stop"), ("assistant", "relay printed stop, quiet hold")]
                if i % 2:  # second typed prompt: an interactive session
                    rows += [("user", "ok"), ("assistant", "honestly fine, quiet hold")]
                for t, c in rows:
                    f.write(json.dumps({"type": t, "timestamp": "2026-01-01T00:00:00Z", "message": {"content": c}}) + "\n")
        n, m, d, rows, _ = tics.analyze(tics.transcripts(3650, None, root), 1)
        names = {r["phrase"] for r in rows}
        self.assertEqual(m, 2)  # one-prompt sessions skipped
        self.assertNotIn("printed stop", names)  # echoed from the prompt
        self.assertIn("quiet hold", names)
        self.assertIn("honestly", names)

if __name__ == "__main__":
    unittest.main()
