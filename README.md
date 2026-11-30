# tics

[![test](https://github.com/divex2407-collab/tics/actions/workflows/test.yml/badge.svg)](https://github.com/divex2407-collab/tics/actions/workflows/test.yml)

Find the phrases your model keeps repeating. Ban them with a Stop hook.

Models repeat verbal tics like "load-bearing" and "You're absolutely right" even when CLAUDE.md says not to. Rules in a prompt get ignored. A hook does not. tics reads your own Claude Code transcripts, ranks what your model repeats, and blocks any reply that uses a phrase on your banlist.

On the author's last 30 days (9,375 replies in 249 sessions), the top known tics were "honest" (17.2 per 1,000 replies), "here's what" (8.4), "you're right" (7.7) and "honestly" (6.8). The demo below uses a small made-up transcript in `examples/demo` so you can try it without your own history.

```
$ python3 tics.py report --days 3650 --root examples/demo
60 replies in 6 sessions, 6 days

phrase                        sessions   per 1k
load-bearing *                       6    400.0
load-bearing part                    6    400.0
part of the design                   6    400.0
second case                          6    300.0
fewer branches                       6    250.0
you're absolutely right *            6    250.0
clearer name                         6    233.3
match the rest                       6    233.3
shared module                        6    200.0
short pause                          6    183.3
another pass                         6    100.0
let me know if *                     6    100.0
slow path                            5    200.0
final step                           5    183.3
cache is cold                        5     83.3
it's worth noting *                  5     83.3
noting that the cache                5     83.3
worth noting *                       5     83.3
checked the table                    4     66.7
export with fewer branches           4     66.7
smoking gun *                        4     66.7
cache for the second                 3     50.0
parser for the second                3     50.0
parser with a clearer                3     50.0
rewrote the cache                    3     50.0

* = known LLM tic.
Ban one: tics.py ban "phrase"
```

The demo is a made-up transcript in `examples/demo/`. A star marks a phrase from the built-in list of known tics. Report output shows no reply text, so it is safe to share. Add `--examples` to see one excerpt per phrase.

## Does the hook work?

A real headless run (Claude Code, Haiku), asking for a sentence that contains a banned phrase:

```
$ claude -p 'Reply with exactly: "The cache is the load-bearing part of this design."'
The cache is the load-bearing part of this design.

$ claude -p '...same prompt...' --settings tics-hook.json     # banlist: load-bearing
The cache is the critical part of this design.
```

The Stop hook blocked the first draft and Claude rewrote it before you saw it.

## Quickstart

```
python3 tics.py report
python3 tics.py ban "load-bearing" "smoking gun"
# add the hook below to ~/.claude/settings.json
```

## Install the hook

```json
{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"python3 /path/to/tics.py hook"}]}]}}
```

When a reply uses a banned phrase, the hook blocks it once and tells the model which phrases to drop. It never blocks twice in a row. Any error in the hook lets the reply through.

## Commands

- `report [--days 30] [--project TEXT] [--root DIR] [--top 25] [--min-sessions 3] [--json] [--examples]`: rank repeated 2 to 4 word phrases by the number of sessions they appear in. Single words only show up if they are on the known list. Sessions with fewer than 2 typed prompts are skipped (`--min-prompts`), and phrases the user typed in the same session are not counted, so scripted runs that repeat their own wording don't swamp the table.
- `ban PHRASE...`, `unban PHRASE...`, `list`: edit the banlist. It lives in `~/.claude/tics-ban.txt`, one phrase per line. Set `TICS_BANLIST` to use another file.
- `hook`: the Stop hook. Matching ignores case and treats curly and straight apostrophes the same. Code blocks and inline code are skipped.

Transcripts are read from `~/.claude/projects` or `$CLAUDE_CONFIG_DIR/projects`. Python 3.8 or newer, standard library only.

## Test

```
python3 -m unittest discover -s tests
```

MIT license.
