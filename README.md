# TV Vision Agent

Screenshot-driven test automation for any app on an Android-based TV (Android TV, Google TV, Fire TV and similar). A local vision model (Qwen3-VL in [Ollama](https://ollama.com)) looks at the TV screen and presses remote buttons over ADB. Once a path works, it's saved as a **flow** that can be replayed again and again without the model doing the navigating. A replay checks every screen along the way and, for video apps, confirms at the end that a video is actually playing.

Nothing is tied to a particular app: you point it at an app package, give it a goal or a key path, and it works out the rest. Everything runs locally, so there are no cloud APIs or keys.

![Demo flow on the simulated TV: launch → home → Search focused → Search screen](examples/flow_overview.png)

**Try it without a TV:** [`flows/demo_search/`](flows/demo_search/) is a flow recorded on the built-in simulated TV, and [`examples/sample_replay/`](examples/sample_replay/) has the report and screenshots from replaying it.

## How it works

```
 record (once)                          replay (any number of times)
 ─────────────                          ────────────────────────────
 force-stop + launch app                force-stop + launch app
 model reads screenshot → presses key   for each saved step:
   …repeat until goal reached            screenshot ≈ reference?  ── no → DRIFT (or --heal: model takes over)
   (or press a known --actions list)      press saved key
 confirm playback (optional)            confirm playback (optional)
 save flows/<name>/                     report.json + screenshots
   flow.json + reference screenshots
```

**Playback confirmation** (for video apps) combines two signals: the video frames are changing, and the model answers "yes" to one question about both frames, namely whether actual video fills the screen with no menu, guide or loading spinner. Neither signal is enough by itself. Some live-TV apps play a channel *behind* their guide, so frames change even on the menu, and a model looking at a single frame can mistake a spinner for video. Turn it off with `--no-playback-check` for apps that don't play video.

## Tests in plain English

Tests for a real TV are written in Gherkin. Any `.feature` file you put in [`features/tv/`](features/tv/) runs with the generic steps in [`tests/bdd/test_app_steps.py`](tests/bdd/test_app_steps.py), so testing a new app needs no Python. The template [`features/tv/example_app.feature`](features/tv/example_app.feature):

```gherkin
Feature: Example app smoke test

  Scenario: Start a video from the app's menu
    Given the app under test is freshly launched
    When I press "BACK, LEFT x3"
    And I press "DOWN x2, OK"
    And I press "RIGHT, OK"
    Then a video is playing full screen
```

| Step | What it does |
|---|---|
| `Given the app "<package>" is freshly launched` | force-stop, launch, wait `--launch-wait` seconds (default 15) |
| `Given the app under test is freshly launched` | same, for the package given by `--tv-app` / `TV_APP` |
| `When I press "BACK, LEFT x3, OK"` | press the keys (`x3` repeats a key) |
| `When I press "<keys>" and see the screen in "<png>"` | press the keys, then fail if the screen doesn't match a recorded screenshot, such as one from `flows/<name>/` |
| `Then a video is playing full screen` | frames changing + the model confirms both frames are full-screen video |
| `Then the screen shows "<description>"` | ask the model a yes/no question about the current screen, for apps without video |

Run it:

```bash
pytest tests/bdd --tv-serial <device-ip>:5555 --tv-app <package> -v -s
```

Each run writes `runs/bdd_<scenario>_<time>/report.html`. The report has one card per Gherkin step showing the keys pressed, the match score, and the expected and actual screens side by side. [`examples/gherkin_report/report.html`](examples/gherkin_report/report.html) is an example from the simulated TV; download the folder and open the file. Without `--tv-serial`, the `features/tv/` scenarios are skipped, and the demo scenario ([`features/demo_tv.feature`](features/demo_tv.feature)) runs against the simulated TV.

## Setup

Requires Python 3.10+, [Ollama](https://ollama.com/download) 0.12.7 or newer, and Android platform-tools (`adb`).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen3-vl:4b
```

**Try it without a TV.** This runs the model against a simulated TV screen:

```bash
python main.py --device demo
python main.py --device demo --replay flows/demo_search     # no model needed
```

**Connect a TV.** Any Android-based TV with ADB debugging works. Turn on developer options and ADB/USB debugging in the TV's settings (on most devices: Settings → About, press the build number or device name 7 times, then enable ADB debugging under Developer options), and find the TV's IP address under its network settings. Then:

```bash
adb connect <device-ip>:5555
adb devices          # should list <device-ip>:5555  device
python main.py --device adb --serial <device-ip>:5555 --screenshot-only
```

Accept the "Allow USB debugging?" prompt on the TV the first time. Find an app's package name with `adb shell pm list packages -3`.

## Record a flow

```bash
# Let the model explore toward a goal
python main.py --device adb --serial <device-ip>:5555 --launch <package> --launch-wait 15 \
  --record my_flow --max-steps 20 --delay 3 --goal 'Open the Movies section and play the first movie'

# Or record a key path you already know (more reliable with small models)
python main.py --device adb --serial <device-ip>:5555 --launch <package> --launch-wait 30 \
  --record my_flow --delay 2 --actions BACK,LEFT,LEFT,LEFT,DOWN,DOWN,OK,RIGHT,OK

# Apps without video: skip the playback check
python main.py --device adb --serial <device-ip>:5555 --launch <package> \
  --record open_settings --no-playback-check --goal 'Open the Settings screen'
```

With the playback check on, a flow is saved only if playback is confirmed at the end. While recording, any screen that changes by itself (live video) is detected and left out of comparisons during replay.

Replay it:

```bash
python main.py --device adb --serial <device-ip>:5555 --replay flows/my_flow
```

Each step prints how closely the screen matched its recorded reference, and the results are written to `runs/replay_<timestamp>/`.

| Option | Purpose |
|---|---|
| `--launch PKG` / `--launch-wait S` | Open this app first, then wait S seconds |
| `--record NAME` | Save a flow to `flows/NAME/` |
| `--actions K1,K2,…` | When recording, press these keys instead of having the model explore |
| `--replay DIR` | Replay a saved flow |
| `--heal` | During replay, let the model take over if a screen no longer matches |
| `--no-playback-check` / `--no-model-verify` | Skip the playback check, or check frame change only |
| `--model qwen3-vl:8b` | Use a larger model (better at exploring, slower) |

### Tips

- **Start state can vary:** many apps open on a different screen depending on how long they've been idle. Start key paths with a key that's harmless from every start state (often BACK), and give the app enough `--launch-wait` to settle.
- **Small models are slow explorers:** `qwen3-vl:4b` takes several seconds per step, so screens with timeouts may change before it acts. Record known paths with `--actions` and let the model do the checking.
- **Some apps can't be captured:** apps that protect their video block screenshots, so they can't be automated this way. Screen capture returns nothing and the run stops with a clear error.

## Project layout

- **`main.py`:** command-line options for demo, ADB, record and replay modes.
- **`tv_agent/controllers.py`:** device drivers for the simulated TV and ADB: screenshot, key press, launch, force-stop and media-session playback state.
- **`tv_agent/agent.py`:** the model loop (screenshot → decide → press), plus yes/no screen checks.
- **`tv_agent/flow.py`:** saving flows, replaying them with screen-drift detection, and checking playback.
- **`flows/demo_search/`:** a flow recorded on the simulated TV.
- **`examples/`:** a sample replay report, a sample Gherkin report and an overview image.
- **`features/`:** Gherkin scenarios: `tv/` for real TVs (any app), plus a demo scenario that needs no TV.
- **`tests/bdd/`:** the generic step definitions, plus the pytest-bdd wiring that generates the HTML report.
- **`tv_agent/scenario.py`, `tv_agent/html_report.py`:** the code behind the steps (press keys, check the screen, confirm playback) and the report writer.
- **`tests/`:** tests that need neither a TV nor Ollama. Run them with `pytest -q`; the TV scenarios are skipped unless you pass `--tv-serial`.

## Limitations

- **Six buttons only:** UP, DOWN, LEFT, RIGHT, OK and BACK. There's no text entry.
- **Content can change:** a replay picks whatever tile is in the saved position. If the app's layout changes, the run reports `DRIFT`. Re-record the flow, or run with `--heal`.
- **The model can be wrong:** small local models make mistakes, so watch exploration runs. `--max-steps` limits how long a run can go.
- **Screenshots stay on your computer:** they're saved under `runs/`. Avoid capturing personal content, and check screenshots before committing a flow.
