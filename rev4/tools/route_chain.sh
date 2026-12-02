#!/usr/bin/env bash
# Routing chain of the HV supplies rev 4: placed board -> kicad/tube_hv_supplies_rev4.kicad_pcb, every step rerunnable.
#   rev4/tools/route_chain.sh [LAST_STEP_NAME]          FROM=stepname reuses the boards before that step
# Steps (PLAN 10.2): placement (tools/make_pcb.py) -> drawn power stage (tools/bridge_copper.py) -> KiCadRoutingTools steps by net group (routing.json, written by
# tools/route_groups.py), each locked when done -> GND planes on In1 / In4 (make_pcb.py --zones, filled) ->
# supplies -> leftovers -> HV clearance cleanup + fixup -> refill -> unlock. Work files: rev4/build/route/NN_step.kicad_pcb (+ .log / .json).
# Needs ~/dev/KiCadRoutingTools (.venv) and the kicad-agentic-routing skill's scripts.
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"
SK="${ROUTING_SKILL:-$HOME/.claude/skills/kicad-agentic-routing/scripts}"
source "$R/../tools/p2k/bin/kicad_env.sh"
export KICAD_PYTHON="$KICAD_MOUNT/bin/python3.11" KICAD_CLI="$R/../tools/p2k/bin/kicad-cli"
source "$SK/kenv.sh"
export ROUTING_CONFIG="$R/routing.json"
LAST="${1:-}"
FROM="${FROM:-}"
W="$R/build/route"; mkdir -p "$W"
OUT="$R/kicad/tube_hv_supplies_rev4.kicad_pcb"
KIPY="$R/../tools/p2k/bin/kipy"
P="$R/kicad/tube_hv_supplies_rev4"
proj() { for x in kicad_pro kicad_dru; do cp "$P.$x" "${1%.kicad_pcb}.$x"; done; }
N=0; CUR="$W/00_placed.kicad_pcb"
if [ -z "$FROM" ]; then
    python3 "$R/tools/route_groups.py" >/dev/null
    "$KIPY" "$R/tools/make_pcb.py" "$CUR" 2>&1 | grep -v "memory leak" | tail -1
fi
proj "$CUR"
[ "$LAST" = "placed" ] && exit 0
step() {    # step NAME GROUPS [route.py options]
    N=$((N + 1)); local out="$W/$(printf %02d "$N")_$1.kicad_pcb"
    if [ -n "$FROM" ] && [ "$FROM" != "$1" ]; then CUR="$out"; echo "== $1 (reused)"; return 0; fi
    FROM=""
    echo "== $1"
    local t0=$SECONDS
    python3 -I "$SK/route_step.py" "$CUR" "$out" "${@:2}" 2>&1 | cut -c1-300
    CUR="$out"
    kpy "$SK/lock_tracks.py" "$CUR" lock "$2" | tail -1
    echo "   ($((SECONDS - t0)) s)"
    if [ "$LAST" = "$1" ]; then echo "stopped after $1: $CUR"; exit 0; fi
}
script() {  # script NAME COMMAND...: a scripted (non-router) step IN -> OUT
    N=$((N + 1)); local out="$W/$(printf %02d "$N")_$1.kicad_pcb"
    if [ -n "$FROM" ] && [ "$FROM" != "$1" ]; then CUR="$out"; echo "== $1 (reused)"; return 0; fi
    FROM=""
    echo "== $1"
    "${@:2}" "$CUR" "$out" 2>&1 | grep -v "memory leak" | tail -1
    proj "$out"; CUR="$out"
    if [ "$LAST" = "$1" ]; then echo "stopped after $1: $CUR"; exit 0; fi
}
# Layer costs follow --layers F.Cu In2.Cu In3.Cu B.Cu. HV: F (the through-hole side) first, inner layers next, the
# crowded plate face last; kept out of the LV area and the standoff circles (User.2).
script bridge "$KIPY" "$R/tools/bridge_copper.py"      # drawn power stage, locked
# plane vias for every GND pad of the LV area before routing (no room left for them after it, runs 19-27)
script planevias kpy "$R/tools/plane_vias.py" --all
HV=(--keepout --keepout-layer User.2 --board-edge-clearance 2.6 --layer-costs 1 3 3 6)
step hvpow hvpow "${HV[@]}" --max-iterations 5000000 \
    --power-nets 'UC1' 'UC2' 'V_ANODE' 'V_SCREEN' 'IC1' 'IC2' '*' --power-nets-widths 1.0 1.0 1.0 1.0 1.0 1.0 0.8
step hvsmall hvsmall "${HV[@]}" --power-nets '*/CD1' '*/CD2' '*' --power-nets-widths 0.8 0.8 0.5
step ground ground --escalation board --max-iterations 3000000 --layer-costs 1 2 2 3 \
    --power-nets '*PGND' '*CHASSIS' '*BR_DC' --power-nets-widths 1.2 1.0 1.0
step star star --escalation board --max-iterations 3000000 --layer-costs 1 2 2 4 \
    --power-nets '*GND_STAR' --power-nets-widths 1.2
step gate gate --track-width 0.5 --escalation board --layer-costs 2 3 3 1
step boost boost --escalation board --layer-costs 2 3 3 1 --power-nets '*VDRV_SW' '*' --power-nets-widths 0.8 0.6
step kelvin kelvin --track-width 0.3 --escalation board --layer-costs 2 1.5 1.5 1
step analog analog --track-width 0.25 --escalation board
step spi spi --track-width 0.25 --escalation board
step lv lv --track-width 0.25 --escalation board
# GND planes on In1 / In4, filled before the supplies so the router reads the real fill: in run 3 the zones were
# unfilled outlines and the router dropped GND vias onto In1 / In4 far outside them. 0.3 mm supply widths: 0.4-0.5 mm
# could not enter the UQFN / MSOP pins.
script pour "$KIPY" "$R/tools/make_pcb.py" --zones
script fill kpy "$SK/fill_zones.py"
step supply pour --escalation board --max-iterations 3000000 \
    --power-nets '*GND' '*+3V3' '*+12V' --power-nets-widths 0.3 0.3 0.3
step leftover hvpow,hvsmall,ground,star,gate,boost,kelvin,analog,spi,lv,pour --track-width 0.25 \
    --escalation board --max-iterations 5000000
# a second, longer pass on whatever is still open (LV stragglers that change from run to run)
step fixup2 hvpow,hvsmall,ground,star,gate,boost,kelvin,analog,spi,lv,pour --track-width 0.2 \
    --escalation board --max-iterations 10000000 --power-nets '*GND' '*+3V3' --power-nets-widths 0.25 0.25
# the router sometimes lays a supply track inside an HV clearance (runs 7, 9, 28): delete that copper (never drawn
# copper) and reroute what it opens
script hvfix kpy "$R/tools/hv_cleanup.py" "$W/01_bridge.kicad_pcb"
step fixup hvpow,hvsmall,ground,star,gate,boost,kelvin,analog,spi,lv,pour --track-width 0.25 \
    --escalation board --max-iterations 3000000 --power-nets '*GND' '*+3V3' --power-nets-widths 0.3 0.3
N=$((N + 1)); F="$W/$(printf %02d "$N")_refill.kicad_pcb"
kpy "$SK/fill_zones.py" "$CUR" "$F" | tail -1; CUR="$F"; proj "$CUR"
kpy "$SK/lock_tracks.py" "$CUR" unlock | tail -1
cp "$CUR" "$OUT"
echo "wrote $OUT"
