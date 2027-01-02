"""Run one of two bundled fictional journals in an isolated, disposable store."""

import argparse
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.learning import LearningPipeline
from app.memory import Store
from app.memory_models import IngestionInput, SourceInput
from app.twin_atlas import AtlasRequest, build


def seed(store, lang):
    text = (ROOT / f"docs/examples/atlas.{lang}.md").read_text(encoding="utf-8")
    pipe = LearningPipeline(store)
    source = pipe.register(
        SourceInput(kind="document", name="Fictional design journal")
    )
    source = pipe.approve(source["id"], expected_revision=1)
    run = pipe.ingest(
        source["id"],
        IngestionInput(
            mode="journal", content=text, expected_source_revision=source["revision"]
        ),
    )
    if run["status"] != "completed" or len(run["items"]) != 12:
        raise RuntimeError("Unexpected demo journal")
    for item in run["items"]:
        store.confirm(item["memory_id"], [], 1)


def show(store, lang):
    question = "设计评审" if lang == "zh" else "Design review"
    atlas = build(store, AtlasRequest(language=lang))
    for source in atlas.core:
        print(f"{source.key}: {source.text}")
    example = build(store, AtlasRequest(language=lang, question=question))
    print(example.answer)
    (rule,) = example.patterns
    for branch in rule.branches:
        focus = rule.focus.model_copy(update={"replies": (branch.value,)})
        response = build(
            store, AtlasRequest(language=lang, question=question, follow=focus)
        )
        print(f"  {branch.value} → {response.answer}")
        for row in response.patterns[0].evidence:
            print(f"    {row.at.date()} · {row.choice} · {row.reasons}")


def serve(root, port, *, with_ui=True):
    import uvicorn
    from app.config import Settings, get_settings
    from app.main import app
    from fastapi.staticfiles import StaticFiles

    web = ROOT / "frontend/dist"
    if with_ui and not (web / "index.html").is_file():
        raise SystemExit("Build the local UI first: cd frontend && npm run build")
    token = secrets.token_urlsafe(32)
    config = Settings(
        _env_file=None,
        app_name="Agent-Me · Demo",
        personal_enabled=True,
        personal_data_dir=str(root),
        personal_token=token,
        knowledge_dir=str(ROOT / "knowledge"),
        llm_base_url="",
        llm_api_key="",
        llm_model="",
    )
    app.dependency_overrides[get_settings] = lambda: config
    if with_ui:
        app.mount("/", StaticFiles(directory=web, html=True))
    print(f"Demo only · http://127.0.0.1:{port} · Ctrl+C to discard", flush=True)
    print(f"Workspace token: {token}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=("zh", "en"), default="en")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--web", action="store_true", help="Serve the API and built UI")
    mode.add_argument("--api", action="store_true", help="Serve just the local API")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        workspace = Store(temp)
        seed(workspace, args.lang)
        show(workspace, args.lang)
        if args.web or args.api:
            serve(temp, args.port, with_ui=args.web)
