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


def test_public_homepage_has_business_agnostic_story_and_qualified_evidence():
    html = (ROOT / "web/index.html").read_text()
    assert "Give your agents the right tools." in html
    assert "Not every tool you have." in html
    for section in ('id="product"', 'id="explainer"', 'id="how-it-works"',
                    'id="use-cases"', 'id="usecase-panel"'):
        assert section in html
    assert "74.1%" in html and "533" in html and "138" in html
    assert "Single deterministic local fixture" in html
    assert "not active customer integrations" in html
    assert 'customer-support.refunds.check_eligibility' in html
    assert 'customer-support.orders.get_order' in html
    assert 'developer-tools.context7.resolve-library-id' in html
    assert 'data-page="playground"' in html or 'data-go="playground"' in html


def test_public_interactions_are_keyboard_accessible_and_respect_reduced_motion():
    html = (ROOT / "web/index.html").read_text()
    app = (ROOT / "web/app.js").read_text()
    css = (ROOT / "web/public.css").read_text()
    assert 'aria-controls="publicNavLinks"' in html
    assert 'role="tablist"' in html and 'aria-selected="true"' in html
    assert 'id="explainerPlay"' in html and 'id="productVideo"' in html
    assert 'data-explainer-step' not in html
    assert 'event.key==="ArrowRight"' in app and 'event.key==="Home"' in app
    assert 'walkthroughVideo.play()' in app and 'videoPlayStatus' in app
    assert '@media (max-width: 390px)' in css and '@media (max-width: 760px)' in css
    assert '@media (prefers-reduced-motion: reduce)' in css
    assert 'body.workspace-view .site-nav' in css


def test_final_polish_copy_and_homepage_destinations_are_accurate():
    html = (ROOT / "web/index.html").read_text()
    app = (ROOT / "web/app.js").read_text()
    assert "See how it works" in html and "Watch the demo" not in html
    assert "ContextGraph retrieves and assembles tool definitions" in html
    assert "Your host application receives that context and executes the tools." in html
    assert 'data-go="graph"' in html
    assert 'data-page="docs"' in html and 'data-go="playground"' in html
    for destination in ("product", "explainer", "how-it-works", "use-cases"):
        assert f'id="{destination}"' in html
        assert f'href="#{destination}"' in html
    for tab in ("retail", "support", "developer", "finance"):
        assert f"{tab}:{{title:" in app
        assert f'data-usecase="{tab}"' in html
    assert "SAMPLE WORKFLOW · NOT A LIVE INTEGRATION" in html
    assert "$$('[data-usecase]').forEach" in app
    assert 'button.addEventListener("click",()=>showUseCase(button.dataset.usecase))' in app
    assert 'el.addEventListener("click",()=>navigate(el.dataset.go))' in app


def test_context7_conditional_example_matches_registered_demo_rule():
    html = (ROOT / "web/index.html").read_text()
    app = (ROOT / "web/app.js").read_text()
    css = (ROOT / "web/public.css").read_text()
    assert "developer-tools.context7.query-docs" in html
    assert "developer-tools.context7.resolve-library-id" in html
    assert "context7_library_id_missing" in html
    assert "Resolve library ID first, then query documentation." in app
    assert "Use /facebook/react; query documentation directly." in app
    assert '"PREREQUISITE EDGE SKIPPED"' in app
    assert 'id="libraryIdMissing"' in html and 'id="libraryIdKnown"' in html
    assert 'data-state="missing"' in html and 'graph.dataset.state=hasLibraryId?"known":"missing"' in app
    assert ".known-library[hidden] { display: none; }" in css


def test_homepage_video_is_native_controlled_captioned_and_lazy_loaded():
    html = (ROOT / "web/index.html").read_text()
    assert "id=\"product-video\"" in html
    assert '<video id="productVideo" controls playsinline preload="none"' in html
    assert 'aria-label="ContextGraph narrated product walkthrough"' in html
    assert 'aria-describedby="productVideoCaption"' in html
    assert 'poster="/assets/media/contextgraph-demo-poster.jpg"' in html
    assert 'src="/assets/media/contextgraph-demo.mp4" type="video/mp4"' in html
    assert '<track kind="captions" src="/assets/media/contextgraph-demo.en.vtt" srclang="en" label="English">' in html
    assert 'id="explainerPlay"' in html and 'id="productVideo"' in html
    assert 'id="productVideoTranscript"' not in html
    assert 'Read the video transcript' not in html and 'download>Download editable English subtitles' not in html
    assert 'Watch the walkthrough.' in html
    assert "autoplay" not in html
    for asset in ("contextgraph-demo.mp4", "contextgraph-demo-poster.jpg", "contextgraph-demo.en.srt", "contextgraph-demo.en.vtt", "contextgraph-demo-silent-fallback.mp4"):
        assert (ROOT / "web/media" / asset).is_file()


def test_mobile_catalog_and_how_it_works_cards_can_grow_without_overlap():
    css = (ROOT / "web/public.css").read_text()
    mobile_breakpoint = css.split('@media (max-width: 900px)', 1)[1].split('@media (max-width: 760px)', 1)[0]
    mobile = css.split('@media (max-width: 390px)', 1)[1].split('@media (prefers-reduced-motion', 1)[0]
    how_card = css.split('.how-card {', 1)[1].split('}', 1)[0]
    how_footer = css.split('.how-card small {', 1)[1].split('}', 1)[0]
    hero_copy = css.split('.hero-copy {', 1)[1].split('}', 1)[0]
    hero_footnote = css.split('.hero-footnote {', 1)[1].split('}', 1)[0]
    assert 'grid-template-columns: minmax(0,.78fr) minmax(32px,.38fr) minmax(0,1.2fr)' in mobile
    assert 'min-width: 0' in how_card and 'display: flex' in how_card
    assert 'position: absolute' not in how_footer and 'margin-top: auto' in how_footer
    assert '.selected-tool>span { min-width: 0; }' in css
    assert 'min-width: 0' in hero_copy and 'flex-wrap: wrap' in hero_footnote
    assert 'grid-template-columns: minmax(0,.78fr) minmax(32px,.38fr) minmax(0,1.2fr)' in mobile_breakpoint
    assert 'clamp(12px,4vw,16px)' in mobile_breakpoint
    assert 'background: #f8f6ef' in mobile_breakpoint
