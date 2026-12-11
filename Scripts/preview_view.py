"""Ray-cast preview of the sky + Earth textures from the station viewpoint.  usage: preview_view.py out.jpg [tilt_deg]"""
import sys
import numpy as np
from PIL import Image

out, tilt = sys.argv[1], np.radians(float(sys.argv[2]) if len(sys.argv) > 2 else 10)
sky = np.asarray(Image.open("SharedAssets/Planets/sky_view.jpg"))
earth = np.asarray(Image.open("SharedAssets/Planets/earth_view.jpg"))
W, H = 1600, 900
f = W / 2 / np.tan(np.radians(48))
x, y = np.meshgrid(np.arange(W) - W / 2, H / 2 - np.arange(H))
d = np.stack([x, y, -f * np.ones_like(x)], -1)
d /= np.linalg.norm(d, axis=-1, keepdims=True)
c, s = np.cos(tilt), np.sin(tilt)          # the sky is rotated by +tilt about X, so undo it on the ray
d = np.stack([d[..., 0], c * d[..., 1] + s * d[..., 2], -s * d[..., 1] + c * d[..., 2]], -1)
C, R = np.array([0, -780, 0.0]), 735.0
b = d @ C
disc = b * b - (C @ C - R * R)
hit = (disc > 0) & (b > 0)
az = lambda v: (np.arctan2(v[..., 0], -v[..., 2]) % (2 * np.pi)) / (2 * np.pi)
th = lambda v: np.arccos(np.clip(v[..., 1], -1, 1))
img = sky[np.clip((th(d) / np.pi * sky.shape[0]).astype(int), 0, sky.shape[0] - 1), (az(d) * sky.shape[1]).astype(int) % sky.shape[1]].copy()
t = b - np.sqrt(np.clip(disc, 0, None))
n = (d * t[..., None] - C) / R
ev = np.clip((th(n) / np.radians(20.6) * earth.shape[0]).astype(int), 0, earth.shape[0] - 1)
eu = (az(n) * earth.shape[1]).astype(int) % earth.shape[1]
img[hit] = earth[ev[hit], eu[hit]]
Image.fromarray(img).save(out, quality=90)
