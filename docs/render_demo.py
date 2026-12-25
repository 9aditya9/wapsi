import json, os, subprocess, pathlib
from PIL import Image, ImageDraw, ImageFont
import matplotlib, imageio_ffmpeg

FONT_DIR = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
def font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), size)

BOLD = font("DejaVuSans-Bold.ttf", 22)
H1 = font("DejaVuSans-Bold.ttf", 30)
MONO = font("DejaVuSansMono-Bold.ttf", 18)
MONO_S = font("DejaVuSansMono.ttf", 14)
BODY = font("DejaVuSans.ttf", 16)
SMALL = font("DejaVuSans.ttf", 14)
BIG = font("DejaVuSansMono-Bold.ttf", 46)

W, H, FPS = 1280, 760, 5
BG, PANEL, INK, MUTED, TEAL, AMBER = "#0a1a26", "#12293a", "#e9f2f7", "#9db4c4", "#35c0a0", "#f0b429"

HERE = pathlib.Path(__file__).resolve().parent
data = json.load(open(HERE / "agentic_demo_trace.json"))
# Repeated nodes are kept as separate rows. A retry is the interesting part of a
# case, and merging "draft" twice into one row would hide that the guard refused
# the first one and the model was asked again.
nodes, counts = [], {}
for entry in data["trace"]:
    name = entry["node"]
    counts[name] = counts.get(name, 0) + 1
    label = name if counts[name] == 1 else f"{name} (retry {counts[name] - 1})"
    nodes.append({"node": label, "ms": entry["ms"], "detail": entry.get("detail", "")})

total_ms = sum(n["ms"] for n in nodes) or data["total_ms"]
start = 0.0
for n in nodes:
    n["start"] = start
    n["end"] = start + n["ms"] / 1000
    start = n["end"]

WHAT = {
    "ingest": "code: case, rail, dates",
    "research": "code retrieves the clause, the model calls lookup_rule",
    "assess": "the model calls compute_compensation — code does the arithmetic",
    "draft": "the model writes the complaint over the evidence",
    "critique": "the model checks its own draft against the tool results",
    "guard": "code: every rupee traced, every citation resolved",
    "close": "done, nothing sent",
}

def wrap(draw, text, fnt, width):
    words, lines, line = text.split(), [], ""
    for w in words:
        trial = (line + " " + w).strip()
        if draw.textlength(trial, font=fnt) <= width:
            line = trial
        else:
            lines.append(line); line = w
    if line:
        lines.append(line)
    return lines

def fmt(t):
    return f"{int(t)//60:02d}:{t%60:04.1f}"

frames_dir = pathlib.Path("/tmp/wapsi-frames"); frames_dir.mkdir(exist_ok=True)
for f in frames_dir.glob("*.png"):
    f.unlink()

duration = total_ms / 1000 + 3.0
frame_count = int(duration * FPS)
for i in range(frame_count):
    t = i / FPS
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 44):
        d.line([(x, 0), (x, H)], fill="#0e2331")
    for y in range(0, H, 44):
        d.line([(0, y), (W, y)], fill="#0e2331")

    d.text((40, 34), "Wapsi case agent — one case, recorded at real pace", font=H1, fill=INK)
    d.text((40, 74), "nothing sped up, no frames dropped: the bars fill at the speed the laptop actually took",
           font=SMALL, fill=MUTED)
    d.rounded_rectangle([1010, 34, 1240, 68], radius=8, outline=AMBER, width=2)
    d.text((1026, 44), "REAL TIME · 1x", font=MONO_S, fill=AMBER)

    d.rounded_rectangle([40, 112, 740, 640], radius=12, fill=PANEL, outline="#2c4b60")
    d.text((60, 130), "THE CASE", font=MONO_S, fill=TEAL)
    qlines = wrap(d, data["question"], BODY, 650)[:3]
    for k, line in enumerate(qlines):
        d.text((60, 152 + k * 22), line, font=BODY, fill=INK)
    d.text((60, 152 + len(qlines) * 22 + 6), f"as of {data['as_of']}", font=SMALL, fill=MUTED)

    y = 240
    for n in nodes:
        done = t >= n["end"]
        running = n["start"] <= t < n["end"] and n["ms"] > 0
        frac = 1.0 if done else (0.0 if not running else (t - n["start"]) / (n["end"] - n["start"]))
        colour = TEAL if done else (AMBER if running else "#3d5464")
        d.text((60, y), n["node"], font=MONO, fill=colour)
        d.rounded_rectangle([190, y + 5, 520, y + 15], radius=5, fill="#0d2331")
        if frac > 0:
            d.rounded_rectangle([190, y + 5, 190 + int(330 * frac), y + 15], radius=5, fill=colour)
        if done and n["ms"] >= 100:
            d.text((534, y), f"{n['ms']/1000:5.1f} s", font=MONO_S, fill=INK)
        elif running:
            d.text((534, y), f"{(t - n['start']):5.1f} s", font=MONO_S, fill=AMBER)
        else:
            d.text((534, y), "   -   ", font=MONO_S, fill="#3d5464")
        if running:
            d.text((60, y + 22), WHAT.get(n["node"], ""), font=SMALL, fill=MUTED)
        y += 52

    d.rounded_rectangle([760, 112, 1240, 640], radius=12, fill=PANEL, outline="#2c4b60")
    d.text((780, 130), "ELAPSED", font=MONO_S, fill=TEAL)
    d.text((780, 152), fmt(min(t, total_ms / 1000)), font=BIG, fill=INK)
    d.text((1000, 176), "of " + fmt(total_ms / 1000), font=MONO_S, fill=MUTED)
    d.line([(780, 220), (1220, 220)], fill="#2c4b60")

    yy = 238
    d.text((780, yy), "NODE", font=MONO_S, fill=MUTED)
    d.text((1140, yy), "SECONDS", font=MONO_S, fill=MUTED)
    yy += 26
    for n in nodes:
        if n["start"] > t:
            continue
        done = t >= n["end"]
        d.text((780, yy), n["node"], font=MONO_S, fill=INK if done else AMBER)
        value = f"{n['ms']/1000:.2f}" if done else f"{(t - n['start']):.1f}"
        d.text((1140, yy), value, font=MONO_S, fill=INK if done else AMBER)
        yy += 24

    if t >= nodes[-1]["end"]:
        d.line([(780, yy + 10), (1220, yy + 10)], fill="#2c4b60")
        d.text((780, yy + 22), "guard: pass", font=MONO, fill=TEAL)
        for k, line in enumerate(["every rupee traced to a tool result,",
                                  "every citation resolved to a retrieved chunk"]):
            d.text((780, yy + 52 + k * 20), line, font=SMALL, fill=MUTED)

    d.line([(40, 664), (1240, 664)], fill="#2c4b60")
    d.text((40, 680), "Model: Qwen2.5-7B-Instruct, 4-bit, llama.cpp, 4 CPU threads on a laptop. Every figure computed by code, not the model.",
           font=SMALL, fill=MUTED)
    d.text((40, 704), f"Case: GRAPH_CASES[3] in wapsi/agent/eval_set.py · tools {data['tools_called']} · wall clock {total_ms/1000:.1f} s · branch agentic, 19 Dec 2026",
           font=SMALL, fill="#7b8c99")

    img.save(frames_dir / f"{i:04d}.png")
    if abs(t - total_ms / 1000 * 0.62) < 1 / FPS:
        img.save(HERE / "demo-agentic-poster.png")

ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
out = str(HERE / "demo-agentic.mp4")
subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS),
                "-i", str(frames_dir / "%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-crf", "30", "-movflags", "+faststart", out], check=True)
print("frames", frame_count, "seconds", round(duration, 1))
print("mp4", round(os.path.getsize(out) / 1024, 1), "KB")
