"""Reusable step definitions for testing any app on a real TV.

Every .feature file in features/tv/ is bound here, so a new test for a new app is just a new
feature file: no Python needed. Steps:

    Given the app "com.example.tvapp" is freshly launched
    Given the app under test is freshly launched            (package from --tv-app / TV_APP)
    When I press "BACK, LEFT x3, OK"
    When I press "DOWN x2, OK" and see the screen in "flows/my_flow/step_007.png"
    Then a video is playing full screen
    Then the screen shows "a search box with an on-screen keyboard"
"""
import re
import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from tv_agent.agent import VisionAgent
from tv_agent.controllers import ACTIONS, ADBController
from tv_agent.flow import Flow
from tv_agent.scenario import StepFailed, TVSession
from .conftest import ROOT

scenarios(str(ROOT / 'features' / 'tv'))


def parse_keys(text: str) -> list[str]:
    """'BACK, LEFT x3, OK' -> ['BACK', 'LEFT', 'LEFT', 'LEFT', 'OK']"""
    keys = []
    for part in filter(None, (p.strip() for p in text.split(','))):
        m = re.fullmatch(r'([A-Za-z]+)(?:\s*[x×]\s*(\d+))?', part)
        if not m or m.group(1).upper() not in ACTIONS:
            raise ValueError(f'Unknown key "{part}"; allowed: {", ".join(ACTIONS)} (optionally "KEY x3")')
        keys += [m.group(1).upper()] * int(m.group(2) or 1)
    return keys


@pytest.fixture
def make_session(request, run_dir):
    controller = ADBController(request.config.getoption('--tv-serial'))
    agent = VisionAgent(controller, model=request.config.getoption('--ollama-model'))
    title = re.sub(r'^test_', '', request.node.name).replace('_', ' ')
    return lambda: TVSession(controller, run_dir, title=title, verifier=agent.check)


def _launch(tv_session, request, package: str) -> None:
    tv_session.app = package
    tv_session.launch_fresh(package, wait=request.config.getoption('--launch-wait'))


@given(parsers.parse('the app "{package}" is freshly launched'))
def launch_named_app(tv_session, request, package):
    _launch(tv_session, request, package)


@given('the app under test is freshly launched')
def launch_app_under_test(tv_session, request):
    package = request.config.getoption('--tv-app')
    if not package:
        raise ValueError('Pass --tv-app <package> (or set TV_APP) for "the app under test"')
    _launch(tv_session, request, package)


@when(parsers.parse('I press "{keys}" and see the screen in "{reference}"'))
def press_and_check(tv_session, keys, reference):
    tv_session.navigate(parse_keys(keys), expect=ROOT / reference, screen_name=reference)


@when(parsers.parse('I press "{keys}"'))
def press(tv_session, keys):
    tv_session.navigate(parse_keys(keys))


@then('a video is playing full screen')
def video_playing(tv_session):
    tv_session.assert_playing(tv_session.app, Flow.playback_question)


@then(parsers.parse('the screen shows "{description}"'))
def screen_shows(tv_session, description):
    question = f'Does this screenshot clearly show {description}? Answer "no" if unsure.'
    image = tv_session._snap('Checked by the model')
    yes, reason = tv_session.verifier(image, question)
    tv_session._note(f'Model: {"yes" if yes else "no"} ({reason})')
    if not yes:
        raise StepFailed(f'Expected the screen to show {description}. Model said: {reason}')
