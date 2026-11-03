"""Runtime behind Gherkin step definitions.

A step definition says *what* the user does ("open the main menu") and calls TVSession.navigate()
with the remote keys that do it plus, optionally, a reference screenshot of the screen that should
appear afterwards. TVSession presses the keys, checks the screen, and records every step for the
HTML report, so a run reads like the scenario with a screenshot under each line.
"""
from __future__ import annotations
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from .controllers import ACTIONS, TVController
from .flow import check_playback, similarity, start_app
from .html_report import write_html_report


class StepFailed(AssertionError):
    pass


class TVSession:
    def __init__(self, controller: TVController, run_dir: Path, *, title: str = 'TV scenario',
                 min_similarity: float = 0.80, key_wait: float = 2.0,
                 verifier: Callable[[bytes, str], tuple[bool, str]] | None = None):
        self.controller = controller
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.title = title
        self.min_similarity = min_similarity
        self.key_wait = key_wait
        self.verifier = verifier
        self.steps: list[dict[str, Any]] = []
        self.started = datetime.now(timezone.utc)
        self.pending: dict[str, Any] | None = None

    # pytest-bdd hooks call these so each report card carries the Gherkin wording
    def begin_step(self, keyword: str, text: str) -> None:
        self.pending = {'keyword': keyword, 'text': text, 'status': 'PASS', 'images': []}
        self.steps.append(self.pending)

    def fail_step(self, message: str) -> None:
        if self.pending is not None:
            self.pending['status'] = 'FAIL'
            self.pending['detail'] = (self.pending.get('detail', '') + ' ' + message).strip()

    def _snap(self, caption: str) -> bytes:
        image = self.controller.screenshot()
        name = f'{len(self.steps):02d}_{len(self.pending["images"]) if self.pending else 0}.png'
        (self.run_dir / name).write_bytes(image)
        if self.pending is not None:
            self.pending['images'].append((name, caption))
        return image

    def _note(self, text: str) -> None:
        if self.pending is not None:
            self.pending['detail'] = (self.pending.get('detail', '') + ' ' + text).strip()

    # actions used by step definitions
    def launch_fresh(self, package: str, wait: float) -> None:
        start_app(self.controller, package, wait)
        self._note(f'Force-stopped and launched {package}, waited {wait:g}s.')
        self._snap('Screen after launch')

    def navigate(self, keys: list[str], expect: Path | None = None, screen_name: str = '') -> float | None:
        """Press keys, then (if a reference is given) assert the screen looks like it."""
        if self.pending is not None:
            self.pending.setdefault('keys', []).extend(keys)
        for key in keys:
            if key not in ACTIONS:
                raise ValueError(f'Unknown key {key}')
            self.controller.press(key)
            time.sleep(self.key_wait)
        shot = self._snap(f'After: {screen_name}' if screen_name else 'After keys')
        if expect is None:
            return None
        reference = Path(expect).read_bytes()
        score = similarity(shot, reference)
        self._note(f'Screen match vs recording: {score:.2f} (needs {self.min_similarity:.2f}).')
        if self.pending is not None:
            name = f'{len(self.steps):02d}_expected.png'
            (self.run_dir / name).write_bytes(reference)  # copy so the report folder is self-contained
            self.pending['images'].insert(0, (name, 'Expected (recorded)'))
        if score < self.min_similarity:
            raise StepFailed(f'Expected the {screen_name or "recorded"} screen, but it does not match '
                             f'(similarity {score:.2f} < {self.min_similarity:.2f}). The app UI may have changed.')
        return score

    def assert_playing(self, package: str, question: str, wait: float = 8.0) -> dict[str, Any]:
        pb = check_playback(self.controller, package, wait, question=question, verifier=self.verifier)
        for frame, cap in zip(pb.pop('frames'), ('Frame A', 'Frame B (3s later)')):
            name = f'{len(self.steps):02d}_{cap[:7].strip().replace(" ", "_").lower()}.png'
            (self.run_dir / name).write_bytes(frame)
            self.pending['images'].append((name, cap))
        model = pb.get('model_fullscreen', 'not asked')
        self._note(f"Frame change {pb['frame_change']}, model says full-screen video: {model}"
                   f" (attempt {pb.get('attempt', 1)}).")
        if not pb['playing']:
            foreground = self.controller.foreground_package()
            if foreground and foreground != package:
                raise StepFailed(f'{package} is no longer on screen; {foreground} is in the foreground. '
                                 'The app was closed or sent to the background (for example by a Home press on a remote).')
            raise StepFailed('No full-screen video playback detected. ' + str(pb.get('model_reason', '')))
        return pb

    def finish(self, outcome: str) -> Path:
        seconds = (datetime.now(timezone.utc) - self.started).total_seconds()
        return write_html_report(self.run_dir / 'report.html', self.title, outcome, self.steps,
                                 meta=f'{self.started:%Y-%m-%d %H:%M UTC} · {seconds:.0f}s · {len(self.steps)} steps')
