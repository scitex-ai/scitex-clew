#!/usr/bin/env python3
"""A two-step pipeline whose runs are real processes, each with its own TZ.

``make.py`` reads ``in.csv`` and writes ``a.json``; ``plot.py`` reads that and
writes ``b.json``. :meth:`Lab.run` executes one of them. With ``old=True`` the
run is recorded exactly as Clew 0.75.1 did: the same rows, stamped with
``datetime.now().isoformat()``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

STEP = """\
import json, sys
import scitex_clew as clew
source, target = {source!r}, {target!r}
with clew.session(script_path=__file__) as run:
    run.record_input(source)
    text = open(source).read()
    open(target, "w").write(json.dumps({{"n": len(text)}}))
    run.record_output(target)
    print("SID", run.session_id)
"""

OLD_STEP = """\
import json, sys, uuid
from datetime import datetime
from pathlib import Path
from scitex_dev.store import ANY_REVISION
from scitex_clew._db import get_db
from scitex_clew._hash import hash_file

script, source, target = (str(Path(p).resolve()) for p in sys.argv[1:4])
sid, db = uuid.uuid4().hex, get_db()

def now():
    return datetime.now().isoformat()

def file_row(path, role):
    db._file_hashes.put(
        {"session_id": sid, "file_path": path, "role": role, "hash": hash_file(path),
         "size_bytes": None, "frozen": False, "host": "old", "recorded_at": now()},
        expected_revision=ANY_REVISION)

db._runs.put(
    {"session_id": sid, "script_path": script, "script_hash": hash_file(script),
     "started_at": now(), "finished_at": None, "status": "running",
     "provenance": "tracked"}, expected_revision=ANY_REVISION)
file_row(source, "input")
Path(target).write_text(json.dumps({"n": len(Path(source).read_text())}))
file_row(target, "output")
db._runs.put(
    {"session_id": sid, "finished_at": now(), "status": "success", "exit_code": 0},
    expected_revision=ANY_REVISION)
db.close()
print("SID", sid)
"""

STEPS = {"make": ("in.csv", "a.json"), "plot": ("a.json", "b.json")}


def summer_time_ends(minutes: float) -> str:
    """A TZ like Berlin's whose summer time ends ``minutes`` from now (ago if < 0).

    The C library applies the change by itself, so a process lives through the
    hour that repeats at any time of the year.
    """
    summer = timezone(timedelta(hours=2))
    end = (datetime.now(timezone.utc) + timedelta(minutes=minutes)).astimezone(summer)
    day = end.timetuple().tm_yday - 1
    return f"CET-1CEST-2,{(day + 180) % 365}/0,{day}/{end:%H:%M:%S}"


class Lab:
    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        (root / "in.csv").write_text("1,2,3\n")
        for name, (source, target) in STEPS.items():
            text = STEP.format(source=source, target=target)
            (root / f"{name}.py").write_text(text)

    def path(self, name: str) -> str:
        return str((self.root / name).resolve())

    def edit(self, name: str) -> None:
        """Change a script so that it still writes the same bytes."""
        script = self.root / f"{name}.py"
        script.write_text(script.read_text() + "# edited\n")

    def run(self, name: str, tz: str, *, old: bool = False, host: str | None = None):
        """Execute a step in the zone ``tz``; returns its session id."""
        env = {**os.environ, "TZ": tz}
        if host:
            env["SCITEX_CLEW_HOST"] = host
        command = [sys.executable, f"{name}.py"]
        if old:
            command = [sys.executable, "-c", OLD_STEP, f"{name}.py", *STEPS[name]]
        done = subprocess.run(
            command, cwd=self.root, env=env, capture_output=True, text=True, timeout=300
        )
        if done.returncode:
            raise RuntimeError(done.stdout + done.stderr)
        (sid,) = [x[4:] for x in done.stdout.splitlines() if x.startswith("SID ")]
        return sid


# EOF
