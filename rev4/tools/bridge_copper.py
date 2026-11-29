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


def lv_stubs(d):
    """Low-voltage links the router failed in runs 3-5 although the pads are neighbours."""
    d.track("B", 0.3, ["U305.4", "U305.5"])        # +12V: VIN / EN of the boost


def main():
    src, dst = sys.argv[1], sys.argv[2]
    b = pcbnew.LoadBoard(src)
    d = Drawer(b)
    uin(d)
    bridge1(d)
    bridge2(d)
    b_p(d)
    gates(d)
    lv_stubs(d)
    pcbnew.SaveBoard(dst, b)
    print(f"{dst}: bridge copper drawn")


if __name__ == "__main__":
    main()
