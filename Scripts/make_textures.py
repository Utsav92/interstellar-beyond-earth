"""Rendered Earth view, sky dome and surface textures (numpy + Pillow).

  python Scripts/make_textures.py            (needs the NASA map in build/dl, see Scripts/fetch_nasa.sh)

The Earth and sky are pre-rendered for the exact viewpoint of the game (the viewer never
leaves the neighbourhood of the station compared with the planet), so lighting, cloud
shadows and atmospheric haze cost nothing at run time. Geometry must match make_assets.py.
Clouds, stars, galaxy band and surface textures are procedural art, not measured data.
"""
import pathlib
import numpy as np
from PIL import Image, ImageFilter

Image.MAX_IMAGE_PIXELS = None
ROOT = pathlib.Path(__file__).resolve().parents[1]
PLANETS = ROOT / "SharedAssets" / "Planets"
MATERIALS = ROOT / "SharedAssets" / "Materials"
MATERIALS.mkdir(parents=True, exist_ok=True)
F = np.float32
rng = np.random.default_rng(11)

# shared geometry (station frame, +Y radially outward)
EARTH_CENTRE = np.array([0, -780, 0], F)
EARTH_RADIUS = 735.0
CAP_DEG = 20.6
LIMB_DEG = np.degrees(np.arcsin(EARTH_RADIUS / 780.0))
SUN = np.array([0.55, 0.5, 0.35], F)
SUN /= np.linalg.norm(SUN)


def save(arr, path, quality=92):
    img = Image.fromarray((np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8))
    img.save(path, quality=quality) if path.suffix == ".jpg" else img.save(path, optimize=True)
    print("wrote", path.relative_to(ROOT), img.size)


_lattice = rng.random((96, 96, 96), dtype=F)


def noise3(p):
    i = np.floor(p).astype(np.int32)
    f = p - i
    f = f * f * (3 - 2 * f)
    i %= 96
    j = (i + 1) % 96
    x0, y0, z0 = i[..., 0], i[..., 1], i[..., 2]
    x1, y1, z1 = j[..., 0], j[..., 1], j[..., 2]
    fx, fy, fz = f[..., 0], f[..., 1], f[..., 2]
    a = _lattice[x0, y0, z0] * (1 - fx) + _lattice[x1, y0, z0] * fx
    b = _lattice[x0, y1, z0] * (1 - fx) + _lattice[x1, y1, z0] * fx
    c = _lattice[x0, y0, z1] * (1 - fx) + _lattice[x1, y0, z1] * fx
    d = _lattice[x0, y1, z1] * (1 - fx) + _lattice[x1, y1, z1] * fx
    return (a * (1 - fy) + b * fy) * (1 - fz) + (c * (1 - fy) + d * fy) * fz


def fbm(p, octaves, gain=0.55):
    total, amp, norm = 0, 0.5, 0
    for k in range(octaves):
        total = total + amp * noise3(p * F(2.03 ** k) + F(17.1 * k))
        norm += amp
        amp *= gain
    return total / F(norm)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def dirs(w, h, theta_max):
    """Row = polar angle from +Y, column = azimuth (0 = forward -Z). Matches make_assets.py."""
    a = (np.arange(w, dtype=F) + 0.5) / w * F(2 * np.pi)
    t = (np.arange(h, dtype=F) + 0.5) / h * F(theta_max)
    a, t = np.meshgrid(a, t)
    return np.stack([np.sin(t) * np.sin(a), np.cos(t), -np.sin(t) * np.cos(a)], -1).astype(F)


# ---------------------------------------------------------------- Earth cap
def earth():
    W, H = 4096, 1280
    n = dirs(W, H, np.radians(CAP_DEG))
    lat0, lon0 = np.radians(3.0), np.radians(74.0)      # ocean below, India towards the horizon
    up = np.array([np.cos(lat0) * np.cos(lon0), np.cos(lat0) * np.sin(lon0), np.sin(lat0)], F)
    east = np.array([-np.sin(lon0), np.cos(lon0), 0], F)
    north = np.cross(up, east)
    g = n[..., :1] * east + n[..., 1:2] * up - n[..., 2:3] * north
    lat = np.arcsin(np.clip(g[..., 2], -1, 1))
    lon = np.arctan2(g[..., 1], g[..., 0])

    src = ROOT / "build" / "dl" / "world.topo.bathy.200401.3x21600x10800.jpg"
    img = Image.open(src)
    img.draft("RGB", (10800, 5400))
    bm = np.asarray(img.convert("RGB"))
    bh, bw = bm.shape[:2]
    x = (lon / (2 * np.pi) + 0.5) * bw - 0.5
    y = (0.5 - lat / np.pi) * bh - 0.5
    x0, y0 = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]

    def tap(dx, dy):
        return bm[np.clip(y0 + dy, 0, bh - 1), (x0 + dx) % bw].astype(F) / 255

    ground = (tap(0, 0) * (1 - fx) + tap(1, 0) * fx) * (1 - fy) + (tap(0, 1) * (1 - fx) + tap(1, 1) * fx) * fy
    del bm, img
    water = smooth(0.02, 0.07, ground[..., 2] - ground[..., 0])[..., None]
    fine = fbm(g * F(420), 3)[..., None]
    ground = ground * (1 + (fine - 0.5) * (0.28 * (1 - water) + 0.05 * water))   # terrain grain

    def cloud_density(q):
        warp = np.stack([fbm(q * F(9) + F(k * 5.7), 3) for k in range(3)], -1) - 0.5
        q = q * np.array([1, 1, 1.7], F) + warp * F(0.11)
        weather = smooth(0.40, 0.66, fbm(q * F(7), 4))
        puffs = fbm(q * F(48), 5, 0.6)
        streaks = fbm(q * np.array([22, 22, 70], F), 4)
        d = smooth(0.46, 0.76, puffs) * weather
        d = d + 0.55 * smooth(0.52, 0.78, streaks) * smooth(0.35, 0.7, fbm(q * F(13) + F(3), 3))
        return np.clip(d, 0, 1).astype(F)

    cloud = cloud_density(g)
    sun_g = SUN[0] * east + SUN[1] * up - SUN[2] * north
    toward = cloud_density(g + sun_g * F(0.0035))
    shadow = cloud_density(g + sun_g * F(0.0075))

    p = EARTH_CENTRE + n * F(EARTH_RADIUS)
    v = -p / np.linalg.norm(p, axis=-1, keepdims=True)
    mu = np.clip((n * v).sum(-1), 0, 1)[..., None]
    ndl = (n * SUN).sum(-1)[..., None]
    day = smooth(-0.1, 0.25, ndl)
    light = np.clip(ndl, 0, 1) * 1.05 + 0.12 * day

    ground = np.power(ground, F(0.88)) * np.array([1.08, 1.08, 1.12], F)
    ground = ground * (1 - water) + (ground * 0.55 + np.array([0.012, 0.075, 0.17], F)) * water
    lit = ground * light * (1 - 0.55 * shadow[..., None] * day)
    r = 2 * (n * SUN).sum(-1, keepdims=True) * n - SUN
    spec = np.clip((r * v).sum(-1, keepdims=True), 0, 1)
    ripple = 0.6 + 0.8 * fbm(g * F(900), 3)[..., None]
    lit = lit + water * day * ripple * (0.55 * spec ** 80 + 0.10 * spec ** 10) * np.array([1.0, 0.92, 0.75], F)

    relief = np.clip((cloud - toward) * 1.6, -0.5, 0.5)[..., None]
    cloud_col = np.array([0.97, 0.98, 1.0], F) * (np.clip(light, 0, 1) * 0.92 + relief * 0.45 * day)
    alpha = np.clip(cloud[..., None] * 1.08, 0, 0.97)
    lit = lit * (1 - alpha) + cloud_col * alpha

    haze = np.clip(np.power(1 - mu, F(2.6)), 0, 1)
    air = np.array([0.30, 0.55, 0.95], F) * (0.25 + 0.85 * np.clip(ndl, 0, 1))
    lit = lit * (1 - 0.88 * haze) + air * 0.88 * haze
    rim = smooth(0.16, 0.0, mu)
    lit = lit * (1 - rim) + np.array([0.62, 0.80, 1.0], F) * (0.35 + 0.65 * day) * rim
    lit = lit + np.array([0.01, 0.03, 0.07], F) * (1 - mu) * day

    night = ROOT / "build" / "dl" / "BlackMarble_2016_3km.jpg"
    if night.exists() and float(day.min()) < 0.99:
        nm = Image.open(night)
        nm.draft("RGB", (6750, 3375))
        nm = np.asarray(nm.convert("RGB"))
        nh, nw = nm.shape[:2]
        lights = nm[np.clip(((0.5 - lat / np.pi) * nh).astype(int), 0, nh - 1),
                    ((lon / (2 * np.pi) + 0.5) * nw).astype(int) % nw].astype(F) / 255
        lit = lit + lights * (1 - day) * (1 - alpha) * 1.3
    lit = 1 - np.exp(-lit * 1.55)                    # gentle filmic shoulder
    out = Image.fromarray((np.clip(lit * 1.12, 0, 1) * 255).astype(np.uint8))
    out = out.filter(ImageFilter.UnsharpMask(radius=1.4, percent=60, threshold=2))
    out.save(PLANETS / "earth_view.jpg", quality=92)
    print("wrote earth_view.jpg", out.size)


# ---------------------------------------------------------------- sky dome
def sky():
    W, H = 4096, 2048
    d = dirs(W, H, np.pi)
    img = np.zeros((H, W, 3), F)

    pole = np.array([0.35, 0.82, 0.45], F)
    pole /= np.linalg.norm(pole)
    off = (d * pole).sum(-1)
    band = np.exp(-(off / 0.23) ** 2)
    clumps = fbm(d * F(6), 6, 0.6)
    dust = smooth(0.45, 0.68, fbm(d * F(11) + F(9), 6, 0.62)) * np.exp(-(off / 0.09) ** 2)
    glow = band * smooth(0.3, 0.8, clumps) * (1 - 0.8 * dust)
    img += glow[..., None] * np.array([0.115, 0.10, 0.115], F)
    img += (band ** 3 * smooth(0.45, 0.8, fbm(d * F(14) + F(2), 5)) * (1 - dust))[..., None] * np.array([0.08, 0.06, 0.045], F)
    for centre, colour, size in (((-0.45, 0.22, -0.86), (0.09, 0.035, 0.12), 0.26), ((0.55, 0.38, -0.74), (0.02, 0.07, 0.12), 0.22)):
        c = np.array(centre, F)
        c /= np.linalg.norm(c)
        fall = np.exp(-((1 - (d * c).sum(-1)) / (size * size)))
        wisps = smooth(0.42, 0.78, fbm(d * F(9) + fbm(d * F(5), 4)[..., None] * F(2.5), 6, 0.62))
        img += (fall * wisps)[..., None] * np.array(colour, F)

    # stars: uniform on the sphere, extra density along the band
    def stars(count, lo, hi, power, in_band):
        z = rng.uniform(-1, 1, count)
        a = rng.uniform(0, 2 * np.pi, count)
        s = np.stack([np.sqrt(1 - z * z) * np.cos(a), z, np.sqrt(1 - z * z) * np.sin(a)], -1)
        if in_band:
            s -= pole * ((s @ pole) * rng.uniform(0.7, 1.0, count))[:, None]
            s /= np.linalg.norm(s, axis=1, keepdims=True)
        x = (np.arctan2(s[:, 0], -s[:, 2]) % (2 * np.pi)) / (2 * np.pi) * W
        y = np.arccos(np.clip(s[:, 1], -1, 1)) / np.pi * H
        b = lo + (hi - lo) * rng.random(count) ** power
        tint = np.array([(1, 1, 1), (0.75, 0.85, 1), (1, 0.88, 0.7), (1, 0.78, 0.62)], F)[rng.choice(4, count, p=[0.5, 0.25, 0.18, 0.07])]
        xi, yi = x.astype(int) % W, np.clip(y.astype(int), 0, H - 1)
        np.add.at(img, (yi, xi), tint * b[:, None])
        for k in np.flatnonzero(b > 0.75):
            stretch = 1 / max(0.2, np.sin(y[k] / H * np.pi))
            for dy in range(-3, 4):
                for dx in range(-4, 5):
                    fall = np.exp(-((dx / stretch) ** 2 + dy * dy) / 1.3) * 0.55 * b[k]
                    img[np.clip(yi[k] + dy, 0, H - 1), (xi[k] + dx) % W] += tint[k] * fall

    stars(60000, 0.03, 0.35, 6, False)
    stars(70000, 0.02, 0.25, 5, True)
    stars(1400, 0.2, 1.0, 4, False)

    # atmosphere seen edge-on, just outside the planet's limb
    gamma = np.degrees(np.arccos(np.clip(-d[..., 1], -1, 1)))
    h = gamma - F(LIMB_DEG)
    horizontal = d.copy()
    horizontal[..., 1] = 0
    horizontal /= np.linalg.norm(horizontal, axis=-1, keepdims=True) + 1e-6
    sunside = 0.62 + 0.38 * np.clip((horizontal * SUN).sum(-1) * 1.4, 0, 1)
    inner = np.exp(-np.clip(h, 0, None) / 0.55)
    outer = np.exp(-np.clip(h, 0, None) / 2.1)
    veil = (h > -1.5)[..., None]
    img = img * (1 - np.clip(outer, 0, 0.95)[..., None] * veil)
    img += veil * sunside[..., None] * (inner[..., None] * np.array([0.50, 0.75, 1.0], F)
                                        + (outer * 0.55)[..., None] * np.array([0.08, 0.30, 0.85], F))
    img += (np.exp(-((h - 4.2) / 0.28) ** 2) * 0.07)[..., None] * np.array([0.45, 0.9, 0.55], F)

    ang = np.degrees(np.arccos(np.clip((d * SUN).sum(-1), -1, 1)))
    img += smooth(1.5, 1.1, ang)[..., None] * np.array([1.0, 0.98, 0.93], F)
    img += (np.exp(-ang / 2.4) * 0.75 + np.exp(-ang / 12) * 0.16)[..., None] * np.array([1.0, 0.88, 0.68], F)
    save(img, PLANETS / "sky_view.jpg", 93)

    # environment for reflections, standard equirectangular (top row = +Y)
    ew, eh = 512, 256
    e = dirs(ew, eh, np.pi)
    below = smooth(LIMB_DEG + 6, LIMB_DEG - 8, np.degrees(np.arccos(np.clip(-e[..., 1], -1, 1))))[..., None]
    patch = fbm(e * F(3.5), 4)[..., None]
    env = np.array([0.025, 0.03, 0.045], F) * (1 - below) + (np.array([0.16, 0.30, 0.52], F) + patch * 0.35) * below
    a = np.degrees(np.arccos(np.clip((e * SUN).sum(-1), -1, 1)))[..., None]
    env += np.exp(-(a / 9) ** 2) * np.array([1.6, 1.5, 1.3], F) + np.exp(-a / 45) * 0.12
    save(np.roll(env, ew // 2, axis=1), PLANETS / "environment.png")   # forward in the centre column


# ---------------------------------------------------------------- map planets (illustrative art)
def planets():
    import json
    W, H = 512, 256
    d = dirs(W, H, np.pi)
    lat = d[..., 1]
    wob = fbm(d * F(4), 5)
    for b in json.loads((ROOT / "SharedGameplayData/PlanetData/solar_system.json").read_text())["bodies"]:
        key, c = b["id"], np.array(b["color"], F)
        n = fbm(d * F(5) + F(len(key) * 3.1), 6, 0.62)[..., None]
        if key == "earth":
            continue                                  # uses the NASA map
        if key in ("jupiter", "saturn", "uranus", "neptune", "venus"):
            amp = {"jupiter": 0.55, "saturn": 0.3, "venus": 0.18}.get(key, 0.1)
            bands = np.sin(lat * F(26) + (wob - 0.5) * F(7)) * 0.5 + np.sin(lat * F(61) + wob * F(4)) * 0.25
            img = c * (1 + amp * bands[..., None]) + (n - 0.5) * 0.18
            if key == "jupiter":
                spot = np.exp(-(((d[..., 0] - 0.2) / 0.16) ** 2 + ((lat + 0.36) / 0.08) ** 2)) * (d[..., 2] < 0)
                img = img * (1 - spot[..., None]) + np.array([0.75, 0.3, 0.18], F) * spot[..., None]
        elif key == "sun":
            img = c * (0.75 + 0.9 * fbm(d * F(22), 5, 0.65)[..., None]) + np.array([0.2, 0.1, 0.0], F)
        else:
            maria = smooth(0.44, 0.6, fbm(d * F(2.3) + F(8), 5))[..., None]
            pits = smooth(0.62, 0.75, fbm(d * F(18), 4))[..., None]
            img = c * (0.8 + 0.5 * n) * (1 - 0.28 * maria) * (1 - 0.18 * pits)
            if key == "mars":
                img = img + smooth(0.9, 0.96, np.abs(lat))[..., None] * 0.6
        save(img, PLANETS / f"map_{key}.jpg", 90)


# ---------------------------------------------------------------- tiling surface textures
S = 1024


def tile_noise(freq, seed):
    g = np.random.default_rng(seed).random((freq, freq), dtype=F)
    t = np.arange(S, dtype=F) * freq / S
    i = t.astype(int)
    f = t - i
    f = f * f * (3 - 2 * f)
    j = (i + 1) % freq
    a = g[np.ix_(i, i)] * (1 - f)[None, :] + g[np.ix_(i, j)] * f[None, :]
    b = g[np.ix_(j, i)] * (1 - f)[None, :] + g[np.ix_(j, j)] * f[None, :]
    return a * (1 - f)[:, None] + b * f[:, None]


def tile_fbm(base, seed, octaves=5):
    return sum(tile_noise(base * 2 ** k, seed + k) * 0.5 ** k for k in range(octaves)) / (2 - 0.5 ** (octaves - 1))


def normal_from(height, strength):
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * strength
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * strength
    n = np.stack([-dx, dy, np.ones_like(height)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5


def panels(seed):
    """Irregular riveted panelling: returns (per-panel tone, height)."""
    r = np.random.default_rng(seed)
    tone, height = np.zeros((S, S), F), np.ones((S, S), F)
    y = 0
    for ph in (192, 128, 256, 160, 288):
        x = int(r.integers(0, 200))
        end = x + S
        while x < end:
            pw = int(min(end - x, r.choice([128, 192, 256, 320])))
            xs = np.arange(x, x + pw) % S
            tone[y:y + ph, xs] = r.uniform(-1, 1)
            height[y:y + 3, xs] = 0
            height[y:y + ph, xs[:3]] = 0
            for rx in range(14, pw - 6, 30):
                for ry in (10, ph - 8):
                    height[y + ry - 2:y + ry + 3, (x + rx - 2 + np.arange(5)) % S] = 1.45
            if r.random() < 0.22:          # access hatch
                hx, hy = x + pw // 5, y + ph // 4
                cols = np.arange(hx, hx + pw // 2) % S
                for row in (hy, hy + ph // 2):
                    height[row:row + 3, cols] = 0.1
                height[hy:hy + ph // 2, cols[:3]] = 0.1
                height[hy:hy + ph // 2, cols[-3:]] = 0.1
            x += pw
        y += ph
    return tone, height


def surfaces():
    tone, height = panels(3)
    grime = tile_fbm(6, 40)
    streak = tile_noise(128, 90) * tile_noise(8, 91)
    for name, base, seam in (("hull", (0.80, 0.81, 0.83), 0.45), ("silver", (0.62, 0.64, 0.68), 0.5), ("dark", (0.13, 0.14, 0.16), 0.55)):
        albedo = np.array(base, F) * (1 + tone[..., None] * 0.055 - (grime[..., None] - 0.5) * 0.16 - streak[..., None] * 0.07)
        albedo = albedo * np.where(height[..., None] < 0.5, seam, 1.0)
        save(albedo, MATERIALS / f"{name}_albedo.jpg", 90)
    soft = np.asarray(Image.fromarray((np.clip(height / 1.5, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.0)), F) / 255
    save(normal_from(soft, 5.0), MATERIALS / "panel_normal.png")
    save(np.repeat(np.clip(0.42 + tone * 0.09 + (grime - 0.5) * 0.35, 0.12, 0.9)[..., None], 3, -1), MATERIALS / "panel_rough.jpg", 90)

    # crinkled multi-layer insulation foil
    crinkle = np.abs(tile_fbm(7, 60) - 0.5) + 0.55 * np.abs(tile_fbm(17, 70) - 0.5)
    gold = np.array([0.86, 0.62, 0.22], F) * (0.78 + 0.55 * tile_fbm(5, 80)[..., None])
    save(gold, MATERIALS / "foil_albedo.jpg", 90)
    save(normal_from(crinkle, 34.0), MATERIALS / "foil_normal.png")

    # solar cells
    yy, xx = np.mgrid[0:S, 0:S]
    cw, ch = 128, 64
    gap = (xx % cw < 4) | (yy % ch < 4)
    bus = ((xx % cw) % 31 == 17)
    finger = (yy % 7 == 3)
    shade = np.random.default_rng(8).uniform(0.75, 1.2, (S // ch, S // cw))[yy // ch, xx // cw]
    cell = np.array([0.025, 0.055, 0.20], F) * shade[..., None] + tile_fbm(24, 100)[..., None] * 0.03
    cell = np.where(finger[..., None], cell + 0.035, cell)
    cell = np.where(bus[..., None], np.array([0.45, 0.48, 0.55], F), cell)
    cell = np.where(gap[..., None], np.array([0.62, 0.52, 0.30], F), cell)
    save(cell, MATERIALS / "solar_albedo.jpg", 92)

    # quilted fabric (interior walls and blankets)
    q = (np.sin((xx + yy) * 2 * np.pi / 128) * np.sin((xx - yy) * 2 * np.pi / 128))
    pad = np.sqrt(np.abs(q)).astype(F)
    weave = tile_noise(512, 120)
    save(np.array([0.74, 0.73, 0.70], F) * (0.86 + 0.14 * pad[..., None] + (weave[..., None] - 0.5) * 0.07),
         MATERIALS / "fabric_albedo.jpg", 90)
    save(normal_from(pad + weave * 0.06, 7.0), MATERIALS / "fabric_normal.png")


import sys
for step in sys.argv[1:] or ["surfaces", "planets", "sky", "earth"]:
    globals()[step]()
