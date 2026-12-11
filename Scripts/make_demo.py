#!/usr/bin/env python3
"""Cut build/demo/tour.mov (Scripts/record_demo.sh) into a captioned two-minute demo."""
import json, re, subprocess, sys, wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "build/demo"
OUT = ROOT / "Documentation/Demo/interstellar_demo.mp4"
FPS, TOTAL = 30, 120.0
# sections with a set length (seconds); everything else is sped up to fill the rest
FIXED = {"lab": 6.0, "complete": 6.0, "unreal": 6.0, "results": 12.0, "end": 6.0}
# full-resolution crops that make the in-game result panels readable
ZOOM = {"lab": "crop=1120:630:1360:764", "complete": "crop=960:540:1440:772"}
FONT = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"

# section: (caption, narration)
TEXT = {
    "title": ("INTERSTELLAR: Beyond Earth  |  Apple Vision Pro Simulator", "Interstellar: Beyond Earth."),
    "intro": ("Story intro", "A silent station, and a signal from deep space."),
    "hangar": ("Spacecraft hangar: paint and cabin options", "Customise the Odyssey X1 in the hangar."),
    "solar": ("Solar system map", "Explore a map of the solar system."),
    "lab": ("AI laboratory: AutoDock results", "The A I lab shows how the docking pilot performed."),
    "startup": ("Mission 01: power, navigation, target, NOVA, flight modes", "Mission one. Power up, lock the station, ask Nova, and pick a flight mode."),
    "approach": ("Approach: six degrees of freedom flight with autopilot", "Cross the debris field to Meridian station."),
    "autodock": ("AutoDock neural pilot (Core ML) with predicted path", "At forty metres, a neural network takes over and flies the docking."),
    "docked": ("Docked", ""),
    "pause": ("Comfort and accessibility settings", "Comfort settings are one pause away."),
    "station": ("Board the station and recover the data", "Board the station and recover the data."),
    "eva": ("Spacewalk: tether, inspection and repairs", "Then step outside: recover a module, inspect the collar, and repair the antenna and solar array."),
    "return": ("Return to the ship", ""),
    "complete": ("Mission complete", "Mission complete."),
    "training": ("Docking academy", "Practise in the docking academy."),
    "free": ("Free exploration", "Or just explore."),
    "unreal": ("Mac version in Unreal Engine 5 (screenshots)", "The same mission also runs on the Mac, in Unreal Engine."),
    "results": ("", "The results. Mission complete, with no hull damage. In five hundred test dockings, the neural pilot never failed, and was much faster than the classic autopilot, but used more fuel."),
    "end": ("", "Mission one is playable today. More worlds are still to come."),
}
END_CARD = ["INTERSTELLAR: BEYOND EARTH",
            "Playable now: Mission 01, Orbital Rendezvous",
            "Not built yet: Moon, Mars and Saturn flights",
            "Simulator capture, scripted pilot. Not tested on a headset."]


def run(*a):
    subprocess.run([str(x) for x in a], check=True)


def results_card(path):
    """Large readable page: this recording's mission result and the saved AutoDock evaluation."""
    log = (WORK / "tour.log").read_text()
    t, score, hull, fuel = re.search(r"t=([\d.]+) .*?status=1 score=(\d+) hull=([\d.]+) fuel=([\d.]+)", log).groups()
    res = ROOT / "AICompanion/autodock/results"
    ev = json.loads((res / "evaluation.json").read_text())
    curve = [r.get("success_full", 0) for r in json.loads((res / "ppo_log.json").read_text())]
    im = Image.new("RGB", (1920, 1080), (8, 11, 20))
    d = ImageDraw.Draw(im)
    f = lambda s: ImageFont.truetype(FONT, s)
    white, grey, cyan, green, amber = (240, 244, 250), (140, 150, 170), (90, 200, 250), (110, 230, 140), (255, 180, 80)
    d.text((100, 60), "RESULTS", font=f(72), fill=white)
    d.text((100, 170), "Mission 01 run shown in this video", font=f(34), fill=cyan)
    tiles = [("Objectives", "10 / 10"), ("Score", f"{int(score):,}"), ("Time", f"{int(float(t)) // 60}:{int(float(t)) % 60:02d}"),
             ("Hull", f"{float(hull):.0%}"), ("Fuel left", f"{int(float(fuel) + 0.5)} kg")]
    for i, (k, v) in enumerate(tiles):
        x = 100 + i * 348
        d.rounded_rectangle((x, 222, x + 324, 380), 18, fill=(22, 28, 46))
        d.text((x + 28, 242), k, font=f(28), fill=grey)
        d.text((x + 28, 290), v, font=f(60), fill=green)
    d.text((100, 436), "Docking pilots: 500 test starts each (simulation only)", font=f(34), fill=cyan)
    cols = [100, 620, 860, 1100, 1420]
    for x, h in zip(cols, ["Pilot", "Docked", "Failed", "Time to dock", "Fuel used"]):
        d.text((x, 492), h, font=f(30), fill=grey)
    rows = [("Classic autopilot", "pd_guidance"), ("Neural, PPO (in game)", "ppo"), ("Neural, SAC", "sac")]
    for i, (name, key) in enumerate(rows):
        r, y = ev[key], 546 + i * 58
        cells = [name, f"{r['success']:.0%}", f"{r['crash_or_reject']:.0%}",
                 "-" if r["seconds_to_dock"] is None else f"{r['seconds_to_dock']:.0f} s",
                 "-" if r["fuel_kg"] is None else f"{r['fuel_kg']:.1f} kg"]
        for x, c in zip(cols, cells):
            d.text((x, y), c, font=f(40), fill=amber if key == "sac" else white)
    d.text((100, 742), "Neural pilot success while training", font=f(30), fill=grey)
    box = (100, 790, 1160, 990)
    d.rounded_rectangle(box, 14, fill=(22, 28, 46))
    pts = [(box[0] + 20 + (box[2] - box[0] - 40) * i / (len(curve) - 1), box[3] - 20 - (box[3] - box[1] - 40) * v)
           for i, v in enumerate(curve)]
    d.line(pts, fill=cyan, width=5, joint="curve")
    d.text((box[0] + 20, box[1] + 100), "0% to 100%", font=f(24), fill=grey)
    for i, (line, colour) in enumerate([("Core checks: 60 passed, 0 failed", green),
                                        ("Mission completes in the", white), ("Simulator and in Unreal", white),
                                        ("SAC training failed", amber), ("No headset testing yet", amber)]):
        d.text((1230, 794 + i * 42), line, font=f(30), fill=colour)
    im.save(path)


def text(name, content, size, x, y, box=True):
    f = WORK / f"txt_{name}.txt"
    f.write_text(content)
    b = ":box=1:boxcolor=black@0.55:boxborderw=14" if box else ""
    return f"drawtext=fontfile='{FONT}':textfile='{f}':expansion=none:fontsize={size}:fontcolor=white:x={x}:y={y}{b}"


start = float((WORK / "start.txt").read_text())
marks = [(float(t) - start, n, float(s)) for t, n, s in
         re.findall(r"TOUR ([\d.]+) (\w+) ([\d.]+)", (WORK / "tour.log").read_text())]
sections = [(n, a, b - a, speed) for (a, n, speed), (b, _, _) in zip(marks, marks[1:])]
scale = (TOTAL - sum(FIXED.values())) / sum(d for n, _, d, _ in sections if n not in FIXED)

timeline, parts, frames_done, clock = [], [], 0, 0.0
order = ([s for s in sections if s[0] != "end"] + [("unreal", 0, 0, 0), ("results", 0, 0, 0)]
         + [s for s in sections if s[0] == "end"])
for name, begin, length, speed in order:
    out_len = FIXED.get(name, length * scale)
    timeline.append((name, clock, out_len))
    clock += out_len
    frames = round(clock * FPS) - frames_done
    frames_done += frames
    caption = TEXT[name][0]
    vf = []
    part = WORK / f"part_{len(parts):02d}.mp4"
    encode = ["-frames:v", frames, "-r", FPS, "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
              "-pix_fmt", "yuv420p", part]
    if name == "results":
        results_card(WORK / "results.png")
        run("ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", FPS, "-i", WORK / "results.png", *encode)
    elif name == "unreal":
        stills = [ROOT / f"Documentation/Screenshots/unreal_{s}.png" for s in ("approach", "chase", "dock")]
        inputs = []
        for s in stills:
            inputs += ["-loop", "1", "-framerate", FPS, "-t", FIXED["unreal"] / 3, "-i", s]
        graph = "".join(f"[{i}:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1[v{i}];"
                        for i in range(3))
        graph += "[v0][v1][v2]concat=n=3:v=1:a=0," + text(name, caption, 38, "(w-text_w)/2", "h-200")
        run("ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, *encode)
    else:
        rate = length / out_len
        vf.append(f"setpts=(PTS-STARTPTS)/{rate},fps={FPS}")
        # tighten the framing, except where a menu sits far to the side
        if name in ZOOM:
            vf.append(ZOOM[name] + ",scale=1920:1080:flags=lanczos")
        else:
            vf.append("scale=1920:1080" if name in ("hangar", "solar") else "crop=3328:1872:256:180,scale=1920:1080")
        vf.append("tpad=stop_mode=clone:stop_duration=10,setsar=1")
        if name == "end":
            vf.append("drawbox=0:0:iw:ih:black@0.72:fill")
            for i, line in enumerate(END_CARD):
                vf.append(text(f"end{i}", line, 58 if i == 0 else 38, "(w-text_w)/2", 340 + i * 95 + (20 if i else 0), box=False))
        else:
            if caption:
                vf.append(text(name, caption, 38, 48, 40))
            shown = rate * (speed if speed > 0 else 1)
            vf.append(text(name + "_x", f"FAST MOTION {shown:.1f}x", 28, "w-text_w-48", 46))
        run("ffmpeg", "-v", "error", "-y", "-ss", begin, "-t", length, "-i", WORK / "tour.mov",
            "-vf", ",".join(vf), *encode)
    parts.append(part)
    print(f"{name:9s} {clock - out_len:6.1f}s  {out_len:5.1f}s")

(WORK / "parts.txt").write_text("".join(f"file '{p}'\n" for p in parts))

# narration (macOS system voice), squeezed if a line is longer than its section
voices = []
for name, at, length in timeline:
    line = TEXT[name][1] if "--voice" in sys.argv else ""
    if not line:
        continue
    f = WORK / f"say_{name}.wav"
    run("say", "-v", "Samantha", "--data-format=LEI16@22050", "-o", f, line)
    with wave.open(str(f)) as w:
        spoken = w.getnframes() / w.getframerate()
    # short sections may let the sentence run into a following section that has no line of its own
    index = [t[0] for t in timeline].index(name)
    room = length
    for later, _, extra in timeline[index + 1:]:
        if TEXT[later][1]:
            break
        room += extra
    tempo = max(1.0, spoken / max(room - 0.3, 0.5))
    if tempo > 1.25:
        print(f"warning: narration for {name} sped up {tempo:.2f}x")
    voices.append((f, at + 0.2, tempo))

inputs, graph = [], []
for i, (f, at, tempo) in enumerate(voices):
    inputs += ["-i", f]
    graph.append(f"[{i + 1}:a]atempo={tempo},aresample=48000,adelay={int(at * 1000)}:all=1,volume=1.5[a{i}]")
# soft original drone under the voice
drone = ("aevalsrc='0.035*sin(2*PI*55*t)+0.022*sin(2*PI*82.5*t)*(0.6+0.4*sin(2*PI*0.07*t))"
         "+0.012*sin(2*PI*220.4*t)*(0.5+0.5*sin(2*PI*0.11*t))+0.008*sin(2*PI*329.6*t)*(0.5+0.5*sin(2*PI*0.05*t))'"
         f":s=48000:d={TOTAL},afade=t=in:d=3,afade=t=out:st={TOTAL - 4}:d=4[bed]")
graph.append(drone)
graph.append("[bed]" + "".join(f"[a{i}]" for i in range(len(voices))) +
             f"amix=inputs={len(voices) + 1}:normalize=0,alimiter=limit=0.95,aformat=channel_layouts=stereo[mix]")
run("ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", WORK / "parts.txt", *inputs,
    "-filter_complex", ";".join(graph), "-map", "0:v", "-map", "[mix]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
    "-t", TOTAL, "-movflags", "+faststart", OUT)
print(OUT)
