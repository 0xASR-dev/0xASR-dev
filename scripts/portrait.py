"""One-off: photo -> portrait-dark.txt / portrait-light.txt. Needs numpy and opencv-python.
The daily job never runs this; rerun it by hand only to change the photo.

    python scripts/portrait.py path/to/photo.jpg
"""
import sys
from pathlib import Path

import cv2
import numpy as np

COLS, ROWS = 78, 49
ZOOM = (0.02, 0.73)  # rows of the wide crop to keep: hair to collar
CELL = 5.7 / 10  # glyph width / line height, must match pw / ph in build.py
RAMP = " .:-=+*#%@"
HERE = Path(__file__).parent


def main(photo):
    g = cv2.imread(photo, cv2.IMREAD_GRAYSCALE)
    h, w = g.shape
    # Crop fractions tuned to public/avatar.jpg in the portfolio repo: head and shoulders.
    ch = int(h * 0.80)
    cw = int(ch * COLS * CELL / ROWS)
    y0, x0 = int(h * 0.11), int(w * 0.465 - cw / 2)
    x0 = max(0, min(x0, w - cw))
    g = g[y0:y0 + ch, x0:x0 + cw]
    g = cv2.resize(g, (COLS * 8, ROWS * 16), interpolation=cv2.INTER_AREA)
    H, W = g.shape

    # Cut the person out: GrabCut seeded with a head ellipse and a torso polygon.
    m = np.full((H, W), cv2.GC_PR_BGD, np.uint8)
    sure = np.zeros_like(m)
    cv2.ellipse(sure, (int(W * .50), int(H * .33)), (int(W * .20), int(H * .22)), 0, 0, 360, 1, -1)
    poly = (np.array([[.40, .5], [.62, .5], [.655, .55], [.70, .615], [.86, .66], [1, .71], [1, 1], [.03, 1], [.12, .80], [.36, .66]]) * [W, H]).astype(np.int32)
    cv2.fillPoly(sure, [poly], 1)
    m[sure == 1] = cv2.GC_PR_FGD
    m[cv2.erode(sure, np.ones((25, 25))) == 1] = cv2.GC_FGD
    # Dark hair on a dark background: GrabCut drops it, so pin it by hand.
    cv2.ellipse(m, (int(W * .497), int(H * .185)), (int(W * .215), int(H * .15)), 0, 0, 360, cv2.GC_FGD, -1)
    m[cv2.dilate(sure, np.ones((70, 70))) == 0] = cv2.GC_BGD
    cv2.grabCut(cv2.cvtColor(g, cv2.COLOR_GRAY2BGR), m, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
    fg = np.isin(m, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((15, 15)))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, np.ones((25, 25)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fg)
    fg = (lab == 1 + stats[1:, 4].argmax()).astype(np.uint8)

    y0, y1 = int(H * ZOOM[0]), int(H * ZOOM[1])
    zw = int((y1 - y0) * COLS * CELL / ROWS)
    x0 = max(0, min(int(W * .5 - zw / 2), W - zw))
    g, fg = (cv2.resize(a[y0:y1, x0:x0 + zw], (W, H), interpolation=cv2.INTER_LINEAR) for a in (g, fg))

    eq = cv2.createCLAHE(1.6, (4, 4)).apply(g).astype(float) / 255
    eq = np.clip(eq + 1.1 * (eq - cv2.GaussianBlur(eq, (0, 0), 9)), 0, 1)  # local contrast: eyes, teeth, collar
    rim = cv2.GaussianBlur(cv2.morphologyEx(fg, cv2.MORPH_GRADIENT, np.ones((9, 9))).astype(float), (0, 0), 3)
    cells = lambda a: cv2.resize(a.astype(float), (COLS, ROWS), interpolation=cv2.INTER_AREA)
    lum, cover, edge = cells(eq), cells(fg), cells(rim)
    lo, hi = np.percentile(lum[cover > .5], (4, 96))
    lum = np.clip((lum - lo) / (hi - lo), 0, 1)
    dark = np.where(cover > .5, np.clip(lum ** 1.2 + 0.2 * edge, 0, 1), 0)
    light = np.where(cover > .5, np.clip((1 - lum) ** 0.85 + 0.2 * edge, 0, 1), 0)
    for name, d in (("dark", dark), ("light", light)):
        idx = np.round(d * (len(RAMP) - 1)).astype(int)
        idx[(cover > .5) & (idx == 0)] = 1
        txt = "\n".join("".join(RAMP[i] for i in row).rstrip() for row in idx)
        (HERE / f"portrait-{name}.txt").write_text(txt + "\n", encoding="utf8")
    print((HERE / "portrait-dark.txt").read_text())


main(sys.argv[1])
