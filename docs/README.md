# Documentation index

Read in this order. Each file is written for a strong 3rd-year student and says *why*, not only *what*.

| # | File | Read it to... | Time |
|---|---|---|---|
| 00 | [00-gap-analysis.md](00-gap-analysis.md) | see what was wrong with the original project, with evidence, before anything was changed | 10 min |
| 01 | [01-overview-and-architecture.md](01-overview-and-architecture.md) | understand the system: concepts (UDP, ACK, RTO, dedupe, queue, simulator), components, packet format, diagrams | 25 min |
| 02 | [02-what-changed.md](02-what-changed.md) | see every change, why it was made, which files and which commit; final status of each gap | 15 min |
| 03 | [03-build-run-test.md](03-build-run-test.md) | build, run, demo and test it (macOS and Ubuntu), with expected output and fixes for common errors | 15 min |
| 04 | [04-design-decisions.md](04-design-decisions.md) | know the trade-offs, alternatives and honest limitations | 15 min |
| 05 | [05-interview-guide.md](05-interview-guide.md) | present the project in 60 s / 5 min and answer 30 likely questions; glossary | 30 min |
| - | [results/README.md](results/README.md) | read the benchmark results correctly (and what they do not prove) | 10 min |

Quick start (details in 03):

```bash
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev]"
make check      # lint + secret scan + 301 tests
make demo       # 10-second end-to-end demo
```

Other documents in the repository:
* [`../README.md`](../README.md) - the project front page.
* [`../reports/`](../reports/README.md) - the original course reports, kept as written (they describe the
  *original* implementation and contain claims this rework does not stand behind).
* [`assets/`](assets/) - banner and flow images used by the README.
