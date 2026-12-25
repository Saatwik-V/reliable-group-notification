"""Smoke tests: the demo and the benchmark scripts run and tell the truth about what they did."""

import csv
import json
import re

from benchmarks import localhost_latency, loss_sweep
from examples import demo


def test_demo_runs_end_to_end(capsys):
    assert demo.main(["--no-color"]) == 0
    out = capsys.readouterr().out
    assert "queue drained in priority order: NORMAL, NORMAL, LOW, LOW" in out
    assert "delivered=[2] failed=[] pending=[]" in out  # selective message
    assert "shown more than once: 0" in out
    assert re.search(r"failed=\[2[,\]]", out)  # the crashed client was reported, not hidden


def test_loss_sweep_writes_reproducible_results(tmp_path):
    assert loss_sweep.main(["--seeds", "2", "--no-plot", "--out", str(tmp_path)]) == 0
    first = (tmp_path / "loss_sweep_raw.csv").read_text()
    rows = list(csv.DictReader(first.splitlines()))
    assert len(rows) == 3 * len(loss_sweep.LOSSES) * 2
    assert loss_sweep.main(["--seeds", "2", "--no-plot", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "loss_sweep_raw.csv").read_text() == first  # same seeds, same numbers
    summary = list(csv.DictReader((tmp_path / "loss_sweep_summary.csv").read_text().splitlines()))
    at = {(r["variant"], float(r["loss"])): float(r["delivery_rate_mean"]) for r in summary}
    assert at[("naive", 0.0)] == 1.0 and at[("reliable", 0.0)] == 1.0
    assert at[("reliable", 0.3)] > at[("naive", 0.3)] + 0.2


def test_loss_sweep_plot_is_created(tmp_path):
    import pytest

    pytest.importorskip("matplotlib")
    loss_sweep.main(["--seeds", "1", "--out", str(tmp_path)])
    assert (tmp_path / "loss_sweep.png").stat().st_size > 5_000


def test_localhost_benchmark_runs(tmp_path):
    assert localhost_latency.main(["--alerts", "15", "--clients", "3", "--out", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "localhost_latency.json").read_text())
    assert data["stress"]["deliveries_ok"] == data["stress"]["deliveries_expected"] == 300
    for variant in ("udp-naive", "udp-alerts", "tcp"):
        assert data[variant]["n"] == 15 and data[variant]["median_ms"] > 0
