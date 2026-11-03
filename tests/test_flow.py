import json
import pytest
from tv_agent import flow as flow_mod
from tv_agent.controllers import DemoController, parse_media_session_playing
from tv_agent.flow import Flow, flow_from_run, replay, similarity

APP = 'com.example.tv'
ACTIONS = ['BACK', 'RIGHT', 'RIGHT', 'OK']


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(flow_mod.time, 'sleep', lambda s: None)


def fake_recording(tmp_path):
    """Simulate a PASS agent run on the demo TV: screenshots before each action, then DONE."""
    run_dir = tmp_path / 'run'
    run_dir.mkdir()
    tv = DemoController()
    tv.launch(APP)
    steps = []
    for i, action in enumerate(ACTIONS + ['DONE']):
        (run_dir / f'step_{i:03d}.png').write_bytes(tv.screenshot())
        steps.append({'step': i + 1, 'action': action, 'reason': f'r{i}', 'screen_state': f's{i}'})
        if action != 'DONE':
            tv.press(action)
    return {'status': 'PASS', 'steps': steps, 'run_dir': str(run_dir)}


def make_flow(tmp_path):
    return flow_from_run('demo', APP, 'open search', fake_recording(tmp_path), tmp_path / 'flows' / 'demo',
                         launch_wait=0, step_wait=0, model='m', verify_playback=False)


def test_flow_saved_and_reloaded(tmp_path):
    flow = make_flow(tmp_path)
    flow_dir = tmp_path / 'flows' / 'demo'
    assert [s.action for s in flow.steps] == ACTIONS
    assert (flow_dir / 'final.png').exists() and (flow_dir / 'step_003.png').exists()
    loaded = Flow.load(flow_dir)
    assert loaded == flow
    assert json.loads((flow_dir / 'flow.json').read_text())['app'] == APP


def test_replay_reaches_same_screen(tmp_path):
    flow = make_flow(tmp_path)
    tv = DemoController()
    report = replay(flow, tmp_path / 'flows' / 'demo', tv, tmp_path / 'out', log=lambda m: None)
    assert report['status'] == 'PASS', report['error']
    assert tv.screen == 'SEARCH'
    assert all(s['similarity'] > 0.99 for s in report['steps'])
    assert report['final_similarity'] > 0.99


def test_replay_detects_drift(tmp_path):
    flow = make_flow(tmp_path)
    flow.steps[2].reference = flow.steps[0].reference  # recorded screen no longer matches reality
    flow.min_similarity = 0.995
    tv = DemoController()
    report = replay(flow, tmp_path / 'flows' / 'demo', tv, tmp_path / 'out', log=lambda m: None)
    assert report['status'] == 'DRIFT'
    assert len(report['steps']) == 3


def test_replay_heals_on_drift(tmp_path):
    flow = make_flow(tmp_path)
    flow.steps[2].reference = flow.steps[0].reference
    flow.min_similarity = 0.995
    called = []
    heal = lambda: called.append(1) or {'status': 'PASS', 'run_dir': 'x'}
    report = replay(flow, tmp_path / 'flows' / 'demo', DemoController(), tmp_path / 'out', heal=heal, log=lambda m: None)
    assert called and report['status'] == 'PASS' and report['healed']['from_step'] == 3


def test_flow_requires_pass(tmp_path):
    with pytest.raises(ValueError):
        flow_from_run('x', APP, 'g', {'status': 'FAIL', 'steps': [], 'run_dir': str(tmp_path)}, tmp_path / 'f',
                      launch_wait=0, step_wait=0, model='m', verify_playback=False)


def test_similarity_bounds():
    tv = DemoController()
    a = tv.screenshot()
    tv.press('RIGHT')
    assert similarity(a, a) == 1.0
    assert similarity(a, tv.screenshot()) < 1.0


DUMP = '''  Sessions Stack - have 2 sessions:
    VoiceSession
      package=com.example.voiceassistant
      active=false
      state=PlaybackState {state=0, position=0, buffered position=0, speed=0.0}
    ExampleSession
      package=com.example.tvapp
      active=true
      state=PlaybackState {state=3, position=1200, buffered position=0, speed=1.0}
'''


def test_media_session_parsing():
    assert parse_media_session_playing(DUMP, 'com.example.tvapp') is True
    assert parse_media_session_playing(DUMP, 'com.example.voiceassistant') is False
    assert parse_media_session_playing(DUMP, 'com.not.there') is None


class FakeVideoTV(DemoController):
    """Every screenshot differs, like a playing video."""
    def screenshot(self):
        self.press('RIGHT' if self.focus < 3 else 'LEFT')
        return super().screenshot()


def test_playback_needs_motion_and_model_confirmation():
    from tv_agent.flow import check_playback
    assert check_playback(DemoController(), APP, 0)['playing'] is False  # static screen
    assert check_playback(FakeVideoTV(), APP, 0)['playing'] is True
    guide = check_playback(FakeVideoTV(), APP, 0, question='q', verifier=lambda img, q: (False, 'guide visible'))
    assert guide['moving'] is True and guide['playing'] is False


def test_scripted_recording_replays(tmp_path):
    from tv_agent.flow import scripted_run
    tv = DemoController()
    tv.launch(APP)
    result = scripted_run(tv, ACTIONS, tmp_path / 'runs', 0, log=lambda m: None)
    flow = flow_from_run('s', APP, 'g', result, tmp_path / 'flows' / 's', launch_wait=0, step_wait=0,
                         model='', verify_playback=False)
    assert [s.action for s in flow.steps] == ACTIONS
    report = replay(flow, tmp_path / 'flows' / 's', DemoController(), tmp_path / 'out', log=lambda m: None)
    assert report['status'] == 'PASS'
