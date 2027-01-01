#!/usr/bin/env python3
"""Compares the interfaces that STABLE.md promises with tools/stable.txt: `python3 tools/check_stable.py`

Needs build/moroi, build/moroi-server and build/moroi-tui. Each line of the list is one thing that somebody may rely on. A line
that is gone or changed breaks a promise. New lines are fine: add them with `--write`, and look at the difference in Git.
"""

import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "tools/stable.txt"
COMMANDS = [["moroi"], ["moroi", "analyze"], ["moroi", "restore"], ["moroi", "split"], ["moroi", "tracks"], ["moroi", "curves"], ["moroi-server", "serve"], ["moroi-tui"]]
# What programs read as JSON.
JSON = """
moroi.Report moroi.Merge
moroi_cli.Recipe moroi_cli.Notes moroi_cli.Place moroi_cli.FolderReport moroi_cli.FolderFile moroi_cli.Repairs moroi_cli.Rise
moroi_jobs.Order moroi_jobs.Phase moroi_jobs.Status moroi_jobs.Outcome moroi_jobs.Cut moroi_jobs.Shape moroi_jobs.CurveName
moroi_server.Info moroi_server.Received
""".split()
TYPES = """
Analysis Click Corners Curve Error Louder LoudnessTarget Merge NotchQ Piece Reduction ReferenceHz Report Restored RumbleHz Settings
Sides Span Speed Stage Strength Threshold TrackCount Volume
""".split()
FUNCTIONS = """
Error.message Report.is_hissy Settings.preset Settings.set_clicks Settings.shellac Settings.tape Settings.vinyl Sides.named
Strength.named RIAA analyze analyze_mono analyze_samples change_speed curves_78 find_curve find_tracks find_tracks_in
find_tracks_mono frames_at moroi_analyze_json moroi_restore raise_level removed restore restore_mono restore_mono_watched
restore_watched seems_mono
""".split()


def run(*args):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=True).stdout


def options(command):
    name = " ".join(command)
    text = run(f"build/{command[0]}", *command[1:], "--help")
    usage = re.search(r"^Usage: (.*)$", text, re.M)[1]
    # For the arguments without a name, their number and order count.
    lines = [f"command {name}: {len(re.findall(r' <[A-Z]+>', usage.replace('<COMMAND>', '')))} needed, {len(re.findall(r' .[A-Z]+.', usage.replace('[OPTIONS]', '')))} at most"]
    # An option goes on until the next one begins.
    for part in re.split(r"^(?=  +(?:-\w, )?--)", text, flags=re.M)[1:]:
        short, long, value = re.match(r" +(?:(-\w), )?(--[a-z-]+)( <)?", part).groups()
        default = re.search(r"\[default:\s+([^\]]*)\]", part)
        lines.append(f"option {name} {long}" + (f" {short}" if short else "") + (" VALUE" if value else "") + (f" default {default[1]}" if default else ""))
    return lines


def members(symbol):
    """The fields or cases of a type, one for each line."""
    text = "\n".join(line.split(" | ", 1)[-1] for line in run("blood", "show", symbol).splitlines())
    text = re.sub(r"^\s*//.*$", "", text, flags=re.M)
    found = re.search(r"^(?:pub|priv) (struct|enum|type) \w+(.*)", text, re.M | re.S)
    kind, rest = found.groups()
    if kind == "type":
        return [f"{symbol}{' '.join(rest.split())}"]
    inside = rest[rest.index("{") + 1 : rest.rindex("}")]
    # Commas and line ends part them, unless they are within brackets.
    parts, depth = [""], 0
    for c in inside:
        depth += (c in "<([{") - (c in ">)]}")
        if c in ",\n" and depth == 0:
            parts.append("")
        else:
            parts[-1] += c
    return [f"{symbol}.{' '.join(p.split()).removeprefix('pub ')}" for p in parts if p.strip()]


def signatures():
    known = {s["name"]: s["sig"] for s in json.loads(run("blood", "map", "--json", "--sig", "moroi.*"))["sigs"]}
    return [known[f"moroi.{name}"] for name in FUNCTIONS]


def addresses():
    text = (ROOT / "moroi-server/web.blood").read_text()
    return [f"{method.upper()} {path}" for method, path in re.findall(r'b\.add\(\.(\w+), "([^"]+)"', text)]


def errors():
    files = [ROOT / "moroi-server/web.blood", *(p for p in (ROOT / "moroi-jobs").glob("*.blood") if not p.name.endswith("_tests.blood"))]
    # These two are between the server and its worker.
    return {f"error {status} {code}" for f in files for status, code in re.findall(r'refuse\((\d+), "(\w+)"', f.read_text())} - {"error 400 no_job", "error 409 at_work"}


def now():
    with ThreadPoolExecutor(4) as pool:
        types = pool.map(members, dict.fromkeys(JSON + [f"moroi.{t}" for t in TYPES]))
        lines = [line for found in types for line in found]
    for command in COMMANDS:
        lines += options(command)
    lines += [f"curve {line.split()[0]}" for line in run("build/moroi", "curves").splitlines()[1:]]
    return sorted({*lines, *signatures(), *addresses(), *errors()})


def main():
    lines = now()
    if sys.argv[1:] == ["--write"]:
        LIST.write_text("\n".join(lines) + "\n")
        return
    before = LIST.read_text().splitlines()
    gone, new = sorted({*before} - {*lines}), sorted({*lines} - {*before})
    for line in gone:
        print(f"gone  {line}")
    for line in new:
        print(f"new   {line}")
    if gone:
        sys.exit("STABLE.md promises that these stay")
    if new:
        sys.exit("take the new ones into the list: python3 tools/check_stable.py --write")
    print(f"ok  all {len(lines)} promised names, options, fields and addresses are as they were")


main()
