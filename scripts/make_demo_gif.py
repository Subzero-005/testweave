"""Render docs/demo.gif from real testweave runs on the sample projects.

Usage: python scripts/make_demo_gif.py   (needs Pillow, Node.js, Maven and a JDK;
run `npm ci` in tests/fixtures/projects/node-jest and react-vitest first)

The output is genuine: the script copies the four sample projects into a temporary
"shop" repo, plants one bug in the Node.js API and one in the Java service, runs
the commands below and animates the captured text.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "projects"
OUT = ROOT / "docs" / "demo.gif"
LAYOUT = {
    "web": "react-vitest",
    "api": "node-jest",
    "inventory-service": "java-maven",
    "pricing": "python-pytest",
}
BUGS = [
    ("api/src/cart.js", "item.price * item.quantity", "item.price + item.quantity"),
    (
        "inventory-service/src/main/java/com/example/Inventory.java",
        "available - quantity",
        "available + quantity",
    ),
]
COMMANDS = ["testweave test", "testweave test api/src/cart.js::subtotal"]
WIDTH_CHARS, FONT_SIZE, PAD = 96, 15, 16
MAX_DETAIL_LINES = 3
BG, FG = (24, 26, 33), (220, 223, 228)
COLORS = {
    "red": (240, 98, 98),
    "green": (120, 210, 120),
    "yellow": (230, 200, 90),
    "cyan": (110, 190, 230),
    "dim": (130, 136, 148),
}
FONTS = [
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "C:/Windows/Fonts/consola.ttf",
]


def make_repo(tmp: Path) -> Path:
    repo = tmp / "shop"
    for name, fixture in LAYOUT.items():
        shutil.copytree(
            FIXTURES / fixture,
            repo / name,
            symlinks=True,
            ignore=shutil.ignore_patterns("target", ".pytest_cache", "__pycache__"),
        )
    for rel, old, new in BUGS:
        path = repo / rel
        text = path.read_text(encoding="utf-8")
        if old not in text:
            sys.exit(f"could not plant the bug in {rel}")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return repo


def shorten(lines: list[str]) -> list[str]:
    """Keep each failure's header, location and first detail lines."""
    kept: list[str] = []
    detail = 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("✗"):
            detail = -1
        elif detail >= 0 and line.startswith("    ") and not stripped.startswith(("✗", "✓")):
            detail += 1 if stripped else 0
            if detail > MAX_DETAIL_LINES:
                continue
        elif line.startswith("  ") and detail == -1:
            detail = 0
        if stripped.startswith("at ") or "\tat " in line or (detail > 0 and not stripped):
            continue
        if line.startswith(("  ✗", "FAILED", "PASSED")) and kept and kept[-1].strip():
            kept.append("")
        kept.append(line.replace("\t", "    ")[:WIDTH_CHARS])
    return kept


def capture(repo: Path, command: str) -> list[str]:
    env = {**os.environ, "NO_COLOR": "1", "COLUMNS": str(WIDTH_CHARS)}
    done = subprocess.run(
        [sys.executable, "-m", "testweave", *command.split()[1:]],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    text = done.stdout.replace(str(repo) + os.sep, "")
    return shorten(text.rstrip().splitlines())


def color_for(line: str) -> tuple[int, int, int]:
    stripped = line.strip()
    if stripped.startswith("✓"):
        return COLORS["green"]
    if stripped.startswith(("✗", "FAILED")):
        return COLORS["red"]
    if stripped.startswith("PASSED"):
        return COLORS["green"]
    if stripped.startswith("testweave:"):
        return COLORS["dim"]
    if line.startswith("    ") and ("(" in stripped and stripped.endswith(")")):
        return COLORS["cyan"]
    return FG


def main() -> int:
    font_path = next((f for f in FONTS if Path(f).exists()), None)
    font = ImageFont.truetype(font_path, FONT_SIZE) if font_path else ImageFont.load_default()
    char_w = font.getbbox("M")[2]
    line_h = FONT_SIZE + 6
    with tempfile.TemporaryDirectory() as tmp:
        repo = make_repo(Path(tmp))
        scenes = [(command, capture(repo, command)) for command in COMMANDS]
    rows = max(len(output) for _, output in scenes) + 2
    size = (PAD * 2 + char_w * WIDTH_CHARS, PAD * 2 + line_h * rows)

    def frame(typed: str, output: list[str]) -> Image.Image:
        image = Image.new("RGB", size, BG)
        draw = ImageDraw.Draw(image)
        draw.text((PAD, PAD), "$ ", font=font, fill=COLORS["green"])
        draw.text((PAD + char_w * 2, PAD), typed, font=font, fill=FG)
        for i, line in enumerate(output):
            draw.text((PAD, PAD + line_h * (i + 1)), line, font=font, fill=color_for(line))
        return image

    frames: list[Image.Image] = []
    durations: list[int] = []
    for command, output in scenes:
        frames.append(frame("", []))
        durations.append(600)
        for n in range(1, len(command) + 1):
            frames.append(frame(command[:n], []))
            durations.append(55)
        durations[-1] = 500
        for shown in range(1, len(output) + 1):
            frames.append(frame(command, output[:shown]))
            durations.append(90)
        durations[-1] = 4500
    OUT.parent.mkdir(exist_ok=True)
    frames[0].save(OUT, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    for command, output in scenes:
        print(f"$ {command}", *output, sep="\n")
    print(f"wrote {OUT} ({len(frames)} frames, {sum(durations) / 1000:.1f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
