"""Choices stick, chat apps answer here on the same plan, and finished answers can be copied, shared and downloaded."""
import io
import zipfile

import yaml
from fastapi.testclient import TestClient

from switchboard.catalog import Catalog
from switchboard.config import Config
from switchboard.credits import Ledger
from switchboard.engine import Engine
from switchboard.router import Router, classify
from switchboard.store import Store
from switchboard.web.app import create_app

from .conftest import MOCK_MODELS, make_home

PLAN_MODELS = MOCK_MODELS + [
    {"provider": "claude-code", "id": "sonnet", "label": "Claude Code - Sonnet (your Claude plan)", "q": 8.5,
     "price": [0, 0], "features": ["cli", "tools", "code"]},
    {"provider": "claude-app", "id": "chat", "label": "Claude chat (open app and paste answer)", "price": [0, 0],
     "features": ["handoff", "chat", "manual_only"]},
    {"provider": "codex-images", "id": "default", "label": "Codex images", "q": 9, "price": [0, 0], "features": ["cli", "image_gen"]},
]


def router(tmp_path):
    cfg = Config(make_home(tmp_path / "h", models=PLAN_MODELS))
    return Router(Catalog(PLAN_MODELS), Ledger(cfg, Store(cfg.db_path)))


def test_chat_app_choice_answers_here_on_the_same_plan(tmp_path):
    r = router(tmp_path)
    q = "where is errachidia"
    plan = r.plan(q, {"mock", "claude-code", "claude-app"}, classify(q), model="claude-app:chat")
    assert plan.provider == "claude-code"  # no copy and paste, the answer comes back here
    assert any("answers here through" in x for x in plan.reasons)
    assert not plan.needs_confirmation
    # Without Claude Code on any machine, the copy-paste route is still what you picked.
    manual = r.plan(q, {"mock", "claude-app"}, classify(q), model="claude-app:chat")
    assert manual.provider == "claude-app" and manual.needs_confirmation  # the chat skips this for a route you picked


def test_picture_requests_leave_a_text_only_choice_for_that_message(tmp_path):
    r = router(tmp_path)
    q = "build me a picture for nature in morocco"
    avail = {"mock", "claude-code", "claude-app", "codex-images"}
    for choice in ("claude-code:sonnet", "claude-app:chat"):
        plan = r.plan(q, avail, classify(q), model=choice)
        assert plan.provider == "codex-images", choice
        assert any("can't make pictures" in w and "stays selected" in w for w in plan.warnings), choice
    # The next ordinary question still uses the choice.
    nxt = r.plan("where is errachidia", avail, classify("where is errachidia"), model="claude-code:sonnet")
    assert nxt.provider == "claude-code"


def test_old_default_does_not_block_files_in_the_task_folder(tmp_path):
    home = make_home(tmp_path / "h")
    raw = yaml.safe_load((home / "config.yaml").read_text())
    raw["permissions"] = {"cli_agents_can_edit": False}  # what older installs wrote as the default
    (home / "config.yaml").write_text(yaml.safe_dump(raw))
    assert Config(home).task_folder_edits is True
    raw["permissions"]["edit_choice_saved"] = True  # switched off in Settings on purpose
    (home / "config.yaml").write_text(yaml.safe_dump(raw))
    assert Config(home).task_folder_edits is False


ANSWER = "# Errachidia\n\nA city in **south-east Morocco**, on the Ziz river.\n\n- Region: Drâa-Tafilalet\n- Altitude: 1,060 m\n\n```\ncode stays as is\n```\n"


def finished(engine, task_id="t1"):
    folder = engine.config.output_dir / task_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "view.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "notes.txt").write_text("private")
    engine.store.save_task(task_id, "done", prompt="where is errachidia", result=ANSWER, output_path=str(folder),
                           plan={"model_label": "Mock Large", "provider": "mock"})


def test_download_share_and_stop_sharing(tmp_path):
    engine = Engine(Config(make_home(tmp_path / "hub")))
    finished(engine)
    engine.store.save_task("t2", "running", prompt="later")
    with TestClient(create_app(engine), client=("203.0.113.9", 5000)) as client:
        assert client.get("/api/tasks/t1/export?format=md").status_code == 401
        client.headers["Authorization"] = "Bearer test-token"
        md = client.get("/api/tasks/t1/export?format=md")
        assert md.status_code == 200 and "south-east Morocco" in md.text and "where is errachidia" in md.text
        assert "attachment" in md.headers["content-disposition"] and ".md" in md.headers["content-disposition"]
        docx = client.get("/api/tasks/t1/export?format=docx")
        with zipfile.ZipFile(io.BytesIO(docx.content)) as z:
            body = z.read("word/document.xml").decode()
        assert "south-east Morocco" in body and "Drâa-Tafilalet" in body
        pdf = client.get("/api/tasks/t1/export?format=pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and pdf.content.rstrip().endswith(b"%%EOF")
        assert client.get("/api/tasks/t1/export?format=exe").status_code == 400
        assert client.get("/api/tasks/t2/export?format=md").status_code == 404  # not finished yet

        share = client.post("/api/tasks/t1/share").json()
        token = share["url"].rsplit("/", 1)[-1]
        assert client.post("/api/tasks/t1/share").json()["url"] == share["url"]  # same link each time
        assert client.post("/api/tasks/t2/share").status_code == 404
        anon = TestClient(create_app(engine), client=("203.0.113.10", 5000))
        page = anon.get(f"/s/{token}")
        assert page.status_code == 200 and "south-east Morocco" in page.text and "noindex" in page.text
        assert anon.get(f"/s/{token}/file", params={"path": "view.png"}).status_code == 200
        assert anon.get(f"/s/{token}/file", params={"path": "notes.txt"}).status_code == 404  # pictures only
        assert anon.get(f"/s/{token}/file", params={"path": "../../secrets.env"}).status_code in (400, 404)
        assert anon.get("/s/not-a-token").status_code == 404
        assert client.delete("/api/tasks/t1/share").status_code == 200
        assert anon.get(f"/s/{token}").status_code == 404


def test_no_share_links_under_household_security(tmp_path, monkeypatch):
    engine = Engine(Config(make_home(tmp_path / "hub")))
    finished(engine)
    token = engine.store.share_token("t1")
    import switchboard.security as security
    monkeypatch.setattr(security, "protected_mode", lambda cfg: True)
    with TestClient(create_app(engine), client=("203.0.113.9", 5000)) as client:
        client.headers["Authorization"] = "Bearer test-token"
        assert client.post("/api/tasks/t1/share").status_code == 403
        assert client.get(f"/s/{token}").status_code == 404
