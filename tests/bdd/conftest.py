"""pytest-bdd wiring: each Gherkin step becomes a card in runs/bdd_<scenario>_<time>/report.html."""
import os
import re
from datetime import datetime, timezone
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]


def pytest_addoption(parser):
    parser.addoption('--tv-serial', default=os.environ.get('TV_SERIAL'),
                     help='ADB serial (IP:port) of the TV for @tv scenarios; or set TV_SERIAL. Without it they are skipped.')
    parser.addoption('--ollama-model', default=os.environ.get('OLLAMA_MODEL', 'qwen3-vl:4b'))
    parser.addoption('--tv-app', default=os.environ.get('TV_APP'), help='Package of the app under test; or set TV_APP')
    parser.addoption('--launch-wait', type=float, default=float(os.environ.get('LAUNCH_WAIT', 15)), help='Seconds to wait after launching the app')


def pytest_configure(config):
    config.addinivalue_line('markers', 'tv: needs a real TV (pass --tv-serial)')


def pytest_collection_modifyitems(config, items):
    if config.getoption('--tv-serial'):
        return
    skip = pytest.mark.skip(reason='needs a real TV: pass --tv-serial <ip>:5555 or set TV_SERIAL')
    for item in items:
        if 'tv' in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def run_dir(request):
    name = re.sub(r'[^a-z0-9]+', '_', request.node.name.lower()).strip('_')[:50]
    return ROOT / 'runs' / f"bdd_{name}_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == 'call':
        item.bdd_outcome = 'PASS' if report.passed else 'FAIL'


@pytest.fixture
def tv_session(request, make_session):
    session = make_session()
    yield session
    path = session.finish(getattr(request.node, 'bdd_outcome', 'ERROR'))
    print(f'\nReport: {path}')


def pytest_bdd_before_step(request, feature, scenario, step, step_func):
    request.getfixturevalue('tv_session').begin_step(step.keyword.strip(), step.name)


def pytest_bdd_step_error(request, feature, scenario, step, step_func, step_func_args, exception):
    request.getfixturevalue('tv_session').fail_step(str(exception))
