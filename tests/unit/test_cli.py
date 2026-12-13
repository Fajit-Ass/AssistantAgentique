import pytest

import src.agent.demo_live as demo_live
import src.cli as cli


def test_demo_live_dispatches_to_live_runner(monkeypatch):
    calls = []
    monkeypatch.setattr(demo_live, "run_live_demos", calls.append)

    assert cli.main(["demo", "--live"]) == 0
    assert len(calls) == 1


def test_demo_requires_exactly_one_mode():
    with pytest.raises(SystemExit):
        cli.main(["demo"])
    with pytest.raises(SystemExit):
        cli.main(["demo", "--offline", "--live"])
