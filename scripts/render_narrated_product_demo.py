#!/usr/bin/env python3
"""Assemble the narrated product tour from captured UI states and voiceover.

The supplied ElevenLabs MP4 is retained as a local source. This renderer uses
its AAC voiceover and rebuilds only the visuals from the verified browser
captures, so the old burned-in captions/watermark and black end slate are not
repeated. The browser displays the synchronized WebVTT captions as a native
track. Requires Pillow and FFmpeg with libx264.
"""
from __future__ import annotations

import subprocess
import tempfile
import textwrap
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SCENES_DIR = ROOT / "docs/visual-review/contextgraph-demo-scenes"
VOICEOVER = ROOT / "docs/media/contextgraph-demo-voiceover.m4a"
OUTPUT = ROOT / "web/media/contextgraph-demo.mp4"
SRT = ROOT / "web/media/contextgraph-demo.en.srt"
VTT = ROOT / "web/media/contextgraph-demo.en.vtt"
FPS = 30
FADE = 0.30

# Visible intervals match the locally transcribed narration sections. The
# transition overlap is added to each clip (except the final one) so each
# scene boundary remains at the stated narration timestamp.
SCENES = [
    ("01-hero.jpg", 11.28),
    ("02-walkthrough-1.jpg", 2.04),
    ("03-walkthrough-2.jpg", 2.04),
    ("04-walkthrough-3.jpg", 2.04),
    ("05-walkthrough-4.jpg", 2.04),
    ("06-walkthrough-5.jpg", 2.04),
    ("07-support-relationship.jpg", 9.56),
    ("08-playground-retrieval.jpg", 7.92),
    ("09-token-comparison.jpg", 13.12),
    ("08-playground-retrieval.jpg", 13.12),
    ("10-usecase-retail.jpg", 2.24),
    ("11-usecase-support.jpg", 2.24),
    ("12-usecase-developer.jpg", 2.24),
    ("13-usecase-finance.jpg", 2.24),
    ("14-sdk-snippet.jpg", 6.80),
    ("15-final-cta.jpg", 5.325),
]

# English ASR transcript from the supplied audio, recognized locally with the
# cached faster-whisper tiny.en model. It is aligned to the narration timings.
CAPTIONS = [
    (0.00, 3.92, "Imagine your AI agent has access to dozens of tools,"),
    (3.92, 7.72, "but for any single request, it probably needs only a few."),
    (7.72, 9.96, "That's where ContextGraph comes in."),
    (9.96, 11.28, "Here's how it works."),
    (11.28, 14.44, "Start with a task and your existing tool catalog."),
    (14.44, 17.28, "ContextGraph finds relevant capabilities,"),
    (17.28, 19.28, "follows declared dependencies,"),
    (19.28, 21.48, "and flags anything that's missing."),
    (21.48, 23.12, "Take a refund request."),
    (23.12, 25.92, "In this example, checking eligibility requires"),
    (25.92, 27.72, "order details first."),
    (27.76, 31.04, "ContextGraph makes that relationship explicit."),
    (31.04, 32.44, "Inside the Playground,"),
    (32.44, 35.68, "you can see the selected tools and their dependencies."),
    (35.68, 38.96, "Your application still handles tool execution."),
    (38.96, 41.32, "Now, here's the interesting part."),
    (41.32, 43.08, "In one synthetic test,"),
    (43.08, 46.24, "the full catalog used eight tool definitions"),
    (46.24, 49.52, "estimated at 533 tokens."),
    (49.52, 53.88, "ContextGraph selected just two at 138."),
    (53.88, 57.88, "That's roughly 74% less tool-definition context"),
    (57.88, 60.56, "with the same verified fixture answer."),
    (60.56, 63.52, "These are estimates, not actual model usage"),
    (63.52, 65.20, "or production savings,"),
    (65.20, 67.60, "and it's not limited to customer support."),
    (67.60, 70.12, "The same approach can work across retail,"),
    (70.12, 74.16, "developer tools, finance, and internal operations."),
    (74.16, 77.44, "With the Python SDK, you control execution"),
    (77.44, 80.96, "while ContextGraph handles tool-context retrieval."),
    (80.96, 83.28, "ContextGraph: give your agents"),
    (83.28, 86.28, "the right tools, not every tool you have."),
]


def timestamp(seconds: float, separator: str) -> str:
    millis = round(seconds * 1000)
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    whole, millis = divmod(millis, 1000)
    return f"{hours:02}:{minutes:02}:{whole:02}{separator}{millis:03}"


def write_captions() -> None:
    srt_blocks = []
    vtt_blocks = ["WEBVTT", ""]
    for index, (start, end, text) in enumerate(CAPTIONS, 1):
        lines = textwrap.wrap(text, width=43)
        body = "\n".join(lines)
        srt_blocks.append(
            f"{index}\n{timestamp(start, ',')} --> {timestamp(end, ',')}\n{body}\n"
        )
        vtt_blocks.append(
            f"{timestamp(start, '.')} --> {timestamp(end, '.')}\n{body}\n"
        )
    SRT.write_text("\n".join(srt_blocks), encoding="utf-8")
    VTT.write_text("\n".join(vtt_blocks), encoding="utf-8")


def main() -> None:
    missing = [str(path) for path in (VOICEOVER,) if not path.is_file()]
    missing += [name for name, _ in SCENES if not (SCENES_DIR / name).is_file()]
    if missing:
        raise SystemExit("Missing render inputs: " + ", ".join(missing))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    write_captions()

    with tempfile.TemporaryDirectory(prefix="contextgraph-narrated-") as temp:
        visual_only = Path(temp) / "visual-only.mp4"
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        clip_durations = [duration + (FADE if i < len(SCENES) - 1 else 0)
                          for i, (_, duration) in enumerate(SCENES)]
        for (filename, _), clip_duration in zip(SCENES, clip_durations):
            cmd += ["-loop", "1", "-framerate", str(FPS), "-t", str(clip_duration),
                    "-i", str(SCENES_DIR / filename)]

        filters = []
        for index, clip_duration in enumerate(clip_durations):
            filters.append(
                f"[{index}:v]zoompan=z='min(zoom+0.00008,1.025)':d=1:"
                f"s=1920x1080:fps={FPS},trim=duration={clip_duration},"
                f"setpts=PTS-STARTPTS,format=yuv420p[v{index}]"
            )
        output = "v0"
        offset = SCENES[0][1]
        for index in range(1, len(SCENES)):
            label = f"mix{index}"
            filters.append(
                f"[{output}][v{index}]xfade=transition=fade:duration={FADE}:"
                f"offset={offset:.3f}[{label}]"
            )
            output = label
            offset += SCENES[index][1]
        cmd += ["-filter_complex", ";".join(filters), "-map", f"[{output}]", "-an",
                "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt",
                "yuv420p", "-r", str(FPS), "-movflags", "+faststart", str(visual_only)]
        subprocess.run(cmd, check=True)

        # Preserve the ElevenLabs AAC stream exactly; only the UI visual track
        # is encoded again to remove stale captions and the black end slate.
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(visual_only), "-i", str(VOICEOVER),
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy",
            "-movflags", "+faststart", str(OUTPUT),
        ], check=True)
    print(f"Narrated demo: {OUTPUT.relative_to(ROOT)}")
    print(f"Transcript subtitles: {SRT.relative_to(ROOT)}")
    print(f"Native captions track: {VTT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
