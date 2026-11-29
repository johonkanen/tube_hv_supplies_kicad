#!/usr/bin/env python3
"""Via-forbidden area of rev 4 under three HV via bases (PLAN 10.2, option (a) check, 2026-11-29).

    tools/p2k/bin/kipy rev4/tools/via_map.py BOARD.kicad_pcb

A point is via-forbidden when a 0.6 mm via there would break the HV clearance:
  now      2.5 mm to HV copper on every layer (the via pad sits on every layer): 2.8 mm from the via centre
  (a)      pads removed on unused layers: the barrel ends on F / B still face F / B HV copper at 2.5 mm (B2);
           inside the laminate 0.25 mm (B1) from the barrel to In2 / In3 HV copper
  tented   as (a), via ends tented / plugged on both faces and counted as coated (B4, 301-500 V 0.8 mm) to the
           masked HV tracks; exposed HV pads keep 2.5 mm
Area: x 630-677, y 45-127 (chassis frame, the plate face's power / driver half), 0.25 mm grid.
"""
import math
import sys

import pcbnew

OX, OY = 525.0, 30.0
HV = ("HV_RAW", "HV_SW1", "HV_SW2", "HV_OUT", "HV_MID")
X0, X1, Y0, Y1, G = 630.0, 677.0, 45.0, 127.0, 0.25
VIA_R, HOLE_R = 0.3, 0.15


def c(v):
    return pcbnew.ToMM(v.x) + OX, pcbnew.ToMM(v.y) + OY


def dseg(px, py, s):
    x0, y0, x1, y1, r = s
    dx, dy = x1 - x0, y1 - y0
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / L))
    return math.hypot(px - x0 - t * dx, py - y0 - t * dy) - r


def drect(px, py, r):
    x0, y0, x1, y1 = r
    return math.hypot(max(x0 - px, 0, px - x1), max(y0 - py, 0, py - y1))


def main():
    b = pcbnew.LoadBoard(sys.argv[1])
    outer, inner, pads = [], [], []
    for t in b.GetTracks():
        if not any(h in t.GetNetClassName() for h in HV):
            continue
        if t.GetClass() == "PCB_VIA":
            x, y = c(t.GetPosition())
            outer.append((x, y, x, y, pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2))
        else:
            (x0, y0), (x1, y1) = c(t.GetStart()), c(t.GetEnd())
            s = (x0, y0, x1, y1, pcbnew.ToMM(t.GetWidth()) / 2)
            (outer if t.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu) else inner).append(s)
    for f in b.GetFootprints():
        for p in f.Pads():
            if any(h in p.GetNetClassName() for h in HV):
                bb = p.GetBoundingBox()
                pads.append((*c(bb.GetOrigin()), *c(bb.GetEnd())))
    n = {"now": 0, "a": 0, "tented": 0}
    tot = 0
    nx, ny = int((X1 - X0) / G), int((Y1 - Y0) / G)
    for i in range(nx):
        x = X0 + i * G
        near = lambda s: min(abs(s[0] - x), abs(s[2] - x)) < 40
        po = [s for s in outer if near(s)]
        for j in range(ny):
            y = Y0 + j * G
            tot += 1
            dp = min((drect(x, y, r) for r in pads), default=99)
            do = min((dseg(x, y, s) for s in po), default=99)
            di = min((dseg(x, y, s) for s in inner), default=99)
            n["now"] += min(dp, do, di) < 2.5 + VIA_R
            n["a"] += min(dp, do) < 2.5 + VIA_R or di < 0.25 + HOLE_R
            n["tented"] += dp < 2.5 + VIA_R or do < 0.8 + VIA_R or di < 0.25 + HOLE_R
    a = G * G
    print(f"{sys.argv[1]}: x {X0:g}-{X1:g}, y {Y0:g}-{Y1:g} ({tot * a:.0f} mm2); via-forbidden: "
          f"now {n['now'] * a:.0f} mm2, (a) {n['a'] * a:.0f} mm2, tented + B4 {n['tented'] * a:.0f} mm2")


if __name__ == "__main__":
    main()
