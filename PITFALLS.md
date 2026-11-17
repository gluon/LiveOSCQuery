# Pitfalls met on this project

Each one with what made it invisible and the dated case that revealed it.

| Pitfall | What made it invisible | Case |
| :- | :- | :- |
| Live hands out a fresh wrapper object per access to a Live object: `app.model.root.obj is song` is False while both `_live_ptr` are equal. Identity of a Live object is its `_live_ptr`, never `is` | an `is` test reads as the obvious way to ask "is the model built on the current document", and it answers False, which looks like a confirmed cause | 2026-11-17, diagnosing the cold start: a check built on `is` would have reported a stale `Song` that was not stale |
| `tools/live.py exec '<code>'` must take the code **before** the options: `argument` is `nargs="?"`, and argparse leaves a positional that follows an option unrecognized | the script printed the probe's answer into a JSON field nobody reads first, and the dry run skipped the probe because Live was not running | 2026-11-17, the cold-start check ran six times with its diagnosis step silently lost |
| A test fixture that passes a value Live's model never passes (a tuple where `app/lom.py` passes a bare value) is dropped by `Shape.coerce` and the test still passes, comparing two trees that both lack every VALUE | both sides of the comparison were built from the same empty values, so the equality held | 2026-11-17, `tests/test_tree_json.py` had never compared a single VALUE |
| A dry run with the host absent checks less than it appears to: every step that needs the host is skipped, and a bug in one of them survives the dry run | the dry run printed only successes, with no line saying what it had not been able to check | 2026-11-17, the probe's argument order |
