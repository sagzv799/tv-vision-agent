from __future__ import annotations
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from ollama import Client
from .controllers import ACTIONS, TVController

SYSTEM = '''You control a TV with a remote. Your goal is to navigate using the screenshot.
Choose exactly ONE action from UP, DOWN, LEFT, RIGHT, OK, BACK, DONE, FAIL.
Focus is indicated by a highlighted border. Never assume an action worked.
Only choose DONE if the screenshot clearly demonstrates the requested goal.
If on the wrong page, use BACK. If blocked, choose FAIL.
Respond ONLY as JSON: {"action":"RIGHT","reason":"short explanation","screen_state":"short visual description"}'''

@dataclass
class Decision:
    action: str
    reason: str
    screen_state: str

class VisionAgent:
    def __init__(self, controller: TVController, model: str = 'qwen3-vl:4b', host: str = 'http://localhost:11434', delay: float = 0.8, output_dir: str = 'runs'):
        self.controller = controller
        self.model = model
        self.client = Client(host=host, timeout=180)
        self.delay = delay
        self.output_dir = Path(output_dir)

    def check(self, image: bytes, question: str) -> tuple[bool, str]:
        """Ask a yes/no question about a screenshot. Used as a semantic assertion, not for navigation."""
        response = self.client.chat(model=self.model, messages=[
            {'role': 'system', 'content': 'You verify TV screenshots. Respond ONLY as JSON: {"answer":"yes" or "no","reason":"short explanation"}'},
            {'role': 'user', 'content': question, 'images': [image]},
        ], format='json', options={'temperature': 0})
        raw = response.message.content or ''
        match = re.search(r'\{.*\}', raw, flags=re.S)
        payload = json.loads(match.group()) if match else {}
        return str(payload.get('answer', '')).strip().lower() == 'yes', str(payload.get('reason', raw[:200]))

    def decide(self, image: bytes, goal: str, history: list[dict[str, Any]]) -> Decision:
        prompt = f'Goal: {goal}\nRecent action history: {json.dumps(history[-8:])}\nWhat is the best next remote action?'
        response = self.client.chat(model=self.model, messages=[
            {'role': 'system', 'content': SYSTEM},
            {'role': 'user', 'content': prompt, 'images': [image]},
        ], format='json', options={'temperature': 0})
        raw = response.message.content or ''
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            match = re.search(r'\{.*\}', raw, flags=re.S)
            if not match: raise ValueError(f'Model returned non-JSON: {raw[:400]}')
            payload = json.loads(match.group())
        action = str(payload.get('action', '')).upper()
        if action not in (*ACTIONS, 'DONE', 'FAIL'):
            raise ValueError(f'Model returned invalid action: {action}')
        return Decision(action, str(payload.get('reason', '')), str(payload.get('screen_state', '')))

    def run(self, goal: str, max_steps: int = 20) -> dict[str, Any]:
        run_dir = self.output_dir / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
        run_dir.mkdir(parents=True, exist_ok=True)
        history: list[dict[str, Any]] = []
        status = 'MAX_STEPS'
        error = None
        try:
            for index in range(max_steps):
                image = self.controller.screenshot()
                (run_dir / f'step_{index:03d}.png').write_bytes(image)
                decision = self.decide(image, goal, history)
                entry = {'step': index + 1, 'action': decision.action, 'reason': decision.reason, 'screen_state': decision.screen_state}
                history.append(entry)
                print(f"[{index+1:02d}] {decision.action:5} | {decision.reason}", flush=True)
                if decision.action == 'DONE':
                    status = 'PASS'
                    break
                if decision.action == 'FAIL':
                    status = 'FAIL'
                    break
                if len(history) >= 6 and len({(h['action'], h['screen_state']) for h in history[-6:]}) == 1:
                    status = 'STUCK'
                    break
                self.controller.press(decision.action)
                time.sleep(self.delay)
        except Exception as exc:
            status = 'ERROR'
            error = f'{type(exc).__name__}: {exc}'
        result = {'goal': goal, 'model': self.model, 'status': status, 'steps': history, 'error': error, 'run_dir': str(run_dir)}
        (run_dir / 'report.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        return result
