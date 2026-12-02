#!/usr/bin/env python3
"""Give every still-unconnected GND pad over the In1 / In4 GND planes a via of its own (PLAN 10.2).

    kpy rev4/tools/plane_vias.py [--all] IN.kicad_pcb OUT.kicad_pcb

--all (used before routing, right after the drawn copper): every GND pad on B inside LV_AREA that has no drawn
track yet gets its via, so the router never has to find one (runs 19-27 left one or two GND pads open each time,
and after routing there is no room left round them).

The router's supply step leaves one or two GND pads of the low-voltage area without a plane via in most runs, a
different pad each time. This runs KiCad's DRC on IN, takes the unconnected items that are GND pads on B inside
LV_AREA (tools/make_pcb.py), and for each tries via spots round the pad (0.9-1.6 mm out, 16 directions); the first
spot whose via and stub keep 0.25 mm from every other net's copper on every layer gets a 0.6 / 0.3 mm via and a
0.25 mm stub. The planes are refilled later in the chain. Needs KICAD_CLI.
"""
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

import pcbnew

OX, OY = 525.0, 30.0
LV_AREA = (562.0, 56.5, 584.5, 114.5)
CLR = 0.25


def mm(v):
    return pcbnew.FromMM(v)


def drc(path):
    with tempfile.TemporaryDirectory() as d:
        stem = os.path.splitext(path)[0]
        name = os.path.basename(stem)
        shutil.copy(path, os.path.join(d, f"{name}.kicad_pcb"))
        for x in ("kicad_pro", "kicad_dru"):
            if os.path.exists(f"{stem}.{x}"):
                shutil.copy(f"{stem}.{x}", d)
        out = os.path.join(d, "drc.json")
        subprocess.run([os.environ.get("KICAD_CLI", "kicad-cli"), "pcb", "drc", "--refill-zones", "--format", "json",
                        "-o", out, os.path.join(d, f"{name}.kicad_pcb")], check=True, capture_output=True)
        return json.load(open(out))


def main():
    allpads = "--all" in sys.argv
    src, dst = [a for a in sys.argv[1:] if a != "--all"][:2]
    shutil.copy(src, dst)
    for x in ("kicad_pro", "kicad_dru"):
        s = os.path.splitext(src)[0] + "." + x
        if os.path.exists(s):
            shutil.copy(s, os.path.splitext(dst)[0] + "." + x)
    want = set()
    if allpads:
        b0 = pcbnew.LoadBoard(dst)
        g0 = b0.GetNetsByName()["GND"].GetNetCode()
        ends = [e for t in b0.GetTracks() if t.GetNetCode() == g0
                for e in ([t.GetPosition()] if t.GetClass() == "PCB_VIA" else [t.GetStart(), t.GetEnd()])]
        for f in b0.GetFootprints():
            for p in f.Pads():
                x, y = pcbnew.ToMM(p.GetPosition().x) + OX, pcbnew.ToMM(p.GetPosition().y) + OY
                if p.GetNetCode() == g0 and p.IsOnLayer(pcbnew.B_Cu) and not p.IsOnLayer(pcbnew.F_Cu) \
                        and LV_AREA[0] < x < LV_AREA[2] and LV_AREA[1] < y < LV_AREA[3] \
                        and not any(p.HitTest(e) for e in ends):
                    want.add(p.m_Uuid.AsString())
    rep = {} if allpads else drc(dst)
    for u in rep.get("unconnected_items", []):
        for i in u["items"]:
            x, y = i["pos"]["x"] + OX, i["pos"]["y"] + OY
            if i["description"].startswith("Pad") and "[GND]" in i["description"] and "B.Cu" in i["description"] \
                    and LV_AREA[0] < x < LV_AREA[2] and LV_AREA[1] < y < LV_AREA[3]:
                want.add(i["uuid"])
    b = pcbnew.LoadBoard(dst)
    gnd = b.GetNetsByName()["GND"]
    cu = [l for l in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu, pcbnew.In4_Cu, pcbnew.B_Cu)]
    others = []
    for t in b.GetTracks():
        if t.GetNetCode() != gnd.GetNetCode():
            others.append(t)
    pads_other = [p for f in b.GetFootprints() for p in f.Pads() if p.GetNetCode() != gnd.GetNetCode()]
    done = []
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.m_Uuid.AsString() not in want:
                continue
            c = p.GetPosition()
            placed = False
            for r in (0.9, 1.1, 1.3, 1.6):
                for k in range(16):
                    a = 2 * math.pi * k / 16
                    v = pcbnew.VECTOR2I(c.x + mm(r * math.cos(a)), c.y + mm(r * math.sin(a)))
                    via_shape = pcbnew.SHAPE_CIRCLE(v, mm(0.3))
                    seg_shape = pcbnew.SHAPE_SEGMENT(c, v, mm(0.25))
                    ok = True
                    for o in others + pads_other:
                        for layer in cu:
                            if not o.IsOnLayer(layer):
                                continue
                            sh = o.GetEffectiveShape(layer)
                            if sh.Collide(via_shape, mm(CLR)) or (layer == pcbnew.B_Cu and sh.Collide(seg_shape, mm(CLR))):
                                ok = False
                                break
                        if not ok:
                            break
                    if not ok:
                        continue
                    if not b.GetBoardEdgesBoundingBox().Contains(v):
                        continue
                    t = pcbnew.PCB_TRACK(b)
                    t.SetStart(c)
                    t.SetEnd(v)
                    t.SetWidth(mm(0.25))
                    t.SetLayer(pcbnew.B_Cu)
                    t.SetNet(gnd)
                    t.SetLocked(True)
                    b.Add(t)
                    via = pcbnew.PCB_VIA(b)
                    via.SetPosition(v)
                    via.SetWidth(mm(0.6))
                    via.SetDrill(mm(0.3))
                    via.SetNet(gnd)
                    via.SetLocked(True)
                    b.Add(via)
                    others_new = [t, via]
                    done.append(f"{f.GetReference()}.{p.GetNumber()}")
                    placed = True
                    break
                if placed:
                    break
            if not placed:
                print(f"  no via spot for {f.GetReference()}.{p.GetNumber()}")
    b.Save(dst)
    print(f"{dst}: plane_vias added a GND via at {done or 'no pads'}")


if __name__ == "__main__":
    main()
