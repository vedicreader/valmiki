"Shared fixtures: the app on ramabana's scripted backend."
import time
import pytest
from starlette.testclient import TestClient
from ramabana.agent import Approvals
from ramabana.testing import fake_agent, ScriptedBackend
from valmiki.app import mk_app

def until(f, t=5):
    end = time.time() + t
    while time.time() < end:
        if (v := f()): return v
        time.sleep(.02)
    raise AssertionError('timed out')

@pytest.fixture
def env(tmp_path):
    bes = {}
    def mk(bot, session, cfg):
        a, _ = fake_agent(approvals=Approvals(mode='ask', no_listener='wait', timeout=None), cfg=cfg, session_id=session)
        be = bes[session] = ScriptedBackend(steps=[], token_delay=0)
        a._be = a._be_or_none = lambda job='turn': be
        return a
    app = mk_app(tmp_path, mk=mk, sched=False, push=False)
    c = TestClient(app)
    yield app, c, bes
    app.state.hub.close()

