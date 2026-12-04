"""Static route and legacy-flow checks for the vanilla-JS frontend."""
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.page_controls = set()
        self.details_depth = 0
        self.legacy_text = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if attrs.get("data-page"):
            self.page_controls.add(attrs["data-page"])
        if tag == "details":
            self.details_depth += 1

    def handle_endtag(self, tag):
        if tag == "details":
            self.details_depth = max(0, self.details_depth - 1)


def test_primary_navigation_is_small_and_legacy_routes_remain_available():
    parser = _PageParser()
    parser.feed((ROOT / "web/index.html").read_text())
    assert {"overview", "playground", "docs"} <= parser.page_controls
    assert {"graph", "learning", "registry", "evaluations"} <= parser.page_controls
    assert {"page-overview", "page-playground", "page-graph", "page-learning",
        "page-registry", "page-evaluations", "page-docs"} <= parser.ids
    assert {"runTask", "orderSelect", "answerText", "objectiveList"} <= parser.ids


def test_playground_has_accessible_task_input_and_real_retrieval_controls():
    html = (ROOT / "web/index.html").read_text()
    assert 'id="demoTask"' in html and 'for="demoTask"' in html
    assert 'id="runDemoRetrieval"' in html
    assert 'id="demoGraph"' in html and 'id="demoTechnical"' in html
    app = (ROOT / "web/app.js").read_text()
    assert 'api(`/api/demo/retrieve/${encodeURIComponent(catalog)}`' in app
    assert "result.edges" in app and "result.missing_dependencies" in app


def test_demo_renderer_declares_missing_dependencies_before_displaying_them():
    app = (ROOT / "web/app.js").read_text()
    declaration = app.index('const complete=!!result.complete;const missing=result.missing_dependencies||[],omitted=result.omitted_tool_ids||[]')
    display = app.index("missingBox.hidden=!notes.length")
    assert declaration < display
    assert declaration < app.index("const sdkMode=mode===")
    assert 'mode==="static"?\'strategy="static"\'' in app


def test_demo_renderer_distinguishes_missing_prerequisites_from_budget_omissions():
    app = (ROOT / "web/app.js").read_text()
    assert '"MISSING DECLARED PREREQUISITE"' in app
    assert '"CANDIDATES OMITTED BY TOOL BUDGET"' in app
    assert 'Other candidates omitted by the tool budget:' in app
