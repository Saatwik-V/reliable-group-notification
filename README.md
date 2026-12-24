<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/banner-phone.svg">
  <img src="docs/assets/banner.svg" width="100%" alt="UDP Alerts: priority-aware group alerts over UDP that retry until clients acknowledge">
</picture>

<p align="center">
<br>
<b>Team project</b> (this is a fork) &nbsp;·&nbsp; <b>My part:</b> the server reliability layer, priority queue, queue-full handling, selective messaging and the performance scripts &nbsp;·&nbsp; <a href="#try-it">Try it</a>
</p>

## Watch the walkthrough

https://github.com/user-attachments/assets/8707da68-23ce-44c7-8c62-adbd4935f907

<sub>About 90 seconds: the problem, the approach, how it fits together, then a real localhost run with one server and three clients. The log lines are condensed from the project's own logs.</sub>

## What it does

A server sends alerts to a group of clients over UDP, which on its own never confirms delivery. This project adds that guarantee on top. Each alert has a sequence number, each client answers with an ACK, and anything unanswered is sent again.

<table>
  <tr>
    <td width="33%" valign="top"><h3>Retries until heard</h3>No ACK within 0.5 s means a retransmit. After a bounded number of tries the server reports a failure.</td>
    <td width="33%" valign="top"><h3>Urgent first</h3>HIGH, NORMAL and LOW alerts share one priority queue, and a full queue is handled instead of dropped silently.</td>
    <td width="33%" valign="top"><h3>Send to some</h3>Alerts can go to everyone or to chosen clients. Clients show colour-coded alerts and beep on HIGH.</td>
  </tr>
</table>

## How it works

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/flow-phone.svg">
  <img src="docs/assets/flow.svg" width="100%" alt="Server with a priority queue sends ALERT packets to clients, clients answer with ACK, and unacknowledged alerts are retransmitted after 0.5 seconds">
</picture>

Every packet is a plain text line, `TYPE|SEQ|PRIORITY|DATA`, on UDP port 5000. Clients announce themselves with a JOIN. The design is in [`reports/ARCHITECTURE.md`](reports/ARCHITECTURE.md) and [`reports/DESIGN.md`](reports/DESIGN.md). It uses only the Python standard library.

## Results

A recorded localhost run with 15 clients and 20 messages logged **300 acknowledgements and 100% delivery** ([results](performance/stress_test_results.json)). The comparison script **simulates** packet loss with random probabilities, so its with-and-without-ACK delivery rates illustrate the idea and are not measurements of real networks.

## Try it

You need Python 3. From the repository root, start the server in one terminal and a client in each of the others:

```bash
python -m server.server
python -m client.client
```

The server prints a menu: send an alert to all clients, send to selected clients, queue a batch, process the queue, or list who is connected.

```bash
PYTHONPATH=. python performance/test_runner.py        # functional checks
PYTHONPATH=. python performance/stress_test.py        # 15 concurrent clients on localhost
PYTHONPATH=. python performance/comparison_test.py    # simulated delivery with and without ACKs
```

<details>
<summary><b>Layout</b></summary>

<br>

| Folder | What is in it |
|---|---|
| `server/` | Server, reliability layer, client manager, priority queue |
| `client/` | Client and helpers |
| `protocol/` | Packet format |
| `performance/` | Tests, stress test, benchmarks and their results |
| `reports/` | Design and implementation notes |

</details>

<sub>Academic project at PES University.</sub>
