# Web demo redesign

Plan written before the build. The "before" screenshots and the closing assessment are at the end.

## Audit of the current page: 5/10

The idea is strong and everything on the page is real. A first-time visitor still has to work to see it.

What a first-time visitor cannot figure out:
- **What one retry looks like.** Dozens of dots cross two panels at once. Nothing ever follows a single alert, so "lost, resent, acknowledged" is never shown as a sequence.
- **The conclusion, on the first screen.** At 1440x900 the verdict sentence is below the fold. On a 390 px phone neither panel's score is fully visible without scrolling.
- **What a crashed client does.** It is a checkbox; the give-up and its report are a few small crosses.
- **Why to open the other sections.** "Wire" is a long table, "Sweep" is an empty chart until a button is pressed, "Proof" is a 24-row hash table.

Where navigation fails: the floating pill covers the playback controls on the first screen; its five labels name widgets ("Wire", "Sweep"), not questions.

Clutter: a seven-item legend; the hash table and the Python prompt fully open; a closing bullet list that repeats the sections above.

## Who it is for

1. Recruiter, two minutes: what it is, why it is interesting, that it is real.
2. Interviewer: the bytes, the code, the tests, the limits, one click away.

## Information architecture

One page, in the order a person asks questions. Cobalt surfaces are the story, told by a run; paper surfaces are where you check it. Drawings of a run stay on cobalt even inside the paper sections.

| Beat | Section | Question it answers | Signature effect | What the effect explains |
|---|---|---|---|---|
| 1 | The race (first screen) | What is this? | Real datagrams in flight, lost ones break apart; the two scores roll as they change | Which side is losing alerts, as it happens |
| 2 | Follow one alert | How does it get through? | Scroll steps one real alert through its own datagrams | The order: lost, timeout, resend, shown, acknowledged |
| 3 | A client has crashed | What if it cannot? | None (a quiet screen): a to-scale ladder of the real send times | The doubling wait, then the report |
| 4 | Every datagram | Is it an animation? | Hover or focus links a list row and its mark on the diagram | Each mark is one real datagram with real bytes |
| 5 | Every loss rate | Was that one lucky run? | The chart lines extend as each point is computed | It is being computed now, here |
| 6 | Proof | Can I trust it? | A tile opens in place onto its evidence | Claim and evidence are the same object |

The loss control lives in beat 1, where its effect is visible. The protocol settings stay folded under it. The "break duplicate suppression" switch moves to beat 4, next to the datagrams that show why it matters. Limits (simulator, no authentication, one loopback CI run) sit beside the claims they limit and again at the end.

## Design tokens

- **Colour.** Cobalt `#1626d8` (kept: it is already the identity of the README banner, and neither of the author's other demos uses it), deep cobalt `#0d178f`, ink `#0a0f3a`, paper `#f4f5fc`. Three data colours with one meaning everywhere: alert `#ffd84a`, resend or loss `#ff8a50`, acknowledgement `#9fe8ff`. They are never used as decoration.
- **Type.** Bricolage Grotesque (display and text) and Spline Sans Mono (only for things that are literally data: bytes, times, counters). Both already self-hosted with their OFL licences.
- **Space.** 8 px base. Sections are separated by surface and space, not rules or eyebrow labels.
- **Shape.** Radius encodes level: 24 px for a stage, 12 px for a control group, 999 px only for things you press.
- **Motion.** Press and hover 120 ms; open and close 260 ms `cubic-bezier(.2,.8,.2,1)`; counters and nav indicator use a damped spring. Nothing loops by itself after a run finishes.

## Dependencies

None added. The page stays at one dependency, `pyodide` 0.27.7 (MPL-2.0, already present, self-hosted).

| Need | Solution | Rejected |
|---|---|---|
| Particles (tens to hundreds of datagrams) | Canvas 2D | three.js / WebGL: hundreds of marks do not need it |
| Scrollytelling | `position: sticky` + one passive scroll listener | GSAP ScrollTrigger (licence is not MIT-style), scrollama (30 lines do it) |
| Springs | ~20 lines | motion libraries |
| Glass | `backdrop-filter` on the nav | SVG refraction filters |

Because there is no WebGL, there is no WebGL fallback to maintain.

## Critique of this plan, and what was cut

- **Liquid distortion on the link: cut.** The simulator drops datagrams independently; it does not bend or distort a link. A wobbling wire would be decoration that looks like data. Loss is shown by datagrams breaking where they die.
- **Kinetic headline: cut.** It would delay the largest paint and compete with the race, which is the thing to look at.
- **Magnetic controls and node handles: cut.** Targets that move toward the cursor are harder to hit, and the nodes have nothing to drag.
- **Glass on the packet inspector: cut.** It holds hex and a CRC; contrast matters more than material. Glass stays on the nav only.
- **A particle cloud: rejected.** "One particle per datagram" is kept, but each one is placed by its real send time, client and fate (a sequence diagram), so it can be read.
- **Feature-card grid for proof:** a default. Kept only because each tile is a claim that opens onto its own evidence; tiles are sized by the weight of the evidence.
- **The seven-item legend:** cut to the four colours that need naming.
- **The closing "what you are looking at" bullets:** replaced by a short list of limits.

## Risks and tests

| Risk | Test |
|---|---|
| The page shows numbers that differ from the run | Browser check: marks drawn equal `packets.length`, lost equals `stats.lost`, scores equal `stats.displayed` |
| Pyodide parity breaks | `npm test` (no change to Python or `build.mjs`) |
| Hero interaction gets slower | Later sections are a dynamic `import()` after the first result |
| Layout shift | Canvases get their size from CSS before any data; Lighthouse CLS |
| Jank | Draw only while something moves or is visible; frame-time sample on a throttled CPU |
| Motion sensitivity | `prefers-reduced-motion`: end states, no scrubbing, no smooth scrolling |
| Keyboard, contrast | Tab walk-through, Lighthouse accessibility, contrast computation |
| 390 px overflow | `scrollWidth` check |

## Before and after

First screen at 1440x900:

| Before | After |
|---|---|
| ![before, desktop](assets/redesign/before-desk.jpg) | ![after, desktop](assets/redesign/after-desk.jpg) |

At 390x844:

| Before | After |
|---|---|
| <img src="assets/redesign/before-phone.jpg" width="260" alt="before, phone"> | <img src="assets/redesign/after-phone.jpg" width="260" alt="after, phone"> |

## What changed from the plan

- The journey needed a step the plan did not have. When an acknowledgement is lost, a later one can still cover the alert (selective acknowledgement). The page decodes those numbers from the real bytes and shows that step.
- Removed in the last pass: the glow behind the first screen, the one thing that explained nothing.

## Measured

Lighthouse, three runs each, headless Chromium on a MacBook Air M4 against a local gzip server (not the Vercel deployment):

| | Performance | Accessibility | Best practices | LCP | CLS | Total blocking time |
|---|---|---|---|---|---|---|
| Mobile preset | 100 | 100 | 100 | 0.8 s | 0 | 0 to 30 ms |
| Desktop preset | 100 | 100 | 100 | 0.2 s | 0 | 0 ms |

- Frame interval with the CPU slowed 4x: median and 95th percentile 16.7 to 16.8 ms while the race plays and while scrolling, at both sizes; at most 1 frame in 240 over 33 ms. This is not a real phone.
- No horizontal page scroll at 390 px with every disclosure open. No console errors.
- Keyboard: 32 tab stops, each with a visible focus ring and on screen. The datagram list is one stop; arrow keys move inside it.
- At 0, 30 and 60% loss and with a crashed client, marks, rows, lost counts and scores equalled the run's own statistics.
- Pyodide and CPython output identical on all seven scenarios; ruff and the secret scan pass. No Python, build or test file changed.
- pytest on macOS: 300 pass, 1 fails (`test_client_ignores_packets_from_unexpected_sources_and_corrupt_data`, "No route to host"). It failed the same way before any change.

## Rating: 7.5/10

The first screen and the single-alert journey are clearly better than before. Known weak spots:

- The datagram diagram is dense at 30% loss and hard to read at 60%. On a phone it scrolls sideways inside its box.
- The journey section is mostly empty space between steps, especially on a wide screen.
- On a phone, the client count, crash switch and new-network button sit below the first screen.
- Opening a proof tile can leave a hole in its old row.
- The numbers in the proof tiles are typed into the HTML from the README, so they can go stale.
- Not tested in Safari or Firefox, on a real phone, or with a screen reader.
- The walkthrough video in the README still shows the previous design.
