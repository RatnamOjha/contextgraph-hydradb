#!/usr/bin/env python3
"""Render the caption-led local product tour from verified browser captures.

Source captures live in docs/visual-review/contextgraph-demo-scenes. Re-run this
script after regenerating any capture from the local website. Requires Pillow
and FFmpeg with libx264; it makes no network or model calls.
"""
from __future__ import annotations

import subprocess
import tempfile
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
SCENES_DIR = ROOT / "docs/visual-review/contextgraph-demo-scenes"
OUTPUT_DIR = ROOT / "web/media"
OUTPUT = OUTPUT_DIR / "contextgraph-demo-silent-fallback.mp4"
POSTER = OUTPUT_DIR / "contextgraph-demo-poster.jpg"
SUBTITLES = OUTPUT_DIR / "contextgraph-demo-silent.en.srt"
FPS = 30
FADE_SECONDS = 0.30

SCENES = [
    ("01-hero.jpg", 7.0, "For each task, an agent may need only a small part of a connected tool catalog."),
    ("02-walkthrough-1.jpg", 3.0, "Start with the task and the catalog you want to search."),
    ("03-walkthrough-2.jpg", 3.0, "Retrieve the relevant capability and explain why it was selected."),
    ("04-walkthrough-3.jpg", 3.0, "Check declared prerequisites alongside task relevance."),
    ("05-walkthrough-4.jpg", 3.0, "A required tool can add context needed to complete the task."),
    ("06-walkthrough-5.jpg", 3.0, "Report unresolved prerequisites so the host can decide what to do."),
    ("07-support-relationship.jpg", 8.0, "Sample support catalog: refund eligibility depends on order details."),
    ("08-playground-retrieval.jpg", 8.0, "The Playground shows API-backed results from a synthetic catalog, not live customer data."),
    ("09-token-comparison.jpg", 14.0, "One deterministic synthetic fixture. Same checked answer: 8 tools / 533 estimated tokens → 2 tools / 138 estimated tokens (74.1% less). Tool-definition estimate only; no actual LLM usage or production savings."),
    ("10-usecase-retail.jpg", 3.5, "Illustrative retail workflow: investigate a sales dip."),
    ("11-usecase-support.jpg", 3.5, "Illustrative support workflow: inspect order and policy context."),
    ("12-usecase-developer.jpg", 3.5, "Illustrative developer workflow: retrieve documentation capabilities."),
    ("13-usecase-finance.jpg", 3.5, "Illustrative finance workflow: investigate a reconciliation exception."),
    ("14-sdk-snippet.jpg", 10.0, "The Python SDK returns definitions and dependency evidence. Your host executes tools and owns authorization."),
    ("15-final-cta.jpg", 8.0, "Connect a catalog and try ContextGraph in the Playground."),
]


def captioned(source: Path, destination: Path, caption: str) -> None:
    image = Image.open(source).convert("RGBA")
    if image.size != (1920, 1080):
        raise ValueError(f"Expected 1920x1080 capture, got {image.size}: {source}")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    left, top, right, bottom = 118, 850, 1802, 1048
    draw.rounded_rectangle((left, top, right, bottom), radius=22,
                           fill=(24, 42, 31, 242), outline=(199, 239, 57, 255), width=2)
    font_path = "/System/Library/Fonts/Supplemental/Arial.ttf"
    label_font = ImageFont.truetype(font_path, 22)
    font_size = 36 if len(caption) < 125 else 31
    body_font = ImageFont.truetype(font_path, font_size)
    draw.text((left + 36, top + 22), "CONTEXTGRAPH · LOCAL PRODUCT TOUR",
              font=label_font, fill=(205, 239, 83, 255))
    max_width = right - left - 72
    words = caption.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and draw.textbbox((0, 0), candidate, font=body_font)[2] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    while len(lines) > 3 and font_size > 25:
        font_size -= 2
        body_font = ImageFont.truetype(font_path, font_size)
        lines = textwrap.wrap(caption, width=90)
    y = top + 64
    for line in lines[:3]:
        draw.text((left + 36, y), line, font=body_font, fill=(250, 249, 240, 255))
        y += font_size + 8
    Image.alpha_composite(image, overlay).convert("RGB").save(destination, quality=94, optimize=True)


def srt_time(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    whole, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02}:{minutes:02}:{whole:02},{milliseconds:03}"


def write_srt(path: Path) -> None:
    starts = [0.0]
    for _, duration, _ in SCENES[:-1]:
        starts.append(starts[-1] + duration - FADE_SECONDS)
    blocks = []
    for index, ((_, duration, caption), start) in enumerate(zip(SCENES, starts), 1):
        visible_start = start + (FADE_SECONDS / 2 if index > 1 else 0)
        visible_end = start + duration - (FADE_SECONDS / 2 if index < len(SCENES) else 0)
        blocks.append(f"{index}\n{srt_time(visible_start)} --> {srt_time(visible_end)}\n{caption}\n")
    path.write_text("\n".join(blocks), encoding="utf-8")


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    missing = [name for name, _, _ in SCENES if not (SCENES_DIR / name).is_file()]
    if missing:
        raise SystemExit("Missing browser captures: " + ", ".join(missing))

    # The poster is an uncaptioned, directly captured homepage frame.
    Image.open(SCENES_DIR / SCENES[0][0]).convert("RGB").save(POSTER, quality=90, optimize=True)
    write_srt(SUBTITLES)

    with tempfile.TemporaryDirectory(prefix="contextgraph-video-") as temp:
        temp_dir = Path(temp)
        inputs = []
        for index, (filename, _, caption) in enumerate(SCENES):
            path = temp_dir / f"scene-{index:02}.jpg"
            captioned(SCENES_DIR / filename, path, caption)
            inputs.append(path)

        command = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
        for path, (_, duration, _) in zip(inputs, SCENES):
            command += ["-loop", "1", "-framerate", str(FPS), "-t", str(duration), "-i", str(path)]
        filters = []
        for index, (_, duration, _) in enumerate(SCENES):
            filters.append(
                f"[{index}:v]zoompan=z='min(zoom+0.00008,1.025)':d=1:s=1920x1080:fps={FPS},"
                f"trim=duration={duration},setpts=PTS-STARTPTS,format=yuv420p[v{index}]"
            )
        output_label = "v0"
        accumulated = SCENES[0][1]
        for index in range(1, len(SCENES)):
            next_label = f"mix{index}"
            offset = accumulated - FADE_SECONDS
            filters.append(
                f"[{output_label}][v{index}]xfade=transition=fade:duration={FADE_SECONDS}:offset={offset:.3f}[{next_label}]"
            )
            output_label = next_label
            accumulated += SCENES[index][1] - FADE_SECONDS
        command += ["-filter_complex", ";".join(filters), "-map", f"[{output_label}]",
                    "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "21",
                    "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart", str(OUTPUT)]
        subprocess.run(command, check=True)
    print(f"Rendered {OUTPUT.relative_to(ROOT)}")
    print(f"Poster: {POSTER.relative_to(ROOT)}")
    print(f"Subtitles: {SUBTITLES.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
