#!/usr/bin/env python3
"""Writes the net groups of rev4/routing.json from the schematic netlist (full KiCad net names).

    python3 rev4/tools/route_groups.py
Groups (routed in this order by tools/route_chain.sh, each locked when done): see GROUPS below; every net not
named lands in 'lv' (low-voltage control), except the pour nets GND / +3V3 / +12V handled last.
"""
import json
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET

R4 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(os.path.dirname(R4), "tools", "p2k", "bin", "kicad-cli")
SCH = os.path.join(R4, "kicad", "tube_hv_supplies_rev4.kicad_sch")
GROUPS = [
    # SW1 / SW2 / IS1 / IS2 main copper is drawn (tools/bridge_copper.py); their driver-side pads go with 'gate'
    ("hvpow", ["B_P", "UIN", "RAW_SS1", "RAW_SS2", "UC1", "UC2", "V_ANODE", "V_SCREEN", "IC1", "IC2"]),
    ("hvsmall", ["BLD1", "LED_RAW", "BL1", "BL2", "CD1", "CD2", "DV01", "DV02", "DV11", "DV12", "DV21", "DV22",
                 "DV31", "DV32", "DV41", "DV42", "DV51", "DV52"]),
    ("ground", ["PGND", "CHASSIS", "BR_DC"]),
    ("star", ["GND_STAR"]),
    ("gate", ["SW1", "SW2", "IS1", "IS2", "GH1", "GHON1", "GHOFF1", "BOOT1", "BS1", "GL1", "GLON1", "GLOFF1",
              "GH2", "GHON2", "GHOFF2", "BOOT2", "BS2", "GL2", "GLON2", "GLOFF2"]),
    ("boost", ["VDRV", "VDRV_SW", "VDRV_FB"]),
    ("kelvin", ["KS0P", "KS0N", "KS1P", "KS1N", "KS2P", "KS2N", "KS3P", "KS3N"]),
    ("analog", ["IA0P", "IA0N", "IA1P", "IA1N", "IA2P", "IA2N", "IA3P", "IA3N", "I_IC1", "I_IC2", "I_IL1", "I_IL2",
                "MX_IC1", "MX_IC2", "MX_IL1", "MX_IL2", "MX_VA", "MX_VR1", "MX_VR2", "MX_VS", "MX_VU1", "MX_VU2",
                "V_VA", "V_VR1", "V_VR2", "V_VS", "V_VU1", "V_VU2", "DV03", "DV13", "DV23", "DV33", "DV43", "DV53",
                "MUXO1", "MUXO2", "ADRV1", "ADRV2", "AIN1", "AIN2", "MID", "MID_DIV", "MID_FB", "VREF", "+3V3_REF"]),
    ("spi", ["ADC_CS", "ADC_SCK", "ADC_SCK_RET", "ADC_SDO1", "ADC_SDO2", "SDOL1", "SDOL2", "MUX_A0", "MUX_A1",
             "MUX_A2"]),
]
POUR = ["GND", "+3V3", "+12V"]


def main():
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "n.xml")
        subprocess.run([CLI, "sch", "export", "netlist", "--format", "kicadxml", "-o", out, SCH], check=True,
                       capture_output=True)
        names = [n.get("name") for n in ET.parse(out).iter("net")]
    short = {n: n.rsplit("/", 1)[-1] for n in names}
    groups, used = {}, set()
    for g, ss in GROUPS:
        groups[g] = sorted(n for n in names if short[n] in ss)
        used.update(groups[g])
        missing = set(ss) - {short[n] for n in groups[g]}
        if missing:
            raise SystemExit(f"{g}: no net {missing}")
    groups["pour"] = sorted(n for n in names if short[n] in POUR)
    used.update(groups["pour"])
    groups["lv"] = sorted(n for n in names if n not in used and not short[n].startswith("unconnected-"))
    p = os.path.join(R4, "routing.json")
    cfg = json.load(open(p))
    cfg["groups"] = groups
    json.dump(cfg, open(p, "w"), indent=2)
    print({g: len(v) for g, v in groups.items()}, "lv:", [short[n] for n in groups["lv"]])


if __name__ == "__main__":
    main()
