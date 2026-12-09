# Usage: python scripts/render-theater.py public/theater  (then save drape.webp as drape-l.webp and a mirrored drape-r.webp)
# Renders the premium theater pieces as images (velvet that CSS stripes cannot fake):
#   curtain.webp  2560x400  front curtain, lit from hidden footlights below, gold bullion fringe
#   drape.webp     240x1400 side drape (left; the right one is the same image mirrored in CSS)
#   floor.webp    2560x92   polished stage boards in perspective (shown at 46px tall, 2x crisp)
# usage: python render_stage.py <outDir>
import sys
import numpy as np
from PIL import Image

OUT = sys.argv[1]
rng = np.random.default_rng(11)
ROOM = np.array([27, 17, 11], float)          # the room colour, #1b110b
BASE = np.array([118, 38, 28], float)          # deep wine velvet
SHEEN = np.array([214, 128, 88], float)       # warm velvet sheen where the pile turns away
GOLD = np.array([196, 150, 84], float)
LAMP = 150                                     # footlight spacing in px
W = 2560

def folds(x, y, H, seed, scale=1.0):
    r = np.random.default_rng(seed)
    h = np.zeros_like(x, float)
    # a few organic frequencies + slight flare toward the hem
    for per, amp in [(97, 1.0), (61, 0.55), (173, 0.8), (37, 0.18), (251, 0.5)]:
        per *= scale
        ph = r.uniform(0, 2 * np.pi)
        drift = r.uniform(-1, 1) * 10 * (y / H) ** 2
        h += amp * np.sin(2 * np.pi * (x + drift) / per + ph)
    return h * 24 * scale            # fold depth in px

def velvet(h, dx, light, grain):
    slope = np.gradient(h, axis=1) / dx
    n = 1 / np.sqrt(1 + slope ** 2)                    # n.z of the surface (1 = facing us)
    diffuse = np.clip(0.35 + 0.65 * n, 0, 1)
    sheen = np.clip(1 - n, 0, 1) ** 1.4                  # velvet brightens at the grazing turn of a fold
    hollow = np.clip((h - h.min()) / (np.ptp(h) + 1e-6), 0, 1)  # deep folds are darker
    occl = 0.55 + 0.45 * hollow
    col = (BASE[None, None] * (diffuse * occl)[..., None] + SHEEN[None, None] * (1.3 * sheen * occl)[..., None])
    col = col * light[..., None] * (0.97 + 0.05 * grain[..., None])
    return col

def footlight(xs, ys, H):
    d = (H - ys).astype(float)                           # distance above the floor
    I = np.zeros_like(d)
    for xi in np.arange(LAMP / 2, W + LAMP, LAMP):
        w = 26 + 0.55 * d
        I += np.exp(-((xs - xi) ** 2) / (2 * w ** 2)) * (60 / w)
    I = I / I.max()
    return (0.35 + 0.65 * I) * np.exp(-d / 210) * 1.5 + 0.07 * np.exp(-d / 600)

def mix_to_room(col, light):
    t = np.clip(light * 3.2, 0, 1)[..., None]           # where unlit, fall into the room's own colour
    return ROOM * (1 - t) + col * t

# ---------------------------------------------------------------- curtain
H = 400
ys, xs = np.mgrid[0:H, 0:W].astype(float)
h = folds(xs, ys, H, 3)
grain = rng.normal(0, 1, (H, W))
grain = sum(np.roll(grain, k, 0) for k in range(8)) / 8
grain = (grain + np.roll(grain, 1, 1)) / 2      # soft vertical pile streaks
light = footlight(xs, ys, H)
col = mix_to_room(velvet(h, 1.0, light, grain), light)

# hem: a heavy turned edge, slightly darker, then a gold bullion fringe on the boards
hem_top, fr_top = H - 34, H - 22
edge = (ys >= hem_top) & (ys < fr_top)
col[edge] *= 0.78
# braid line on the hem
braid = (ys >= fr_top - 6) & (ys < fr_top)
rv = (ys - (fr_top - 6)) / 6                                   # 0..1 across the rope
round_ = np.clip(np.sin(np.pi * rv), 0, 1) ** 0.7           # a round rope: lit centre, dark edges
tw = 0.78 + 0.22 * np.sin(2 * np.pi * (xs + ys * 1.3) / 9)
gb = GOLD[None, None] * (0.35 + 0.5 * light)[..., None] * (round_ * tw)[..., None] * 0.95
col[braid] = gb[braid]
alpha = np.ones((H, W))
# fringe: twisted gold threads, each slightly different
fr = ys >= fr_top
alpha[fr] = 0
col_var = np.convolve(rng.normal(0, 1, W), np.ones(3) / 3, mode="same")     # strand-to-strand tone
lens = 14 + np.convolve(rng.normal(0, 1.2, W), np.ones(3) / 3, mode="same")   # uneven fringe tips
k = (ys - fr_top) / lens[None, :]
inside = fr & (k < 1)
shade = (0.42 + 0.5 * light) * (1.0 - 0.55 * k) * (1 + 0.08 * col_var[None, :]) * (0.86 + 0.14 * np.sin(xs * 2.3))
fr_col = GOLD[None, None] * shade[..., None]
col[inside] = fr_col[inside]
alpha[inside] = np.clip((1 - k[inside]) * 6, 0, 1)
# top: fade into transparency so it melts into the room
alpha *= np.clip(ys / 120, 0, 1) ** 1.5
img = np.dstack([np.clip(col, 0, 255), alpha * 255]).astype(np.uint8)
Image.fromarray(img, "RGBA").save(f"{OUT}/curtain.webp", quality=88, method=6)

# ---------------------------------------------------------------- side drape (left)
DW, DH = 240, 1400
ys, xs = np.mgrid[0:DH, 0:DW].astype(float)
h = folds(xs, ys, DH, 7, scale=0.55) * (1 + 0.2 * (ys / DH))
grain = rng.normal(0, 1, (DH, DW))
grain = (grain + np.roll(grain, 1, 0) + np.roll(grain, 2, 0)) / 3
d = DH - ys
lit = 0.24 + 0.85 * np.exp(-d / 330) + 0.10 * np.exp(-((xs - DW) ** 2) / (2 * 60 ** 2))  # footlights + spill on the inner edge
col = mix_to_room(velvet(h, 1.0, lit, grain), lit * 0.9)
# the gathered inner edge: a soft turn of the cloth catching light
edge = np.exp(-((DW - 8 - xs) ** 2) / (2 * 5 ** 2))[..., None]
col = col + SHEEN[None, None] * edge * 0.35 * lit[..., None]
alpha = np.clip((DW - xs) / 3, 0, 1)                   # crisp cloth edge on the inner side
img = np.dstack([np.clip(col, 0, 255), alpha * 255]).astype(np.uint8)
Image.fromarray(img, "RGBA").save(f"{OUT}/drape.webp", quality=88, method=6)

# ---------------------------------------------------------------- stage floor (2x tall for crispness)
FH = 92
ys, xs = np.mgrid[0:FH, 0:W].astype(float)
vy = -2600.0                                            # vanishing point far above the centre
u = (xs - W / 2) / (ys - vy) * 2600                     # floor coordinate across
plank = np.floor(u / 22)
tone = (np.sin(plank * 12.9898) * 43758.5453) % 1       # stable random tone per plank
wood = np.array([74, 47, 28], float)[None, None] * (0.78 + 0.32 * tone)[..., None]
g = rng.normal(0, 1, (FH, W))
g = (g + np.roll(g, 1, 1) * 0 + np.roll(g, 1, 0) + np.roll(g, 2, 0) + np.roll(g, 3, 0)) / 4   # grain runs toward us
wood *= (0.92 + 0.10 * g)[..., None]
seam = (np.abs(u / 22 - np.round(u / 22)) * 22 < 0.7)
wood[seam] *= 0.7
# light: brightest at the back (curtain foot + trough glow), polished reflections of each lamp's pool
back = np.exp(-ys / 70)
refl = np.zeros_like(xs)
for xi in np.arange(LAMP / 2, W + LAMP, LAMP):
    refl += np.exp(-((xs - xi) ** 2) / (2 * 18 ** 2))
lightf = 0.55 + 0.55 * back + 0.55 * refl * np.exp(-ys / 55)
col = wood * lightf[..., None] + np.array([255, 196, 130])[None, None] * (0.10 * refl * np.exp(-ys / 40))[..., None]
# the front edge of the boards is slightly lit by the trough
col += np.array([255, 205, 140])[None, None] * (0.12 * np.exp(-(FH - 1 - ys) / 6))[..., None]
img = np.clip(col, 0, 255).astype(np.uint8)
Image.fromarray(img, "RGB").save(f"{OUT}/floor.webp", quality=88, method=6)
print("done")
