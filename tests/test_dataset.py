"""The bundled dataset reproduces every documented scenario, and the CLI works end to end."""

import json
import subprocess
import sys

from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import gen_data  # noqa: E402

from traceguard.loader import load_file  # noqa: E402
from traceguard.tools import EventStore  # noqa: E402
from traceguard.workflow import investigate  # noqa: E402

DATA = ROOT / "data" / "events.jsonl"


def test_dataset_size_and_scenarios():
    loaded = load_file(DATA)
    assert loaded.total_lines >= 100
    store = EventStore(loaded)
    for (t, o), expected in gen_data.SCENARIOS.items():
        assert investigate(store, t, o).status.value == expected, (t, o)


def test_cli_end_to_end():
    out = subprocess.run(
        [sys.executable, str(ROOT / "run.py"), "--events", str(DATA), "--tenant", "T1", "--order", "O-201",
         "--question", "Was this order paid?"],
        capture_output=True, text=True, check=True,
    )
    result = json.loads(out.stdout)
    assert result["status"] == "PAID"
    assert result["captured_cents"] == 12900 and result["net_paid_cents"] == 12900
    assert set(result) == {"status", "captured_cents", "refunded_cents", "net_paid_cents", "anomalies",
                           "evidence_event_ids", "explanation", "confidence"}


def test_cli_missing_file_is_controlled():
    out = subprocess.run([sys.executable, str(ROOT / "run.py"), "--events", "/nope.jsonl", "--tenant", "T1", "--order", "X"],
                         capture_output=True, text=True)
    assert out.returncode == 2 and "cannot read" in out.stderr
