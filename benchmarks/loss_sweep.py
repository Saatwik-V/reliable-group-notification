"""
Benchmark 1: delivery rate and latency versus packet loss (virtual time, fully reproducible).

Runs the REAL server and client logic over the simulated network (netsim) for every combination of

* loss rate (applied independently to every datagram, both directions),
* variant: ``naive`` fire-and-forget UDP, ``reliable`` (this project, adaptive RTO) and
  ``fixed-rto`` (this project but with the original fixed 0.5 s timeout, no RTT estimation),
* seed (so every number is an average over many different random networks).

Raw rows go to ``docs/results/loss_sweep_raw.csv``; per-loss summaries to
``loss_sweep_summary.csv``; the chart to ``loss_sweep.png``.

Latency here is *virtual seconds* from the server submitting an alert to the client displaying it
(one-way delay 5-15 ms, so a round trip is about 20 ms). It is not a wall-clock measurement.

Run:  python -m benchmarks.loss_sweep            (from the repository root)
"""

from __future__ import annotations

import argparse
import csv
import logging
import statistics
import sys
from pathlib import Path

from netsim.conditions import NetworkConditions
from netsim.scenario import ScenarioResult, run_scenario
from server.reliability import DeliveryState, ReliabilityConfig

LOSSES = [0.0, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50]
VARIANTS = {
    "naive": dict(mode="naive", reliability=None),
    "fixed-rto": dict(mode="reliable", reliability=ReliabilityConfig(adaptive_rto=False)),
    "reliable": dict(mode="reliable", reliability=ReliabilityConfig()),
}
N_CLIENTS = 5
N_ALERTS = 40
SPACING = 0.05  # one alert every 50 virtual ms
DELAY = (0.005, 0.015)  # one-way latency range, seconds
OUT = Path(__file__).resolve().parent.parent / "docs" / "results"


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(pct / 100 * (len(ordered) - 1))))
    return ordered[index]


def one_run(variant: str, loss: float, seed: int) -> dict:
    spec = VARIANTS[variant]
    result: ScenarioResult = run_scenario(
        n_clients=N_CLIENTS,
        n_alerts=N_ALERTS,
        conditions=NetworkConditions(loss=loss, delay_min=DELAY[0], delay_max=DELAY[1]),
        seed=seed,
        spacing=SPACING,
        mode=spec["mode"],
        reliability=spec["reliability"],
    )
    lat = result.display_latencies
    deliveries = result.expected_deliveries
    failed = result.count(DeliveryState.FAILED) if spec["mode"] == "reliable" else 0
    return {
        "variant": variant,
        "loss": loss,
        "seed": seed,
        "deliveries": deliveries,
        "displayed": result.displayed_deliveries,
        "delivery_rate": result.delivery_rate,
        "reported_failed": failed,
        "latency_mean_s": statistics.fmean(lat) if lat else float("nan"),
        "latency_p95_s": percentile(lat, 95),
        "latency_max_s": max(lat) if lat else float("nan"),
        "datagrams_sent": result.net.sent,
        "datagrams_per_delivery": result.net.sent / deliveries,
        "retransmissions": result.sender.retransmissions,
        "duration_s": result.duration,
    }


def summarise(rows: list[dict]) -> list[dict]:
    out = []
    for variant in VARIANTS:
        for loss in LOSSES:
            sel = [r for r in rows if r["variant"] == variant and r["loss"] == loss]
            rate = [r["delivery_rate"] for r in sel]
            lat = [r["latency_mean_s"] for r in sel if r["latency_mean_s"] == r["latency_mean_s"]]
            p95 = [r["latency_p95_s"] for r in sel if r["latency_p95_s"] == r["latency_p95_s"]]
            out.append(
                {
                    "variant": variant,
                    "loss": loss,
                    "runs": len(sel),
                    "delivery_rate_mean": statistics.fmean(rate),
                    "delivery_rate_min": min(rate),
                    "delivery_rate_std": statistics.pstdev(rate),
                    "reported_failed_mean": statistics.fmean(r["reported_failed"] for r in sel),
                    "latency_mean_s": statistics.fmean(lat) if lat else float("nan"),
                    "latency_p95_s_mean": statistics.fmean(p95) if p95 else float("nan"),
                    "datagrams_per_delivery": statistics.fmean(
                        r["datagrams_per_delivery"] for r in sel
                    ),
                }
            )
    return out


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as fh:  # newline="" + lineterminator keeps LF everywhere
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: (f"{v:.6f}" if isinstance(v, float) else v) for k, v in row.items()}
            )


def plot(summary: list[dict], path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colours = {"naive": "#d62728", "fixed-rto": "#ff7f0e", "reliable": "#2ca02c"}
    labels = {
        "naive": "naive UDP (fire and forget)",
        "fixed-rto": "this protocol, fixed 0.5 s timeout",
        "reliable": "this protocol, adaptive timeout",
    }
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2))
    for variant in VARIANTS:
        pts = [s for s in summary if s["variant"] == variant]
        x = [s["loss"] * 100 for s in pts]
        ax1.plot(x, [s["delivery_rate_mean"] * 100 for s in pts], "o-", color=colours[variant],
                 label=labels[variant])
        ax2.plot(x, [s["latency_mean_s"] * 1000 for s in pts], "o-", color=colours[variant],
                 label=labels[variant])
    ax1.set(xlabel="packet loss per datagram, each direction (%)", ylabel="alerts displayed (%)",
            title="Delivery rate", ylim=(0, 102))
    ax2.set(xlabel="packet loss per datagram, each direction (%)",
            ylabel="mean time to display (ms, virtual)", title="Latency of delivered alerts",
            yscale="log")
    for ax in (ax1, ax2):
        ax.grid(alpha=0.3)
    ax1.legend(loc="lower left", fontsize=8)
    fig.suptitle(
        f"{N_CLIENTS} clients x {N_ALERTS} alerts, one-way delay 5-15 ms, "
        f"{len(set(r['loss'] for r in summary))} loss levels, simulated network (seeded)",
        fontsize=9,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seeds", type=int, default=20, help="random networks per cell (20)")
    parser.add_argument("--out", type=Path, default=OUT, help="output directory")
    parser.add_argument("--no-plot", action="store_true")
    args = parser.parse_args(argv)
    logging.disable(logging.CRITICAL)  # the server logs every FAILED delivery; we count them
    args.out.mkdir(parents=True, exist_ok=True)

    rows = []
    for variant in VARIANTS:
        for loss in LOSSES:
            for seed in range(1, args.seeds + 1):
                rows.append(one_run(variant, loss, seed))
        print(f"  {variant}: done", file=sys.stderr)
    summary = summarise(rows)
    write_csv(args.out / "loss_sweep_raw.csv", rows)
    write_csv(args.out / "loss_sweep_summary.csv", summary)
    if not args.no_plot:
        plot(summary, args.out / "loss_sweep.png")
    print(f"{'variant':10} {'loss':>5} {'delivered %':>12} {'min %':>7} {'lat ms':>8} "
          f"{'p95 ms':>8} {'pkts/deliv':>10} {'failed':>7}")
    for s in summary:
        print(f"{s['variant']:10} {s['loss']*100:4.0f}% {s['delivery_rate_mean']*100:12.2f} "
              f"{s['delivery_rate_min']*100:7.1f} {s['latency_mean_s']*1000:8.1f} "
              f"{s['latency_p95_s_mean']*1000:8.1f} {s['datagrams_per_delivery']:10.2f} "
              f"{s['reported_failed_mean']:7.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
