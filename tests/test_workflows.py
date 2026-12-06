from tin_local.agents import AgentAnswer
from tin_local.config import load_site
from tin_local.workflows.prompt_panel import generate
from tin_local.workflows.visibility import score


def test_panel():
    assert len(generate(load_site("gslawfirm"))) == 36


def test_visibility_score():
    s = load_site("gslawfirm")
    r = score(AgentAnswer("GS Law Firm https://sunitha.sindhole.com", [], "fake", "test", 0), s)
    assert r["brand_mentioned"] and r["domain_cited"]
