"""A player a browser can open. It is the video.

The desk does not render pixels and it does not call a video model. The shots
are the frames. Their lengths were fixed so the reel stays under a minute.
"""

from __future__ import annotations

import json
from pathlib import Path


def _clock(seconds: int) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes:02d}:{rest:02d}.000"


def vtt(shots: list[dict]) -> str:
    lines = ["WEBVTT", ""]
    cursor = 0
    for shot in shots:
        start = cursor
        cursor += int(shot["seconds"])
        lines.append(f"{_clock(start)} --> {_clock(cursor)}")
        lines.append(shot["narration"])
        lines.append("")
    return "\n".join(lines)


def player_html(report: dict) -> str:
    payload = json.dumps(
        [{"id": shot["id"], "seconds": shot["seconds"], "narration": shot["narration"], "cite": shot["cite"]} for shot in report["shots"]]
    )
    total = int(report["total_seconds"])
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Developer reel</title>
<style>
  body {{ margin: 0; background: #111; color: #f4f1ea; font: 20px/1.45 Georgia, serif; }}
  main {{ max-width: 760px; margin: 8vh auto; padding: 0 24px; }}
  p.kicker {{ letter-spacing: 0.08em; text-transform: uppercase; font: 12px/1 sans-serif; color: #c8c2b4; }}
  h1 {{ font-size: 34px; font-weight: normal; min-height: 2.6em; }}
  .cite {{ font: 14px/1.4 ui-monospace, monospace; color: #d7d2c8; }}
  .bar {{ height: 4px; background: #333; margin-top: 28px; }}
  .bar span {{ display: block; height: 100%; background: #f4f1ea; width: 0; }}
  button {{ margin-top: 18px; font: 14px sans-serif; padding: 8px 14px; }}
</style>
</head>
<body>
<main>
  <p class="kicker" id="kicker"></p>
  <h1 id="line"></h1>
  <p class="cite" id="cite"></p>
  <div class="bar"><span id="bar"></span></div>
  <button id="play" type="button">Play</button>
</main>
<script>
const shots = {payload};
const total = {total};
const line = document.getElementById("line");
const cite = document.getElementById("cite");
const kicker = document.getElementById("kicker");
const bar = document.getElementById("bar");
const play = document.getElementById("play");
let timer = null;
function show(index, offset) {{
  const shot = shots[index];
  kicker.textContent = shot.id + "  ·  " + shot.seconds + "s";
  line.textContent = shot.narration;
  cite.textContent = shot.cite || "no citation";
  const start = shots.slice(0, index).reduce((sum, item) => sum + item.seconds, 0) + offset;
  bar.style.width = Math.min(100, (start / total) * 100) + "%";
}}
function run() {{
  if (timer) {{ clearTimeout(timer); }}
  let index = 0;
  const step = () => {{
    if (index >= shots.length) {{ play.disabled = false; return; }}
    show(index, 0);
    const wait = shots[index].seconds * 1000;
    index += 1;
    timer = setTimeout(step, wait);
  }};
  play.disabled = true;
  step();
}}
play.addEventListener("click", run);
show(0, 0);
</script>
</body>
</html>
"""


def write_outputs(report: dict, vtt_path: Path | None, html_path: Path | None) -> None:
    if vtt_path is not None:
        vtt_path.parent.mkdir(parents=True, exist_ok=True)
        vtt_path.write_text(vtt(report["shots"]), encoding="utf-8")
    if html_path is not None:
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(player_html(report), encoding="utf-8")
