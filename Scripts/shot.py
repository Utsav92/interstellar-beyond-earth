"""Launch the app in a demo state, let it settle, capture a real Simulator screenshot.
usage: python3 Scripts/shot.py <demo> [more demos...]
"""
import os, pathlib, re, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "Documentation" / "Screenshots"
BUNDLE = "research.interstellar.beyondearth"
listing = subprocess.run(["xcrun", "simctl", "list", "devices", "available"], capture_output=True, text=True).stdout
DEVICE = next(re.search(r"[0-9A-F-]{36}", l).group() for l in listing.splitlines() if "Apple Vision Pro" in l)
for demo in sys.argv[1:]:
    subprocess.run(["xcrun", "simctl", "terminate", DEVICE, BUNDLE], capture_output=True)
    time.sleep(3)
    subprocess.run(["xcrun", "simctl", "launch", DEVICE, BUNDLE, "-demo", demo], check=True, capture_output=True)
    time.sleep(float(os.environ.get("SETTLE", "20")))
    subprocess.run(["xcrun", "simctl", "io", DEVICE, "screenshot", str(OUT / f"visionos_{demo}.png")],
                   check=True, capture_output=True)
    print(OUT / f"visionos_{demo}.png")
