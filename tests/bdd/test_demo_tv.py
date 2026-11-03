"""Step definitions for features/demo_tv.feature (simulated TV; runs anywhere)."""
import pytest
from pytest_bdd import given, parsers, scenarios, then, when
from tv_agent.controllers import DemoController
from tv_agent.scenario import TVSession
from .conftest import ROOT

scenarios(str(ROOT / 'features' / 'demo_tv.feature'))


@pytest.fixture
def make_session(run_dir):
    return lambda: TVSession(DemoController(), run_dir, title='Demo TV: open Search', key_wait=0)


@given('the demo TV is on the home screen')
def home(tv_session):
    assert tv_session.controller.screen == 'HOME'
    tv_session.navigate([], screen_name='home screen')


@when(parsers.parse('I move right to "{item}"'))
def move_right_to(tv_session, item):
    tv = tv_session.controller
    tv_session.navigate(['RIGHT'] * (tv.items.index(item) - tv.focus), screen_name=f'{item} focused')


@when('I press OK')
def press_ok(tv_session):
    tv_session.navigate(['OK'], screen_name='after OK')


@then(parsers.parse('the "{screen}" screen is shown'))
def screen_shown(tv_session, screen):
    assert tv_session.controller.screen == screen, f'Expected {screen}, got {tv_session.controller.screen}'
