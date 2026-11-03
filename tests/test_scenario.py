import pytest
from tv_agent.controllers import DemoController
from tv_agent.scenario import StepFailed, TVSession


def test_navigate_fails_on_wrong_screen_and_reports_it(tmp_path):
    ref_tv = DemoController()
    ref = tmp_path / 'search.png'
    for key in ('RIGHT', 'RIGHT', 'OK'):
        ref_tv.press(key)
    ref.write_bytes(ref_tv.screenshot())

    s = TVSession(DemoController(), tmp_path / 'run', key_wait=0, min_similarity=0.99)
    s.begin_step('When', 'I open Search')
    assert s.navigate(['RIGHT', 'RIGHT', 'OK'], expect=ref) > 0.99
    s.begin_step('And', 'I go back')
    with pytest.raises(StepFailed):
        s.navigate(['BACK'], expect=ref, screen_name='Search')
    s.fail_step('screen mismatch')
    html = s.finish('FAIL').read_text()
    assert 'I open Search' in html and 'Expected (recorded)' in html
    assert [st['status'] for st in s.steps] == ['PASS', 'FAIL']


def test_playback_failure_names_app_that_took_over(tmp_path, monkeypatch):
    from tv_agent import flow as flow_mod
    monkeypatch.setattr(flow_mod.time, 'sleep', lambda s: None)
    tv = DemoController()
    tv.foreground_package = lambda: 'com.example.launcher'
    s = TVSession(tv, tmp_path / 'run', key_wait=0)
    s.begin_step('Then', 'a video is playing full screen')
    with pytest.raises(StepFailed, match='com.example.launcher is in the foreground'):
        s.assert_playing('com.example.tvapp', 'q')


def test_foreground_package_parsing(monkeypatch):
    import subprocess
    from tv_agent.controllers import ADBController
    out = '  mCurrentFocus=Window{b1523d8 u0 com.example.launcher/com.example.launcher.HomeActivity}\n'
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=out, stderr=''))
    assert ADBController().foreground_package() == 'com.example.launcher'
