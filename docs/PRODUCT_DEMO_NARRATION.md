# ContextGraph narrated product demo

The public homepage uses `web/media/contextgraph-demo.mp4`. It contains the
ElevenLabs AAC narration and a rebuilt H.264 visual track from the verified
local website captures. The original ElevenLabs export's voice track was
preserved; the video was rebuilt to remove its stale caption overlay and
unintended black/brand end slate. English captions are provided as a native
WebVTT track and an editable SRT download. The full transcript is also in the
homepage disclosure.

## Transcript

> Imagine your AI agent has access to dozens of tools, but for any single
> request, it probably needs only a few. That's where ContextGraph comes in.
> Here's how it works. Start with a task and your existing tool catalog.
> ContextGraph finds relevant capabilities, follows declared dependencies, and
> flags anything that's missing. Take a refund request. In this example,
> checking eligibility requires order details first. ContextGraph makes that
> relationship explicit. Inside the Playground, you can see the selected tools
> and their dependencies. Your application still handles tool execution. Now,
> here's the interesting part. In one synthetic test, the full catalog used
> eight tool definitions estimated at 533 tokens. ContextGraph selected just
> two at 138. That's roughly 74% less tool-definition context with the same
> verified fixture answer. These are estimates, not actual model usage or
> production savings, and it's not limited to customer support. The same
> approach can work across retail, developer tools, finance, and internal
> operations. With the Python SDK, you control execution while ContextGraph
> handles tool-context retrieval. ContextGraph: give your agents the right
> tools, not every tool you have.

This English transcript was checked against the supplied narration with a
local speech recognizer. No audio was uploaded to a transcription service.

## Rebuild locally

```sh
.venv/bin/python scripts/render_narrated_product_demo.py
```

Inputs: the retained local voiceover at
`docs/media/contextgraph-demo-voiceover.m4a` and the 15 actual browser captures
in `docs/visual-review/contextgraph-demo-scenes/`. The renderer uses the
transcript timings in the script to pace each UI state, creates the H.264 video
track, copies the AAC voice track without re-encoding it, writes SRT and WebVTT
captions, and applies MP4 fast-start metadata. It does not call a model or a
paid service.

The former silent video remains available as
`web/media/contextgraph-demo-silent-fallback.mp4`; the silent renderer writes
that file and its separate subtitle file. No API, retrieval, Olist, or
deployment configuration changes are part of this video integration.

## Final verification

The final narrated MP4 is 86.3 seconds, 1920×1080 at 30 fps, H.264 video with
44.1 kHz stereo AAC audio, and 4,625,805 bytes. The AAC packet hash matches the
supplied narration; only the video track was re-encoded. The narration has
31 synchronized English caption cues and ends with the final spoken CTA. The
video has no black end slate; FFmpeg found no black interval over 0.1 seconds
and no silence interval over one second. Headless Chrome decoded unmuted audio,
loaded all caption cues, and passed the homepage, Playground, and mobile-width
checks. Representative frames are in
[`docs/visual-review/contextgraph-demo-narrated-contact-sheet.jpg`](visual-review/contextgraph-demo-narrated-contact-sheet.jpg).

## Evidence limits

The narrated token comparison is from one deterministic synthetic support
fixture. The 533 and 138 figures estimate serialized tool-definition context;
they are not actual LLM token usage, cost, production savings, or a broad
benchmark result. The video demonstrates retrieval and dependency assembly,
not end-to-end agent execution or customer data access.
