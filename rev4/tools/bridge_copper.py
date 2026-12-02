#!/usr/bin/env python3
"""Scripted power-stage copper of rev 4: the two half bridges' commutation loops, switch-node links to the output
toroids, shunts and PGND returns, the UIN trunk (C104 / C105 / L101 to the collectors) and the B_P input trunk.
Drawn deterministically and locked before the router runs (PLAN 10.2); the router does the rest.

    tools/p2k/bin/kipy rev4/tools/bridge_copper.py IN.kicad_pcb OUT.kicad_pcb

Every point is a pad ("REF.PAD") or a chassis coordinate (x, y); a track takes the net of its first pad.
Layers: F = bottom (THT side), In2, In3 (QH2 gate only), B = plate side. In3 is kept free under the In2 power copper (the In2-In3
prepreg is thin). TO-220 lead rows at x 674.5: copper inside a pin field keeps 0.8 mm (IPC A6, rule 'TO-220 pin
fields'), the vertical links run at x 671.6, 0.95 mm from the neighbouring leads.
"""
import math
import sys

import pcbnew

OX, OY = 525.0, 30.0
LAYERS = {"F": pcbnew.F_Cu, "In2": pcbnew.In2_Cu, "In3": pcbnew.In3_Cu, "B": pcbnew.B_Cu}


def mm(v):
    return pcbnew.FromMM(v)


def pt(x, y):
    return pcbnew.VECTOR2I(mm(x - OX), mm(y - OY))


class Drawer:
    def __init__(self, b):
        self.b = b
        self.fp = {f.GetReference(): f for f in b.GetFootprints()}

    def pad(self, s):
        ref, num = s.split(".")
        ps = [p for p in self.fp[ref].Pads() if p.GetNumber() == num]
        if not ps:
            raise SystemExit(f"no pad {s}")
        return ps[0]

    def xy(self, p):
        if isinstance(p, str):
            q = self.pad(p).GetPosition()
            return pcbnew.ToMM(q.x) + OX, pcbnew.ToMM(q.y) + OY
        return p

    def net(self, net):
        if isinstance(net, str):
            return self.pad(net).GetNet() if "." in net else self.b.GetNetsByName()[net]
        return net

    def track(self, layer, w, pts, net=None):
        net = self.net(net) if net is not None else next(self.pad(p).GetNet() for p in pts if isinstance(p, str))
        xy = [self.xy(p) for p in pts]
        for (x0, y0), (x1, y1) in zip(xy, xy[1:]):
            if math.hypot(x1 - x0, y1 - y0) < 1e-3:
                continue
            t = pcbnew.PCB_TRACK(self.b)
            t.SetStart(pt(x0, y0))
            t.SetEnd(pt(x1, y1))
            t.SetWidth(mm(w))
            t.SetLayer(LAYERS[layer])
            t.SetNet(net)
            t.SetLocked(True)
            self.b.Add(t)
        return net

    def via(self, x, y, net, size=0.8, drill=0.4):
        v = pcbnew.PCB_VIA(self.b)
        v.SetPosition(pt(x, y))
        v.SetWidth(mm(size))
        v.SetDrill(mm(drill))
        v.SetNet(self.net(net))
        v.SetLocked(True)
        self.b.Add(v)


VX = 671.6      # x of the vertical links beside the TO-220 lead rows


def uin(d):
    """UIN (F): C104 north between C102's pads (0.5 mm to B_P, 2.5 mm to PGND) to L101 and Q203's collector;
    C104 south to C105 and Q201's collector."""
    d.track("F", 1.5, ["C104.1", (661.0, 81.3), (661.0, 62.4), (669.9, 62.4), (671.0, 66.0), "Q203.2"])
    d.track("F", 1.5, [(661.0, 62.4), (661.0, 58.8), "L101.2"], net="C104.1")
    d.track("F", 1.8, ["C104.1", (659.6, 85.3), (659.6, 98.0), "C105.1"])
    d.track("F", 1.6, ["C105.1", (663.0, 100.0), "Q201.2"])


def bridge1(d):
    """Rear bridge: C105 -> Q201 (F, y 100) -> SW1 link x 671.6 (F) -> Q202 -> IS1 (B) -> R201 -> PGND bar (B)
    -> vias -> F back to C105's negative. SW1 west to L201 along y 115.5 (F). PGND from C104 down In2 to the bar."""
    d.track("F", 1.5, ["Q201.3", (VX, 105.0), (VX, 114.0), "Q202.2"])
    d.track("F", 1.5, [(VX, 114.0), (VX, 115.5), (647.0, 115.5), "L201.1"], net="Q201.3")    # south of L201's slot
    d.track("B", 1.2, ["Q202.3", (VX, 119.4), "R201.1"])
    d.track("B", 2.4, ["R202.2", "R201.2"])
    for y in (119.6, 121.0, 122.4):
        d.via(668.0, y, "R201.2")
    d.track("F", 2.5, [(668.0, 121.0), (663.0, 121.0), "C105.2"], net="R201.2")
    d.track("In2", 1.5, ["C104.2", (666.5, 85.0), (666.5, 119.6), (668.0, 121.0)])
    # IC1 escape from the shunt (south, then a via) for the router
    d.track("B", 0.8, ["R202.1", (664.36, 125.0)])
    d.via(664.36, 125.0, "R202.1", 0.6, 0.3)


def bridge2(d):
    """Front bridge: UIN from the north trunk into Q203 (F), SW2 link on In2 (x 671.6, crosses under the UIN stub)
    -> Q204 -> IS2 (B) -> R206 -> PGND bar (B) -> C103 (B) and C102 (via, In2) -> F down to C104's negative. SW2 west to
    L203 along y 79.5 (In2)."""
    d.track("In2", 1.5, ["Q204.2", (VX, 52.0), (VX, 79.5)])
    # west between L203's tie slot (y 72.3-76.3) and C104's pads (y 84): 1.2 mm, 2.6 mm to each
    d.track("In2", 1.2, [(VX, 79.5), (650.0, 79.5), (647.0, 82.5), "L203.1"], net="Q204.2")
    d.track("In2", 1.5, ["Q203.3", (VX, 68.54)])
    d.track("B", 1.2, ["Q204.3", (671.3, 56.5), "R206.1"])
    d.track("B", 2.5, [(667.01, 58.8), (669.05, 58.8)], net="R206.2")
    d.track("B", 1.0, ["R206.2", (669.05, 54.6), (667.2, 54.0), "C103.2"])
    d.via(667.6, 58.6, "R207.2")      # on the bar; In2 to C102 (the B side south of R207 holds the Kelvin ties)
    d.track("In2", 1.2, [(667.6, 58.6), "C102.2"], net="R207.2")
    d.track("F", 1.5, ["C102.2", "C104.2"])
    # C107 (bridge 2's local UIN cap, plate face): UIN pad to Q203's collector, PGND pad to C102's PGND pad
    # (each starts at its pad's outer edge: the round end stays 2.5 mm from the other pad)
    d.track("B", 1.0, [(672.55, 66.0), "Q203.2"], net="C107.1")
    d.track("B", 1.0, [(668.35, 66.0), "C102.2"], net="C107.2")


def gates(d):
    """Gate networks at the TO-220 gate leads (plate side; the router cannot reach a lead inside the pin field).
    Width 0.4-0.5 mm; inside a floating driver domain 0.25 mm between its nets."""
    # QH1: R303 / R304 / C304 / R305 node, out to Q201's gate; GHON1 from U301 pin 7 under the SOIC's edge
    d.track("B", 0.5, ["R303.2", "R304.2", (670.9, 97.46), "Q201.1"])
    d.track("B", 0.5, ["R303.2", "C304.1"])
    d.track("B", 0.5, ["R304.2", "R305.1"])
    d.track("B", 0.2, ["U301.7", (667.6, 93.13), (667.6, 95.6), "R303.1"])    # 2.5 mm to the primary pins
    # QL1 / QL2: from the gate resistors' node to the gate lead
    d.track("B", 0.5, ["R307.2", "Q202.1"])
    d.track("B", 0.5, ["R316.2", "Q204.1"])
    # QH2: Q203's gate down beside its leads (0.85 mm to the collector) to R313 / R312, then between the bootstrap
    # caps C310 / C311 (0.3 mm wide, 0.27 mm each side, same domain) to R314 / C312
    # The gate link runs on In3 (C107 sits on the plate face beside the collector), 0.8 mm from the collector lead,
    # over the In2 SW2 link (same domain), up by a via east of R313 / R312
    d.track("In3", 0.4, ["Q203.1", (672.3, 64.4), (672.3, 69.9), (674.0, 71.3)])
    d.via(674.0, 71.3, "Q203.1", 0.6, 0.3)
    d.track("B", 0.4, [(674.0, 71.3), "R313.2", "R312.2"], net="Q203.1")
    d.track("B", 0.25, ["R312.2", (672.15, 73.6), (672.15, 77.3), "R314.1", "C312.1"])

def b_p(d):
    """B_P input trunk (F): J101 -> L101 (input choke) and C102 west of L101's UIN pad; C103 on the plate face;
    west round J101's PGND tabs and C101's negative to C101's positive."""
    d.track("F", 2.0, ["J101.1", "L101.1"])
    d.track("F", 1.5, ["L101.1", (655.8, 52.0), (655.8, 65.0), "C102.1"])
    d.track("B", 1.5, ["L101.1", "C103.1"])
    d.track("F", 1.5, [(655.8, 52.2), (628.5, 52.2), "C101.1"], net="L101.1")


def kelvin1(d):
    """Bridge 1's Kelvin pairs to U401 (PLAN 10.2 run 8). KS1 (R202, ties north): plate face west of R202 to vias
    between the SW1 band and the F PGND return (y 119.1), In3 west, up beside R408 / R406 (In3 >= 2.5 mm from L201.1's pad). KS0 (R201, ties
    south): plate face west along the board's south edge (y 125.8 / 126.35, 0.5 mm to the edge), under IC1's escape
    via, into R403 and R401. NT501's GND pad gets its via here: the KS0 pair closes its way south."""
    w = 0.25
    d.track("B", w, ["NT403.2", (663.6, 117.7), (663.2, 118.1), (663.2, 119.1)])
    d.via(663.2, 119.1, "NT403.2", 0.6, 0.3)
    d.track("B", w, ["NT404.2", (666.3, 117.45), (665.8, 116.95), (662.3, 116.95), (662.3, 119.1)])
    d.via(662.3, 119.1, "NT404.2", 0.6, 0.3)
    d.track("In3", w, [(663.2, 119.1), (663.2, 119.8), (649.9, 119.8), (649.9, 125.3)], net="NT403.2")
    d.track("In3", w, [(662.3, 119.1), (648.8, 119.1), (648.8, 122.3)], net="NT404.2")
    d.via(649.9, 125.3, "NT403.2", 0.6, 0.3)
    d.via(648.8, 122.3, "NT404.2", 0.6, 0.3)
    d.track("B", w, [(649.9, 125.3), "R406.1"], net="NT403.2")
    d.track("B", w, [(648.8, 122.3), "R408.1"], net="NT404.2")
    d.track("B", w, ["NT402.2", (669.65, 125.1), (668.95, 125.8), (660.375, 125.8), "R403.1"])
    d.track("B", w, ["NT401.2", (671.3, 125.6), (670.55, 126.35), (658.2, 126.35), (658.2, 122.825), "R401.1"])
    d.track("B", 0.4, ["NT501.1", (667.45, 124.3)])
    d.via(667.45, 124.3, "NT501.1", 0.6, 0.3)


def kelvin2(d):
    """Bridge 2's Kelvin pairs to U402 (PLAN 10.2 run 8). No via may sit within 2.8 mm of HV copper on any layer, and
    the F-side UIN / B_P trunks leave no legal via spot between the shunts and the amplifier, so each pair runs to
    the nearest legal via pocket and crosses on the other layer. Both pairs pass the strip between the through-hole
    pads L101.2 (UIN) and C102.1 (B_P), which have copper on every layer: y 60.2-63.2 at x 655-662 (KS2 on B, KS3 on
    In3). In3 is free of HV here; L203.2's pad (UC2) sets x >= 648.85 there. 0.25 mm tracks, 0.35-0.45 mm apart."""
    w = 0.25
    # KS3 (R207, IC2): ties at R207's north end, vias in the pocket south of C103 (>= 2.8 mm from C103.1); In3 south
    # into the strip (y 60.8 / 61.5), west, up west of the north channel (x 646.8-647.6, clear of the B_P band
    # y <= 55.75), plate face to R416 / R418
    d.track("B", w, ["NT407.2", (665.8, 56.75)])
    d.via(665.8, 56.75, "NT407.2", 0.6, 0.3)
    d.track("B", w, ["NT408.2", (666.6, 56.75)])
    d.via(666.6, 56.75, "NT408.2", 0.6, 0.3)
    d.track("In3", w, [(665.8, 56.75), (665.8, 60.8), (651.5, 60.8), (651.5, 56.75), (647.6, 56.75)], net="NT407.2")
    d.track("In3", w, [(666.6, 56.75), (666.6, 61.5), (646.8, 61.5), (646.8, 57.45)], net="NT408.2")
    d.via(647.6, 56.75, "NT407.2", 0.6, 0.3)
    d.via(646.8, 57.45, "NT408.2", 0.6, 0.3)
    d.track("B", w, [(647.6, 56.75), (647.6, 54.65), "R416.1"], net="NT407.2")
    d.track("B", w, [(646.8, 57.45), (646.8, 53.6), (653.925, 53.6), "R418.1"], net="NT408.2")
    # KS2 (R206, IS2): ties at R206's south end; under R207's south end (y 63.0 / 63.65, 0.25 mm to its PGND pad),
    # north into the strip (y 62.5 / 63.15; KS2P 2.5 mm from C102.1, U402's +3V3 lane above KS2N), under U402's body to vias west of it; In3 east to x 649.0 / 649.7, south,
    # up beside R411 / R413
    d.track("B", w, ["NT406.2", (668.0, 60.95), (668.0, 63.0), (663.8, 63.0), (663.3, 62.5), (648.6, 62.5)])
    d.via(648.6, 62.5, "NT406.2", 0.6, 0.3)
    d.track("B", w, ["NT405.2", (670.9, 61.4), (670.65, 61.65), (668.6, 61.65), (668.6, 63.65), (663.6, 63.65),
                     (663.1, 63.15), (647.8, 63.15)])
    d.via(647.8, 63.15, "NT405.2", 0.6, 0.3)       # 2.5 mm to L203.2
    d.track("In3", w, [(648.6, 62.5), (649.7, 62.5), (649.7, 69.6), (650.5, 70.4), (654.0, 70.4), (654.9, 71.3)],
            net="NT406.2")
    d.track("In3", w, [(647.8, 63.15), (649.0, 63.15), (649.0, 70.6), (648.3, 71.3), (647.7, 71.3)], net="NT405.2")
    d.via(654.9, 71.3, "NT406.2", 0.6, 0.3)
    d.via(647.7, 71.3, "NT405.2", 0.6, 0.3)
    d.track("B", w, [(654.9, 71.3), "R413.1"], net="NT406.2")
    d.track("B", w, [(647.7, 71.3), "R411.1"], net="NT405.2")


def escapes(d):
    """Nets the Kelvin lanes and the via-free bands box in (PLAN 10.2 run 9).
    IC2 (1 mm, R207's shunt node): its run 7 way south from R207.1 is the KS2 lanes' now; the only legal via spot next
    to R207 is inside R207.1's pad at its north end (>= 2.8 mm from the UIN trunk's copper), then In2 west through the
    strip between L101.2 and C102.1 (2.5 mm to both) to x 650.5, where vias are legal again; the router goes on.
    U303's inputs: the UIN trunk (x 661) bans vias at its pins and passives; plate-face stubs to vias east of L203's
    tie slot (x 657.1, y <= 76.1 for the In2 SW2 run)."""
    d.via(664.76, 58.5, "R207.1", 0.8, 0.4)
    # to a via west of the KS2 vias, outside AMP2_AREA (the HV steps keep out of it, run 9 left IC2 open there)
    d.track("In2", 1.0, [(664.76, 58.5), (664.76, 61.3), (647.3, 61.3), (646.0, 60.0)], net="R207.1")
    d.via(646.0, 60.0, "R207.1", 0.8, 0.4)      # 2.5 mm to L204.1 (UC2), 0.25 mm to the In3 KS3N lane
    for pad, y in (("C309.2", 73.2), ("C309.1", 74.75)):
        d.track("B", 0.3, [pad, (657.1, y)])
        d.via(657.1, y, pad, 0.6, 0.3)
    d.track("B", 0.3, ["U303.1", (662.0, 75.9), (657.1, 75.95)])      # PWM_H2 (its pull-down R310 is at J1)
    d.track("B", 0.3, ["U303.2", "C309.1"])            # left open by the router in run 9
    # +3V3 islands of runs 10-12 (cut off by the via-free bands and the Kelvin lanes): U402 by a 0.2 mm lane under its
    # body (0.25 mm to its north pins and to the KS2N via) to C410 and a via west of U402, where the main +3V3
    # passes. U303 / C309 (walled in by the KS2 lanes on B, KS3 on In3, IC2 on In2 and the UIN trunk on F): In3 from
    # its via east round the PWM_H2 via, west along y 77.4 (between L203's tie-slot keep-out and the In2 SW2 run,
    # 1.65 mm beside it) to a via at (647.0, 77.4), where the main +3V3 passes
    d.track("B", 0.2, ["U402.8", (654.0, 61.85), (647.0, 61.85), (646.5, 62.2)])
    d.via(646.5, 62.2, "U402.8", 0.6, 0.3)
    d.track("B", 0.3, ["C410.1", (647.8, 61.85)])
    d.track("B", 0.3, ["C410.2", (647.8, 58.4)])
    d.via(647.8, 58.4, "C410.2", 0.6, 0.3)
    d.track("In3", 0.3, [(657.1, 74.75), (657.8, 75.45), (657.8, 76.7), (657.1, 77.4), (647.0, 77.4)], net="C309.1")
    d.via(647.0, 77.4, "C309.1", 0.6, 0.3)
    # U304 / C313 (run 14: neither on the main +3V3; J101.1 / L101.1 / C103.1 (B_P) wall the pocket off to the west on
    # every layer): C313.1 to U304.2 under U304's body; a via beside C313, In3 east of the KS3 vias and the bar's PGND
    # via (x 668.5), below the KS3 lanes west of C102.2's pad (x 664.3), south to U303's +3V3 lane above
    d.track("B", 0.3, ["C313.1", (664.825, 49.45), (666.2, 49.45), (666.2, 47.6), (665.7, 47.14), "U304.2"])
    d.track("B", 0.3, ["C313.1", (665.6, 51.6)])
    d.via(665.6, 51.6, "C313.1", 0.6, 0.3)
    d.track("In3", 0.3, [(665.6, 51.6), (665.6, 52.5), (668.5, 52.5), (668.5, 64.0), (664.3, 64.0), (664.3, 72.0),
                         (660.3, 76.0), (657.8, 76.0)], net="C313.1")      # west of C102.2 below y 64: U303.5's SW2 via keeps 2.5 mm
    # U304 / C313's GND: C313.2 to U304.3 under U304's body; on to the main GND by tools/replay/gnd_u304.json (run 18's
    # router route; a drawn In3 lane beside the +3V3 one blocked U303.5's SW2 via in run 20)
    d.track("B", 0.3, ["C313.2", (667.0, 49.6), (667.0, 46.3), (666.6, 45.86), "U304.3"])
    # ... and the chain to the main +3V3 at C301 (U301's decoupler) on In3, deterministic (run 17's router left it an
    # island): west from the via at (647.0, 77.4) past L203.1's pad (x 640.3; In3 must not pass under the In2 SW2 run),
    # south, east along y 91.5 (2.65 mm to C201.1), south at x 656 above L201's tie slot, to a via beside C301
    d.track("In3", 0.3, [(647.0, 77.4), (640.3, 77.4), (640.3, 91.5), (656.0, 91.5), (656.0, 103.0), (658.0, 105.1),
                         (660.1, 105.1)], net="C313.1")
    d.via(660.1, 105.1, "C313.1", 0.6, 0.3)
    # U402's +3V3 lane via onto the same In3 chain: between the IC2 via and L203.2's inner pad (y 61.0), west to x 640.3
    d.track("In3", 0.3, [(646.5, 62.2), (646.1, 61.6), (645.7, 61.0), (640.3, 61.0), (640.3, 77.4)], net="U402.8")
    d.track("B", 0.3, [(660.1, 105.1), "C301.1"], net="C313.1")
    d.track("B", 0.3, ["U303.3", "C309.2"])
    # UIN to the UIN divider's top resistor R446: run 7's route (west from the lamp resistor R105 on F, B into R446);
    # the router missed it in runs 8 and 9
    d.track("F", 0.8, ["R105.1", (627.8, 79.25), (605.25, 79.25), (602.55, 81.95), (602.55, 82.75)])
    d.via(602.55, 82.75, "R105.1", 0.8, 0.4)
    d.track("B", 0.8, [(602.55, 82.75), (599.25, 82.75), "R446.1"], net="R105.1")
    d.via(657.1, 75.95, "U303.1", 0.6, 0.3)


def replays(d):
    """Router routes kept as drawn copper (tools/replay/*.json: net, segments [layer, x0, y0, x1, y1, width], vias
    [x, y]), for nets the router finds only in some runs (PLAN 10.2)."""
    import glob
    import json
    import os
    for path in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "replay", "*.json"))):
        r = json.load(open(path))
        net = r["net"]
        for layer, x0, y0, x1, y1, w in r["segments"]:
            d.track(layer, w, [(x0, y0), (x1, y1)], net=net)
        for x, y in r["vias"]:
            d.via(x, y, net, 0.6, 0.3)


def lv_stubs(d):
    """Low-voltage links the router failed in runs 3-5 although the pads are neighbours."""
    d.track("B", 0.3, ["U305.4", "U305.5"])        # +12V: VIN / EN of the boost
    # last three opens of run 18 (short links the router made in other runs): C424 / C426 / R452's GND island to
    # C425's GND pad (on the main GND); the two ADCs' ADC_SCK pins by vias west of pin 3 joined on In3; VDRV_FB from
    # U305.3 to the divider R319 (run 17's route)
    d.track("B", 0.3, ["C424.2", "C425.2"])
    d.track("B", 0.3, ["C425.1", "U406.8"])                                   # +3V3 to U406 (run 28)
    d.track("B", 0.3, ["U301.3", (664.45, 92.3)])     # U301's GND: the only legal via spot (UIN band west, run 28)
    d.via(664.45, 92.3, "U301.3", 0.6, 0.3)
    d.track("B", 0.3, ["C426.2", "R452.2", (593.1, 111.98), (593.1, 108.6), "C424.2"])    # run 26: west of C424.1
    # U411's three west pins all get a via (run 19: SDOL2's router via took the only spot for CS): SCK north-west,
    # SDOL2 west, CS south; the SCK link on In3 at x 567.2, between J1's pads and the SDOL2 via
    d.track("B", 0.2, ["U411.3", (568.0, 96.95)])
    d.via(568.0, 96.95, "U411.3", 0.6, 0.3)
    d.track("B", 0.2, ["U411.2", (567.8, 98.2)])
    d.via(567.8, 98.2, "U411.2", 0.6, 0.3)
    d.track("B", 0.2, ["U411.1", (568.35, 99.65)])
    d.via(568.35, 99.65, "U411.1", 0.6, 0.3)
    d.track("B", 0.2, ["U409.3", (567.8, 101.4), (567.8, 101.1)])
    d.via(567.8, 101.1, "U409.3", 0.6, 0.3)
    d.track("In3", 0.2, [(568.0, 96.95), (567.2, 97.75), (567.2, 100.5), (567.8, 101.1)], net="U409.3")
    # MUX_A1 from J1.13 (boxed in by its neighbours' routes in run 22; routing the SPI group first opened six analog
    # nets in run 23): In2 north at x 567.2 between J1's pads and the U411 vias (0.2 mm each), east to U407.10
    d.track("In2", 0.2, ["J1.13", (567.2, 102.2), (567.2, 94.5), (575.35, 92.9)])
    d.via(575.35, 92.9, "J1.13", 0.6, 0.3)
    d.track("B", 0.25, [(575.35, 92.9), "U407.10"], net="J1.13")
    # mux address lines U407 <-> U410 (pins 9 / 10 / 11 at the same x, 30 mm apart; the router lost one or two of
    # them in runs 20-25): straight In3 lanes, vias north of each pin row (staggered, the pins are 0.65 mm apart)
    for (p7, p10, x, y7, y10) in (("U407.9", "U410.9", 574.73, 92.3, 63.1),
                                  ("U407.10", "U410.10", 575.38, 92.9, 62.2),
                                  ("U407.11", "U410.11", 576.02, 92.3, 63.1)):
        if p7 != "U407.10":         # U407.10 has its via from the J1.13 link above
            d.track("B", 0.2, [p7, (x, y7)])
            d.via(x, y7, p7, 0.6, 0.3)
        d.track("B", 0.2, [p10, (x, y10)])
        d.via(x, y10, p10, 0.6, 0.3)
        xm = x + 0.1 if p10 == "U410.9" else x      # MUX_A2 0.1 mm east in the middle: C208's pad (IC2)
        d.track("In3", 0.2, [(575.35 if p7 == "U407.10" else x, y7), (xm, y7 - 0.6), (xm, y10 + 0.7), (x, y10)],
                net=p10)
    d.track("B", 0.25, ["R310.2", (572.5, 70.2)])      # R310's GND to a plane via (run 25)
    d.via(572.5, 70.2, "R310.2", 0.6, 0.3)
    d.track("B", 0.3, ["U305.3", (653.6, 95.25), (653.6, 94.1), (654.3, 93.4), (654.3, 88.75), (654.6, 88.45),
                       (654.6, 87.2), "R319.2"])
    # U410 (TSSOP-16): GND pins 2 / 4 / 6 / 8 to vias onto the In1 / In4 planes, below the pins (left open in runs 10-16)
    d.track("B", 0.2, ["U410.16", (579.28, 63.55), (578.95, 63.2), "C432.1"])    # +3V3 to its decoupler (run 24)
    for pad, x in (("U410.2", 578.62), ("U410.4", 577.32)):
        d.track("B", 0.2, [pad, (x, 71.75)])
        d.via(x, 71.75, pad, 0.6, 0.3)
    # pins 6 / 8 below the row (pin 7 is N/C) to one via west of the mux address lanes (In3, x 574.73-576.02)
    d.track("B", 0.2, ["U410.6", (576.03, 71.5), (574.72, 71.5), "U410.8"])
    d.track("B", 0.2, [(574.72, 71.5), (573.9, 71.6)], net="U410.8")
    d.via(573.9, 71.6, "U410.8", 0.6, 0.3)
    # ADS7056 U411 / U409 (X2QFN, 0.4-0.5 mm pins): GND and +3V3 pins to vias (GND planes In1 / In4 under the LV
    # area); the signal routes boxed them in in runs 3-7. U411.8 GND and U409.4 +3V3 share the gap between the two
    w = 0.2
    # (pin 5's via 0.5 mm north of the pin: VREF leaves pin 6 eastward)
    for ref, gnd8, gnd5, v4 in (("U411", (569.0, 100.15), (571.3, 97.4), (569.6, 96.6)),
                                ("U409", (569.6, 103.45), (571.3, 100.9), (570.2, 100.15))):
        for pad, xy in (("8", gnd8), ("5", gnd5), ("4", v4)):
            d.track("B", w, [f"{ref}.{pad}", xy])
            d.via(*xy, f"{ref}.{pad}", 0.6, 0.3)


def main():
    src, dst = sys.argv[1], sys.argv[2]
    b = pcbnew.LoadBoard(src)
    d = Drawer(b)
    uin(d)
    bridge1(d)
    bridge2(d)
    b_p(d)
    gates(d)
    kelvin1(d)
    kelvin2(d)
    escapes(d)
    replays(d)
    lv_stubs(d)
    pcbnew.SaveBoard(dst, b)
    print(f"{dst}: bridge copper drawn")


if __name__ == "__main__":
    main()
