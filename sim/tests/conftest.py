"""Shared by the add8 view suites: `klt extract` replaced, and the command its committed output names."""

import json
import re
import subprocess
from pathlib import Path

import pytest


class FakeKlt:
    """Stands in for `subprocess.run`. Records each call and answers as klt would.

    Set ``returncode``, ``stdout`` or ``stderr`` before the call under test. Like klt,
    a run that exits 0 writes the netlist at ``-o``, relative to ``cwd``.
    """
    returncode = 0
    #: Not canonical JSON: the report is kept byte for byte.
    stdout = '{"status": "extracted",\n   "netlist_sha256": "00"}\n\n'
    stderr = ""
    netlist = ".GLOBAL vsubs\n.SUBCKT c A VSS\n.ENDS c\n"

    def __init__(self):
        self.calls = []

    def run(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        if not self.returncode:
            (Path(kwargs["cwd"]) / argv[argv.index("-o") + 1]).write_text(self.netlist)
        return subprocess.CompletedProcess(argv, self.returncode, self.stdout, self.stderr)


@pytest.fixture
def klt_extract(monkeypatch):
    klt = FakeKlt()
    monkeypatch.setattr(subprocess, "run", klt.run)
    return klt


@pytest.fixture
def committed_command():
    """The `klt extract` argv that a committed report and its netlist record as their own.

    The input and output paths are the ones klt wrote in the report, and the pins are
    the ports of the netlist's subcircuit, in its order. ``tie`` is the view's
    substrate flag, which the report does not spell.
    """
    def command(view_dir: Path, name: str, tie: list[str], pdk_root: str) -> list[str]:
        report = json.loads((view_dir / f"{name}.extract.json").read_text())
        ports = re.search(rf"^\.SUBCKT {name} (.+)$", (view_dir / f"{name}.spice").read_text(), re.MULTILINE)[1]
        return ["klt", "extract", report["file"]["path"], "--deck", report["deck"], "--parasitics", *tie,
                "--pins", ",".join(ports.split()), "--top", report["top"], "--pdk", "sg13g2",
                "--pdk-root", pdk_root, "-o", report["netlist_path"]["path"], "--format", "json"]
    return command
