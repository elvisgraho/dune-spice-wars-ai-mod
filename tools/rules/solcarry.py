"""Solari carry: what a pick adds to the daily upkeep is priced against what the faction can carry (killplan 20261218-112940,
the first realistic match: 1000 Solari and +75 a day at the start, Normal AI).

Facts (rows, data): Fremen's Solari stock was below 0 from g1590 to g6090 (-701 / -795 / -1034), Smugglers' from g2730 to g5880
(down to -1289), with `soln` near 0 the whole time, so the debt was never repaid. The data trait `SolariDeficit` stops Knowledge
production (x0), mechanical units' healing and recruiting, and its `TRes_Deficit_Counter` (1000) deserts units and breaks
Village buildings. Fremen finished 9 developments to Atreides' 23. While in debt Fremen started 41 buildings (+519 Solari a day
of upkeep: MissileBattery x14, RecruitmentOffice, WindTrap, ResearchHub, ...) and Smugglers 29 (+309): `econ-score` priced only
producers of valued resources (its value model), so a MissileBattery (vanilla score -3 .. 0: a filler pick) never carried its
10 Solari, and vanilla picks the best of what is buildable even at a negative score. Units cost Solari 2 x their CP upkeep (data
`costs.upkeep`: 8 / 4 for a trooper, 6 / 3, 20 / 5 for an elite); the army is bounded by the CP cap (40-65), but
`resource.CommandPoint.prodGoals` low 1 / high 0 (patches/data.json, the user rule "always max out the army") removed vanilla's
free-CP reserve with its `cp == 0` Solari test, so nothing in the buy path reads the Solari net.

Held Solari is no carry (153731 Harkonnen: 944-956 Solari kept for the 1000-Solari Command Post carried +95 a day, so Marketplaces,
MaintenanceCenters, MonitoringStations and recruits passed on it, the net stayed -30..-190 and the stock fell to 36; the hold only
yields building pairs that COST Solari, and upkeep is no cost): the stock that carries is stock - `reserve.held` (the ledger of
rules/reserve.py), so while a main-base pick waits on Solari the upkeep it would take is priced against the net alone. The Command
Post also cuts army Solari upkeep by 30%: it is the build that lifts the net. This overturns nothing in killplan 112940's carry
design (the carry is still net + stock / NEED_DAYS); it only takes the pot another rule has already spoken for out of the stock.
One reading carries all of it: carry = net Solari a day + free stock / NEED_DAYS (rules/need.py: the days a stock is spread over; a
stock below 0 is a debt repaid over the same days). A pick adds upkeep U a day; it is carried when carry - U >= 0. A spend that adds a
LASTING upkeep (a unit, a building) reads carry with the stock above 0 left out (`lasting`): only a net that persists carries it.

- `upkeep-pick` (`emit_upkeep_pick`, called at the top of `econ-score`'s pair scoring): a building kind whose first state costs
  Solari upkeep beyond the flat Solari it makes (data) scores NaN (why `carry`, row `esteer`) when the LASTING carry - U < 0. Every
  upkeep lasts the match, so a one-off stock does not carry it: lasting carry = the structural net (+ a debt / NEED_DAYS,
  `solari_carry(lasting=True)`; one-time costs, uhq-gate / CHOAM stake / black market, keep net + stock / NEED_DAYS). This replaces
  07f451c's stock-assisted carry for priced producers and `Main_*` kinds, which 04b9100 had left it to (164535: RecruitmentOffice 20 at
  g5224 / g5497 / g6241 and DataCenter 12 at g5683 admitted on stock 541-714 at soln -9 .. -33; soln fell to -52). U is the upkeep
  LESS the Solari the pick's own Spice brings (`upkeep_table`): the Refinery (`Harvester_Prod_MRatio`) deploys a harvester making
  data constant `Spice_Production_Base` 25 Spice a day, and a Spice is worth the CHOAM rate, the middle of data `choamValueMin` /
  `choamValueMax` (2): the engine sells the share of the raw production the faction does not keep at that rate
  (`Contracts.getIncoming`), and what it keeps pays the Spice tax (REVERSING "Spice exchange"). 50 against 12 Solari: a pick with
  U <= 0 is carried whatever the net, a broke faction is never kept from the building that funds it (164535: Smugglers' later
  Refineries scored NaN 127 times, g913-g6425, `04b9100` having read the Refinery, which `econ.RES_VALUE` does not price, as a filler: upkeep
  and no income; `spp` 28 against 55-77, tax cost 80 -> 557 against `spn` +20). A kind that lowers army upkeep (Command Post,
  `Army_TResUpkeep_MRatio` 0.7) is exempt. A kind the value model does not price (every kind but the producers of valued
  resources) also scores - (U x the Solari value) (`_res_value`: the need rises as the net and the stock fall, and with a debt,
  rules/need.py; positive for the Refinery: its score rises by the Spice), row `esteer` why `upkeep`; the producers keep the model's own upkeep term.
- `sol-recruit`: the `compareGoals("CommandPoint")` calls in `checkCommandPoint` (the buy) and `AIUnits.buyUnit` (every other
  recruit path, e.g. `requestUnitRecruitment`) answer +1 (nothing to buy) when the LASTING carry (the persistent net, no one-off stock) < the cheapest unit upkeep in the data
  (the smallest Solari upkeep of a unit with CP upkeep; 164535 Smugglers g2300-2330: 10 units admitted on a pillage stock of 607, carry +50 at
  soln -23, then soln -101 as they finished training and `sol-balance` shed 10-11 at g2500; again g3497, g4577). The CP patch stays: the army still fills the cap whenever the Solari
  carries it. Row `solgate` (f, carry, sol, net) once per faction per SOLGATE_LOG_T s.
- `sol-buy` (`build_sol_buy`): the `Structure.recruit` call of `AIUnits.buyUnit` debits a Success's upkeep (`Faction.getUnitResUpkeep`) from both means at once, so
  the next `sol-recruit` read sees the recruits already started (their upkeep reaches the net only when training ends). Row: none (`solgate` carry falls within a burst).
- `sol-balance`: in debt (stock < 0) every SOL_BAL_T s per faction, when the structural carry is negative (the instant net is a trough
  or a peak: it swung -102 .. +168 in 30 s, 125938 Harkonnen g4770-4800; the structural net is the lower of its time-weighted means over NEED_DAYS and FAST_DAYS
  days, maps `solema` / `solemf` / `solemt`, so a fall shows within days; every disbanded upkeep is added to both means at once so the next pass does not shed it twice),
  it reads the HIGHER of the two means (`solari_carry(persist=True)`): a disband is the one irreversible step (a unit's 30-50 Manpower, 164535: 38 Fremen / 56 Smugglers /
  56 Harkonnen units shed, 30-50% of each faction's Manpower income, 14 Harkonnen units at g4676 on a ~120 s dip, `soln` +39 -> -108 -> +42; a debt of 10-130 Solari costs
  Knowledge for a minute), so it cuts only a fall both means show (one that lasted NEED_DAYS), while every spend still reads the lower. This refines ce9ada4, which took the
  lower for the cut too (140258: slow mean +17..+41 while the net fell to -20, debts to -179); that debt is the price, a unit is not refunded.
  Armies with CP and Solari upkeep are disbanded, least power per Solari of upkeep first (`aimod_pw` / upkeep), until their upkeep
  covers -(structural net + stock / NEED_DAYS) (both per day: `Unit.doGetUpkeepDetail` sums the data's upkeep).
  Retain a last responder, or two if even cutting all paid troops cannot balance income. A committed army
  (march member, live claim >= P_RAZE, an order from REGROUP on: Regroup / Engage / Action / Retreat) goes last; while
  `own_base_siege` holds (the forecast leg) it is no candidate at all, nor is an army within
  SIEGE_NEAR_R of the base, and `sol-recruit` refuses nothing: the fight that decides the match comes first, the armies far from
  it are shed first (the deficit breaks Village buildings and makes units desert: 112940 Smugglers lost both Refineries g4091-4190). Row `soldis` (f, a, sol its upkeep, net = the structural net, stock). Not built: selling a building (no worth
  reading for the non-producers to set against an army's power; the pricing above keeps the debt-time picks out).
Fails safe: every wrapper returns vanilla's value on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.army import _one_site
from rules import bkstate as bks
from rules import reserve
from rules.need import NEED_DAYS
from rules.vgate import gate_site

CP_RES = 13           # resource sheet index of CommandPoint
SOLGATE_LOG_T = 30    # s: `solgate` log throttle per faction
FAST_DAYS = 3         # days of the fast Solari net mean (solari_carry): a fall shows within days, not NEED_DAYS
SOL_BAL_T = 15        # s: sol-balance pace per faction (vanilla's CP deficit pacing, rules/army.py CP_DISBAND_T)
MAX_DISBAND_PER_TICK = 2  # at most 2 combat units disbanded per sol-balance tick so net prod / trades / spice settle
LOW_CP_MAX = 3            # CP <= 3 non-specialist infantry (e.g. C_Trooper, C_Soldier) are shed first
SPEC_CP_MIN = 5           # CP >= 5 units (Elites, C_Special, C_Drone, ...) are protected as high-tier specialists
KEEP_MID = 1000000        # sol-balance key added to mid-tier (3 < CP < 5) non-specialists: shed after CP <= 3
KEEP_SPEC = 100000000     # protect high-tier / elite units within the same commitment tier
KEEP_LAST = 2 * KEEP_SPEC  # keep a committed army ahead of even an idle elite, below protected siege specialists
KEEP_SIEGE = 1000000000   # sol-balance key added to siege specialists (C_Drone*, C_Special): shed last even in crisis
P1_CRISIS_SOL = -250      # Phase-1 muster: skip sol-balance unless debt < -250 AND persistent net < -15
P1_CRISIS_NET = -15       # Phase-1 muster: persistent net floor required alongside P1_CRISIS_SOL for crisis disband
SOL_BAL_DEBT_FLOOR = -100 # require real debt (stock < -100) before sol-balance disbands combat armies
SOL_BAL_NET_FLOOR = -3    # require persistent deficit (net < -3) before sol-balance disbands (blocks transient spice-outage wipes)
SPEC_CRISIS_SOL = -400    # PLAN_LEVEL >= 2: hard-skip siege specialists (C_Drone*, C_Special) unless stock < -400
ASN_MIN_ARMIES = 2    # living combat armies kept under a detected assassination (sol-recruit floor & sol-balance stop)
RECOVERY_MIN_ARMIES = 2  # retain a pair if removing every paid unit still leaves a daily deficit
ASN_REC_MIN_ARMIES = 3  # min living combat armies required before pausing recruiting to save Solari for CellSearch
CELL_SEARCH_SOL = 200.0   # Solari cost of CellSearch (data.effective.cdb)
CELL_SEARCH_BUF = 220.0   # Solari floor (200 + 20 buffer) reserved for CellSearch during a detected assassination
CELL_SEARCH_REC_DAYS = 4  # max days of positive Solari net to pause recruiting while saving for CellSearch
INVESTIGATE_T = 7     # AIOrderType Investigate (Basic Military Defense Protect Resupply Discovery Patrol Investigate)
SOL_CARRY_FLOOR = 500  # positive free Solari above this adds (hv - floor) / (2 * NEED_DAYS) to lasting carry
SOL_BUF_SMOOTH = 600   # at or above this Solari stock, lasting/spend carry uses symmetric ema_slow (ignores 2-day troughs)
BOTTLENECK_SOL = 400   # minimum Solari stock for critical bottleneck buildings to bypass hard carry NaN veto
CRAFTS_EXEMPT_SOL = 300  # minimum Solari stock for CraftsWorkshop (0 Sol build cost) to bypass hard carry NaN veto
CRAFTS_EXEMPT_NET = -40  # structural Solari net floor (net > -40) for CraftsWorkshop carry NaN exemption
CAMP_AIRFIELD_SOL = 150  # minimum Solari stock for Airfield to bypass carry NaN during PLAN_LEVEL >= 2
KIT_SOL_MAP = 'bckrs'      # faction -> Solari quote reserved for MDefenseSabotage (posted by opsbrain/buying.py)
KIT_SOL_T_MAP = 'bckrt'    # faction -> State.time when KIT_SOL_MAP was posted
KIT_SOL_W_MAP = 'bckrw'    # faction -> State.time when Phase-1 kitwait is actively waiting on MDefenseSabotage
KIT_SOL_TGT_MAP = 'bckrf'  # faction -> target ent.Faction bound to KIT_SOL_MAP (invalidates on target change/peace/death)
KIT_SOL_TTL = 60           # s: freshness TTL for KIT_SOL_* posts
KIT_SOL_PAD = 20           # Solari buffer above MDefenseSabotage quote (500 + 20 = 520)
KIT_SOL_DAYS = 10       # max days of positive Solari net to reach kit floor for pausing Solari-cost buildings when stock <= 0
KIT_SOL_REC_INT = 350   # Intel floor to honor MDefenseSabotage Solari reserve in sol-recruit (even in Phase 0)
KIT_SOL_REC_CP = 0.65   # min CP utilization (cp_used / cp_cap) before sol-recruit pauses for MDefenseSabotage
KIT_SOL_REC_BUF = 200   # headroom above kit floor (520 + 200 = 720) so one recruit does not drain below 520
RECRUIT_ECON_CP = 32          # CP used threshold above which peacetime recruiting keeps RECRUIT_ECON_HEADROOM Solari/day
RECRUIT_ECON_HEADROOM = 20.0  # extra Solari/day carry floor above unit_floor() when cp_used >= 32 outside siege / L2 muster+assault
SOL_ECON_KINDS = frozenset({  # Solari-generating / multiplier buildings allowed when sol_net <= 0 under kitres/asnres
    'Main_HarvesterWorks', 'Main_ChoamBranch', 'SpiceSilos', 'InvestmentOffice', 'PropagandaOffice',
})
UPKEEP_EXEMPT = frozenset({  # Solari-generating & multiplier buildings exempt from hard NaN carry vetoes
    'Main_AdministrativeHall', 'Main_MasonGuild', 'Main_HarvesterWorks',
    'Main_ChoamBranch', 'Main_Monument', 'SpiceSilos',
    'InvestmentOffice', 'PropagandaOffice',
})
BOTTLENECK_EXEMPT = (  # (kinds, resource index, net-prod threshold): exempt from carry NaN when stock >= BOTTLENECK_SOL
    (('FuelCellFactory', 'Main_FusionPlant'), RES_FUEL, 15),
    (('DewCollector', 'WindTrap'), RES_WATER, 18),
    (('ResearchHub',), RES_KNOWLEDGE, 18),
)


def _qty(fb, b, v):
    return b.const('f64', int(v)) if v == int(v) else _ratio(fb, b, v)


def clear_kit_reserve(fb, b, cx, fac):
    """Invalidate `fac`'s MDefenseSabotage Solari reserve posts (`bckrs`, `bckrt`, `bckrw`, `bckrf`)."""
    fk = fb.dyn(fac)
    for name in (KIT_SOL_MAP, KIT_SOL_T_MAP, KIT_SOL_W_MAP, KIT_SOL_TGT_MAP):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, name), fk)


def emit_kit_reserve(fb, b, cx, fac, now, dst_f64, *, pad=KIT_SOL_PAD, missing=None, state=None):
    """Load `fac`'s fresh, valid MDefenseSabotage Solari reserve (`bckrs` + `pad`, within `KIT_SOL_TTL` of `bckrt`)
    into f64 register `dst_f64` (always initialized to 0.0).

    Invalidates (`clear_kit_reserve`) and leaves `dst_f64 = 0.0` (jumping to `missing` when given) on:
    - expired or negative-age timestamp (`now - bckrt < 0` or `> KIT_SOL_TTL`)
    - non-positive quote (`bckrs <= 0`)
    - payment (`MDefenseSabotage` already started or held in `fac.missionManager`)
    - lost Landsraad access (`land_level(fac) < 1`)
    - changed, eliminated, or explicit-Peace target (`bckrf` != live `V_TGT`, missing main base, or `areAtPeace`).
    Fast-exits on the first lookup when `bckrs` is absent (human / vanilla factions never post `bckrs`)."""
    from rules.opsbrain.missions import mission_present
    from rules.opsbrain.designate import land_level
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    u = _uid('kr')
    miss = missing if missing is not None else u + 'end'
    inv = u + 'inv'
    fb.op('Mov', dst=dst_f64, src=zero)
    fk = fb.dyn(fac)
    krsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, KIT_SOL_MAP), fk)
    fb.op('JNull', reg=krsv, offset=miss)
    krtv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, KIT_SOL_T_MAP), fk)
    fb.op('JNull', reg=krtv, offset=inv)
    kage, kval = fb.reg(f64), fb.reg(f64)
    fb.op('SafeCast', dst=kage, src=krtv)
    fb.op('Sub', dst=kage, a=now, b=kage)
    fb.op('JSLt', a=kage, b=zero, offset=inv)
    fb.op('JSGt', a=kage, b=b.const('f64', KIT_SOL_TTL), offset=inv)
    fb.op('SafeCast', dst=kval, src=krsv)
    fb.op('JSLte', a=kval, b=zero, offset=inv)
    kmm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=kmm, offset=u + 'll')
    mission_present(fb, b, cx, kmm, 'MDefenseSabotage', inv)
    fb.label(u + 'll')
    fb.op('JSLt', a=land_level(fb, b, cx, fac), b=b.const('i32', 1), offset=inv)
    ktv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, KIT_SOL_TGT_MAP), fk)
    fb.op('JNull', reg=ktv, offset=u + 'ok')
    ktf = b.as_a(ktv, 'ent.Faction', inv)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', ktf), offset=inv)
    kvt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fk)
    fb.op('JNull', reg=kvt, offset=u + 'pc')
    fb.op('JNotEq', a=b.as_a(kvt, 'ent.Faction', u + 'pc'), b=ktf, offset=inv)
    fb.label(u + 'pc')
    if state is not None:
        fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', state, fac, ktf), offset=inv)
    fb.label(u + 'ok')
    if pad:
        fb.op('Add', dst=dst_f64, a=kval, b=b.const('f64', float(pad)))
    else:
        fb.op('Mov', dst=dst_f64, src=kval)
    fb.op('JAlways', offset=u + 'end')
    fb.label(inv)
    clear_kit_reserve(fb, b, cx, fac)
    if missing is not None:
        fb.op('JAlways', offset=miss)
    fb.label(u + 'end')


def spice_solari():
    """Solari one Spice is worth: the middle of the CHOAM exchange rate's range (data `resource.Spice.props.choamValueMin` /
    `choamValueMax`; `SpiceReport.changeSolariValue` starts the rate at that middle and draws every later one inside the range).
    The engine pays the share of the raw Spice production the faction does not keep at that rate (`Contracts.getIncoming` =
    (1 - ratio) x `getCachedResProd(Spice)` x `getOutValue` = `SpiceReport.rate` x the CHOAM_SolariRate factors), and what it
    keeps pays the Spice tax, which it would otherwise have to buy with that same sale: a Spice is worth its rate in Solari either way."""
    pr = next(r for r in game_rows('resource', False) if r['id'] == 'Spice')['props']
    return (float(pr['choamValueMin']) + float(pr['choamValueMax'])) / 2


def harvest_base():
    """Spice one harvester makes a day before any factor: data constant `Spice_Production_Base` (`HarvestComponent.getSpiceProduction`
    multiplies it by `Const.valueCache[190]`; a Refinery holds one harvester, `Refinery.getMaxHarvesters`)."""
    return float(next(r['value'] for r in game_rows('constant', False) if r['id'] == 'Spice_Production_Base'))


def upkeep_table(priced):
    """{building id: (Solari upkeep a day it adds, priced, Solari a day its Spice adds)} from the data in effect: the first state's
    Solari upkeep less its flat unconditional Solari production (`TRes_Prod_Flat`), for the kinds that add some; a kind that cuts
    army Solari upkeep (`Army_TResUpkeep_MRatio` below 1: the Command Post) is left out. `priced`: the kinds the value model
    already prices. The income is the Spice the building makes possible, in Solari (`spice_solari`): a kind that carries
    `Harvester_Prod_MRatio` (the Refinery: it deploys the harvester, `harvest_base` x that ratio a day) has no production attribute
    of its own, so the value model cannot price it, yet its Spice pays its upkeep several times over (data: 25 x 2 = 50 a day
    against 12)."""
    out = {}
    for r in game_rows('building', False):
        st = (r.get('states') or [{}])[0]
        qty = sum(float(u.get('qty') or 0) for u in st.get('upkeep') or [] if u.get('res') == 'Solari')
        attrs = st.get('attributes') or []
        gain = sum(float(a.get('val') or 0) for a in attrs
                   if a.get('ref') == 'TRes_Prod_Flat' and not a.get('faction') and (a.get('target') or {}).get('resource') == 'Solari')
        cut = any(a.get('ref') == 'Army_TResUpkeep_MRatio' and (a.get('target') or {}).get('resource') == 'Solari'
                  and float(a.get('val') or 0) < 1 for a in attrs)
        spice = sum(float(a.get('val') or 0) for a in attrs if a.get('ref') == 'Harvester_Prod_MRatio' and not a.get('faction'))
        if qty - gain > 0 and not cut and r['id'] not in UPKEEP_EXEMPT:
            out[r['id']] = (qty - gain, r['id'] in priced or r['id'] == 'CraftsWorkshop', spice * harvest_base() * spice_solari())
    return out


def unit_floor():
    """The smallest Solari upkeep of a unit that also costs CP (the cheapest recruit that adds army upkeep), from the data."""
    best = None
    for r in game_rows('unit', False):
        up = {u.get('res'): float(u.get('qty') or 0) for u in ((r.get('costs') or {}).get('upkeep') or [])}
        if up.get('Solari', 0) > 0 and up.get('CommandPoint', 0) > 0 and (best is None or up['Solari'] < best):
            best = up['Solari']
    return best or 1


def _sol_econ_kinds():
    """Building ids with a Solari build cost that directly generate Solari/Spice or cut army Solari upkeep
    (e.g. Main_Command, Main_HarvesterWorks, Main_ChoamBranch): exempted from kitres/asnres when sol_net <= 0
    so a cash-negative faction can still build the economy fix that restores positive net."""
    out = set()
    for r in game_rows('building', False):
        st = (r.get('states') or [{}])[0]
        if not any(c.get('res') == 'Solari' and float(c.get('qty') or 0) > 0 for c in (st.get('cost') or [])):
            continue
        qty = sum(float(u.get('qty') or 0) for u in st.get('upkeep') or [] if u.get('res') == 'Solari')
        attrs = st.get('attributes') or []
        gain = sum(float(a.get('val') or 0) for a in attrs
                   if a.get('ref') == 'TRes_Prod_Flat' and not a.get('faction') and (a.get('target') or {}).get('resource') == 'Solari')
        cut = any(a.get('ref') == 'Army_TResUpkeep_MRatio' and (a.get('target') or {}).get('resource') == 'Solari'
                  and float(a.get('val') or 0) < 1 for a in attrs)
        spice = sum(float(a.get('val') or 0) for a in attrs if a.get('ref') == 'Harvester_Prod_MRatio' and not a.get('faction'))
        if cut or spice > 0 or gain > qty or r['id'] in SOL_ECON_KINDS:
            out.add(r['id'])
    return sorted(out)


def _siege_specialist_units():
    """Data-derived siege specialist unit ids (ground HeavyDemo_Trait artillery C_Drone* and structure
    damage amplifiers C_Special): hard-protected by `sol-balance` unless catastrophic bankruptcy."""
    from rules.focus import _siege_artillery_units, struct_amp_units
    return sorted(set(_siege_artillery_units()) | set(struct_amp_units()))


def _specialist_units():
    """Data-derived siege specialist and elite unit ids protected by `sol-balance`: ground HeavyDemo_Trait artillery
    (C_Drone*), structure damage amplifiers (C_Special), and permanent elite/capital units whose base Solari upkeep
    is >= 4 x CP (e.g. C_Elite / *_Elite, still protected even if ArrakisHeroes or TSmallFormation lowers live CP
    from 5 to 4). Live CP >= SPEC_CP_MIN (5) and FuelCell > 0 checks in `build_sol_balance` cover all other heavy/fuel units."""
    out = set(_siege_specialist_units())
    for r in game_rows('unit', False):
        up = {u.get('res'): float(u.get('qty') or 0) for u in ((r.get('costs') or {}).get('upkeep') or [])}
        cp = up.get('CommandPoint', 0)
        traits = {t.get('ref') for t in (r.get('traits') or [])}
        if cp > 0 and up.get('FuelCell', 0) == 0 and up.get('Solari', 0) >= 4 * cp and 'NoHealthRegen' not in traits:
            out.add(r['id'])
    return sorted(out)


def _alpha(fb, b, dst, age, span, u):
    """`dst` = age / span clamped to 0..1: the share of a mean that moves to the instant value after `age` s."""
    fb.op('SDiv', dst=dst, a=age, b=b.const('f64', span))
    fb.op('JSLt', a=dst, b=b.const('f64', 1), offset=u + 'a')
    fb.op('Mov', dst=dst, src=b.const('f64', 1))
    fb.label(u + 'a')
    fb.op('JSGte', a=dst, b=b.const('f64', 0), offset=u + 'b')   # a clock that went back
    fb.op('Mov', dst=dst, src=b.const('f64', 0))
    fb.label(u + 'b')


def solari_carry(fb, b, cx, fac, persist=False, lasting=False):
    """(net, stock, carry) f64 registers of faction register `fac`: net = the STRUCTURAL net Solari a day, carry = net + stock /
    NEED_DAYS (a debt counts negative; the Solari a waiting pick holds, `reserve.held`, is not part of the stock that carries). The one reading every Solari decision shares (sol-recruit, sol-balance, upkeep-pick, the
    CHOAM stake's path funding, uhq-gate): the instant `getCachedResNetProd` swings -102 .. +168 within 30 s (125938 Harkonnen
    g4770-4800), so it is smoothed, but never so that a fall is hidden: net = the lower of two time-weighted means of it, a slow one
    over NEED_DAYS days (map `solema`) and a fast one over FAST_DAYS days (`solemf`), both stamped in `solemt`, updated by every reader
    (a reader at the same instant adds nothing). The slow mean alone read +17..+41 for 300 s while the net fell 20 -> -20
    (140258 Smugglers g484-g1135) and +8 against an instant -100..-32 after a spike (g3255); the fast one follows a fall within
    days, and a rise is only believed at the slow pace. `persist`: the HIGHER of the two means instead (only `sol-balance` asks: it cuts
    only a fall both means show, i.e. one that lasted NEED_DAYS; every spend reads the lower, so a dip never funds a spend and never
    sheds a unit). `lasting`: for a spend that adds upkeep (a recruit, a building: `sol-recruit`, `upkeep-pick`) a stock above 0 is
    left out, carry = net (+ a debt / NEED_DAYS): a one-off stock pays debts and one-time costs (the other readers, which keep it),
    not an upkeep that lasts. `credit_net` adds an upkeep the caller has just removed."""
    net, stock, carry, ema, emf, al, dn, tnow, age = (fb.reg(cx.t('f64')) for _ in range(9))
    u = _uid('sn')
    emap, efm, emt = _global_map(fb, b, cx, 'solema'), _global_map(fb, b, cx, 'solemf'), _global_map(fb, b, cx, 'solemt')
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=tnow, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('Mov', dst=ema, src=net)
    fb.op('Mov', dst=emf, src=net)
    ev = b.call('haxe.ds.ObjectMap.get', emap, fb.dyn(fac))
    fb.op('JNull', reg=ev, offset=u + 's')
    fb.op('SafeCast', dst=ema, src=ev)
    fb.op('Mov', dst=emf, src=ema)   # no fast mean yet: it starts at the slow one
    fv = b.call('haxe.ds.ObjectMap.get', efm, fb.dyn(fac))
    fb.op('JNull', reg=fv, offset=u + 'g')
    fb.op('SafeCast', dst=emf, src=fv)
    fb.label(u + 'g')
    _age(fb, b, cx, emt, fac, tnow, u + 's', dst=age)
    _alpha(fb, b, al, age, NEED_DAYS * bks.DAY, u + 'x')
    fb.op('Sub', dst=dn, a=net, b=ema)
    fb.op('Mul', dst=dn, a=dn, b=al)
    fb.op('Add', dst=ema, a=ema, b=dn)
    _alpha(fb, b, al, age, FAST_DAYS * bks.DAY, u + 'y')
    fb.op('Sub', dst=dn, a=net, b=emf)
    fb.op('Mul', dst=dn, a=dn, b=al)
    fb.op('Add', dst=emf, a=emf, b=dn)
    fb.label(u + 's')
    b.call('haxe.ds.ObjectMap.set', emap, fb.dyn(fac), fb.dyn(ema))
    b.call('haxe.ds.ObjectMap.set', efm, fb.dyn(fac), fb.dyn(emf))
    b.call('haxe.ds.ObjectMap.set', emt, fb.dyn(fac), fb.dyn(tnow))
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=net, src=ema)
    if not persist:
        # With a healthy cash buffer (>= SOL_BUF_SMOOTH), use symmetric slow EMA so 2-day Spice-tax dips don't freeze builds/recruits
        fb.op('JSGte', a=stock, b=b.const('f64', SOL_BUF_SMOOTH), offset=u + 'm')
    fb.op('JSGte' if persist else 'JSLte', a=ema, b=emf, offset=u + 'm')   # spend on the lower mean, cut (persist) on the higher
    fb.op('Mov', dst=net, src=emf)
    fb.label(u + 'm')
    # the Solari a waiting building pick holds for itself (rules/reserve.py ledger `held`) is no carry: it is saved for that pick, not
    # spread over NEED_DAYS as upkeep room (153731 Harkonnen: 944-956 Solari held for a 1000 Command Post carried +95 a day, so
    # village fillers, Marketplaces and recruits passed on it and the stock fell to 36 at -50..-190 a day, the Command Post never
    # paid). A debt (stock below 0) holds nothing.
    hv = fb.reg(cx.t('f64'))
    reserve.held(fb, b, cx, fac, 'Solari', hv)
    u2 = _uid('sh')
    fb.op('JSLte', a=hv, b=stock, offset=u2 + 'a')
    fb.op('Mov', dst=hv, src=stock)
    fb.label(u2 + 'a')
    fb.op('JSGte', a=hv, b=b.const('f64', 0), offset=u2 + 'b')
    fb.op('Mov', dst=hv, src=b.const('f64', 0))
    fb.label(u2 + 'b')
    fb.op('Sub', dst=hv, a=stock, b=hv)   # the stock free to carry upkeep
    if lasting:
        # Bank-assisted runway for lasting upkeeps: debt (hv < 0) counts in full (hv / NEED_DAYS); 0..SOL_CARRY_FLOOR contributes 0;
        # surplus free stock above SOL_CARRY_FLOOR contributes (hv - SOL_CARRY_FLOOR) / (2 * NEED_DAYS)
        fb.op('JSLte', a=hv, b=b.const('f64', 0), offset=u2 + 'l')
        fb.op('JSGt', a=hv, b=b.const('f64', SOL_CARRY_FLOOR), offset=u2 + 'p')
        fb.op('Mov', dst=hv, src=b.const('f64', 0))
        fb.op('JAlways', offset=u2 + 'l')
        fb.label(u2 + 'p')
        fb.op('Sub', dst=hv, a=hv, b=b.const('f64', SOL_CARRY_FLOOR))
        fb.op('SDiv', dst=hv, a=hv, b=b.const('f64', 2))
        fb.label(u2 + 'l')
    fb.op('SDiv', dst=carry, a=hv, b=b.const('f64', NEED_DAYS))
    fb.op('Add', dst=carry, a=carry, b=net)
    return net, stock, carry


def credit_net(fb, b, cx, fac, net, upkeep):
    """Add the Solari upkeep a day just removed (a disbanded army, `Entity.getUpkeep` of it: the day's saving) to the net `net`
    (a register of `solari_carry`) and to BOTH means: they lag, and the next pass must not shed the same upkeep twice. Each mean
    takes the saving alone, so the fast one still tracks the real net and the credit fades as the cached net shows the removal.
    `net` None: the means only, and a negative `upkeep` is a debit (`build_sol_buy`: the upkeep a recruit has just committed)."""
    if net is not None:
        fb.op('Add', dst=net, a=net, b=upkeep)
    for name in ('solema', 'solemf'):
        m = _global_map(fb, b, cx, name)
        u = _uid('cn')
        v = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(fac))
        fb.op('JNull', reg=v, offset=u)
        x = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=x, src=v)
        fb.op('Add', dst=x, a=x, b=upkeep)
        b.call('haxe.ds.ObjectMap.set', m, fb.dyn(fac), fb.dyn(x))
        fb.label(u)


def emit_upkeep_pick(fb, b, cx, helpers, se, ks, v0, res, why, price, priced):
    """`upkeep-pick` inside `econ-score` (module doc): `ks` the pair's kind, `se` its village, `v0` vanilla's score, `res` the running
    score, `why` the log reason; `price(fb, b, cx, fac, ri, dst)` the Solari value (`econ._res_value`); `priced` the kinds the
    value model prices. Jumps to label `nan` (why carry) when the pick cannot be carried; falls through otherwise."""
    from rules.opsbrain.missions import mission_present
    from rules.opsbrain.slots import _assassination
    table = upkeep_table(priced)
    if not table:
        return
    u = _uid('uk')
    zero = b.const('f64', 0)
    # Solari-cost building reserves:
    # 1) Kit Solari reserve (`kitres`, Match #15 Bug #2, Match #21): while opsbrain/buying.py posts a fresh
    #    MDefenseSabotage Solari reserve (`bckrs` / `bckrt`, PLAN_LEVEL >= 2, ILandsraad >= 1, !has_ds, intel >= 200),
    #    pause non-economy buildings whose Solari build cost leaves stock - csol < krs + KIT_SOL_PAD (520) whenever
    #    stock > 0 (even if sol_net <= 0: spending positive cash on non-economy buildings worsens bankruptcy and kills
    #    the sabotage buy) or sol_net > 0 reaches kreq within KIT_SOL_DAYS.
    # 2) Assassination CellSearch reserve (`asnres`, Match #18 Bug #2C): while an assassination is detected and CellSearch
    #    is neither started nor held, pause Solari-cost buildings (`csol > 0`, i.e., Main_* / UHQ) that drop
    #    stock - csol < CELL_SEARCH_BUF (220) when sol_net > 0 or stock > 0 (non-economy).
    # Neither applies during own_base_siege, zero-Solari village buildings always pass, and when sol_net <= 0
    # Solari-generating / army-upkeep-cutting economy buildings (`_sol_econ_kinds`) still pass.
    rfloor = fb.reg(cx.t('f64'))
    rwhy = fb.reg(cx.t('String'))
    asn_on = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=rfloor, src=zero)
    fb.op('Null', dst=rwhy)
    fb.op('Bool', dst=asn_on, value=False)
    kreq, kst, knet, krch, csol = (fb.reg(cx.t('f64')) for _ in range(5))
    kst_s = _state(fb, b, cx)
    emit_kit_reserve(fb, b, cx, 1, b.field(kst_s, 'time'), kreq, pad=KIT_SOL_PAD, missing=u + 'krs', state=kst_s)
    fb.op('Mov', dst=kst, src=b.call('ent.Faction.getResource', 1, b.const('i32', RES_SOLARI)))
    fb.op('JSGt', a=kst, b=zero, offset=u + 'kset')
    fb.op('Mov', dst=knet, src=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_SOLARI)))
    fb.op('JSLte', a=knet, b=zero, offset=u + 'krs')
    fb.op('Mul', dst=krch, a=knet, b=b.const('f64', KIT_SOL_DAYS))
    fb.op('Add', dst=krch, a=krch, b=kst)
    fb.op('JSLt', a=krch, b=kreq, offset=u + 'krs')
    fb.label(u + 'kset')
    fb.op('Mov', dst=rfloor, src=kreq)
    fb.op('Mov', dst=rwhy, src=fb.string('kitres'))
    fb.label(u + 'krs')
    _assassination(fb, b, 1, u + 'arx')
    amm = b.call('ent.Faction.get_missionManager', 1)
    fb.op('JNull', reg=amm, offset=u + 'arx')
    mission_present(fb, b, cx, amm, 'CellSearch', u + 'arx')
    fb.op('Bool', dst=asn_on, value=True)
    fb.op('JSGte', a=rfloor, b=b.const('f64', CELL_SEARCH_BUF), offset=u + 'arx')
    fb.op('Mov', dst=rfloor, src=b.const('f64', CELL_SEARCH_BUF))
    fb.op('Mov', dst=rwhy, src=fb.string('asnres'))
    fb.label(u + 'arx')
    fb.op('JSLte', a=rfloor, b=zero, offset=u + 'krx')
    bks.own_base_siege(fb, b, cx, 1, u + 'krx')
    fb.op('Mov', dst=kst, src=b.call('ent.Faction.getResource', 1, b.const('i32', RES_SOLARI)))
    fb.op('Mov', dst=knet, src=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_SOLARI)))
    fb.op('JSGt', a=knet, b=zero, offset=u + 'kgo')
    fb.op('JSLte', a=kst, b=zero, offset=u + 'krx')
    iz_k = b.const('i32', 0)
    for ek in _sol_econ_kinds():
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(ek))), b=iz_k, offset=u + 'krx')
    fb.label(u + 'kgo')
    ks_s = b.as_a(se, 'ent.Structure', u + 'krx')
    ks_up = b.field(ks_s, 'upgrades')
    fb.op('JNull', reg=ks_up, offset=u + 'krx')
    gc = cx.fn('logic.Upgrades.getCost')
    gcn = []
    for t_ in [a.value for a in cx.code.types[gc.type.value].definition.args][2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        gcn.append(r_)
    kcost = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('CallN', dst=kcost, fun=gc.findex.value, args=[ks_up, ks] + gcn)
    fb.op('JNull', reg=kcost, offset=u + 'krx')
    fb.op('Mov', dst=csol, src=zero)
    ki, krs_s, kq_f = fb.reg(cx.t('i32')), fb.reg(cx.t('String')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ki, src=b.const('i32', 0))
    b.loop_head(u + 'kl')
    fb.op('JSGte', a=ki, b=b.field(kcost, 'length'), offset=u + 'kd')
    kit_e = b.call('hl.types.ArrayObj.getDyn', kcost, ki)
    fb.op('Incr', dst=ki)
    fb.op('JNull', reg=kit_e, offset=u + 'kl')
    fb.op('DynGet', dst=krs_s, obj=kit_e, field=cx.s('res'))
    fb.op('JNull', reg=krs_s, offset=u + 'kl')
    fb.op('JNotEq', a=b.call('String.__compare', krs_s, fb.dyn(fb.string('Solari'))), b=b.const('i32', 0), offset=u + 'kl')
    fb.op('DynGet', dst=kq_f, obj=kit_e, field=cx.s('qty'))
    fb.op('Add', dst=csol, a=csol, b=kq_f)
    fb.op('JAlways', offset=u + 'kl')
    fb.label(u + 'kd')
    fb.op('JSLte', a=csol, b=zero, offset=u + 'krx')
    fb.op('Sub', dst=krch, a=kst, b=csol)
    fb.op('JSGte', a=krch, b=rfloor, offset=u + 'krx')
    fb.op('Mov', dst=why, src=rwhy)
    fb.op('JFalse', cond=asn_on, offset=u + 'anw')
    fb.op('JSGte', a=krch, b=b.const('f64', CELL_SEARCH_BUF), offset=u + 'anw')
    fb.op('Mov', dst=why, src=fb.string('asnres'))
    fb.label(u + 'anw')
    fb.op('JAlways', offset='nan')
    fb.label(u + 'krx')
    cu, ci, pu = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cu, src=zero)
    fb.op('Mov', dst=ci, src=zero)
    fb.op('Mov', dst=pu, src=zero)
    for n_, (kind, (qty, pr, inc)) in enumerate(sorted(table.items())):
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(kind))), b=b.const('i32', 0), offset=f'{u}k{n_}')
        fb.op('Mov', dst=cu, src=_qty(fb, b, qty))
        if inc:
            fb.op('Mov', dst=ci, src=_qty(fb, b, inc))
        if not pr:
            fb.op('Mov', dst=pu, src=cu)   # the value model prices no output of it: upkeep less income is its score term
        fb.op('JAlways', offset=u + 't')
        fb.label(f'{u}k{n_}')
    fb.op('JAlways', offset=u + 'x')
    fb.label(u + 't')
    # the upkeep the pick adds beyond the Solari its own Spice brings (`ci`): a pick that pays for itself (Refinery 50 against 12)
    # is carried whatever the net, a broke faction is never kept from the building that funds it
    fb.op('Sub', dst=cu, a=cu, b=ci)
    fb.op('Sub', dst=pu, a=pu, b=ci)
    fb.op('JSLte', a=cu, b=zero, offset=u + 'ok')
    # every upkeep lasts the match (a building until it is razed, a unit until it is shed): the net that persists carries it, not a
    # one-off stock (`lasting`; 164535: RecruitmentOffice / DataCenter admitted on stock 541-714 at soln -9 .. -33)
    net, stock, carry = solari_carry(fb, b, cx, 1, lasting=True)
    fb.op('Sub', dst=carry, a=carry, b=cu)
    fb.op('JSGte', a=carry, b=zero, offset=u + 'ok')
    # Active level-2 base-kill campaign needs its forward staging Airfield (0 Solari build cost, 12 Solari/day upkeep)
    # to shuttle the siege army: exempt Airfield from the hard NaN carry veto when PLAN_LEVEL >= 2 and stock >=
    # CAMP_AIRFIELD_SOL (150), while keeping the upfront kitres/asnres reserve check above and upkeep score penalty below.
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('Airfield'))), b=b.const('i32', 0), offset=u + 'naf')
    fb.op('JSLt', a=stock, b=b.const('f64', CAMP_AIRFIELD_SOL), offset=u + 'no')
    bks.plan_level_below(fb, b, cx, 1, 2, u + 'no')
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'naf')
    # CraftsWorkshop (0 Solari build cost, #1 Hegemony win engine) bypasses the hard NaN carry veto when
    # cash >= CRAFTS_EXEMPT_SOL (300) and structural sol_net > CRAFTS_EXEMPT_NET (-40).
    fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string('CraftsWorkshop'))), b=b.const('i32', 0), offset=u + 'ncw')
    fb.op('JSLt', a=stock, b=b.const('f64', CRAFTS_EXEMPT_SOL), offset=u + 'no')
    fb.op('JSLte', a=net, b=b.const('f64', CRAFTS_EXEMPT_NET), offset=u + 'no')
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'ncw')
    # Critical bottleneck buildings bypass the hard NaN carry veto when cash >= BOTTLENECK_SOL and their resource is short
    fb.op('JSLt', a=stock, b=b.const('f64', BOTTLENECK_SOL), offset=u + 'no')
    for bi, (kinds, ri, thr) in enumerate(BOTTLENECK_EXEMPT):
        nxt_b, hit_b = f'{u}bn{bi}', f'{u}bh{bi}'
        for k_ in kinds:
            fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(k_))), b=b.const('i32', 0), offset=hit_b)
        fb.op('JAlways', offset=nxt_b)
        fb.label(hit_b)
        fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', ri)), b=b.const('f64', thr), offset=u + 'ok')
        fb.op('JAlways', offset=u + 'no')
        fb.label(nxt_b)
    fb.label(u + 'no')
    fb.op('Mov', dst=why, src=fb.string('carry'))
    fb.op('JAlways', offset='nan')
    fb.label(u + 'ok')
    # an unpriced kind pays its upkeep less its Spice income at the Solari value (negative: the Refinery's Spice adds to its score)
    fb.op('JSGt', a=pu, b=zero, offset=u + 'pp')
    fb.op('JSLt', a=pu, b=zero, offset=u + 'pp')
    fb.op('JAlways', offset=u + 'x')
    fb.label(u + 'pp')
    rv = fb.reg(cx.t('f64'))
    price(fb, b, cx, 1, RES_SOLARI, rv)
    fb.op('Mul', dst=pu, a=pu, b=rv)
    fb.op('Sub', dst=res, a=res, b=pu)
    _throttle(fb, b, cx, 'upk', se, 60, u + 'x')   # its own throttle: `esteer`'s per village is spent by the other pairs
    _log_ev(fb, b, cx, helpers, 'esteer', [('f', fb.get(1, 'kind')), ('s', se), ('k', ks), ('sc', v0),
                                           ('why', fb.string('upkeep')), ('new', res)])
    fb.label(u + 'x')


def _sites(cx, caller, target):
    tid = cx.fn(target).findex.value
    return [op for op in cx.fn(caller).ops if op.op.startswith('Call') and op.df.get('fun') is not None
            and op.df['fun'].value == tid]


def build_sol_recruit(cx, helpers, new_ids):
    """`sol-recruit` (module doc): the compareGoals calls of checkCommandPoint (3: Solari, CommandPoint, Manpower) and
    AIUnits.buyUnit (1: CommandPoint) go through one wrapper that changes only a "CommandPoint" answer of 0 / -1 (buy) to +1."""
    from rules.armyclaims import _bk_target
    from rules.opsbrain.missions import mission_present
    from rules.opsbrain.slots import _assassination
    cg = cx.fn('logic.ai.ResourceManager.compareGoals')
    sites = (_sites(cx, 'logic.ai.ResourceManager.checkCommandPoint', 'logic.ai.ResourceManager.compareGoals')
             + _sites(cx, 'logic.ai.AIUnits.buyUnit', 'logic.ai.ResourceManager.compareGoals'))
    if len(sites) != 4:
        raise ValueError(f'sol-recruit: expected 4 compareGoals calls in checkCommandPoint + buyUnit, found {len(sites)}')
    ct = cx.code.types[cg.type.value].definition
    fb = FB(cx, [x.value for x in ct.args], ct.ret.value, fun_type=cg.type.value)
    b = B(fb)
    r = fb.reg(ct.ret.value)
    fb.op('CallN', dst=r, fun=cg.findex.value, args=list(range(len(ct.args))))
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('CommandPoint'))), b=b.const('i32', 0), offset='end')
    fb.op('JSGt', a=r, b=b.const('i32', 0), offset='end')   # vanilla already buys nothing
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='end')
    bks.own_base_siege(fb, b, cx, fac, 'end')   # the existential fight first: a real siege re-recruits whatever the carry
    # Under an active detected assassination, never block recruiting below ASN_MIN_ARMIES living combat armies so a
    # wiped-out faction can always field 1-2 units to run `InvestigateVillage` regardless of lagging EMA `solgate`.
    is_asn = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_asn, value=False)
    acnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=acnt, src=b.const('i32', 0))
    _assassination(fb, b, fac, 'no_asn')
    fb.op('Bool', dst=is_asn, value=True)
    arr, alen = _my_armies(fb, b, fac, 'end')   # null armies => 0 combat armies (< 2) => allow recruit
    ai = fb.reg(cx.t('i32'))
    aa = _army_loop(fb, b, arr, alen, ai, 'asn_lp', 'asn_dn', transported=True)
    fb.op('JNotNull', reg=b.field(aa, 'harvestComponent'), offset='asn_lp')
    fb.op('Incr', dst=acnt)
    fb.op('JAlways', offset='asn_lp')
    fb.label('asn_dn')
    fb.op('JSLt', a=acnt, b=b.const('i32', ASN_MIN_ARMIES), offset='end')
    fb.label('no_asn')
    net, stock, carry = solari_carry(fb, b, cx, fac, lasting=True)   # a unit's upkeep lasts: the persistent net carries it, not a one-off stock
    req_carry = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=req_carry, src=_qty(fb, b, unit_floor()))
    # Outside own_base_siege (checked above) and outside an active level-2 base-kill muster/assault
    # (PLAN_LEVEL >= 2 with PHASE >= 1), once cp_used >= RECRUIT_ECON_CP (32), add RECRUIT_ECON_HEADROOM (20.0)
    # Solari/day to the required carry floor so peacetime/Phase-0 armies leave +20 Sol/d for economy & CHOAM.
    ec_cap = b.call('ent.Faction.getCachedResProd', fac, b.const('i32', CP_RES))
    fb.op('JSLte', a=ec_cap, b=b.const('f64', 0), offset='eh_done')
    ec_free = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES))
    ec_used = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=ec_used, a=ec_cap, b=ec_free)
    fb.op('JSLt', a=ec_used, b=b.const('f64', RECRUIT_ECON_CP), offset='eh_done')
    bks.plan_level_below(fb, b, cx, fac, 2, 'eh_add')
    eh_ld = _bk_target(fb, b, cx, fac, 'eh_add')
    eh_be = bks.camp_base(fb, b, cx, fac, eh_ld, 'eh_add')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.cast(eh_be, 'ent.Structure')), offset='eh_add')
    eh_ph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(eh_be))
    fb.op('JNull', reg=eh_ph, offset='eh_add')
    eh_pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=eh_pi, src=eh_ph)
    fb.op('JSGte', a=eh_pi, b=b.const('i32', 1), offset='eh_done')
    fb.label('eh_add')
    fb.op('Add', dst=req_carry, a=req_carry, b=b.const('f64', RECRUIT_ECON_HEADROOM))
    fb.label('eh_done')
    fb.op('JSLt', a=carry, b=req_carry, offset='gate_hit')
    # Under a detected assassination (`!own_base_siege` checked above), if CellSearch is not yet started/held,
    # stock < CELL_SEARCH_BUF (220), sol_net > 0, reachable within CELL_SEARCH_REC_DAYS (4 days), and we already
    # have >= ASN_REC_MIN_ARMIES (3) living combat armies, briefly pause recruiting so Solari reaches 200+ and
    # CellSearch starts immediately instead of starving at sol=199 (Match #18 Bug #2C).
    fb.op('JFalse', cond=is_asn, offset='kit_chk')
    fb.op('JSLt', a=acnt, b=b.const('i32', ASN_REC_MIN_ARMIES), offset='end')
    fb.op('JSGte', a=stock, b=b.const('f64', CELL_SEARCH_BUF), offset='end')
    amm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=amm, offset='end')
    mission_present(fb, b, cx, amm, 'CellSearch', 'end')
    anet_i, arch = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=anet_i, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)))
    fb.op('JSLte', a=anet_i, b=b.const('f64', 0), offset='end')
    fb.op('Mul', dst=arch, a=anet_i, b=b.const('f64', CELL_SEARCH_REC_DAYS))
    fb.op('Add', dst=arch, a=arch, b=stock)
    fb.op('JSLt', a=arch, b=b.const('f64', CELL_SEARCH_BUF), offset='end')
    fb.op('JAlways', offset='gate_hit')
    fb.label('kit_chk')
    # When MDefenseSabotage Solari reserve (`bckrs` / `bckrt`) is fresh and we are NOT in Phase 2 (or under
    # own_base_siege, checked above), honor the Solari reserve even in Phase 0 whenever EITHER `bckrw` is fresh
    # (Phase-1 kitwait) OR Intel >= KIT_SOL_REC_INT (350), PROVIDED we already hold a solid army
    # (`cp_used >= KIT_SOL_REC_CP * cp_cap`, 65% CP) so recruitment never drains the last 500 Solari right
    # before MDefenseSabotage can be purchased while never blocking recovery after a wipe (Match #21).
    kst_r = _state(fb, b, cx)
    ktnow = b.field(kst_r, 'time')
    kage, kreq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    emit_kit_reserve(fb, b, cx, fac, ktnow, kreq, pad=KIT_SOL_PAD + KIT_SOL_REC_BUF, missing='end', state=kst_r)
    # Never pause recruiting during Phase-2 active strike / GO march on fac's bound target base.
    rk_ld = _bk_target(fb, b, cx, fac, 'rk_np2')
    rk_be = bks.camp_base(fb, b, cx, fac, rk_ld, 'rk_np2')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.cast(rk_be, 'ent.Structure')), offset='rk_np2')
    rk_ph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(rk_be))
    fb.op('JNull', reg=rk_ph, offset='rk_np2')
    rk_pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rk_pi, src=rk_ph)
    fb.op('JEq', a=rk_pi, b=b.const('i32', 2), offset='end')
    fb.label('rk_np2')
    # Trigger: fresh Phase-1 kitwait (`bckrw`) OR Intel >= KIT_SOL_REC_INT (350).
    krwv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, KIT_SOL_W_MAP), fb.dyn(fac))
    fb.op('JNull', reg=krwv, offset='rk_int')
    fb.op('SafeCast', dst=kage, src=krwv)
    fb.op('Sub', dst=kage, a=ktnow, b=kage)
    fb.op('JSLt', a=kage, b=b.const('f64', 0), offset='rk_int')
    fb.op('JSLte', a=kage, b=b.const('f64', KIT_SOL_TTL), offset='rk_cp')
    fb.label('rk_int')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)),
          b=b.const('f64', KIT_SOL_REC_INT), offset='end')
    fb.label('rk_cp')
    # Solid-army guard: never pause recruiting if wiped out or under 65% CP utilization.
    cp_cap = b.call('ent.Faction.getCachedResProd', fac, b.const('i32', CP_RES))
    fb.op('JSLte', a=cp_cap, b=b.const('f64', 0), offset='end')
    cp_free = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', CP_RES))
    cp_used, cp_min = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=cp_used, a=cp_cap, b=cp_free)
    fb.op('Mul', dst=cp_min, a=cp_cap, b=b.const('f64', float(KIT_SOL_REC_CP)))
    fb.op('JSLt', a=cp_used, b=cp_min, offset='end')
    # Honor the Solari reserve (+ unit headroom so one recruit cannot dip below 520 before buying).
    fb.op('JSGte', a=stock, b=kreq, offset='end')
    fb.label('gate_hit')
    fb.op('Mov', dst=r, src=b.const('i32', 1))
    _throttle(fb, b, cx, 'solgate', fac, SOLGATE_LOG_T, 'end')
    _log_ev(fb, b, cx, helpers, 'solgate', [('f', fb.get(fac, 'kind')), ('carry', carry), ('sol', stock), ('net', net)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    for s in sites:
        gate_site(cx, s, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'sol-recruit': 1}


def build_sol_buy(cx, helpers, new_ids):
    """`sol-buy` (module doc): the `Structure.recruit` call of `AIUnits.buyUnit` (the one call every AI recruit path ends in:
    `checkCommandPoint`, `requestUnitRecruitment`) -> wrapper: on a Success (EReason index 1) the unit's Solari upkeep
    (`Faction.getUnitResUpkeep` of its data row: the Command Post cut and every upkeep modifier included) is debited from BOTH means
    of `solari_carry` at once, the other direction of `credit_net`. The unit's upkeep reaches `getCachedResNetProd` only when
    training ends (`recruitUnit`), so a burst of recruits (164535 Smugglers g3518-3611: five or six at Manpower 300 -> 133, net
    -22 -> -84 within 100 s while the means read +9) all passed `sol-recruit` on a net that had not seen the earlier ones."""
    site = _one_site(cx, 'logic.ai.AIUnits.buyUnit', 'ent.Structure.recruit')
    rc = cx.fn('ent.Structure.recruit')
    ft = cx.code.types[rc.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=rc.type.value)
    b = B(fb)
    r = fb.reg(ft.ret.value)
    fb.op('CallN', dst=r, fun=rc.findex.value, args=list(range(len(ft.args))))   # vanilla, outside the trap
    guard = fb.try_()
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=r)
    fb.op('JNotEq', a=ri, b=b.const('i32', 1), offset='end')   # only a Success started a recruit
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fac = b.as_a(b.call('ent.Entity.get_owner', b.cast(fb.dyn(0), 'ent.Entity')), 'ent.Faction', 'end')
    data = fb.reg(cx.t('$Data'))
    fb.op('GetGlobal', dst=data, **{'global': cx.global_of('$Data')})
    inf = b.call('haxe.ds.StringMap.get', b.field(b.field(data, 'unit'), 'byId'), 1)
    fb.op('JNull', reg=inf, offset='end')
    up = b.call('ent.Faction.getUnitResUpkeep', fac, inf, b.const('i32', RES_SOLARI))
    zero = b.const('f64', 0)
    fb.op('JSLte', a=up, b=zero, offset='end')
    neg = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=neg, a=zero, b=up)
    credit_net(fb, b, cx, fac, None, neg)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=r)
    w = fb.build()
    site.df['fun'].value = w
    new_ids.add(w)
    return {'sol-buy': 1}


def build_sol_balance(cx, helpers, new_ids, pw):
    """`sol-balance` (module doc): the checkManpower call in ResourceManager.checkResources -> wrapper (ResourceManager) -> void."""
    from rules.armyclaims import _bk_target
    from rules.opsbrain.slots import _assassination
    cm = cx.fn('logic.ai.ResourceManager.checkManpower')
    site = _one_site(cx, 'logic.ai.ResourceManager.checkResources', 'logic.ai.ResourceManager.checkManpower')
    up_t = cx.code.types[cx.fn('ent.Entity.getUpkeep').type.value].definition.args[2].value
    fb = FB(cx, [cx.t('logic.ai.ResourceManager')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.cast(b.field(b.field(0, 'controller'), 'owner'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='orig')
    zero = b.const('f64', 0)
    ks, ki, kf = b.const('i32', RES_SOLARI), b.const('i32', CP_RES), b.const('i32', RES_FUEL)
    net, stock, cv = solari_carry(fb, b, cx, fac, persist=True)   # net: the persistent net (both means agree on a fall); cv: its carry, the debt repaid over the horizon or not
    tnow = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tnow, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('JSGte', a=stock, b=b.const('f64', SOL_BAL_DEBT_FLOOR), offset='orig')   # require real debt (stock < -100)
    fb.op('JSGte', a=cv, b=zero, offset='orig')
    # Require persistent deficit (`net < -3`): cash-flow positive or tiny transient spice-outage dips self-heal
    # and disbanding units cannot add Solari to stock (Match #7/#8; Match #104 stock=-2/net=-0.2 wiped 9 armies).
    fb.op('JSGte', a=net, b=b.const('f64', SOL_BAL_NET_FLOOR), offset='orig')
    lvl2 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=lvl2, value=False)
    bks.plan_level_below(fb, b, cx, fac, 2, 'no_l2')
    fb.op('Bool', dst=lvl2, value=True)
    fb.label('no_l2')
    # Active base-kill campaign on fac's bound target base:
    # - Phase 2 (GO march / STRIKE combat): never disband (Match #7 g4202; Match #8 g3386).
    # - Phase 1 (active muster): do not disband unless severe bankruptcy (stock < P1_CRISIS_SOL AND net < P1_CRISIS_NET),
    #   so mild dips never gut the staged army or flip cp_util < 0.85 (Match #21 g2868..4074).
    bk_ld = _bk_target(fb, b, cx, fac, 'no_bks')
    bk_be = bks.camp_base(fb, b, cx, fac, bk_ld, 'no_bks')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.cast(bk_be, 'ent.Structure')), offset='no_bks')
    bk_ph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(bk_be))
    fb.op('JNull', reg=bk_ph, offset='no_bks')
    bk_pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=bk_pi, src=bk_ph)
    fb.op('JEq', a=bk_pi, b=b.const('i32', 2), offset='orig')
    fb.op('JNotEq', a=bk_pi, b=b.const('i32', 1), offset='no_bks')
    fb.op('JSGte', a=stock, b=b.const('f64', P1_CRISIS_SOL), offset='orig')
    fb.op('JSGte', a=net, b=b.const('f64', P1_CRISIS_NET), offset='orig')
    fb.label('no_bks')
    _throttle(fb, b, cx, 'solbal', fac, SOL_BAL_T, 'orig')
    sg = fb.reg(cx.t('bool'))   # a real base siege (bkstate.own_base_siege with its forecast leg): committed armies are no candidates
    fb.op('Bool', dst=sg, value=False)
    bks.own_base_siege(fb, b, cx, fac, 'sgy')
    fb.op('JAlways', offset='sgn')
    fb.label('sgy')
    fb.op('Bool', dst=sg, value=True)
    fb.label('sgn')
    asn = fb.reg(cx.t('bool'))  # detected assassination: keep >= ASN_MIN_ARMIES combat units & protect active investigators
    fb.op('Bool', dst=asn, value=False)
    _assassination(fb, b, fac, 'asnn')
    fb.op('Bool', dst=asn, value=True)
    fb.label('asnn')
    mb = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=mb, src=b.call('ent.Faction.get_mainBase', fac))
    # Owned villages currently under siege, in combat, or facing nearby visible/approaching hostile armies
    # (fog-of-war `aimod_threat` within SIEGE_NEAR_R): defenders standing near them are treated as committed so
    # `sol-balance` sheds non-defending idle/rear units first (still allowing cuts under persistent insolvency
    # when no other cuts exist, per AI-IMPROVEMENT-PLAN §2).
    tvs = _new_array(fb, b, cx)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset='tv_done')
    vi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=vi, src=b.const('i32', 0))
    ve = fb.reg(cx.t('ent.Entity'))
    vth = fb.reg(cx.t('f64'))
    b.loop_head('tv_l')
    fb.op('JSGte', a=vi, b=b.field(sts, 'length'), offset='tv_done')
    vd = b.call('hl.types.ArrayObj.getDyn', sts, vi)
    fb.op('Incr', dst=vi)
    vs = b.as_a(vd, 'ent.Structure', 'tv_l')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', vs), offset='tv_l')
    fb.op('Mov', dst=ve, src=vs)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ve), offset='tv_add')
    vsg = b.field(vs, 'siege')
    fb.op('JNull', reg=vsg, offset='tv_th')
    fb.op('JTrue', cond=b.field(vsg, 'isUnderSiege'), offset='tv_add')
    fb.op('JNotNull', reg=b.field(vsg, 'besiegingFaction'), offset='tv_add')
    fb.op('JNotNull', reg=b.call('ent.comp.SiegeComponent.getOccupierFaction', vsg), offset='tv_add')
    fb.label('tv_th')
    fb.op('Call3', dst=vth, fun=helpers['threat'], arg0=fac, arg1=ve, arg2=b.const('f64', bks.SIEGE_NEAR_R))
    fb.op('JSLte', a=vth, b=zero, offset='tv_l')
    fb.label('tv_add')
    b.call('hl.types.ArrayObj.push', tvs, fb.dyn(ve))
    fb.op('JAlways', offset='tv_l')
    fb.label('tv_done')
    nul = fb.reg(up_t)
    fb.op('Null', dst=nul)
    cands = _new_array(fb, b, cx)
    # Upper bound on the daily net after cuts, including even protected units.
    # This stays constant as successful disbands move upkeep into the net.
    best_net = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best_net, src=net)
    arr, alen = _my_armies(fb, b, fac, 'orig')
    i = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, arr, alen, i, 'scan', 'pick')
    fb.op('JSLte', a=b.call('ent.Entity.getUpkeep', a, ki, nul), b=zero, offset='scan')   # fighting units only (harvesters carry no CP)
    daily = b.call('ent.Entity.getUpkeep', a, ks, nul)
    fb.op('JSLte', a=daily, b=zero, offset='scan')
    fb.op('Add', dst=best_net, a=best_net, b=daily)
    b.call('hl.types.ArrayObj.push', cands, fb.dyn(a))
    fb.op('JAlways', offset='scan')
    fb.label('pick')
    # A wiped faction cannot reclaim its producers. Keep at least one paid
    # combatant, and a pair when even the entire roster cannot fix the deficit.
    # Do not relax the recruit gate. A reserve prevents cuts, never forces buys.
    keep = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=keep, src=b.const('i32', 1))
    fb.op('JSGt', a=best_net, b=zero, offset='floor_asn')
    fb.op('Mov', dst=keep, src=b.const('i32', RECOVERY_MIN_ARMIES))
    fb.label('floor_asn')
    fb.op('JFalse', cond=asn, offset='floor_done')
    fb.op('JSGte', a=keep, b=b.const('i32', ASN_MIN_ARMIES), offset='floor_done')
    fb.op('Mov', dst=keep, src=b.const('i32', ASN_MIN_ARMIES))
    fb.label('floor_done')
    # A refused disband leaves the army alive even after it leaves the pick list.
    remaining = b.field(cands, 'length')
    fb.op('JSLte', a=remaining, b=keep, offset='orig')
    spec_kinds = _specialist_units()
    siege_kinds = _siege_specialist_units()
    spm = fb.reg(cx.t('haxe.ds.StringMap'))
    fb.op('New', dst=spm)
    v_sp = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v_sp, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=spm)
    ssm = fb.reg(cx.t('haxe.ds.StringMap'))
    fb.op('New', dst=ssm)
    fb.op('Call1', dst=v_sp, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=ssm)
    sp_one = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sp_one, value=True)
    for sk in spec_kinds:
        b.call('haxe.ds.StringMap.set', spm, fb.string(sk), fb.dyn(sp_one))
    for sk in siege_kinds:
        b.call('haxe.ds.StringMap.set', ssm, fb.string(sk), fb.dyn(sp_one))
    need, got = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=need, a=zero, b=cv)
    fb.op('Mov', dst=got, src=zero)
    dcnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dcnt, src=b.const('i32', 0))
    best, bk, k = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    ce = fb.reg(cx.t('ent.Entity'))
    ti, oix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    b.loop_head('sel')
    fb.op('JSGte', a=dcnt, b=b.const('i32', MAX_DISBAND_PER_TICK), offset='orig')
    fb.op('JSGte', a=got, b=need, offset='orig')
    fb.op('JSGte', a=net, b=zero, offset='orig')
    fb.op('JSLte', a=remaining, b=keep, offset='orig')
    fb.op('Null', dst=best)
    fb.op('Mov', dst=bk, src=b.const('f64', 2 * KEEP_SIEGE))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('mn')
    fb.op('JSGte', a=k, b=b.field(cands, 'length'), offset='mnd')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', cands, k), 'ent.Army')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset='mn')
    # Under an active detected assassination, never disband a unit currently on an Investigate order (hard skip).
    fb.op('JFalse', cond=asn, offset='ninv')
    ictl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ictl, offset='ninv')
    iaio = b.field(ictl, 'aiOrders')
    fb.op('JNull', reg=iaio, offset='ninv')
    iords = b.field(iaio, 'orders')
    fb.op('JNull', reg=iords, offset='ninv')
    ii = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ii, src=b.const('i32', 0))
    b.loop_head('il')
    fb.op('JSGte', a=ii, b=b.field(iords, 'length'), offset='ninv')
    io = b.cast(b.call('hl.types.ArrayObj.getDyn', iords, ii), 'logic.ai.AIOrder')
    fb.op('Incr', dst=ii)
    fb.op('JNull', reg=io, offset='il')
    iot = b.field(io, 'type')
    fb.op('JNull', reg=iot, offset='il_act')
    fb.op('EnumIndex', dst=oix, value=iot)
    fb.op('JEq', a=oix, b=b.const('i32', INVESTIGATE_T), offset='il_u')
    fb.label('il_act')
    ioa = b.cast(fb.get(io, 'action'), 'String')
    fb.op('JNull', reg=ioa, offset='il')
    fb.op('JNotEq', a=b.call('String.__compare', ioa, fb.dyn(fb.string('InvestigateVillage'))), b=b.const('i32', 0), offset='il')
    fb.label('il_u')
    iou = b.field(io, 'units')
    fb.op('JNull', reg=iou, offset='il')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', iou, fb.dyn(c)), offset='mn')
    fb.op('JAlways', offset='il')
    fb.label('ninv')
    # Hard-skip active Phase-2 base-kill marchers (`bks.march_member`) and armies holding a live claim >= P_RAZE
    # (90: base-kill strike / main-base defense) so `sol-balance` never guts an active strike wave.
    bks.march_member(fb, b, cx, c, 'mn', 'nmk')
    fb.label('nmk')
    cpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(c))
    fb.op('JNull', reg=cpv, offset='ncl')
    cpf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cpf, src=cpv)
    fb.op('JSLt', a=cpf, b=b.const('f64', P_RAZE), offset='ncl')
    cage = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, 'tkt'), c, tnow, 'ncl', dst=cage)
    fb.op('JSGt', a=cage, b=b.const('f64', CLAIM_TTL), offset='ncl')
    fb.op('JAlways', offset='mn')
    fb.label('ncl')
    key = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=key, fun=pw, arg0=c)   # power per Solari of upkeep: the least of it goes first
    fb.op('SDiv', dst=key, a=key, b=b.call('ent.Entity.getUpkeep', c, ks, nul))
    # Tier protection (Match #16 Lever #4, Match #21):
    # - Hard-skip siege specialists (HeavyDemo_Trait artillery C_Drone*, struct_amp_units C_Special) unless
    #   catastrophic bankruptcy (stock < SPEC_CRISIS_SOL = -400 when PLAN_LEVEL >= 2, else < P1_CRISIS_SOL = -250),
    #   and even in crisis rank them at KEEP_SIEGE (above all non-siege-specialists).
    # - Shed low-tier infantry (CP <= 3) first, mid-tier (3 < CP < 5) next, elites/heavy (KEEP_SPEC) after.
    ck_s = b.cast(fb.get(c, 'kind'), 'String')
    fb.op('JNull', reg=ck_s, offset='t_nsg')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', ssm, ck_s), offset='t_nsg')
    fb.op('JFalse', cond=lvl2, offset='t_sg0')
    fb.op('JSGte', a=stock, b=b.const('f64', SPEC_CRISIS_SOL), offset='mn')
    fb.op('JAlways', offset='t_sgk')
    fb.label('t_sg0')
    fb.op('JSGte', a=stock, b=b.const('f64', P1_CRISIS_SOL), offset='mn')
    fb.label('t_sgk')
    fb.op('Add', dst=key, a=key, b=b.const('f64', KEEP_SIEGE))
    fb.op('JAlways', offset='t_dn')
    fb.label('t_nsg')
    cp_c = b.call('ent.Entity.getUpkeep', c, ki, nul)
    fb.op('JSGte', a=cp_c, b=b.const('f64', SPEC_CP_MIN), offset='t_sp')
    fb.op('JSGt', a=b.call('ent.Entity.getUpkeep', c, kf, nul), b=zero, offset='t_sp')
    fb.op('JNull', reg=ck_s, offset='t_chk')
    fb.op('JTrue', cond=b.call('haxe.ds.StringMap.exists', spm, ck_s), offset='t_sp')
    fb.label('t_chk')
    fb.op('JSLte', a=cp_c, b=b.const('f64', LOW_CP_MAX), offset='t_dn')
    fb.op('Add', dst=key, a=key, b=b.const('f64', KEEP_MID))
    fb.op('JAlways', offset='t_dn')
    fb.label('t_sp')
    fb.op('Add', dst=key, a=key, b=b.const('f64', KEEP_SPEC))
    fb.label('t_dn')
    # committed: an army in combat, an army near the base while it is besieged, an army standing near a threatened owned village (`tvs`),
    # or an army in one of our Defense orders or any order at REGROUP+. Its value is the fight it is in: it goes
    # last, and under a real base siege not at all
    fb.op('Mov', dst=ce, src=c)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ce), offset='kl')
    fb.op('JFalse', cond=sg, offset='nnb')
    fb.op('JNull', reg=mb, offset='nnb')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ce, mb), b=b.const('f64', bks.SIEGE_NEAR_R), offset='nnb')
    fb.op('JAlways', offset='kl')
    fb.label('nnb')
    fb.op('Mov', dst=ti, src=b.const('i32', 0))
    b.loop_head('tv_c')
    fb.op('JSGte', a=ti, b=b.field(tvs, 'length'), offset='ntv')
    tve = b.cast(b.call('hl.types.ArrayObj.getDyn', tvs, ti), 'ent.Entity')
    fb.op('Incr', dst=ti)
    fb.op('JNull', reg=tve, offset='tv_c')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ce, tve), b=b.const('f64', bks.SIEGE_NEAR_R), offset='tv_c')
    fb.op('JAlways', offset='kl')
    fb.label('ntv')
    ords = b.field(b.field(b.field(fac, 'aiController'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=ords, offset='mk')
    oi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=oi, src=b.const('i32', 0))
    b.loop_head('ol')
    fb.op('JSGte', a=oi, b=b.field(ords, 'length'), offset='mk')
    oo = b.cast(b.call('hl.types.ArrayObj.getDyn', ords, oi), 'logic.ai.AIOrder')
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=oo, offset='ol')
    fb.op('JSGte', a=b.field(oo, 'phase'), b=b.const('i32', REGROUP), offset='ol_chk')
    oot = b.field(oo, 'type')
    fb.op('JNull', reg=oot, offset='ol')
    fb.op('EnumIndex', dst=oix, value=oot)
    fb.op('JNotEq', a=oix, b=b.const('i32', DEFENSE), offset='ol')
    fb.label('ol_chk')
    ou = b.field(oo, 'units')
    fb.op('JNull', reg=ou, offset='ol')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, fb.dyn(c)), offset='ol')
    fb.label('kl')
    fb.op('JTrue', cond=sg, offset='mn')   # besieged: committed armies are not candidates
    fb.op('Add', dst=key, a=key, b=b.const('f64', KEEP_LAST))
    fb.label('mk')
    fb.op('JSGte', a=key, b=bk, offset='mn')
    fb.op('Mov', dst=bk, src=key)
    fb.op('Mov', dst=best, src=c)
    fb.op('JAlways', offset='mn')
    fb.label('mnd')
    fb.op('JNull', reg=best, offset='orig')
    b.call('hl.types.ArrayObj.remove', cands, fb.dyn(best))
    upb = b.call('ent.Entity.getUpkeep', best, ks, nul)
    # `Unit.disband` answers an EReason (BlockedBy: an attribute that forbids it, NoControl, NoHeroDisband): only a Success
    # (enum index 1) removed the upkeep, so only then is it credited to the shed total and the means (live match 164535: unit
    # 74645 was "disbanded" in 4 passes 15 s apart and every pass credited its upkeep again)
    dr = b.call('ent.Unit.disband', best)
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=dr)
    rf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=rf, src=ri)
    _log_ev(fb, b, cx, helpers, 'soldis', [('f', fb.get(fac, 'kind')), ('a', best), ('sol', upb), ('net', net), ('stock', stock), ('r', rf)])
    fb.op('JNotEq', a=ri, b=b.const('i32', 1), offset='sel')   # refused: the next candidate
    fb.op('Incr', dst=dcnt)
    fb.op('Decr', dst=remaining)
    fb.op('Add', dst=got, a=got, b=upb)
    credit_net(fb, b, cx, fac, net, upb)
    fb.op('JAlways', offset='sel')
    fb.label('orig')
    fb.end_try(guard)
    fb.op('Call1', dst=void, fun=cm.findex.value, arg0=0)
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'sol-balance': 1}
