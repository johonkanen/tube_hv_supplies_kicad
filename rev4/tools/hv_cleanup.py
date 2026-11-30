#!/usr/bin/env python3
"""Delete router copper that breaks an HV clearance rule, so a later router step can redo those nets (PLAN 10.2).

    kpy rev4/tools/hv_cleanup.py DRAWN.kicad_pcb IN.kicad_pcb OUT.kicad_pcb

KiCadRoutingTools occasionally lays a supply track 1.9-2.4 mm from HV copper in the late steps (runs 7 and 9). This
runs KiCad's DRC on IN, and for every clearance violation under an 'HV ...' rule deletes the track / via of the
pair that is not HV and not drawn copper (DRAWN = the board after tools/bridge_copper.py; its copper is matched by
position, net and layer). The nets it opens are printed; the chain's next step reroutes them. Needs KICAD_CLI.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

import pcbnew

HV = ("HV_RAW", "HV_SW1", "HV_SW2", "HV_OUT", "HV_MID")


def key(t):
    if t.GetClass() == "PCB_VIA":
        p = t.GetPosition()
        return ("via", t.GetNetname(), p.x, p.y)
    s, e = t.GetStart(), t.GetEnd()
    return (t.GetLayer(), t.GetNetname(), *sorted([(s.x, s.y), (e.x, e.y)]))


def drc(path):
    with tempfile.TemporaryDirectory() as d:
        stem = os.path.splitext(path)[0]
        name = os.path.basename(stem)
        shutil.copy(path, os.path.join(d, f"{name}.kicad_pcb"))
        for x in ("kicad_pro", "kicad_dru"):
            if os.path.exists(f"{stem}.{x}"):
                shutil.copy(f"{stem}.{x}", d)
        out = os.path.join(d, "drc.json")
        subprocess.run([os.environ.get("KICAD_CLI", "kicad-cli"), "pcb", "drc", "--severity-error", "--format",
                        "json", "-o", out, os.path.join(d, f"{name}.kicad_pcb")], check=True, capture_output=True)
        return json.load(open(out))


def main():
    drawn, src, dst = sys.argv[1:4]
    shutil.copy(src, dst)
    for x in ("kicad_pro", "kicad_dru"):
        s = os.path.splitext(src)[0] + "." + x
        if os.path.exists(s):
            shutil.copy(s, os.path.splitext(dst)[0] + "." + x)
    keep = {key(t) for t in pcbnew.LoadBoard(drawn).GetTracks()}
    rep = drc(dst)
    uuids = set()
    for v in rep["violations"]:
        if v["type"] == "clearance" and "rule 'HV" in v["description"]:
            for i in v["items"]:
                if i["description"].startswith(("Track", "Via")):
                    uuids.add(i["uuid"])
    b = pcbnew.LoadBoard(dst)
    opened = set()
    for t in list(b.GetTracks()):
        if t.m_Uuid.AsString() in uuids and not any(h in t.GetNetClassName() for h in HV) and key(t) not in keep:
            opened.add(t.GetNetname())
            b.Delete(t)
    b.Save(dst)
    print(f"{dst}: hv_cleanup removed router copper on {sorted(opened) or 'no nets'}")


if __name__ == "__main__":
    main()
