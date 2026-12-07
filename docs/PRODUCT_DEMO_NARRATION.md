# ContextGraph product demo script

The local product tour is a caption-led, narration-free MP4. No system TTS or
external voice service was used. This editable narration draft can be recorded
with a human voice later; the matching subtitle cues are in
[`web/media/contextgraph-demo.en.srt`](../web/media/contextgraph-demo.en.srt).

| Approx. section | Visual | Editable narration draft |
| --- | --- | --- |
| Intro | Homepage hero and catalog | An agent can connect to many tools, but a single request usually needs only a few. ContextGraph retrieves a focused set for the task. |
| Walkthrough | Five-stage interactive animation | Start with a task and catalog. Retrieve the relevant capability, follow declared prerequisites, and make unresolved dependencies visible to the host. |
| Relationship | Support refund prerequisite graph | This synthetic support catalog declares that refund eligibility depends on order details. The graph makes that relationship inspectable. |
| Playground | API-backed support fixture | The Playground returns results from a synthetic catalog. The host application chooses arguments and executes tools. |
| Comparison | Full catalog and retrieved set | In one deterministic synthetic fixture, both fixed workflows returned the same checked answer. The full catalog exposed eight tool definitions with an estimated 533 tokens; ContextGraph exposed two with an estimated 138. These are tool-definition estimates, not actual LLM usage or production cost savings. |
| Use cases | Retail, support, developer, finance tabs | These are illustrative workflow examples, not live integrations. The same context-layer pattern can apply to different catalogs. |
| SDK and close | Python example and final call to action | The SDK returns selected definitions and dependency evidence. Your host application executes tools and owns authorization. |

## Recreate the MP4

The video was assembled from browser-captured 1920×1080 screenshots of the
local ContextGraph website. The capture set is retained in
[`docs/visual-review/contextgraph-demo-scenes/`](visual-review/contextgraph-demo-scenes/)
so the encoding is reproducible without backend, model, or network calls.

```sh
.venv/bin/python scripts/render_product_demo.py
ffprobe -v error -show_entries format=duration:stream=codec_name,width,height,r_frame_rate -of default=noprint_wrappers=1 web/media/contextgraph-demo.mp4
```

The renderer adds high-contrast captions, gentle camera movement, and brief
crossfades, then encodes H.264 with FFmpeg. It writes the MP4, poster, and
editable English SRT under `web/media/`. The homepage keeps the interactive
walkthrough and provides native video controls, a transcript, and a subtitle
download. The video does not autoplay and loads only when requested.

## Evidence limits

The token comparison is from one deterministic synthetic support fixture. The
numbers estimate serialized tool-definition context only; they do not measure
actual model input/output tokens, latency, billing, general benchmark results,
or production savings. The video demonstrates retrieval and dependency
assembly, not end-to-end agent execution or customer data access.
