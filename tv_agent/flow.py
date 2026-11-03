"""Record an LLM-discovered navigation flow once, then replay it deterministically.

A flow is a directory:
    flows/<name>/flow.json      app, goal, ordered steps, playback check settings
    flows/<name>/step_000.png   reference screenshot taken *before* each step's action
    flows/<name>/final.png      reference screenshot of the end state

Replay never calls the model unless --heal is given: it presses the recorded buttons,
comparing each screen to its reference so UI drift is reported instead of silently
pressing buttons on the wrong screen.
"""
from __future__ import annotations
import io
import json
import shutil
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from PIL import Image, ImageChops, ImageStat
from .controllers import TVController

FLOW_FILE = 'flow.json'


def similarity(a: bytes, b: bytes, size: tuple[int, int] = (64, 36)) -> float:
    """1.0 = identical, 0.0 = opposite. Coarse grayscale compare: tolerant of small
    changes (clock, artwork) but catches being on a different screen."""
    ia = Image.open(io.BytesIO(a)).convert('L').resize(size)
    ib = Image.open(io.BytesIO(b)).convert('L').resize(size)
    return 1.0 - ImageStat.Stat(ImageChops.difference(ia, ib)).mean[0] / 255.0


@dataclass
class FlowStep:
    action: str
    reason: str = ''
    screen_state: str = ''
    wait: float = 1.5
    reference: str = ''
    check: bool = True  # False for screens that change on their own (live video), so they can't be compared


@dataclass
class Flow:
    name: str
    app: str
    goal: str
    steps: list[FlowStep]
    launch_wait: float = 10.0
    verify_playback: bool = True
    playback_wait: float = 8.0
    min_similarity: float = 0.80
    min_frame_change: float = 0.01
    playback_question: str = ('Does this screenshot show actual video content (a movie scene or an ad) filling the '
                              'whole screen? Answer "no" if any app menu, program guide, channel list, grid of movie '
                              'tiles, "Loading" text, spinner or mostly black/blank screen is visible.')
    model: str = ''
    recorded_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def save(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / FLOW_FILE
        path.write_text(json.dumps(asdict(self), indent=2), encoding='utf-8')
        return path

    @classmethod
    def load(cls, directory: Path) -> 'Flow':
        directory = Path(directory)
        if directory.is_file():
            directory = directory.parent
        data = json.loads((directory / FLOW_FILE).read_text(encoding='utf-8'))
        data['steps'] = [FlowStep(**s) for s in data['steps']]
        return cls(**data)


def start_app(controller: TVController, app: str, wait: float) -> None:
    controller.force_stop(app)
    time.sleep(1)
    controller.launch(app)
    time.sleep(wait)


def check_playback(controller: TVController, app: str, wait: float, *, min_frame_change: float = 0.01,
                   question: str = '', verifier: Callable[[bytes, str], tuple[bool, str]] | None = None,
                   attempts: int = 3) -> dict[str, Any]:
    """Playback = video is moving (media session PLAYING, or frames changing) AND, when a verifier
    is given, the model confirms BOTH frames show full-screen video rather than a menu, a guide with
    video behind it, or a loading spinner. Frame change alone can't tell those apart: some live-TV apps
    play a channel behind their guide, and a spinner after an ad also changes the frame.
    Retries a few times because loading gaps between an ad and the movie are normal."""
    time.sleep(wait)
    result: dict[str, Any] = {}
    for attempt in range(1, attempts + 1):
        first = controller.screenshot()
        time.sleep(3)
        second = controller.screenshot()
        frame_change = 1.0 - similarity(first, second, size=(160, 90))
        session = controller.is_playing(app)
        moving = session if session is not None else frame_change > min_frame_change
        result = {'attempt': attempt, 'media_session_playing': session, 'frame_change': round(frame_change, 4),
                  'moving': moving, 'frames': (first, second)}
        playing = moving
        if moving and verifier is not None and question:
            answers = [verifier(img, question) for img in (first, second)]
            result['model_fullscreen'] = all(a for a, _ in answers)
            result['model_reason'] = ' | '.join(r for _, r in answers)
            playing = result['model_fullscreen']
        result['playing'] = playing
        if playing:
            break
        time.sleep(3)
    return result


def scripted_run(controller: TVController, actions: list[str], output_dir: Path, wait: float,
                 log: Callable[[str], None] = print, stable_threshold: float = 0.95) -> dict[str, Any]:
    """Press a known key sequence, screenshotting before each press, and return a result shaped like
    VisionAgent.run() so it can be saved with flow_from_run(). Use when the path is already known."""
    run_dir = output_dir / ('script_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'))
    run_dir.mkdir(parents=True, exist_ok=True)
    steps = []
    for i, action in enumerate(actions + ['DONE']):
        shot = controller.screenshot()
        (run_dir / f'step_{i:03d}.png').write_bytes(shot)
        steps.append({'step': i + 1, 'action': action, 'reason': 'scripted', 'screen_state': ''})
        if action == 'DONE':
            break
        time.sleep(1)
        stability = similarity(shot, controller.screenshot())
        steps[-1]['stable'] = stability >= stable_threshold
        log(f"[{i+1:02d}] {action:5} | scripted | screen {'stable' if steps[-1]['stable'] else 'changing (live video)'} {stability:.2f}")
        controller.press(action)
        time.sleep(wait)
    result = {'status': 'PASS', 'steps': steps, 'run_dir': str(run_dir), 'error': None}
    (run_dir / 'report.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result


def flow_from_run(name: str, app: str, goal: str, result: dict[str, Any], out_dir: Path, *,
                  launch_wait: float, step_wait: float, model: str, verify_playback: bool) -> Flow:
    """Turn a PASSing VisionAgent run into a replayable flow directory."""
    if result['status'] != 'PASS':
        raise ValueError(f"Can only save a flow from a PASS run, got {result['status']}")
    run_dir = Path(result['run_dir'])
    out_dir.mkdir(parents=True, exist_ok=True)
    steps = []
    for i, entry in enumerate(result['steps']):
        src = run_dir / f'step_{i:03d}.png'
        if entry['action'] == 'DONE':
            shutil.copy(src, out_dir / 'final.png')
            break
        ref = f'step_{len(steps):03d}.png'
        shutil.copy(src, out_dir / ref)
        steps.append(FlowStep(entry['action'], entry['reason'], entry['screen_state'], step_wait, ref,
                              check=entry.get('stable', True)))
    flow = Flow(name, app, goal, steps, launch_wait=launch_wait, model=model, verify_playback=verify_playback)
    flow.save(out_dir)
    return flow


def replay(flow: Flow, flow_dir: Path, controller: TVController, output_dir: Path,
           heal: Callable[[], dict[str, Any]] | None = None, log: Callable[[str], None] = print,
           verifier: Callable[[bytes, str], tuple[bool, str]] | None = None) -> dict[str, Any]:
    """Replay recorded steps. On screen mismatch: call `heal` (LLM takeover) if given, else FAIL."""
    run_dir = output_dir / ('replay_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ'))
    run_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {'flow': flow.name, 'app': flow.app, 'goal': flow.goal, 'steps': [],
                              'status': 'PASS', 'error': None, 'run_dir': str(run_dir)}
    try:
        start_app(controller, flow.app, flow.launch_wait)
        for i, step in enumerate(flow.steps):
            shot = controller.screenshot()
            (run_dir / f'step_{i:03d}.png').write_bytes(shot)
            checked = bool(step.reference) and step.check
            score = similarity(shot, (flow_dir / step.reference).read_bytes()) if checked else 1.0
            entry = {'step': i + 1, 'action': step.action, 'similarity': round(score, 3) if checked else None}
            report['steps'].append(entry)
            log(f"[{i+1:02d}] {step.action:5} | {'match %.2f' % score if checked else 'not compared (live video)'} | {step.reason}")
            if score < flow.min_similarity:
                entry['mismatch'] = True
                if heal is None:
                    report['status'] = 'DRIFT'
                    report['error'] = (f'Step {i+1}: screen does not match recording '
                                       f'(similarity {score:.2f} < {flow.min_similarity}). Re-record or use --heal.')
                    break
                log(f'Screen drifted at step {i+1}; handing over to the model')
                healed = heal()
                report['healed'] = {'status': healed['status'], 'run_dir': healed['run_dir'], 'from_step': i + 1}
                if healed['status'] != 'PASS':
                    report['status'] = 'FAIL'
                    report['error'] = f"Model could not recover: {healed['status']} {healed.get('error') or ''}".strip()
                break
            controller.press(step.action)
            time.sleep(step.wait)
        if report['status'] == 'PASS' and 'healed' not in report and (flow_dir / 'final.png').exists():
            shot = controller.screenshot()
            (run_dir / 'final.png').write_bytes(shot)
            report['final_similarity'] = round(similarity(shot, (flow_dir / 'final.png').read_bytes()), 3)
        if report['status'] == 'PASS' and flow.verify_playback:
            pb = check_playback(controller, flow.app, flow.playback_wait, min_frame_change=flow.min_frame_change,
                                question=flow.playback_question, verifier=verifier)
            (run_dir / 'playback_a.png').write_bytes(pb['frames'][0])
            (run_dir / 'playback_b.png').write_bytes(pb['frames'][1])
            report['playback'] = {k: v for k, v in pb.items() if k != 'frames'}
            log(f"Playback: {'PLAYING' if pb['playing'] else 'NOT PLAYING'} (frame change {pb['frame_change']}, "
                f"model full-screen: {pb.get('model_fullscreen', 'not asked')})")
            if not pb['playing']:
                report['status'] = 'FAIL'
                report['error'] = 'Navigation completed but playback was not detected'
    except Exception as exc:
        report['status'] = 'ERROR'
        report['error'] = f'{type(exc).__name__}: {exc}'
    (run_dir / 'report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    return report
