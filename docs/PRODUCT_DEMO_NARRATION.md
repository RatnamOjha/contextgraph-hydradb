# ContextGraph product tour narration

**Target duration:** about 70 seconds at a calm, conversational pace.
**Voice direction:** natural, confident, conversational founder delivery. Leave small pauses between sections. Do not use robotic system speech.

| Time | Visual | Narration |
| --- | --- | --- |
| 0:00–0:11 | A broad tool catalog appears. | “An agent can have access to dozens or hundreds of tools. But for any one request, most of those definitions are just extra context.” |
| 0:11–0:22 | The task card enters: “Can this order be refunded?” | “ContextGraph starts with the task and the catalog you choose. It looks for the capabilities that fit that request.” |
| 0:22–0:34 | `check_eligibility` is highlighted. | “Here, the relevant capability is the refund eligibility check. The result also explains why that tool was selected.” |
| 0:34–0:46 | A directed `DEPENDS_ON` edge reveals `get_order`. | “The graph adds the declared prerequisite: retrieve the order first. If a required dependency is missing, ContextGraph reports it so the host can decide what to do.” |
| 0:46–0:57 | The focused set is compared with the full catalog. | “In one deterministic local fixture, both fixed workflows returned the same checked answer: eight definitions became two. The token figures are estimates, not model usage or production savings.” |
| 0:57–1:10 | Retail, support, developer, and finance sample labels appear, then the SDK snippet. | “The same context-layer pattern can apply across business domains. Developers connect a catalog and retrieve tools with the Python SDK. Your agent host still executes them and owns authorization.” |

This script is a narration aid for the accessible in-page animation. No audio was synthesized or sent to an external service.

## Video rendering status

No standalone MP4 was produced. The browser preview host was unavailable for this run, and the desktop browser window could not be controlled, so a capture of the real product interface could not be reliably verified. Although `ffmpeg` is installed, encoding a slideshow without the rendered site would not be an honest capture of the actual product. The website therefore uses the accessible SVG walkthrough instead of shipping a fabricated video file.
