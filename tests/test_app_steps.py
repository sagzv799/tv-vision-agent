import pytest
from tests.bdd.test_app_steps import parse_keys


def test_parse_keys_expands_repeats():
    assert parse_keys('BACK, left x3, OK') == ['BACK', 'LEFT', 'LEFT', 'LEFT', 'OK']
    assert parse_keys('DOWN×2') == ['DOWN', 'DOWN']


def test_parse_keys_rejects_unknown():
    with pytest.raises(ValueError, match='Unknown key'):
        parse_keys('HOME')
