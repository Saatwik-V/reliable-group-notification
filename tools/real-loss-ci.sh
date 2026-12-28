#!/usr/bin/env bash
# Real packet loss on a CI runner: put a tc netem loss rule on the loopback interface, run the
# real-socket benchmark under it, and print what happened as GitHub annotations. Needs sudo.
# If the runner kernel has no netem, say so and exit 0 (nothing is claimed in that case).
set -uo pipefail

if ! sudo -n true 2>/dev/null || ! command -v tc >/dev/null 2>&1; then
  sudo apt-get update -qq >/dev/null 2>&1
  sudo apt-get install -y -qq iproute2 >/dev/null 2>&1
fi

cleanup() { sudo tc qdisc del dev lo root 2>/dev/null || true; }
trap cleanup EXIT

if ! out=$(sudo tc qdisc add dev lo root netem loss 10% 2>&1); then
  echo "::notice title=real loss::netem is not available on this runner: ${out//$'\n'/ }"
  if ! sudo modprobe sch_netem 2>/dev/null; then
    echo "::notice title=real loss::modprobe sch_netem failed too; no real-loss numbers were produced"
  fi
  exit 0
fi
cleanup

for pct in 10 30 50; do
  sudo tc qdisc add dev lo root netem loss "${pct}%"
  for run in 1 2 3; do
    line=$(python -m benchmarks.real_loss --loss "0.${pct}" 2>/dev/null | tail -1)
    echo "RESULT ${line}"
    echo "::notice title=real loss ${pct}% run ${run}::${line}"
  done
  dropped=$(sudo tc -s qdisc show dev lo | tr '\n' ' ' | sed -n 's/.*dropped \([0-9]*\).*/\1/p')
  sent=$(sudo tc -s qdisc show dev lo | tr '\n' ' ' | sed -n 's/.*Sent [0-9]* bytes \([0-9]*\) pkt.*/\1/p')
  echo "::notice title=kernel counters ${pct}%::tc reports ${dropped:-?} dropped of ${sent:-?} packets sent on lo"
  cleanup
done
