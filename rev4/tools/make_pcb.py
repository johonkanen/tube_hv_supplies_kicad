#!/usr/bin/env python3
"""HV supplies rev 4, layout: the placed board (outline, holes, every part, net classes and rules, keep-outs,
notes) from the schematic netlist (rev3/tools/make_pcb.py adapted; its helpers are reused unchanged).

    tools/p2k/bin/kipy rev4/tools/make_pcb.py [OUT.kicad_pcb]      (default rev4/build/layout/00_placed.kicad_pcb)
    tools/p2k/bin/kipy rev4/tools/make_pcb.py --zones IN OUT       (add the pours of ZONES, fill; route chain)

Frame: every position below is in the chassis frame (D748 top plate, mm: x from the left along the front, y from
the front panel's inner face to the rear). KiCad x = chassis x - 525, KiCad y = chassis y - 30 (as rev3). The board
hangs below the plate: KiCad's F side faces DOWN (through-hole parts, TO-220s, films, tabs, J1); B faces the plate
(SMD). Seen in KiCad you look at the board from below, front panel at the top, x to the right = chassis x.
Board x 562-677, y 39-127 (PLAN D10, mechanical/floorplan.py). TO-220 leads at x 674.5: tab face 677.65, a 0.3 mm
insulating pad to the east wall's inner face at 678 (2 mm wall, user 2026-11-27; PLAN O1).

Placement: PADS (two pads of a part on two chassis points; side mirror and rotation follow), AT (footprint origin
and rotation), GROUPS (small SMD packed by connectivity into zones, nearest free spot to the pads they share a
signal net with).
"""
import json
import math
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import pcbnew

R4 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R3 = R4                                   # name used by the reused helpers (load_fp)
ROOT = os.path.dirname(R4)
PROJECT = "tube_hv_supplies_rev4"
K = os.path.join(R4, "kicad")
PRO = os.path.join(K, PROJECT + ".kicad_pro")
SCH = os.path.join(K, PROJECT + ".kicad_sch")
KICAD_CLI = os.path.join(ROOT, "tools", "p2k", "bin", "kicad-cli")
STOCK = os.path.join(os.environ.get("KICAD_MOUNT") or open(f"/tmp/p2k_kicad_mount.{os.getuid()}").read().strip(),
                     "share", "kicad", "footprints")
OUT = os.path.join(R4, "build", "layout", "00_placed.kicad_pcb")
OX, OY = 525.0, 30.0                     # chassis -> KiCad offset

# ---------------------------------------------------------------- outline and holes (chassis mm)
BX0, BY0, BX1, BY1 = 562.0, 39.0, 677.0, 127.0
OUTLINE = [(BX0, BY0), (BX1, BY0), (BX1, BY1), (BX0, BY1)]
# H101 plated: the chassis bond of the fault / RF network (D102 || C106 || R106), next to it. The east edge is
# held by the four TO-220s screwed to the wall; H104 takes the B_P / B_N tab insertion force. H104 sits between the
# J101 tabs, west of B_N (was (668, 42.5): moved 2026-11-28 to free the plate face at Q204's gate for U304; between
# the tabs the screw head would hit the receptacles).
HOLES = {"H101": (630.5, 113.5), "H102": (566.0, 43.0), "H103": (566.0, 123.0), "H104": (642.0, 43.5)}
TAB_SCREWS = []
# cable ties of the standing toroids: through the slots, along the plate face between them (no B parts there)
# Low-voltage area (measurement block, J1): no HV copper on any layer, so the GND planes on In1 / In4 (next to F and
# B, about 0.2 mm of prepreg away) can lie under it without facing HV through thin dielectric. West of the divider
# rows' low ends (x 585.6), between R102 (B_P / RAW_SS2, y 52) and J201 (V_ANODE, y 118.5).
LV_AREA = (562.0, 56.5, 584.5, 114.5)
AMP2_AREA = (647.8, 56.0, 657.2, 72.2)      # bridge 2's current amp round U402 (north of L203's tie band)
TIE_BANDS = [(633.5, 107.3, 656.5, 111.3), (633.5, 72.3, 656.5, 76.3)]
RESERVED = [("B", b) for b in TIE_BANDS]
WALL_X = 678.0
TO_X = 674.5                              # TO-220 lead row

# ---------------------------------------------------------------- placement (chassis mm)
PADS = {
    # bridge devices on the east edge, tabs east (rotation 270 puts the TO-220's tab side at +x): front to rear
    # QL2 (Q204), QH2 (Q203), QH1 (Q201), QL1 (Q202); pins G, C, E from front to rear
    "Q204": ("F", {"1": (TO_X, 49.46), "3": (TO_X, 54.54)}),
    "Q203": ("F", {"1": (TO_X, 63.46), "3": (TO_X, 68.54)}),
    "Q201": ("F", {"1": (TO_X, 97.46), "3": (TO_X, 102.54)}),
    "Q202": ("F", {"1": (TO_X, 111.46), "3": (TO_X, 116.54)}),
    # interface tabs and headers
    "J101": ("F", {"1": (660.0, 45.0), "2": (648.0, 45.0)}),       # B_P east, B_N west (W01 from the PSU hole)
    "J102": ("F", {"1": (595.0, 45.0), "2": (607.0, 45.0)}),       # RAW_SS1 / GND_PRE1 (W02)
    "J103": ("F", {"1": (573.5, 45.0), "2": (585.5, 45.0)}),       # RAW_SS2 / GND_PRE2 (W03)
    "J201": ("F", {"1": (588.0, 121.0), "2": (576.0, 121.0)}),     # V_ANODE / GND_PWR (W04)
    # facing the control board's J11: same chassis y as its pin 1 (549.635, 110.17; it moved +1.31 mm in 065833f,
    # coordinating session 2026-11-30), x kept (the shroud stays 1.2 mm inside the west edge; 16.735 mm apart)
    "J1": ("F", {"1": (566.37, 110.17), "40": (565.10, 86.04)}),
    # input: B_P bulk, input inductor, UIN bulk between the high-side collectors, UIN film
    "C101": ("F", {"1": (627.25, 47.5), "2": (634.75, 47.5)}),
    # C102 / C104 1.7-1.95 mm west of the stage-0 spots and C102 1 mm rearward, C105 4 mm rearward (2026-11-28):
    # their PGND / UIN pads sat in the gate-drive strip behind the TO-220s. C102 / C104 now against the L203 / L101
    # courtyards; C105 cannot go west (L201's cable-tie slot), rearward its UIN pad meets Q201's collector
    "C102": ("F", {"1": (658.55, 67.0), "2": (666.05, 67.0)}),
    # L101 turned 90 deg (2026-11-28; same body spot): pads along y open an LV column west of it for U402
    "L101": ("F", {"1": (658.5, 51.3), "2": (658.5, 56.3)}),
    "C104": ("F", {"1": (658.3, 84.0), "2": (665.8, 84.0)}),
    "C105": ("F", {"1": (661.75, 99.5), "2": (661.75, 122.0)}),
    # UIN bleeder, front strip: UIN and PGND at the south ends (2026-11-28; a UIN pad at the north end was boxed in by
    # J102's GND pads, R104's PGND pad and the board edge), BLD1 joins the north ends
    "R103": ("F", {"1": (612.0, 51.12), "2": (612.0, 43.5)}),
    "R104": ("F", {"1": (619.0, 43.5), "2": (619.0, 51.12)}),
    # main inductors standing on edge (32 mm along y)
    "L201": ("F", {"1": (645.0, 117.5), "2": (645.0, 101.1)}),
    "L203": ("F", {"1": (645.0, 82.5), "2": (645.0, 66.1)}),
    # first stage 47 uF, damping legs
    "C202": ("F", {"1": (609.25, 108.5), "2": (616.75, 108.5)}),
    "C207": ("F", {"1": (609.25, 75.0), "2": (616.75, 75.0)}),
    "C205": ("F", {"1": (625.5, 96.0), "2": (630.5, 96.0)}),
    "C210": ("F", {"1": (625.5, 64.0), "2": (630.5, 64.0)}),
    "R203": ("F", {"1": (624.5, 105.5), "2": (624.5, 113.12)}),
    "R208": ("F", {"1": (608.0, 61.0), "2": (615.62, 61.0)}),
    # films in the west column (pin 1 east)
    "C209": ("F", {"1": (600.75, 59.5), "2": (573.25, 59.5)}),
    "C208": ("F", {"1": (600.75, 75.5), "2": (573.25, 75.5)}),
    "C203": ("F", {"1": (600.75, 87.5), "2": (573.25, 87.5)}),
    "C204": ("F", {"1": (600.75, 104.5), "2": (573.25, 104.5)}),
    # fault / RF network to H101
    "D102": ("F", {"1": (613.5, 86.5), "4": (628.74, 86.5)}),
    "R106": ("F", {"1": (608.0, 95.0), "2": (615.62, 95.0)}),
    "C106": ("F", {"1": (608.5, 122.0), "2": (631.0, 122.0)}),
    # ---- gate drive (plate face B). Each driver's outputs face its gate (east); the inputs face west. The
    # high-side SW domain (SWx, GHx, BOOTx) keeps 2.5 mm to every other net; D30x straddles the boundary.
    # bridge 1 high side QH1 (Q201, G 97.46): U301 north of the gate, boot caps east, gate R's south
    "C302": ("B", {"1": (671.9, 94.45), "2": (671.9, 92.55)}),        # BOOT1 / SW1
    "C303": ("B", {"1": (673.8, 94.28), "2": (673.8, 92.72)}),
    "D301": ("B", {"1": (672.8, 90.1), "2": (672.8, 86.1)}),          # K BOOT1 south, A BS1 north
    "R302": ("B", {"1": (666.48, 87.2), "2": (668.12, 87.2)}),        # VDRV -> BS1
    "R303": ("B", {"1": (668.0, 96.56), "2": (668.0, 98.38)}),        # GHON1 -> GH1
    "R304": ("B", {"1": (670.0, 96.56), "2": (670.0, 98.38)}),        # GHOFF1 -> GH1
    "R305": ("B", {"1": (670.0, 100.6), "2": (670.0, 102.24)}),       # GH1 - SW1 10k
    "C304": ("B", {"1": (668.0, 100.55), "2": (668.0, 102.45)}),      # GH1 - SW1 1n
    # bridge 1 low side QL1 (Q202, G 111.46)
    "R308": ("B", {"1": (670.59, 107.0), "2": (672.41, 107.0)}),      # GLOFF1 -> GL1
    "R307": ("B", {"1": (670.59, 109.0), "2": (672.41, 109.0)}),      # GLON1 -> GL1
    "R309": ("B", {"1": (670.0, 113.0), "2": (670.0, 114.64)}),       # GL1 - IS1 10k
    "C308": ("B", {"1": (668.0, 112.95), "2": (668.0, 114.85)}),      # GL1 - IS1 1n
    "C306": ("B", {"1": (665.55, 113.0), "2": (663.65, 113.0)}),      # VDRV / PGND
    "C307": ("B", {"1": (665.38, 115.0), "2": (663.82, 115.0)}),
    # bridge 1 shunts: R201 at QL1's emitter, R202 (IC1) beside it, PGND pads together
    "R201": ("B", {"1": (671.6, 121.0), "2": (669.36, 121.0)}),       # IS1 / PGND
    "R202": ("B", {"1": (664.36, 121.0), "2": (666.6, 121.0)}),       # IC1 / PGND
    # bridge 2 high side QH2 (Q203, G 63.46): U303 south of the device (C102's PGND pad is west of the gate)
    "R313": ("B", {"1": (671.39, 70.3), "2": (673.21, 70.3)}),        # GHOFF2 -> GH2
    "R312": ("B", {"1": (671.39, 72.3), "2": (673.21, 72.3)}),        # GHON2 -> GH2
    "C310": ("B", {"1": (671.0, 76.0), "2": (671.0, 74.1)}),          # BOOT2 / SW2
    "C311": ("B", {"1": (673.0, 76.0), "2": (673.0, 74.44)}),
    "R314": ("B", {"1": (672.3, 77.8), "2": (673.94, 77.8)}),        # GH2 - SW2 10k
    "C312": ("B", {"1": (672.05, 79.7), "2": (673.95, 79.7)}),        # GH2 - SW2 1n
    "D302": ("B", {"1": (668.15, 77.8), "2": (668.15, 81.8)}),          # K BOOT2 north, A BS2 south
    "R311": ("B", {"1": (672.82, 83.5), "2": (671.18, 83.5)}),        # VDRV -> BS2
    # bridge 2 low side QL2 (Q204, G 49.46)
    "R317": ("B", {"1": (671.79, 45.5), "2": (673.61, 45.5)}),        # GLOFF2 -> GL2
    "R316": ("B", {"1": (671.79, 47.5), "2": (673.61, 47.5)}),        # GLON2 -> GL2
    "R318": ("B", {"1": (670.0, 50.6), "2": (670.0, 52.24)}),         # GL2 - IS2 10k
    "C316": ("B", {"1": (668.2, 50.45), "2": (668.2, 52.35)}),        # GL2 - IS2 1n
    "C314": ("B", {"1": (667.95, 41.9), "2": (666.05, 41.9)}),        # VDRV / PGND
    "C315": ("B", {"1": (669.52, 41.9), "2": (671.08, 41.9)}),
    # bridge 2 shunts: R206 at QL2's emitter, R207 (IC2) west of it
    "R206": ("B", {"1": (671.3, 57.65), "2": (669.06, 57.65)}),         # IS2 / PGND
    "R207": ("B", {"1": (664.76, 60.0), "2": (667.0, 60.0)}),         # IC2 / PGND
    # bleeders (2512, B) in pairs between the middle column's THT rows, next to C210 / C205
    "R209": ("B", {"1": (620.46, 67.5), "2": (614.54, 67.5)}),        # V_SCREEN -> BL2
    "R210": ("B", {"1": (612.56, 67.5), "2": (606.64, 67.5)}),        # BL2 -> GND_STAR
    "R204": ("B", {"1": (620.46, 101.0), "2": (614.54, 101.0)}),      # V_ANODE -> BL1
    "R205": ("B", {"1": (612.56, 101.0), "2": (606.64, 101.0)}),      # BL1 -> GND_STAR
    # UIN 1 nF HV caps on the plate face alongside C104's pads (UIN bulk between the two high sides); the
    # collectors themselves are boxed in by the gate / emitter pads
    "C206": ("B", {"1": (660.0, 83.5), "2": (664.1, 83.5)}),
    "C201": ("B", {"1": (660.0, 87.5), "2": (664.1, 87.5)}),
    # bridge 2's local UIN cap (1210, user 2026-11-29): UIN pad inside Q203's pin field 2.6 mm from the collector
    # (0.8 mm to the gate / emitter leads, A6), PGND pad to C102's PGND pad; QH2's gate link runs on In3 under it
    # C103 (B_P 100 nF) fixed where layout step 1 packed it: the drawn B_P / PGND copper ends on its pads
    "C103": ("B", {"1": (661.45, 54.0), "2": (665.55, 54.0)}),
    # bridge 2's current amp (U402 at 652.1 / 63.0): one channel per side in two columns of 0603 (x 648.8-654.4: L203's UC2 pad, L101's
    # UIN pad and C102's B_P pad need 2.5 mm). Channel A (KS2, pins 1-3 at y 65.5) south, channel B (KS3, pins 5-7 at
    # y 60.5) north; vias are possible west of x 652.2 (F-side B_P trunk at x 655.8). C410 = U402's +3V3 decoupler.
    "R412": ("B", {"1": (650.875, 67.75), "2": (649.225, 67.75)}),     # IA2P / MID
    "R414": ("B", {"1": (652.275, 67.75), "2": (653.925, 67.75)}),     # IA2N / I_IL2
    "C408": ("B", {"1": (650.825, 69.55), "2": (649.275, 69.55)}),     # IA2P / MID
    "C409": ("B", {"1": (652.325, 69.55), "2": (653.875, 69.55)}),     # IA2N / I_IL2
    "R411": ("B", {"1": (649.225, 71.35), "2": (650.875, 71.35)}),     # KS2P -> IA2P
    "R413": ("B", {"1": (653.925, 71.35), "2": (652.275, 71.35)}),     # KS2N -> IA2N
    "R417": ("B", {"1": (650.875, 58.25), "2": (649.225, 58.25)}),     # IA3P / MID
    "R419": ("B", {"1": (652.275, 58.25), "2": (653.925, 58.25)}),     # IA3N / I_IC2
    "C412": ("B", {"1": (650.825, 56.45), "2": (649.275, 56.45)}),     # IA3P / MID
    "C413": ("B", {"1": (652.325, 56.45), "2": (653.875, 56.45)}),     # IA3N / I_IC2
    "R416": ("B", {"1": (649.225, 54.65), "2": (650.875, 54.65)}),     # KS3P -> IA3P
    "R418": ("B", {"1": (653.925, 54.65), "2": (652.275, 54.65)}),     # KS3N -> IA3N
    # U402's decoupler at the west end of its +3V3 lane (bridge_copper.py escapes), where a GND via is legal: east of
    # U402 (the B_P band) its GND pad could only cross the KS2 lanes (run 13's last open)
    "C410": ("B", {"1": (647.8, 61.1), "2": (647.8, 59.55)}),
    # U304's decoupler south of it, between U304 and C103 (the packer left it in the UIN trunk's via-free band; run 9)
    "C313": ("B", {"1": (664.825, 50.4), "2": (666.375, 50.4)}),
    # U304's PWM_L2 pull-down north of it, between J101's B_P tab (2.9 mm) and C314 (run 10 packed it back into the
    # UIN band, boxed in)
    "R315": ("B", {"1": (664.4, 42.65), "2": (664.4, 41.0)}),
    # amp 1's Kelvin input resistors, fixed under the drawn Kelvin pairs (bridge_copper.py kelvin1): KS0N from the
    # south-edge lane, KS0P west of it, KS1N / KS1P beside their In3 vias
    "R403": ("B", {"1": (660.375, 124.5), "2": (662.025, 124.5)}),      # KS0N -> IA0N
    "R401": ("B", {"1": (659.2, 122.825), "2": (659.2, 121.175)}),      # KS0P -> IA0P
    "R406": ("B", {"1": (651.7, 125.325), "2": (651.7, 123.675)}),      # KS1P -> IA1P
    "R408": ("B", {"1": (649.7, 122.325), "2": (649.7, 120.675)}),      # KS1N -> IA1N
    "C107": ("B", {"1": (671.925, 66.0), "2": (668.975, 66.0)}),
    # ---- HV dividers (B): each output chain is a row running west from its film's HV pin (HV end east), the
    # DVx3 end at x 585.6 next to its buffer; the two RAW chains share the band between UC2 and UC1, fed from the east
    # (B_P / UIN trunk entering between the film pins), U405 at their low ends
    "R431": ("B", {"1": (597.90, 59.5), "2": (594.98, 59.5)}),
    "R432": ("B", {"1": (593.20, 59.5), "2": (590.28, 59.5)}),
    "R433": ("B", {"1": (588.50, 59.5), "2": (585.58, 59.5)}),
    "R436": ("B", {"1": (597.90, 75.5), "2": (594.98, 75.5)}),
    "R437": ("B", {"1": (593.20, 75.5), "2": (590.28, 75.5)}),
    "R438": ("B", {"1": (588.50, 75.5), "2": (585.58, 75.5)}),
    "R426": ("B", {"1": (597.90, 90.0), "2": (594.98, 90.0)}),
    "R427": ("B", {"1": (593.20, 90.0), "2": (590.28, 90.0)}),
    "R428": ("B", {"1": (588.50, 90.0), "2": (585.58, 90.0)}),
    "R421": ("B", {"1": (597.90, 104.5), "2": (594.98, 104.5)}),
    "R422": ("B", {"1": (593.20, 104.5), "2": (590.28, 104.5)}),
    "R423": ("B", {"1": (588.50, 104.5), "2": (585.58, 104.5)}),
    "R441": ("B", {"1": (596.50, 80.0), "2": (593.58, 80.0)}),
    "R442": ("B", {"1": (591.80, 80.0), "2": (588.88, 80.0)}),
    "R443": ("B", {"1": (587.10, 80.0), "2": (584.18, 80.0)}),
    "R446": ("B", {"1": (596.50, 85.5), "2": (593.58, 85.5)}),
    "R447": ("B", {"1": (591.80, 85.5), "2": (588.88, 85.5)}),
    "R448": ("B", {"1": (587.10, 85.5), "2": (584.18, 85.5)}),
}
AT = {
    "J202": ("F", 600.0, 121.0, 90),
    # second-stage 100 uH (SMD, plate side) between the toroids, pad 1 (UC) toward the toroid's UC pad
    "L202": ("B", 643.0, 93.0, 90), "L204": ("B", 640.5, 57.5, 90),   # L204 2 mm west (2026-11-28): core clearance to U402
    "NT101": ("B", 624.0, 57.0, 0),
    # RAW_SS links (0 ohm 2512, interfaces.md 4.2), plate side next to their tabs
    "R101": ("B", 597.0, 52.0, 0), "R102": ("B", 579.0, 52.0, 0),
    # gate drivers (SOIC-8 on B at rot 0: pins 1-4 west, 5-8 east with 5 north)
    "U301": ("B", 666.5, 92.5, 0), "U302": ("B", 666.0, 108.5, 0),
    "U303": ("B", 666.0, 73.5, 0), "U304": ("B", 667.2, 46.5, 0),
    # current amplifiers next to their shunts
    "U401": ("B", 655.5, 122.6, 270), "U402": ("B", 652.1, 63.0, 90),
    # measurement block (B, between the film pins and next to J1): buffers between their chains, muxes west of
    # them, the ADC driver and ADCs at J1's SPI pins
    "U404": ("B", 583.0, 67.5, 270), "U410": ("B", 577.0, 67.5, 90),
    "U405": ("B", 580.5, 82.75, 270),
    "U403": ("B", 583.0, 97.25, 90), "U407": ("B", 577.0, 97.25, 90),
    "U408": ("B", 570.0, 92.6, 90), "U411": ("B", 569.6, 98.4, 0), "U409": ("B", 569.6, 101.9, 0),
}
# Kelvin net ties on the shunt pads: ref -> (shunt, pad, side of the pad it leaves from, coordinate along that side)
# bridge 1's IS1 shunt R201: ties at the south end (the KS0 pair runs west along the board's south edge; the north
# end is boxed in by R202's KS1 ties and the SW1 band, PLAN 10.2 run 8)
KELVIN = {"NT401": ("R201", "1", "+y", 671.3), "NT402": ("R201", "2", "+y", 669.65),
          "NT403": ("R202", "1", "-y", 664.65), "NT404": ("R202", "2", "-y", 666.3),
          "NT501": ("R202", "2", "+y", 666.3),                          # GND - PGND, the one tie
          "NT405": ("R206", "1", "+y", 670.9), "NT406": ("R206", "2", "+y", 669.35),
          # bridge 2's IC2 shunt R207: ties at the north end, beside the via pocket south of C103 (the KS3 pair drops
          # to In3 there; the south end is the KS2 pair's lane, PLAN 10.2 run 8)
          "NT407": ("R207", "1", "-y", 664.95), "NT408": ("R207", "2", "-y", 667.3)}
for _r, (_x, _y) in HOLES.items():
    AT[_r] = ("F", _x, _y, 0)


def _refs(prefix, nums):
    return [f"{prefix}{n}" for n in nums]


# packed groups: name -> (zones [(side, x0, y0, x1, y1)], refs). ICs first: their passives follow them.
GROUPS = {}
EAST_R = [("B", 650.0, 99.5, 674.5, 126.5), ("B", 636.5, 111.5, 650.0, 126.5)]
EAST_F = [("B", 650.0, 39.5, 674.5, 76.0), ("B", 636.5, 39.5, 650.0, 50.0), ("B", 636.5, 64.5, 650.0, 72.2)]
EAST_M = [("B", 650.0, 76.0, 674.5, 99.5), ("B", 636.5, 76.4, 650.0, 85.0)]
GROUPS["boost"] = ([("B", 652.1, 85.0, 657.4, 108.0), ("B", 652.1, 86.0, 662.0, 107.0)],    # west of the UIN band first
                   ["U305", "L301", "D303", "C319", "C317", "R320", "R319", "C318"])
# amp1 / amp2 keep out of the via-free bands over the F-side HV runs (2.5 mm + via radius): SW1 to L201 along
# y 115.5 (y 112-119) and the UIN trunk at x 661 (x 657.4-664.6); run 4 left their nets boxed in there
GROUPS["amp1"] = ([("B", 648.7, 119.0, 662.8, 126.5), ("B", 636.5, 119.0, 648.7, 126.5)],
                  ["R402", "R404", "R407", "R409", "C401", "C402", "C405", "C406", "C403"])
# amp2: U402's parts packed round it in AMP2_AREA (run 5 spread them over 30 mm, across the F-side B_P trunk's band at
# y 52.2 where no via can go, and left their nets boxed in); the HV steps keep out of the area (hv_keepouts)
# drvin keeps out of the KS2 pair's lane (y 61.6-64.0, bridge_copper.py kelvin2)
GROUPS["drvin"] = ([("B", 655.0, 39.5, 664.0, 61.6), ("B", 655.0, 64.0, 664.0, 126.5)],
                   ["R301", "C301", "C305", "R306", "C309"])
MEAS = []
BAND_A = ("B", 574.5, 61.0, 597.0, 74.0)        # between the V_SCREEN and UC2 rows
BAND_B = ("B", 574.5, 76.5, 586.0, 88.8)        # RAW rows' west end
BAND_C = ("B", 574.5, 91.5, 597.0, 103.0)       # between the UC1 and V_ANODE rows
WEST = ("B", 567.0, 61.0, 573.5, 117.0)         # J1 to the film pins
SOUTH = ("B", 567.0, 105.8, 597.0, 115.5)       # V_ANODE row to the output tabs
# R310 (PWM_H2's pull-down) at J1: at U303 its GND pad lay south of the +3V3 link with no legal via left (run 16)
GROUPS["iface"] = ([("B", 567.0, 77.0, 573.5, 88.5), WEST], ["C502", "C501", "R501", "R310"])
GROUPS["buf"] = ([BAND_A, BAND_B, BAND_C],
                 ["C416", "R424", "C415", "R429", "C417", "C419", "R434", "C418", "R439", "C420",
                  "C422", "R444", "C421", "R449", "C423"])
GROUPS["mux"] = ([BAND_C, BAND_A, WEST, BAND_B],
                 ["C427", "R405", "C404", "R410", "C407", "R425", "R430", "R445",
                  "C432", "R415", "C411", "R420", "C414", "R435", "R440", "R450"])
GROUPS["adc"] = ([WEST, SOUTH, BAND_C],
                 ["C428", "C430", "C431", "C434", "C435", "R454", "C429", "R456", "C433", "R455", "R457", "R458",
                  "R459", "R460", "R461", "R462", "R463"])
GROUPS["ref"] = ([SOUTH, WEST], ["U412", "C437", "FB401", "C436", "U406", "C425", "R451", "R452", "C424", "R453", "C426"])
# supply-only parts packed next to a given pad: ref -> (part, pad)
TARGET = {"C416": ("U403", "8"), "C419": ("U404", "8"), "C422": ("U405", "8"), "C425": ("U406", "8"),
          "C427": ("U407", "16"), "C432": ("U410", "16"), "C428": ("U408", "8"), "C430": ("U409", "6"),
          "C431": ("U409", "4"), "C434": ("U411", "6"), "C435": ("U411", "4"), "C403": ("U401", "8"),
          "C502": ("J1", "39"), "C501": ("J1", "35"), "C437": ("U412", "2"),
          "C436": ("U412", "1"), "C301": ("U301", "2"), "C305": ("U302", "2"), "C309": ("U303", "2"),
          "D303": ("U305", "1"), "C319": ("D303", "1"), "C317": ("U305", "5"), "R320": ("U305", "3"),
          "R319": ("U305", "3"), "C318": ("U305", "3"),
          # mux input RC at the mux pins
          "R405": ("U407", "13"), "C404": ("U407", "13"), "R410": ("U407", "14"), "C407": ("U407", "14"),
          "R425": ("U407", "15"), "R430": ("U407", "12"), "R445": ("U407", "1"),
          "R420": ("U410", "13"), "C414": ("U410", "13"), "R415": ("U410", "14"), "C411": ("U410", "14"),
          "R435": ("U410", "15"), "R440": ("U410", "12"), "R450": ("U410", "1")}
GROUPS["lamp"] = ([("F", 640.0, 39.5, 646.0, 57.0), ("F", 621.5, 70.5, 636.0, 89.0)], ["R105", "D101"])

# ---------------------------------------------------------------- net classes and rules
HV_RAW = ["B_P", "UIN", "RAW_SS1", "RAW_SS2"]                       # one potential (links, L101)
HV_SW1 = ["SW1", "GH1", "GHON1", "GHOFF1", "BOOT1"]                # switch node + its floating driver
HV_SW2 = ["SW2", "GH2", "GHON2", "GHOFF2", "BOOT2"]
HV_SW = HV_SW1 + HV_SW2
HV_OUT = ["UC1", "UC2", "V_ANODE", "V_SCREEN"]
HV_MID = ["BLD1", "BL1", "BL2", "DV01", "DV02", "DV11", "DV12", "DV21", "DV22", "DV31", "DV32", "DV41", "DV42",
          "DV51", "DV52"]                                          # <= 300 V to anything
PWR = ["PGND", "GND_STAR", "IS1", "IS2", "IC1", "IC2", "CD1", "CD2"]
KELVIN_NETS = ["KS0P", "KS0N", "KS1P", "KS1N", "KS2P", "KS2N", "KS3P", "KS3N"]
CHASSIS = ["CHASSIS", "BR_DC"]
SUPPLY = ["+12V", "+3V3", "GND", "+3V3_REF", "VREF", "VDRV"]
HV_ALL = HV_RAW + HV_SW + HV_OUT
DIVIDERS = ["R421", "R422", "R423", "R426", "R427", "R428", "R431", "R432", "R433", "R436", "R437", "R438",
            "R441", "R442", "R443", "R446", "R447", "R448"]
# parts whose own pad spacing is below 2.5 mm between HV nets (IPC-2221B A6, component terminations, 301-500 V: 0.8 mm)
A6_PARTS = ["Q201", "Q202", "Q203", "Q204", "D301", "D302", "U301", "U303", "R105", "C107"] + DIVIDERS
TO220 = ["Q201", "Q202", "Q203", "Q204"]


def _or(fmt, items):
    return " || ".join(fmt.format(i) for i in items)


def dru():
    hv = _or("A.NetClass == '{}'", ["HV_RAW", "HV_SW1", "HV_SW2", "HV_OUT"])
    hvb = _or("B.NetClass == '{}'", ["HV_RAW", "HV_SW1", "HV_SW2", "HV_OUT"])
    a6 = _or("(A.memberOfFootprint('{0}') && B.memberOfFootprint('{0}'))", A6_PARTS)
    pf = _or("(A.intersectsArea('PF_{0}') && B.intersectsArea('PF_{0}'))", TO220)
    pfe = _or("A.memberOfFootprint('{0}')", TO220)
    pfa = _or("A.intersectsArea('PF_{0}')", TO220)
    tops = " || ".join(f"(A.NetName == '*{s}' && B.NetName == '*/DV{i}1')" for i, s in
                       enumerate(["V_ANODE", "UC1", "V_SCREEN", "UC2", "B_P", "UIN"]))
    return f"""(version 1)
# HV supplies rev 4 rules (rev4/tools/make_pcb.py; from rev3's).
# Clearance basis: IPC-2221B table 6-1, external conductors, uncoated, sea level to 3050 m (B2):
#   301-500 V 2.5 mm, 151-300 V 1.25 mm; component leads / terminations uncoated (A6): 301-500 V 0.8 mm.
# Creepage check basis: IEC 60664-1 functional insulation, pollution degree 2, material group IIIa (FR-4,
#   CTI >= 175): 500 V working -> 2.5 mm, 250 V -> 1.25 mm; the clearance rules give the same surface distance.
# Working voltages: raw rail <= 450 V (HV_RAW), switch nodes 0-450 V with their floating gate drive (HV_SW1 /
#   HV_SW2), outputs and first-stage nodes 0-430 V (HV_OUT). No hardware trips (PLAN D2).
# 6 layers (In1 / In4 GND planes only under the LV area), 0.2 / 0.2 mm, 0.6 / 0.3 mm vias.

(rule "HV to anything (B2, 301-500 V)"
  (condition "({hv}) && A.NetName != B.NetName")
  (constraint clearance (min 2.5mm)))

(rule "HV mid nodes (B2, 151-300 V)"
  (condition "A.NetClass == 'HV_MID' && A.NetName != B.NetName")
  (constraint clearance (min 1.25mm)))

(rule "divider tops: the top resistor's two ends (<= 175 V apart, B2 151-300 V)"
  (condition "{tops}")
  (constraint clearance (min 1.25mm)))

(rule "HV to board edge"
  (condition "{hv}")
  (constraint edge_clearance (min 2.5mm)))

(rule "HV to the standoff holes (metal standoff r 3 mm + 2.5 mm)"
  (condition "({hv}) && B.memberOfFootprint('H10*')")
  (constraint hole_clearance (min 4.0mm)))

(rule "chassis net to anything (fault path)"
  (condition "A.NetClass == 'CHASSIS' && A.NetName != B.NetName")
  (constraint clearance (min 1.0mm)))

# exceptions, last so they win
(rule "TO-220 leads at the east edge: the air gap that matters is pad to the wall (>= 2.5 mm), not to the edge"
  (condition "{pfe}")
  (constraint edge_clearance (min 1.0mm)))

(rule "copper inside a TO-220 pin field (the stub into a lead pad ends inside the pad: same edge distance)"
  (condition "{pfa}")
  (constraint edge_clearance (min 1.0mm)))

(rule "terminations inside one part (IPC A6, 0.8 mm)"
  (condition "A.Type == 'Pad' && B.Type == 'Pad' && ({a6}) && ({hv} || {hvb})")
  (constraint clearance (min 0.8mm)))

(rule "TO-220 pin fields (IPC A6: copper at the 2.54 mm lead row)"
  (condition "({pf}) && ({hv} || {hvb})")
  (constraint clearance (min 0.8mm)))

(rule "raw rail among itself (same potential through links / L101)"
  (condition "A.NetClass == 'HV_RAW' && B.NetClass == 'HV_RAW'")
  (constraint clearance (min 0.5mm)))

(rule "bridge 1 floating driver domain (SW1 + 15 V)"
  (condition "A.NetClass == 'HV_SW1' && B.NetClass == 'HV_SW1'")
  (constraint clearance (min 0.25mm)))

(rule "bridge 2 floating driver domain (SW2 + 15 V)"
  (condition "A.NetClass == 'HV_SW2' && B.NetClass == 'HV_SW2'")
  (constraint clearance (min 0.25mm)))
"""


def project_settings():
    pro = json.load(open(PRO))

    def cls(name, clr, tw, color, prio):
        return {"name": name, "clearance": clr, "track_width": tw, "via_diameter": 0.8 if tw >= 0.5 else 0.6,
                "via_drill": 0.4 if tw >= 0.5 else 0.3, "pcb_color": color,
                "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": prio}
    classes = [cls("Default", 0.15, 0.25, "rgba(0, 0, 0, 0.000)", 2147483647),
               cls("HV_RAW", 2.5, 1.0, "rgba(220, 0, 0, 1.000)", 0),
               cls("HV_SW1", 2.5, 1.0, "rgba(255, 120, 0, 1.000)", 1),
               cls("HV_SW2", 2.5, 1.0, "rgba(255, 160, 0, 1.000)", 1),
               cls("HV_OUT", 2.5, 1.0, "rgba(200, 0, 160, 1.000)", 2),
               cls("HV_MID", 1.25, 0.4, "rgba(160, 80, 0, 1.000)", 3),
               cls("PWR", 0.25, 1.0, "rgba(0, 120, 200, 1.000)", 4),
               cls("KELVIN", 0.15, 0.25, "rgba(0, 180, 180, 1.000)", 5),
               cls("CHASSIS", 1.0, 1.0, "rgba(0, 160, 0, 1.000)", 6),
               cls("SUPPLY", 0.15, 0.4, "rgba(120, 120, 0, 1.000)", 7)]
    pats = []
    for c, names in (("HV_RAW", HV_RAW), ("HV_SW1", HV_SW1), ("HV_SW2", HV_SW2), ("HV_OUT", HV_OUT),
                     ("HV_MID", HV_MID), ("PWR", PWR), ("KELVIN", KELVIN_NETS), ("CHASSIS", CHASSIS),
                     ("SUPPLY", SUPPLY)):
        for n in names:
            pats += [{"netclass": c, "pattern": n}, {"netclass": c, "pattern": "*/" + n}]
    pro["net_settings"] = {"classes": classes, "meta": {"version": 4}, "net_colors": None,
                           "netclass_assignments": None, "netclass_patterns": pats}
    pro.setdefault("board", {})
    pro["board"]["design_settings"] = {
        "rules": {"min_clearance": 0.15, "min_track_width": 0.2, "min_connection": 0.2, "min_via_diameter": 0.6,
                  "min_via_annular_width": 0.15, "min_through_hole_diameter": 0.3, "min_hole_to_hole": 0.25,
                  "min_hole_clearance": 0.25, "min_copper_edge_clearance": 0.5, "min_silk_clearance": 0.0,
                  "min_text_height": 0.8, "min_text_thickness": 0.12, "solder_mask_to_copper_clearance": 0.0},
        "drc_exclusions": []}
    json.dump(pro, open(PRO, "w"), indent=2)
    open(os.path.join(K, PROJECT + ".kicad_dru"), "w").write(dru())


# ---------------------------------------------------------------- helpers
def mm(v):
    return pcbnew.FromMM(v)


def pt(x, y):
    """chassis mm -> KiCad point"""
    return pcbnew.VECTOR2I(mm(x - OX), mm(y - OY))


def T(v):
    return pcbnew.ToMM(v)


def cpos(p):
    """KiCad point -> chassis mm"""
    return T(p.x) + OX, T(p.y) + OY


def netlist():
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "n.xml")
        subprocess.run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadxml", "-o", out, SCH],
                       check=True, capture_output=True)
        return ET.parse(out)


def load_fp(lib_id):
    lib, name = lib_id.split(":")
    path = os.path.join(R3, "lib", PROJECT + ".pretty") if lib == PROJECT else os.path.join(STOCK, lib + ".pretty")
    f = pcbnew.FootprintLoad(path, name)
    if f is None:
        raise SystemExit(f"footprint {lib_id} not found in {path}")
    f.SetFPID(pcbnew.LIB_ID(lib, name))
    return f


def pad_pos(f, num):
    return [cpos(p.GetPosition()) for p in f.Pads() if p.GetNumber() == num]


def pad_centre(f, num):
    ps = pad_pos(f, num)
    return sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps)


def set_side(f, side):
    if (side == "B") != f.IsFlipped():
        f.Flip(f.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)


def place_at(f, side, x, y, rot):
    set_side(f, side)
    f.SetOrientationDegrees(rot)
    f.SetPosition(pt(x, y))


def place_pads(f, side, targets):
    (n1, (x1, y1)), (n2, (x2, y2)) = list(targets.items())
    set_side(f, side)
    want = math.atan2(y2 - y1, x2 - x1)
    best = None
    for rot in (0, 90, 180, 270):
        f.SetOrientationDegrees(rot)
        f.SetPosition(pt(OX, OY))
        a, b = pad_centre(f, n1), pad_centre(f, n2)
        got = math.atan2(b[1] - a[1], b[0] - a[0])
        err = abs(math.remainder(got - want, 2 * math.pi))
        if best is None or err < best[0]:
            best = (err, rot)
    f.SetOrientationDegrees(best[1])
    f.SetPosition(pt(OX, OY))
    a, b = pad_centre(f, n1), pad_centre(f, n2)
    f.SetPosition(pt(OX + x1 - a[0], OY + y1 - a[1]))
    d = math.hypot(b[0] - a[0], b[1] - a[1]) - math.hypot(x2 - x1, y2 - y1)
    if best[0] > 0.01 or abs(d) > 0.05:
        raise SystemExit(f"{f.GetReference()}: pads {n1}/{n2} can't land on the targets (angle {best[0]:.3f}, d {d:.2f})")


def courtyard_box(f, side):
    lay = pcbnew.B_CrtYd if side == "B" else pcbnew.F_CrtYd
    c = f.GetCourtyard(lay)
    if c.OutlineCount() == 0:
        bb = f.GetBoundingBox(False)
    else:
        bb = c.BBox()
    x0, y0 = cpos(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()))
    x1, y1 = cpos(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
    return x0, y0, x1, y1


def j1_shroud(f):
    """J1's courtyard / fab outline = the shroud of the 1.27 x 1.27 mm box header to be fitted (coordinating session,
    2026-11-30, from LCSC maker drawings of hanxia JN1.27-2xNP / XFCN BH127V, not verified here): 5.0 mm wide,
    (20 x 1.27 + 6.3) = 31.75 mm long, centred on the pin field, no pegs. The stock courtyard moves to Cmts.User."""
    xs = [pcbnew.ToMM(p.GetPosition().x) + OX for p in f.Pads()]
    ys = [pcbnew.ToMM(p.GetPosition().y) + OY for p in f.Pads()]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    for g in f.GraphicalItems():
        if g.GetLayer() == pcbnew.F_CrtYd:
            g.SetLayer(pcbnew.Cmts_User)
    for layer, w in ((pcbnew.F_CrtYd, 0.05), (pcbnew.F_Fab, 0.1)):
        r = pcbnew.PCB_SHAPE(f)
        r.SetShape(pcbnew.SHAPE_T_RECT)
        r.SetStart(pt(cx - 2.5, cy - 31.75 / 2))
        r.SetEnd(pt(cx + 2.5, cy + 31.75 / 2))
        r.SetLayer(layer)
        r.SetWidth(mm(w))
        f.Add(r)


def place_kelvin(f, shf, pnum, d, along):
    """Net tie on a shunt pad: the tie's pad carrying the shunt pad's net lands 0.3 mm inside the pad's edge on side
    d (+x / -x / +y / -y), at `along` on that edge; the other pad points away from the shunt."""
    side = "B" if shf.IsFlipped() else "F"
    pr = [p for p in shf.Pads() if p.GetNumber() == pnum][0]
    mine = [p.GetNumber() for p in f.Pads() if p.GetNetname() == pr.GetNetname()][0]
    x0, y0, x1, y1 = pad_rect(pr)
    tx, ty, ux, uy = {"+x": (x1 - 0.3, along, 1, 0), "-x": (x0 + 0.3, along, -1, 0),
                      "+y": (along, y1 - 0.3, 0, 1), "-y": (along, y0 + 0.3, 0, -1)}[d]
    for rot in (0, 90, 180, 270):
        place_at(f, side, tx, ty, rot)
        a = pad_centre(f, mine)
        o = pad_centre(f, "2" if mine == "1" else "1")
        if (o[0] - a[0]) * ux + (o[1] - a[1]) * uy > 0.5:
            place_at(f, side, tx + (tx - a[0]), ty + (ty - a[1]), rot)
            return
    raise SystemExit(f"{f.GetReference()}: no rotation")


# ---------------------------------------------------------------- packing of small SMD groups
def short_net(n):
    return n.rsplit("/", 1)[-1]


def net_req(a, b):
    """Required clearance (mm, with margin) between two nets for the packer (mirrors the DRC rules)."""
    if not a or not b:
        return 0.3
    if a == b:
        return 0.0
    a, b = short_net(a), short_net(b)
    for dom in (HV_RAW, HV_SW1, HV_SW2):
        if a in dom and b in dom:
            return 0.6 if dom is HV_RAW else 0.3
    if a in HV_ALL or b in HV_ALL:
        return 2.6
    if a in HV_MID or b in HV_MID:
        return 1.35
    if a in CHASSIS or b in CHASSIS:
        return 1.1
    return 0.3


def pad_rect(p):
    bb = p.GetBoundingBox()
    x0, y0 = cpos(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()))
    x1, y1 = cpos(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
    return x0, y0, x1, y1


def pad_layers(p):
    if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
        return {"F", "B"}
    return {"B"} if p.IsOnLayer(pcbnew.B_Cu) else {"F"}


def rect_gap(a, b):
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy)


class Space:
    """Courtyards per side and pads (with nets) in a 5 mm grid, for the packer."""
    def __init__(self):
        self.crt = {"F": [], "B": []}
        self.cells = {}

    def _keys(self, r):
        for i in range(int((r[0] - 3) // 5), int((r[2] + 3) // 5) + 1):
            for j in range(int((r[1] - 3) // 5), int((r[3] + 3) // 5) + 1):
                yield (i, j)

    def add_fp(self, f, with_courtyard=True):
        side = "B" if f.IsFlipped() else "F"
        if with_courtyard:
            self.crt[side].append(courtyard_box(f, side))
        for p in f.Pads():
            r = pad_rect(p)
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH or f.GetReference().startswith("H"):
                x, y = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
                r = (x - 4.2, y - 4.2, x + 4.2, y + 4.2)
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                for sd in ("F", "B"):
                    self.crt[sd].append(r)
            item = (r, p.GetNetname(), pad_layers(p))
            for k in self._keys(r):
                self.cells.setdefault(k, []).append(item)

    def add_rect(self, side, r, net="__keepout__"):
        item = (r, net, {side})
        for k in self._keys(r):
            self.cells.setdefault(k, []).append(item)

    def fits(self, f, side, gap):
        cb = courtyard_box(f, side)
        g = (cb[0] - gap / 2, cb[1] - gap / 2, cb[2] + gap / 2, cb[3] + gap / 2)
        if any(overlaps(g, o) for o in self.crt[side]):
            return False
        for p in f.Pads():
            r, n, ls = pad_rect(p), p.GetNetname(), pad_layers(p)
            seen = set()
            for k in self._keys(r):
                for item in self.cells.get(k, ()):
                    if id(item) in seen:
                        continue
                    seen.add(id(item))
                    r2, n2, ls2 = item
                    if not (ls & ls2):
                        continue
                    req = 0.6 if n2 == "__keepout__" else net_req(n, n2)
                    if n2 != "__keepout__" and n == n2:
                        continue
                    if rect_gap(r, r2) < req:
                        return False
        return True


def overlaps(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def build_space(board):
    sp = Space()
    for f in board.GetFootprints():
        if f.GetReference() in PACKED and f.GetReference() not in DONE:
            continue
        sp.add_fp(f)
    for x, y in TAB_SCREWS:
        sp.add_rect("B", (x - 5.0, y - 5.0, x + 5.0, y + 5.0))
    for side, r in RESERVED:
        sp.crt[side].append(r)
    return sp


def pack(board, fps, name, zones, refs, gap=0.8):
    sp = build_space(board)
    missing = []
    for ref in refs:
        f = fps[ref]
        done = False
        for side, x0, y0, x1, y1 in zones:
            place_at(f, side, x0, y0, 0)
            cx0, cy0, cx1, cy1 = courtyard_box(f, side)
            w, h = cx1 - cx0, cy1 - cy0
            ox, oy = x0 - cx0, y0 - cy0
            y = y0
            while y + h <= y1 and not done:
                x = x0
                while x + w <= x1:
                    place_at(f, side, x + ox, y + oy, 0)
                    if sp.fits(f, side, gap):
                        sp.add_fp(f)
                        DONE.add(ref)
                        done = True
                        break
                    x += 0.5
                y += 0.5
            if done:
                break
        if not done:
            missing.append(ref)
            place_at(f, "B", 700, 100, 0)
    if missing:
        print(f"group {name}: no room for {missing}")
    return missing


POWER_LIKE = {"GND", "+3V3", "+12V", "PGND", "VREF", "+3V3_REF", "IBIAS"}


def pack_near(board, fps, name, zones, refs, gap=1.1):
    """Connectivity-driven packing: each part goes to the free spot nearest to the pads it shares a signal net
    with (or, for a part with only supply nets, to the last IC listed before it), rotation 0 or 90."""
    sp = build_space(board)
    grid = []
    for side, x0, y0, x1, y1 in zones:
        x = x0
        while x <= x1:
            y = y0
            while y <= y1:
                grid.append((side, x, y))
                y += 0.5
            x += 0.5
    placed_pads = {}
    for f in board.GetFootprints():
        if f.GetReference() in PACKED and f.GetReference() not in DONE:
            continue
        for p in f.Pads():
            placed_pads.setdefault(p.GetNetname(), []).append(cpos(p.GetPosition()))
    missing, anchor = [], None
    for ref in refs:
        f = fps[ref]
        nets = {p.GetNetname() for p in f.Pads() if short_net(p.GetNetname()) not in POWER_LIKE and p.GetNetname()}
        pts = [q for n in nets for q in placed_pads.get(n, [])]
        if ref in TARGET:
            tx, ty = pad_centre(fps[TARGET[ref][0]], TARGET[ref][1])
        elif pts:
            tx, ty = sum(q[0] for q in pts) / len(pts), sum(q[1] for q in pts) / len(pts)
        elif anchor is not None:
            tx, ty = anchor
        else:
            side, x0, y0, x1, y1 = zones[0]
            tx, ty = (x0 + x1) / 2, (y0 + y1) / 2
        done = False
        for side, x, y in sorted(grid, key=lambda g: (g[1] - tx) ** 2 + (g[2] - ty) ** 2)[:4000]:
            for rot in (0, 90):
                place_at(f, side, x, y, rot)
                cb = courtyard_box(f, side)
                if not any(z[0] == side and z[1] <= cb[0] and z[2] <= cb[1] and cb[2] <= z[3] and cb[3] <= z[4]
                           for z in zones):
                    continue
                if sp.fits(f, side, gap):
                    sp.add_fp(f)
                    DONE.add(ref)
                    for p in f.Pads():
                        placed_pads.setdefault(p.GetNetname(), []).append(cpos(p.GetPosition()))
                    done = True
                    break
            if done:
                break
        if not done:
            missing.append(ref)
            place_at(f, "B", 700, 100, 0)
        elif ref.startswith("U"):
            anchor = cpos(f.GetPosition())
    if missing:
        print(f"group {name}: no room for {missing}")
    return missing


# ---------------------------------------------------------------- drawing helpers
def shape_poly(board, pts, layer, w=0.1, fill=False):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_POLY)
    s.SetPolyPoints([pt(*p) for p in pts])
    s.SetLayer(layer)
    s.SetWidth(mm(w))
    s.SetFilled(fill)
    board.Add(s)


def seg(board, x0, y0, x1, y1, layer, w=0.1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(pt(x0, y0))
    s.SetEnd(pt(x1, y1))
    s.SetLayer(layer)
    s.SetWidth(mm(w))
    board.Add(s)


def box(board, x0, y0, x1, y1, layer, w=0.1):
    for a, b, c, d in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        seg(board, a, b, c, d, layer, w)


def circle(board, x, y, r, layer, w=0.1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_CIRCLE)
    s.SetCenter(pt(x, y))
    s.SetEnd(pt(x + r, y))
    s.SetLayer(layer)
    s.SetWidth(mm(w))
    board.Add(s)


def note(board, s, x, y, size=1.2, layer=pcbnew.Cmts_User, mirror=False):
    t = pcbnew.PCB_TEXT(board)
    t.SetText(s)
    t.SetPosition(pt(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    t.SetTextThickness(mm(size * 0.15))
    t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
    if mirror:
        t.SetMirrored(True)
    board.Add(t)


CU = (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.In3_Cu, pcbnew.In4_Cu, pcbnew.B_Cu)


def rule_area(board, pts, layers=CU, tracks=True, vias=True, pads=False, fps=False,
              fill=True, name=None):
    z = pcbnew.ZONE(board)
    z.SetIsRuleArea(True)
    z.SetDoNotAllowTracks(tracks)
    z.SetDoNotAllowVias(vias)
    z.SetDoNotAllowZoneFills(fill)
    z.SetDoNotAllowPads(pads)
    z.SetDoNotAllowFootprints(fps)
    if name:
        z.SetZoneName(name)
    ls = pcbnew.LSET()
    for l in layers:
        ls.AddLayer(l)
    z.SetLayerSet(ls)
    o = z.Outline()
    o.NewOutline()
    for x, y in pts:
        o.Append(mm(x - OX), mm(y - OY))
    board.Add(z)


def circle_pts(x, y, r, n=24):
    return [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def rect_pts(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]




# ---------------------------------------------------------------- board features
def outline(board):
    shape_poly(board, OUTLINE, pcbnew.Edge_Cuts)


def keepouts(board, fps):
    # standoffs: no copper within 4 mm of the hole (standoff body / screw head); H101 is the plated chassis pad
    for ref, (x, y) in HOLES.items():
        if ref != "H101":
            rule_area(board, circle_pts(x, y, 4.0))
    # toroid tie slots (NPTH 1.6 x 4.0 mm): the router does not see the oval holes; keep its copper 0.5 mm off
    for f in fps.values():
        for p in f.Pads():
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH and p.GetDrillSizeX() != p.GetDrillSizeY():
                x, y = cpos(p.GetPosition())
                hx, hy = T(p.GetDrillSizeX()) / 2 + 0.5, T(p.GetDrillSizeY()) / 2 + 0.5
                if abs(p.GetOrientationDegrees()) % 180 == 90:
                    hx, hy = hy, hx
                rule_area(board, rect_pts(x - hx, y - hy, x + hx, y + hy))
    # TO-220 pin fields (named areas for the A6 rule), both sides of the lead row
    for ref in TO220:
        ys = [cpos(p.GetPosition())[1] for p in fps[ref].Pads()]
        rule_area(board, rect_pts(TO_X - 3.0, min(ys) - 1.5, TO_X + 2.0, max(ys) + 1.5), tracks=False, vias=False,
                  fill=False, name=f"PF_{ref}")


def hv_keepouts(board):
    """Polygons on User.2 that the router's HV steps keep out of (--keepout): the LV area and 6.2 mm around each
    non-plated standoff (4.0 mm from the hole edge, rule 'HV to the standoff holes'). Not a DRC rule: the DRC rules
    grade the result."""
    shape_poly(board, rect_pts(*LV_AREA), pcbnew.User_2, 0.1, fill=True)
    shape_poly(board, rect_pts(*AMP2_AREA), pcbnew.User_2, 0.1, fill=True)
    for ref, (x, y) in HOLES.items():
        if ref != "H101":
            shape_poly(board, circle_pts(x, y, 6.2), pcbnew.User_2, 0.1, fill=True)


# ---------------------------------------------------------------- pours (after routing)
# (net, layer, priority, polygon). The DRC rules keep every pour 2.5 mm from HV copper on its own layer; the
# inner planes stay inside LV_AREA so no HV copper lies across the thin prepreg from them.
ZONES = [("GND", pcbnew.In1_Cu, 1, rect_pts(*LV_AREA)),
         ("GND", pcbnew.In4_Cu, 1, rect_pts(*LV_AREA))]


def add_zones(board):
    nets = board.GetNetsByName()
    for name, layer, prio, poly in ZONES:
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(nets[name])
        z.SetAssignedPriority(prio)
        z.SetMinThickness(mm(0.3))
        z.SetLocalClearance(mm(0.3))
        z.SetThermalReliefGap(mm(0.5))
        z.SetThermalReliefSpokeWidth(mm(0.5))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline()
        o.NewOutline()
        for x, y in poly:
            o.Append(mm(x - OX), mm(y - OY))
        board.Add(z)


def tie_bands(board):
    for x0, y0, x1, y1 in TIE_BANDS:
        rule_area(board, rect_pts(x0, y0, x1, y1), layers=(pcbnew.B_Cu,), tracks=False, vias=False, fill=False,
                  fps=True, name="TIE_BAND")


def to220_pads(fps):
    """Narrower lead pads (1.6 x 2.4 mm, 1.1 mm drill): 0.94 mm between the 2.54 mm pitch leads (IPC A6 0.8 mm)."""
    for ref in TO220:
        for p in fps[ref].Pads():
            p.SetSize(pcbnew.VECTOR2I(mm(1.6), mm(2.4)))
            p.SetDrillSize(pcbnew.VECTOR2I(mm(1.1), mm(1.1)))


def notes(board, fps):
    C = pcbnew.Cmts_User
    note(board, "HV SUPPLIES rev 4: KiCad = chassis - (525, 30); F faces DOWN, B faces the plate", BX0, BY0 - 3.0, 1.2)
    seg(board, WALL_X, BY0 - 2, WALL_X, BY1 + 2, C, 0.3)
    note(board, "east wall inner face x 678 (2 mm wall)", WALL_X + 0.8, BY0 + 2, 1.0, C)
    # insulated receptacles hanging from the tabs (plan outline 8 x 7 mm)
    for ref in ("J101", "J102", "J103", "J201", "J202"):
        f = fps[ref]
        for num in sorted({p.GetNumber() for p in f.Pads()}):
            ps = pad_pos(f, num)
            cx, cy = sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps)
            along_x = abs(ps[0][0] - ps[-1][0]) > 1
            w, h = (8.0, 7.0) if along_x else (7.0, 8.0)
            box(board, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, C, 0.12)
    S = pcbnew.F_SilkS
    for txt, x, y in (("W01-b B_P / B_N", 645.0, 51.5), ("W02-a RAW_SS1 / GND", 592.0, 51.0),
                      ("W03-a RAW_SS2 / GND", 570.0, 51.0), ("W04-a V_ANODE / GND_PWR", 572.0, 116.0),
                      ("W05-a V_SCREEN", 596.0, 116.0), ("W17-b", 562.8, 80.5),
                      ("DANGER 450 V", 605.0, 100.0)):
        note(board, txt, x, y, 1.0, S)


def small_fab_text(board):
    for f in board.GetFootprints():
        v = f.Value()
        v.SetTextSize(pcbnew.VECTOR2I(mm(0.5), mm(0.5)))
        v.SetTextThickness(mm(0.08))
        v.SetVisible(False)
        r = f.Reference()
        if r.GetLayer() in (pcbnew.F_Fab, pcbnew.B_Fab):
            r.SetTextSize(pcbnew.VECTOR2I(mm(0.6), mm(0.6)))
            r.SetTextThickness(mm(0.1))


def silk_refs(board):
    keep = set(PADS) | {"J202", "D101"}
    for f in board.GetFootprints():
        if f.GetReference() not in keep:
            f.Reference().SetLayer(pcbnew.B_Fab if f.IsFlipped() else pcbnew.F_Fab)
        if f.GetReference().startswith("H") and f.GetReference() != "H101":
            f.Reference().SetVisible(False)


GAPS = {"amp1": 0.2, "amp2a": 0.2, "amp2b": 0.2, "drvin": 0.3, "boost": 0.3, "meas": 0.3}    # extra courtyard gap per group (default 0.6)
DONE = set()
PACKED = set()
for _g in GROUPS.values():
    PACKED.update(_g[1])


def main():
    if "--zones" in sys.argv:
        i = sys.argv.index("--zones")
        src, dst = sys.argv[i + 1], sys.argv[i + 2]
        b = pcbnew.LoadBoard(src)
        add_zones(b)
        zones = b.Zones()
        pcbnew.ZONE_FILLER(b).Fill(zones)
        pcbnew.SaveBoard(dst, b)
        print(f"{dst}: zones added and filled")
        return
    out = sys.argv[1] if len(sys.argv) > 1 else OUT
    os.makedirs(os.path.dirname(out), exist_ok=True)
    project_settings()
    board = pcbnew.NewBoard(out)
    board.SetCopperLayerCount(6)
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(mm(1.6))
    ds.m_TrackMinWidth = mm(0.2)
    ds.m_MinClearance = mm(0.15)
    ds.m_ViasMinSize = mm(0.6)
    ds.m_MinThroughDrill = mm(0.3)
    ds.m_CopperEdgeClearance = mm(0.5)
    ds.m_HoleToHoleMin = mm(0.25)
    outline(board)

    t = netlist()
    nets = {}
    for n in t.iter("net"):
        ni = pcbnew.NETINFO_ITEM(board, n.get("name"))
        board.Add(ni)
        for nd in n.iter("node"):
            nets[(nd.get("ref"), nd.get("pin"))] = ni
    fps = {}
    for c in t.iter("comp"):
        ref = c.get("ref")
        f = load_fp(c.findtext("footprint"))
        f.SetReference(ref)
        f.SetValue(c.findtext("value"))
        sym = {fld.get("name"): fld.text or "" for fld in c.iter("field")}
        for fd in f.GetFields():
            if fd.GetName() in ("Datasheet", "Description"):
                fd.SetText(sym.get(fd.GetName(), ""))
        for k, v in sym.items():
            if k not in ("Reference", "Value", "Footprint", "Datasheet", "Description") and not f.HasField(k):
                f.SetField(k, v)
                fl = f.GetField(k)
                fl.SetVisible(False)
                fl.SetLayer(pcbnew.F_Fab)
        sp = c.find("sheetpath")
        f.SetPath(pcbnew.KIID_PATH(sp.get("tstamps") + c.findtext("tstamps")))
        f.SetSheetname(sp.get("names"))
        f.SetSheetfile(c.find("property[@name='Sheetfile']").get("value"))
        f.SetExcludedFromBOM(c.find("property[@name='exclude_from_bom']") is not None)
        if c.find("property[@name='dnp']") is not None:
            f.SetDNP(True)
        for p in f.Pads():
            ni = nets.get((ref, p.GetNumber()))
            if ni is not None:
                p.SetNet(ni)
        board.Add(f)
        fps[ref] = f
    unplaced = [r for r in fps if r not in PADS and r not in AT and r not in PACKED and r not in KELVIN]
    if unplaced:
        raise SystemExit(f"no position for {sorted(unplaced)}")
    to220_pads(fps)
    for ref, (side, tg) in PADS.items():
        place_pads(fps[ref], side, tg)
    for ref, (side, x, y, rot) in AT.items():
        place_at(fps[ref], side, x, y, rot)
    for ref, (sh, pnum, d, along) in KELVIN.items():
        place_kelvin(fps[ref], fps[sh], pnum, d, along)
    j1_shroud(fps["J1"])
    for ref in PACKED:                          # park the packed parts off the board first
        place_at(fps[ref], "B", 700, 100, 0)
    missing = []
    for name, (zones, refs) in GROUPS.items():
        missing += pack_near(board, fps, name, zones, refs, gap=GAPS.get(name, 0.6))
    for i, ref in enumerate(missing):           # spread what did not fit east of the board, for a later pass
        place_at(fps[ref], "B", 690 + 10 * (i % 4), 50 + 10 * (i // 4), 0)
    keepouts(board, fps)
    tie_bands(board)
    hv_keepouts(board)
    notes(board, fps)
    silk_refs(board)
    small_fab_text(board)
    pcbnew.SaveBoard(out, board)
    for ref in TO220:
        f = fps[ref]
        tab = [s for s in f.GraphicalItems() if s.GetLayer() == pcbnew.F_Fab]
        print(ref, "pins", " ".join(f"{n}=({pad_centre(f, n)[0]:.2f},{pad_centre(f, n)[1]:.2f})" for n in "123"),
              "rot", f.GetOrientationDegrees(), "flipped", f.IsFlipped())
    print(f"{out}: {len(fps)} parts, packed missing: {missing}")


if __name__ == "__main__":
    main()
