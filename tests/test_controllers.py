from io import BytesIO
from PIL import Image
from tv_agent.controllers import DemoController, ACTIONS

def test_demo_search_navigation():
    tv = DemoController()
    tv.press('RIGHT')
    tv.press('RIGHT')
    tv.press('OK')
    assert tv.screen == 'SEARCH'
    assert Image.open(BytesIO(tv.screenshot())).size == (960, 540)

def test_demo_back():
    tv = DemoController()
    tv.press('RIGHT')
    tv.press('OK')
    tv.press('BACK')
    assert tv.screen == 'HOME'

def test_allowed_actions():
    assert 'OK' in ACTIONS


import subprocess
import pytest
from tv_agent.controllers import ADBController


def test_demo_launch_and_back():
    tv = DemoController()
    tv.launch('com.example.app')
    assert tv.screen == 'com.example.app'
    tv.press('BACK')
    assert tv.screen == 'HOME'


def _fake_run(responses, calls):
    def run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=responses.pop(0), stderr='')
    return run


def test_adb_launch_falls_back_to_leanback(monkeypatch):
    calls = []
    responses = ['package:/data/app/base.apk\n', '** No activities found to run, monkey aborted.\n', 'Events injected: 1\n']
    monkeypatch.setattr(subprocess, 'run', _fake_run(responses, calls))
    ADBController('192.168.1.50:5555').launch('com.example.tv')
    assert calls[0][:3] == ['adb', '-s', '192.168.1.50:5555']
    assert 'android.intent.category.LEANBACK_LAUNCHER' in calls[2]


def test_adb_launch_rejects_missing_package(monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, 'run', _fake_run([''], calls))
    with pytest.raises(RuntimeError, match='not installed'):
        ADBController().launch('com.missing.app')
    assert len(calls) == 1


def test_adb_screenshot_rejects_empty_capture(monkeypatch):
    monkeypatch.setattr(subprocess, 'check_output', lambda *a, **k: b'')
    with pytest.raises(RuntimeError, match='blocks screenshots'):
        ADBController().screenshot()
