# UDP Alerts web demo: design notes

Scope: `web/` only. `protocol/`, `server/`, `client/` and `netsim/` are copied into the page unchanged by `scripts/build.mjs`; `web/src/demo_runner.py` only records what the simulator does.

## What the page is for

A reader should see in about a minute that the protocol really survives loss, and be able to check that the page is not an animation: every number comes from the project's Python running in the tab over its own simulated network.

## Structure: six sections, one idea each

The first web version was one long scroll with a scroll-driven story. It is now six sections with tabs, Back/Next, arrow keys and a "Guide me" tour, so each screen has one thing to do.

| Section | The idea | The hands-on part |
|---|---|---|
| Race | The same alerts over the same network, with and without acknowledgements | Loss slider, number of clients, crash the last one, settings, scrubber and speed |
| One alert | A single alert's journey | Step through its datagrams (or play them all): the datagram flies across and breaks if it was lost |
| Crash | A silent client is reported, not hidden | Change the resends and the first timeout and watch the server's waits and its verdict change |
| Packets | Every datagram is real bytes | Click a datagram, read its decoded header, flip a bit and see the real decoder reject it, or turn off duplicate suppression |
| Loss rates | Not one lucky roll | The sweep runs in the browser: five networks at every loss rate |
| Proof | Check it yourself | CI evidence, file hashes computed by the browser, and a Python prompt on the loaded code |

## Design

- Cobalt field, yellow for alerts and the current section, orange for what was lost or sent again, cyan for acknowledgements. Bricolage Grotesque for text, Spline Sans Mono for numbers and bytes.
- White cards hold the evidence (datagram list, inspector, proof tiles) so dense data stays readable on the saturated background.
- Motion answers an action: the datagram flight, the odometer score, the sweep drawing. With `prefers-reduced-motion` the flight jumps to its end state and playback starts at the end.
- Phone layout: sections stack, the tab bar is replaced by the pager.

## Tests

`web/tests/pyodide-matches-cpython.mjs` runs seven scenarios in Pyodide and in CPython and requires identical JSON. `web/tests/page-structure.mjs` checks that every id the scripts use exists once in the page and that the sections in the page and in the frame match.
