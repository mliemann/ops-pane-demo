# Ops Pane demo

[![checks](https://github.com/mliemann/ops-pane-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/mliemann/ops-pane-demo/actions/workflows/ci.yml)

A status board for a small group of computers that answers one question first: is anything wrong right now?
It runs on made-up (synthetic) data. It shows the method, not real company or customer figures.

**What you're looking at.** A read-only dashboard for 8 made-up machines, the timed jobs they run, and the code
changes waiting to go out. Each machine shows its free disk space, its memory load and when it last checked in.

**Why it matters.** Small teams often learn that something broke only when a person notices. A board that shows
green when a machine has gone quiet hides the problem instead of showing it.

**What it solves.** One screen says what needs a look and why, and each count opens the list behind it. Missing or
old data is never shown as healthy.

**Key result.** In the demo fleet, the overview flags 4 of 8 machines, 2 late or failed jobs, 1 code change waiting
on its owner and 1 project whose automatic tests fail, and each of those counts matches the screen it opens.

Everything comes from a generator and a fixed seed. There are no real hosts, addresses, people or metrics in this
repo, and no data file: the generator is the data.

![Overview, light](docs/screenshots/overview-light.png)

| Machines | Jobs | Code changes |
| --- | --- | --- |
| ![Machines](docs/screenshots/nodes-light.png) | ![Jobs](docs/screenshots/jobs-light.png) | ![Code changes](docs/screenshots/prs-light.png) |
| ![Machines, dark](docs/screenshots/nodes-dark.png) | ![Jobs, dark](docs/screenshots/jobs-dark.png) | ![Code changes, dark](docs/screenshots/prs-dark.png) |

**Live demo:** https://mliemann.github.io/ops-pane-demo/ (goes live once the release copy is public and GitHub Pages
is turned on). It is the same page with one seeded fleet baked in: no server and no network requests.

## The problem

Small teams running a handful of machines and scheduled jobs usually find out something broke when a person
notices. A status page helps only if it is honest: stale data must look stale, a missing reading must say "not
reported" instead of showing green, and every number on the summary must match the screen it opens.

## What it does

| Screen | Shows |
| --- | --- |
| Overview | One line per count (machines needing a look, jobs late or failed, PRs waiting on the owner, CI failing on main), each opening its screen, then one line per node. |
| Machines (nodes) | A card per machine: disk free, swap written today (memory spilled to disk), memory pressure, last report, current session. Worst first. |
| Jobs | Each job's state: failed, late (past twice its interval), credential expiring within 14 days, or on time. |
| Code changes (PRs and CI) | Open pull requests per repo, owner-blocking ones first, and the latest CI result on main. |

The limits, which the page also explains under "What the numbers mean" (in [`opspane_demo/assess.py`](opspane_demo/assess.py)):

- Disk: under 15% free is a warning, under 10% is critical ("pause heavy work").
- Swap written today: 50 GB or more is a warning, over 100 GB is critical.
- A node with no report for 30 minutes is stale, and stale is never "OK".
- Data over 2 hours old is not counted: the overview says "Stale: not counted" instead of a number.

Status is never colour alone: every badge has an icon and a word. Keys 1 to 4 switch screens and R refreshes.

### Look

The page shares the portfolio's design: a modern Art Deco palette (ivory and ink in light mode, deco night and
ivory in dark), gold stepped-corner frames over frosted glass, Roman-numeral section titles, and self-hosted Josefin
Sans headings ([SIL OFL 1.1](opspane_demo/static/fonts/OFL.txt)) over the system font. The values live in
[`docs/design/tokens.json`](docs/design/tokens.json); a test checks the stylesheet uses exactly those values, that
every text colour meets WCAG contrast in both modes, and that no font or style loads from another site. Light or
dark follows the system and can be switched in the header. Higher contrast and reduced transparency make the
cards solid.

## Run it

To try it on your own computer. You need only Python.

Needs Python 3.10 or newer and nothing else.

**macOS / Linux**

```sh
git clone <this repo> && cd ops-pane-demo
python3 -m opspane_demo            # http://127.0.0.1:8765/
python3 -m opspane_demo --seed 7 --nodes 20
python3 -m opspane_demo --generate data/fleet.json   # write one fleet to look at
```

**Windows (PowerShell)**

```powershell
git clone <this repo>; cd ops-pane-demo
py -m opspane_demo
py -m opspane_demo --seed 7 --nodes 20
```

**Static demo** (what the live demo serves):

```sh
python tools/build_static.py          # writes site/
python -m http.server -d site 8000   # then open http://127.0.0.1:8000/
```

It bakes one fleet into `site/data-source.js` and adds a Content-Security-Policy meta tag that blocks every
connection. `.github/workflows/pages.yml` builds and deploys it, only in the owner's release copy.

The server binds to `127.0.0.1` only, answers GET and HEAD, serves a fixed list of files, and sends a strict
Content-Security-Policy. The page renders every value as text, never as HTML.

## Checks

How the project checks itself before any change is accepted.

The automated checks come first; a change is ready only when all three pass.

| Check | Command | Runs |
| --- | --- | --- |
| Unit tests (standard library `unittest`) | `python -m unittest discover -s tests -v` | here and in CI |
| Lint and format | `python -m pip install -r requirements-dev.txt` then `python -m ruff check .` and `python -m ruff format --check .` | here and in CI |
| Privacy scan | `python tools/privacy_scan.py --tree` (and `--history` before a push) | hooks, and CI |

Screenshots: `python tools/screenshots.py` (needs `pip install playwright`; uses an installed Chrome or Edge). The
browser's requests are answered in process with a fixed seed and clock, so the pictures change only when the code
does.

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs all three on Linux, Windows and macOS with
Python 3.10 and 3.13, with a read-only token and no secrets. On Windows use `py` in place of `python` if `python` is not on your PATH.

### The privacy scan and hooks

A guard that stops personal data or secrets from being saved into the project.

[`tools/privacy_scan.py`](tools/privacy_scan.py) refuses tokens and keys, private keys, emails outside example
domains, phone numbers, home-folder paths (macOS, Linux and Windows forms) and IPv4 addresses outside the
documentation ranges. It also reads a **personal terms list kept outside the repo** (names, places, host names:
whatever must never appear) and reports a hit by line number only, never the term.

```sh
python tools/install_hooks.py     # once per clone: pre-commit, commit-msg and pre-push
```

The list lives at `$PRIVACY_TERMS_FILE`, or by default:

| OS | Default path |
| --- | --- |
| Windows | `%LOCALAPPDATA%\privacy-guard\privacy-terms.txt` |
| macOS | `~/Library/Application Support/privacy-guard/privacy-terms.txt` |
| Linux | `$XDG_CONFIG_HOME/privacy-guard/privacy-terms.txt` (or `~/.config/...`) |

Commit identities: an author or committer passes when its email is exactly one of the owner's GitHub no-reply
addresses, listed in `privacy-identities.txt` beside the terms list (or `$PRIVACY_IDENTITIES_FILE`), whatever
the display name, so commits made by github.com's merge button pass. Messages and files are still checked in full.

The hooks refuse to run without the terms list; CI, which never sees it, runs the pattern checks only. The scanner's own tests
plant each kind of value in a throwaway repo (built at run time, so the test file stays clean) and prove it is
caught, masked, and that the public test values pass, including a push of a commit that skipped the commit hooks.

## Releasing

How the public copy is kept separate from the working copy.

Work happens in a private working repo; a release copy only ever receives fast-forwards of its `main`,
after a full-history privacy scan and an identity check. See [docs/releasing.md](docs/releasing.md) and
`tools/publish_release.py` (dry run by default, never force-pushes).

## What it shows about the method

- **Synthetic by construction.** A generator and a seed instead of a data file, so nothing real can leak in, and the
  demo is identical on every machine. Host names are `demo-node-NN`; addresses come only from RFC 5737.
- **Honest status.** Missing is "not reported", old is "stale", and neither is ever counted as fine.
- **Checks before features.** Tests, lint and the privacy scan were written before the dashboard and run on three
  operating systems.
- **Governed by default.** Read-only, loopback-only, no dependencies at run time, and hooks that stop personal data
  at commit and again at push.

## Layout

Where each part of the code lives.

```
opspane_demo/   fleet.py (generator), assess.py (limits), server.py (read-only HTTP), static/ (page)
tests/          unit tests for each of the above and for the privacy scan
tools/          privacy_scan.py, install_hooks.py, screenshots.py, publish_release.py, build_static.py
docs/           design tokens and screenshots
.githooks/      pre-commit, commit-msg, pre-push (POSIX sh; Git for Windows runs them too)
```

---

Part of a set of small public builds on governed AI and operations: [marlonliemann.com](https://marlonliemann.com)
