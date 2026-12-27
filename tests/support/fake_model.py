"""Stand-in model for tests: replies with canned files, one per round.

Usage: fake_model.py DIR  -- reads the conversation on stdin, counts the
assistant turns so far and prints DIR/reply<N>.txt (the last one repeats).
The prompt is saved to DIR/prompt<N>.txt so tests can inspect it.
"""

import sys
from pathlib import Path

directory = Path(sys.argv[1])
conversation = sys.stdin.read()
round_number = conversation.count("### assistant\n") + 1
(directory / f"prompt{round_number}.txt").write_text(conversation, encoding="utf-8")
replies = sorted(directory.glob("reply*.txt"))
chosen = directory / f"reply{round_number}.txt"
if not chosen.exists():
    chosen = replies[-1]
sys.stdout.write(chosen.read_text(encoding="utf-8"))
