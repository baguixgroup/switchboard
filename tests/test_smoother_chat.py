"""Fixes from real use: picture requests recognised, picture-only routes don't stick to ordinary questions."""
from switchboard.catalog import Catalog
from switchboard.config import Config
from switchboard.credits import Ledger
from switchboard.router import Router, classify
from switchboard.store import Store

from .conftest import MOCK_MODELS, make_home

MODELS = MOCK_MODELS + [
    {"provider": "codex-images", "id": "default", "label": "Codex images", "q": 9, "price": [0, 0], "features": ["cli", "image_gen"]},
]


def test_picture_requests_are_recognised():
    for p in ("build me a picture for nature in morocco", "make a nice photo of Marrakech at night", "draw a cat",
              "Can you create an image of the Atlas mountains?"):
        assert classify(p).category == "image_gen", p
    for p in ("where is errachidia", "build a website for my bakery", "write a python script that resizes pictures"):
        assert classify(p).category != "image_gen", p


def test_picture_route_does_not_answer_questions_with_pictures(tmp_path):
    cfg = Config(make_home(tmp_path / "h", models=MODELS))
    r = Router(Catalog(MODELS), Ledger(cfg, Store(cfg.db_path)))
    avail = {"mock", "codex-images"}
    pic = r.plan("build me a picture for nature in morocco", avail, classify("build me a picture for nature in morocco"),
                 model="codex-images:default")
    assert pic.provider == "codex-images"
    q = r.plan("where is errachidia", avail, classify("where is errachidia"), model="codex-images:default")
    assert q.provider == "mock" and any("only makes pictures" in w for w in q.warnings)
    auto = r.plan("build me a picture for nature in morocco", avail, classify("build me a picture for nature in morocco"))
    assert auto.provider == "codex-images"
