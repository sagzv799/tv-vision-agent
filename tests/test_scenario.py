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
