"""Offline combat opening, attempt, and outcome reconstruction (docs/COMBAT-FEEDBACK.md §1).

Pure offline reader over prepared, cut, usable log rows (`logdata.usable`, `matchoutcome.cut_rows`).
Reconstructs openings, attempts, and deduplicated global outcomes once per (archive_hash, session):
- Reuses `strategypush.attribute_orders`, `benchmetrics.village_chains`, and `scorecard.siege_outcomes`
  without modifying their semantics or order statistics.
- Tracks openings, attempts, and outcomes separately; splits target histories on owner change or rebuild.
- Links both the order path (`sfc/sfca -> join -> order -> phase -> sact -> sdmg/sfire -> stop/end`) and
  other paths (`bcamp`, `footgo/footcap/footsg/footann/footalt`, `pstart/pannex`, `raid`, `hunt`, `strike`,
  `fgrp/fhit`, `dact`, `odead`, `release`, `elim`, plus optional CF-2 outcome events if present).
- Never manufactures an order, never merges entities by kind+proximity alone, never turns missing
  observations into zero casualties, permanent control, or failed attempts.
"""
from collections import Counter, defaultdict
import math

import benchmetrics
import logdata
import matchoutcome
import scorecard
import strategypush

VERSION = 7

SIEGE_ACTIONS = frozenset({'Annex', 'Liberate', 'Pillage', 'Raze', 'PillageSietch', 'Dismantle'})
MAIN_BASE_KINDS = frozenset({
    # structure IDs with Main_BaseTrait in the pinned data.cdb. Offline readers need no game files.
    'Arrakeen', 'Carthag', 'Tabr', 'Tuek', 'ImpBase', 'Foliage', 'IxianCore', 'TESTBase',
    'ConquestBase', 'ConquestBase_Atreides', 'ConquestBase_Harkonnen', 'ConquestBase_Smugglers',
    'ConquestBase_Ecaz', 'ConquestBase_Vernius', 'ConquestBase_Fremen',
    # Keep historical aliases readable.
    'Sietch', 'MainBase', 'VerniusBase', 'EcazBase', 'CorrinoBase', 'SietchTabr',
})
BUILDING_TOKENS = (
    'Battery', 'Airfield', 'Turret', 'Factory', 'Workshop', 'Building', 'Outpost',
    'Fortress', 'Embassy', 'ResearchHub', 'ListeningPost', 'Windtrap', 'Silo',
    'Recruiting', 'Maintenance', 'Processing', 'Investment', 'DataCenter',
    'Sanctuary', 'HarvesterWorks', 'MilitaryBase',
)
CF2_KINDS = ('sown', 'sdone', 'edmg', 'edead', 'bdead', 'occ')
CF2_ALIASES = {
    'sown': ('sown', 'owner_chg'),
    'sdone': ('sdone', 'siege_done'),
    'edmg': ('edmg', 'dmg_agg'),
    'edead': ('edead', 'death_cause'),
    'bdead': ('bdead', 'bldg_dead'),
    'occ': ('occ', 'occ_state'),
}
SYNC_WINDOW_S = 2.0
NEARBY_RELEASE_S = 3.0
NEARBY_RELEASE_DIST = 120.0
DIRECT_GROUP_GAP_S = 120.0
RETRY_GAP_S = 600.0
OUTCOME_CLASSES = ('annex', 'liberate', 'unit_fight', 'building', 'base_elim')
OPEN_JOIN_WINDOW_S = 30.0
OPEN_REJ_LOOKBACK_S = 20.0
OPEN_TRAIT_WINDOW_S = 75.0
OPEN_STORM_WINDOW_S = 30.0
OPEN_AUTH_SCAN_WINDOW_S = 60.0
OPEN_ANNEX_FALLBACK_DUR_S = 200.0
OPEN_DEF_FALLBACK_DUR_S = 90.0
OPEN_EPISODE_GAP_S = 65.0
OPEN_MIN_ADV_RATIO = 1.5
OPEN_MIN_HP = 75.0
OPEN_MIN_SUP = 60.0
OPEN_WALK_CONS_SPD = 5.0
OPEN_WALK_OPT_SPD = 7.5
OPEN_RELIEF_FAST_SPD = 7.5
OPEN_RELIEF_SLOW_SPD = 5.0
OPEN_DEFAULT_REACH = 480.0
OPEN_CLASSIFICATIONS = ('acted', 'rejected_by_selector', 'justified_skip', 'coverage_gap', 'probable_miss')
OPEN_UNTARGETABLE_TRAITS = ('RenegadeControl', 'Devastated', 'Storm_Village')
OPEN_PANNEX_REJ_PREFIXES = ('MissingResources', 'IsInCombat', 'hop', 'ord')


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _int(v):
    return int(v) if _num(v) else None


def _line(r):
    return int(r['_line']) if isinstance(r, dict) and _num(r.get('_line')) else None


def _lines(*items):
    out = []
    seen = set()
    for item in items:
        if item is None:
            continue
        vals = item if isinstance(item, (list, tuple, set)) else (item,)
        for v in vals:
            iv = _int(v)
            if iv is not None and iv not in seen:
                seen.add(iv)
                out.append(iv)
    out.sort()
    return out


def _dist(x0, y0, x1, y1):
    if not all(_num(v) for v in (x0, y0, x1, y1)):
        return None
    return math.hypot(x1 - x0, y1 - y0)


def _ent_id(e):
    return _int(e.get('id')) if isinstance(e, dict) else None


def _ent_info(e):
    if not isinstance(e, dict):
        return None
    eid = _ent_id(e)
    if eid is None:
        return None
    return {
        'id': eid,
        'k': e.get('k'),
        'o': e.get('o'),
        'p': e.get('p'),
        'x': e.get('x') if _num(e.get('x')) else None,
        'y': e.get('y') if _num(e.get('y')) else None,
    }


def _classify_target_type(kind, mb=False, is_bldg=False, is_unit=False):
    if mb or (isinstance(kind, str) and kind in MAIN_BASE_KINDS):
        return 'MainBase'
    if kind == 'Village':
        return 'Village'
    if is_bldg or (isinstance(kind, str) and any(tok in kind for tok in BUILDING_TOKENS)):
        return 'Building'
    if is_unit:
        return 'Unit'
    if isinstance(kind, str) and kind:
        return 'Unit'
    return 'Unknown'


def _base_type(t):
    if not isinstance(t, str):
        return ''
    return t.split('(', 1)[0]


def _ai_off_overlaps(ai_off, faction, g0, g1):
    if not faction or g0 is None:
        return False
    end = g1 if g1 is not None else g0
    for f, a, b in ai_off:
        if f != faction:
            continue
        b_eff = b if b is not None else float('inf')
        if a <= end and b_eff >= g0:
            return True
    return False


def _fmt_g(g):
    if not _num(g):
        return '?'
    return f'g{g:.0f}'


# ---- Entity & target-history reconstruction ----------------------------------------------------------------------

class _EntityIndex:
    """Tracks observed entity metadata, ownership intervals, target-history splits, and alive/death evidence."""

    def __init__(self, rows):
        self.meta = {}                    # eid -> latest known {k, p, x, y, type, parent}
        self.owner_obs = defaultdict(list)  # eid -> [(g, line, owner, src_kind, exact)]
        self.transitions = defaultdict(list)  # eid -> [transition dicts]
        self.histories = defaultdict(list)    # eid -> [{seq, history_id, prev_history_id, owner, start_g, end_g, reason}]
        self.alive_obs = defaultdict(list)    # eid -> [(g, line, src_kind, x, y, to)]
        self.deaths = defaultdict(list)       # eid -> [death evidence dicts]
        self.bldg_deaths = defaultdict(list)  # eid -> [confirmed bdead(destroy) / bldg_dead dicts]
        self.bldg_dies = defaultdict(list)    # eid -> [bdead(die) removal snapshots; demolition/deficit/cleanup possible]
        self.dmg_by_victim = defaultdict(list)  # eid -> [edmg / dmg_agg dicts]
        self.siege_dones = defaultdict(list)  # eid -> [sdone / siege_done dicts]
        self.base_hp = defaultdict(list)      # eid -> [(g, line, hp, src_kind)]
        self.elims = {}                       # faction -> [{g, line, v}]
        self.bldg_ids = set()
        self.unit_ids = set()
        self.mb_ids = set()
        self._build(rows)

    def _note_ent(self, ent, g, line, src_kind, *, has_owner=True, exact_owner=False,
                  is_bldg=False, is_unit=False, is_mb=False, parent=None):
        info = _ent_info(ent)
        if not info:
            return None
        eid = info['id']
        if is_bldg:
            self.bldg_ids.add(eid)
        if is_unit:
            self.unit_ids.add(eid)
        if is_mb:
            self.mb_ids.add(eid)
        m = self.meta.setdefault(eid, {'id': eid, 'k': None, 'p': None, 'x': None, 'y': None,
                                       'type': None, 'parent': None})
        if info['k']:
            m['k'] = info['k']
        if info['p']:
            m['p'] = info['p']
        if info['x'] is not None:
            m['x'] = info['x']
        if info['y'] is not None:
            m['y'] = info['y']
        if parent is not None and m['parent'] is None:
            m['parent'] = parent
        m['type'] = _classify_target_type(
            m['k'], mb=(eid in self.mb_ids), is_bldg=(eid in self.bldg_ids), is_unit=(eid in self.unit_ids)
        )
        if has_owner and 'o' in ent and _num(g):
            self.owner_obs[eid].append((g, line, ent.get('o'), src_kind, exact_owner))
        return eid

    def _build(self, rows):
        for r in rows:
            k = r.get('e')
            g = r.get('g')
            ln = _line(r)
            if not _num(g):
                continue

            # Explicit CF-2 events (`sown`, `sdone`, `edmg`, `edead`, `bdead`, `occ`) + legacy aliases
            if k in ('sown', 'owner_chg'):
                ent = r.get('s') or r.get('tgt')
                eid = self._note_ent(ent, g, ln, k, has_owner=False) if isinstance(ent, dict) else _int(r.get('id'))
                if eid is not None:
                    prev_o = r.get('o0') if 'o0' in r else r.get('prev')
                    cur_o = r.get('o1') if 'o1' in r else r.get('cur')
                    is_init = bool(r.get('init')) or r.get('src') == 'init'
                    if is_init:
                        # Initial map placement establishes starting owner without recording a combat transfer
                        self.owner_obs[eid].append((g, ln, cur_o, 'sown_init', True))
                    else:
                        if prev_o is not None or 'o0' in r or 'prev' in r:
                            self.owner_obs[eid].append((g, ln, prev_o, 'owner_chg_prev', True))
                        src_tag = f"sown:{r.get('src')}" if r.get('src') else 'owner_chg'
                        if r.get('ab'):
                            src_tag += ':abandoned'
                        self.owner_obs[eid].append((g, ln, cur_o, src_tag, True))
                continue

            if k in ('sdone', 'siege_done'):
                ent = r.get('s') or r.get('tgt')
                eid = self._note_ent(ent, g, ln, k, has_owner=False) if isinstance(ent, dict) else _int(r.get('id'))
                if eid is not None:
                    o0 = r.get('o0') if 'o0' in r else (ent.get('o') if isinstance(ent, dict) else None)
                    o1 = r.get('o1') if 'o1' in r else o0
                    self.siege_dones[eid].append({
                        'g': g, 'line': ln, 'f': r.get('f'), 'rk': r.get('rk'),
                        'sa': r.get('sa') or r.get('act'), 'o0': o0, 'o1': o1,
                        'reward': r.get('reward'),
                    })
                    if 'o1' in r and o0 != o1:
                        self.owner_obs[eid].append((g, ln, o0, 'sdone_prev', True))
                        self.owner_obs[eid].append((g, ln, o1, 'sdone', True))
                continue

            if k in ('bdead', 'bldg_dead'):
                ent = r.get('b') or r.get('tgt')
                par = _ent_info(r.get('parent') or r.get('s'))
                psid = _int(r.get('psid'))
                if par:
                    par_ref = {'id': par['id'], 'name': par['p'] or par['k'], 'kind': par['k']}
                elif psid is not None and psid > 0:
                    par_ref = {'id': psid, 'name': r.get('pp') or r.get('pk'), 'kind': r.get('pk')}
                else:
                    par_ref = None
                eid = self._note_ent(ent, g, ln, k, is_bldg=True, parent=par_ref) if isinstance(ent, dict) else _int(r.get('id'))
                if eid is not None:
                    self.bldg_ids.add(eid)
                    bkind = r.get('bk') or r.get('k') or (ent.get('k') if isinstance(ent, dict) else None)
                    bowner = r.get('o') or (ent.get('o') if isinstance(ent, dict) else None)
                    if bkind and eid in self.meta and not self.meta[eid].get('k'):
                        self.meta[eid]['k'] = bkind
                    act = r.get('act') if k == 'bdead' else 'destroy'
                    rec = {
                        'g': g, 'line': ln, 'act': act, 'kind': bkind, 'uid': _int(r.get('uid')),
                        'owner': bowner, 'parent': par_ref, 'cause': r.get('cause') or r.get('why'),
                        'src': _ent_info(r.get('kl') or r.get('src')),
                    }
                    if act == 'die':
                        # Removal alone can be demolition, deficit or cleanup; keep separate from confirmed destruction
                        self.bldg_dies[eid].append(rec)
                    else:
                        # Merge parent/kind/uid from a co-timed `die` snapshot if absent on `destroy`
                        if not rec['parent'] and self.bldg_dies.get(eid):
                            rec['parent'] = self.bldg_dies[eid][-1].get('parent')
                            if rec['parent'] and eid in self.meta and not self.meta[eid].get('parent'):
                                self.meta[eid]['parent'] = rec['parent']
                        self.bldg_deaths[eid].append(rec)
                        self.deaths[eid].append({
                            'g': g, 'line': ln, 'kind': k, 'cause': rec['cause'] or 'destroyed',
                            'killer': rec['src'], 'ci': 1 if rec['src'] else 0, 'confirmed': True,
                        })
                continue

            if k in ('edead', 'death_cause'):
                ent = r.get('v') or r.get('a') or r.get('tgt')
                is_u = True
                if isinstance(ent, dict) and _classify_target_type(ent.get('k')) == 'Building':
                    is_u = False
                eid = self._note_ent(ent, g, ln, k, is_unit=is_u, is_bldg=not is_u) if isinstance(ent, dict) else _int(r.get('id'))
                if eid is not None:
                    kl = _ent_info(r.get('kl') or r.get('src'))
                    lasts = _ent_info(r.get('lasts'))
                    cause = r.get('cause') or r.get('why') or 'unknown'
                    asst = _int(r.get('asst'))
                    self.deaths[eid].append({
                        'g': g, 'line': ln, 'kind': k, 'cause': cause,
                        'killer': kl, 'assists': asst if asst is not None else r.get('assists'),
                        'total_dmg': r.get('tdmg') if _num(r.get('tdmg')) else None,
                        'last_source': lasts,
                        'ci': asst if asst is not None else (1 if kl else 0),
                        'confirmed': True,
                    })
                continue

            if k in ('edmg', 'dmg_agg'):
                tgt = r.get('v') or r.get('tgt')
                src = r.get('src') or r.get('a')
                tid = self._note_ent(tgt, g, ln, k) if isinstance(tgt, dict) else _int(r.get('tid'))
                if isinstance(src, dict):
                    self._note_ent(src, g, ln, k, is_unit=True)
                if tid is not None:
                    l0 = r.get('l0') if _num(r.get('l0')) else r.get('hp0')
                    l1 = r.get('l1') if _num(r.get('l1')) else r.get('hp1')
                    dmg = r.get('d') if _num(r.get('d')) else (r.get('dmg') if _num(r.get('dmg')) else r.get('dl'))
                    hl = r.get('hl') if _num(r.get('hl')) else 0.0
                    g0_hit = r.get('t0') if _num(r.get('t0')) else r.get('g0', g)
                    g1_hit = r.get('t1') if _num(r.get('t1')) else r.get('g1', g)
                    life_decreased = bool((_num(dmg) and dmg > 0) or (_num(l0) and _num(l1) and l1 < l0))
                    if life_decreased:
                        self.dmg_by_victim[tid].append({
                            'g': g, 'g0': g0_hit, 'g1': g1_hit, 'line': ln,
                            'f': r.get('f') or (src.get('o') if isinstance(src, dict) else None),
                            'src': _ent_info(src), 'dmg': dmg, 'hl': hl,
                            'l0': l0, 'l1': l1, 'n': _int(r.get('n')),
                            'ak': r.get('ak'), 'why': r.get('why'),
                        })
                continue

            if k == 'elim':
                fac = r.get('f')
                if fac:
                    self.elims.setdefault(fac, []).append({'g': g, 'line': ln, 'v': r.get('v')})
                continue

            if k == 'odead':
                a = r.get('a')
                aid = self._note_ent(a, g, ln, 'odead', is_unit=True) if isinstance(a, dict) else None
                if isinstance(r.get('tgt'), dict):
                    self._note_ent(r['tgt'], g, ln, 'odead')
                if isinstance(r.get('kl'), dict):
                    self._note_ent(r['kl'], g, ln, 'odead', is_unit=True)
                if aid is not None:
                    ci = _int(r.get('ci'))
                    self.deaths[aid].append({
                        'g': g, 'line': ln, 'kind': 'odead', 'cause': 'order_unit_death',
                        'f': r.get('f'), 'oid': _int(r.get('oid')),
                        'killer': _ent_info(r.get('kl')), 'ci': ci, 'confirmed': True,
                    })
                continue

            # Alive unit observations (strictly by explicit entity ID; never `aw` which has no IDs)
            if k == 'micro' and isinstance(r.get('army'), dict):
                aid = self._note_ent(r['army'], g, ln, 'micro', is_unit=True)
                if aid is not None:
                    self.alive_obs[aid].append((g, ln, 'micro', r['army'].get('x'), r['army'].get('y'), r.get('to')))
                if isinstance(r.get('tgt'), dict):
                    self._note_ent(r['tgt'], g, ln, 'micro')
                continue

            if k == 'dact':
                if isinstance(r.get('a'), dict):
                    aid = self._note_ent(r['a'], g, ln, 'dact', is_unit=True)
                    if aid is not None:
                        self.alive_obs[aid].append((g, ln, 'dact', r['a'].get('x'), r['a'].get('y'), r.get('k')))
                if isinstance(r.get('tgt'), dict):
                    par = _ent_info(r.get('parent')) if isinstance(r.get('parent'), dict) else None
                    par_ref = {'id': par['id'], 'name': par['p'] or par['k'], 'kind': par['k']} if par else None
                    self._note_ent(r['tgt'], g, ln, 'dact', parent=par_ref)
                continue

            if k == 'ownrel':
                if isinstance(r.get('a'), dict):
                    aid = self._note_ent(r['a'], g, ln, 'ownrel', is_unit=True)
                    if aid is not None:
                        self.alive_obs[aid].append((g, ln, 'ownrel', r['a'].get('x'), r['a'].get('y'), r.get('why')))
                if isinstance(r.get('mission'), dict):
                    self._note_ent(r['mission'], g, ln, 'ownrel')
                continue

            if k == 'bcamp':
                tgt = r.get('tgt')
                act = r.get('act')
                is_mb = isinstance(tgt, dict) and (tgt.get('k') in MAIN_BASE_KINDS)
                if isinstance(tgt, dict):
                    tid = self._note_ent(tgt, g, ln, f'bcamp:{act}', is_mb=is_mb)
                    # Record base life ONLY from base rows (never `kitend` or `skip` army hp)
                    if tid is not None and is_mb and act in ('state', 'bcp'):
                        if _num(r.get('life')) and _num(r.get('lifemax')) and r['lifemax'] > 0:
                            hp = round(100.0 * r['life'] / r['lifemax'], 1)
                            self.base_hp[tid].append((g, ln, hp, f'bcamp:{act}'))
                        elif _num(r.get('hp')):
                            self.base_hp[tid].append((g, ln, float(r['hp']), f'bcamp:{act}'))
                if isinstance(r.get('s'), dict):
                    self._note_ent(r['s'], g, ln, f'bcamp:{act}')
                continue

            if k == 'sfire' and isinstance(r.get('tgt'), dict):
                mb = bool(r.get('mb'))
                tid = self._note_ent(r['tgt'], g, ln, 'sfire', is_mb=mb)
                if tid is not None and mb and _num(r.get('tl')) and _num(r.get('tm')) and r['tm'] > 0:
                    self.base_hp[tid].append((g, ln, round(100.0 * r['tl'] / r['tm'], 1), 'sfire'))
                continue

            # Generic entity extraction for remaining row kinds (excluding `aw`, which has no unit IDs)
            if k == 'aw':
                continue
            for fld in ('tgt', 's', 'M', 'en', 'a', 'anc', 'ax'):
                v = r.get(fld)
                if isinstance(v, dict):
                    is_u = fld in ('a', 'en') or (k in ('fgrp', 'fhit') and fld == 'tgt')
                    self._note_ent(v, g, ln, k, is_unit=is_u)

        self._build_histories()

    def _build_histories(self):
        """Construct owner-transition intervals and split target histories on owner change or rebuild."""
        all_ids = set(self.meta) | set(self.owner_obs) | set(self.bldg_deaths)
        for eid in all_ids:
            obs = sorted(self.owner_obs.get(eid, ()), key=lambda x: (x[0], x[1] or 0))
            bdeaths = sorted(self.bldg_deaths.get(eid, ()), key=lambda x: (x['g'], x['line'] or 0))
            seq = 1
            if not obs:
                self.histories[eid].append({
                    'seq': 1, 'history_id': f'{eid}#h1', 'prev_history_id': None,
                    'owner': None, 'start_g': None, 'end_g': None, 'reason': 'unobserved_owner',
                })
                continue

            cur_owner = obs[0][2]
            last_old_g, last_old_line = obs[0][0], obs[0][1]
            cur_hist = {
                'seq': seq, 'history_id': f'{eid}#h{seq}', 'prev_history_id': None,
                'owner': cur_owner, 'start_g': obs[0][0], 'end_g': None, 'reason': 'initial',
            }
            self.histories[eid].append(cur_hist)
            death_idx = 0

            for g, ln, owner, src_kind, exact in obs[1:]:
                # Check if a building destruction happened before this observation (rebuilt entity with same ID)
                rebuilt = False
                while death_idx < len(bdeaths) and bdeaths[death_idx]['g'] < g:
                    rebuilt = True
                    death_idx += 1
                if owner != cur_owner or rebuilt:
                    cur_hist['end_g'] = g
                    if owner != cur_owner:
                        self.transitions[eid].append({
                            'from_owner': cur_owner,
                            'to_owner': owner,
                            'last_old_g': last_old_g,
                            'last_old_line': last_old_line,
                            'first_new_g': g,
                            'first_new_line': ln,
                            'exact': bool(exact and (src_kind == 'owner_chg' or src_kind.startswith('sown:') or src_kind == 'sdone')),
                            'src_kind': src_kind,
                        })
                    prev_id = cur_hist['history_id']
                    seq += 1
                    cur_owner = owner
                    cur_hist = {
                        'seq': seq, 'history_id': f'{eid}#h{seq}', 'prev_history_id': prev_id,
                        'owner': cur_owner, 'start_g': g, 'end_g': None,
                        'reason': 'rebuilt' if rebuilt else 'owner_change',
                    }
                    self.histories[eid].append(cur_hist)
                    last_old_g, last_old_line = g, ln
                else:
                    last_old_g, last_old_line = g, ln

    def history_at(self, eid, g, owner_hint=None):
        hs = self.histories.get(eid)
        if not hs:
            return {'seq': 1, 'history_id': f'{eid}#h1', 'prev_history_id': None, 'owner': owner_hint}
        if g is None:
            return hs[0]
        chosen = hs[0]
        for h in hs:
            if h['start_g'] is not None and h['start_g'] <= g + 1e-6:
                chosen = h
            else:
                break
        return chosen

    def owner_at_or_before(self, eid, g):
        obs = self.owner_obs.get(eid)
        if not obs:
            return None
        best = None
        for og, oln, owner, src, exact in obs:
            if og <= g + 1e-6:
                best = (og, oln, owner, src, exact)
            else:
                break
        return best

    def owner_transitions_after(self, eid, g0):
        return [t for t in self.transitions.get(eid, ()) if t['first_new_g'] >= g0 - 1e-6]

    def owner_obs_after(self, eid, g0):
        return [o for o in self.owner_obs.get(eid, ()) if o[0] >= g0 - 1e-6]

    def seen_alive_after(self, eid, g0):
        for g, ln, src, x, y, to in self.alive_obs.get(eid, ()):
            if g > g0 + 1e-6:
                return {'g': g, 'line': ln, 'src': src, 'to': to}
        return None


# ---- Order path reconstruction -----------------------------------------------------------------------------------

def _reconstruct_order_attempts(rows, session, attr_by_oid, eidx):
    """Link sfc/sfca -> join -> order -> phase -> sact -> sdmg/sfire -> release/sinc/apay -> stop/end."""
    # Group exact oid/aid rows
    by_oid = {}       # oid -> dict of linked rows
    sfc_by_aid = {}   # (f, aid) -> [sfc/sfca rows]
    joins_by_aid = defaultdict(list)
    unlinked_sfc = []  # sfc/sfca without aid

    def ensure_ord(oid, row):
        rec = by_oid.get(oid)
        if rec is None:
            rec = {
                'oid': oid, 'aid': None, 'cid': None, 'f': row.get('f'),
                'type': None, 'act': None, 'sa': None, 'tgt': None,
                'order_rows': [], 'phase_rows': [], 'sact_rows': [], 'sdmg_rows': [],
                'sfire_rows': [], 'release_rows': [], 'dstop_rel_rows': [],
                'sinc_rows': [], 'sxfail_rows': [], 'apay_rows': [],
                'occ_rows': [], 'siege_done_rows': [], 'end_rows': [], 'stop_rows': [],
                'sfc_rows': [], 'join_rows': [],
            }
            by_oid[oid] = rec
        if not rec['f'] and row.get('f'):
            rec['f'] = row.get('f')
        if rec['aid'] is None and _int(row.get('aid')) is not None:
            rec['aid'] = _int(row.get('aid'))
        if rec['cid'] is None and _int(row.get('cid')) is not None:
            rec['cid'] = _int(row.get('cid'))
        if not rec['type'] and row.get('type'):
            rec['type'] = _base_type(row.get('type'))
        if not rec['act'] and row.get('act'):
            rec['act'] = row.get('act')
        if not rec['sa'] and row.get('sa'):
            rec['sa'] = row.get('sa')
        if rec['tgt'] is None and isinstance(row.get('tgt'), dict):
            rec['tgt'] = row.get('tgt')
        return rec

    # Collect rows with explicit oid/aid first, plus unmatched sfire/sinc/release/apay for unique-in-flight matching
    loose_sfire = []
    loose_release = []
    loose_sinc = []
    loose_sxfail = []
    loose_apay = []
    loose_occ = []
    loose_siege_done = []

    seen_order_oid = set()
    seen_phase_key = set()
    seen_end_oid = set()
    seen_stop_oid = set()

    for r in rows:
        k = r.get('e')
        oid = _int(r.get('oid'))
        aid = _int(r.get('aid'))
        if k in ('sfc', 'sfca'):
            if aid is not None and r.get('f'):
                sfc_by_aid.setdefault((r['f'], aid), []).append(r)
            else:
                unlinked_sfc.append(r)
        elif k == 'join':
            if aid is not None and r.get('f'):
                joins_by_aid[(r['f'], aid)].append(r)
        elif k == 'order' and oid is not None:
            rec = ensure_ord(oid, r)
            if oid not in seen_order_oid:
                seen_order_oid.add(oid)
                rec['order_rows'].append(r)
        elif k == 'phase' and oid is not None:
            rec = ensure_ord(oid, r)
            # Deduplicate mirrored phase rows (same oid, same tick g, same `to`)
            pkey = (oid, round(r['g'], 3), _int(r.get('to')))
            if pkey not in seen_phase_key:
                seen_phase_key.add(pkey)
                rec['phase_rows'].append(r)
        elif k == 'sact' and oid is not None:
            ensure_ord(oid, r)['sact_rows'].append(r)
        elif k == 'sdmg' and oid is not None:
            ensure_ord(oid, r)['sdmg_rows'].append(r)
        elif k == 'sfire':
            if oid is not None:
                ensure_ord(oid, r)['sfire_rows'].append(r)
            else:
                loose_sfire.append(r)
        elif k == 'release':
            if oid is not None:
                ensure_ord(oid, r)['release_rows'].append(r)
            else:
                loose_release.append(r)
        elif k == 'dstop' and oid is not None and r.get('k') == 'removeUnit' and 'release' in str(r.get('src') or ''):
            ensure_ord(oid, r)['dstop_rel_rows'].append(r)
        elif k == 'sinc':
            if oid is not None:
                ensure_ord(oid, r)['sinc_rows'].append(r)
            else:
                loose_sinc.append(r)
        elif k == 'sxfail':
            if oid is not None:
                ensure_ord(oid, r)['sxfail_rows'].append(r)
            else:
                loose_sxfail.append(r)
        elif k == 'apay':
            if oid is not None:
                ensure_ord(oid, r)['apay_rows'].append(r)
            else:
                loose_apay.append(r)
        elif k in ('occ', 'occ_state'):
            if oid is not None:
                ensure_ord(oid, r)['occ_rows'].append(r)
            else:
                loose_occ.append(r)
        elif k in ('sdone', 'siege_done'):
            if oid is not None:
                ensure_ord(oid, r)['siege_done_rows'].append(r)
            else:
                loose_siege_done.append(r)
        elif k == 'end' and oid is not None:
            rec = ensure_ord(oid, r)
            if oid not in seen_end_oid:
                seen_end_oid.add(oid)
                rec['end_rows'].append(r)
        elif k == 'stop' and oid is not None:
            rec = ensure_ord(oid, r)
            if oid not in seen_stop_oid:
                seen_stop_oid.add(oid)
                rec['stop_rows'].append(r)

    # Link sfc/sfca + join into orders by (f, aid)
    used_aids = set()
    for oid, rec in by_oid.items():
        if rec['f'] and rec['aid'] is not None:
            key = (rec['f'], rec['aid'])
            if key in sfc_by_aid:
                rec['sfc_rows'].extend(sfc_by_aid[key])
                used_aids.add(key)
            if key in joins_by_aid:
                rec['join_rows'].extend(joins_by_aid[key])

    # Build in-flight windows for Military/Siege orders so older-log rows without `oid` match ONLY a unique order
    inflight = []
    for oid, rec in by_oid.items():
        if not (rec['order_rows'] or rec['end_rows'] or rec['stop_rows']):
            continue
        is_mil = rec['type'] == 'Military' or rec['sa'] in SIEGE_ACTIONS or rec['act'] == 'ArmySiege'
        if not is_mil:
            continue
        tid = _ent_id(rec['tgt'])
        if tid is None or not rec['f']:
            continue
        gs = [r['g'] for r in (rec['order_rows'] + rec['phase_rows'] + rec['sact_rows'])]
        g0 = min(gs) if gs else min(r['g'] for r in (rec['end_rows'] + rec['stop_rows']))
        end_rs = rec['end_rows'] + rec['stop_rows']
        g1 = max(r['g'] for r in end_rs) if end_rs else float('inf')
        inflight.append((rec['f'], tid, g0, g1, rec))

    def match_unique(row, field_name, tgt_key='tgt'):
        f = row.get('f')
        tid = _ent_id(row.get(tgt_key))
        g = row.get('g')
        if not f or tid is None or not _num(g):
            return False
        hits = [rec for rf, rtid, g0, g1, rec in inflight
                if rf == f and rtid == tid and g0 - 1.0 <= g <= g1 + 1.0]
        if len(hits) == 1:
            hits[0][field_name].append(row)
            return True
        return False

    unmatched_sfire = 0
    for r in loose_sfire:
        if not match_unique(r, 'sfire_rows', 'tgt'):
            unmatched_sfire += 1
    for r in loose_release:
        match_unique(r, 'release_rows', 'tgt')
    for r in loose_sinc:
        match_unique(r, 'sinc_rows', 'tgt')
    for r in loose_sxfail:
        match_unique(r, 'sxfail_rows', 's')
    for r in loose_apay:
        match_unique(r, 'apay_rows', 's')
    for r in loose_occ:
        if not match_unique(r, 'occ_rows', 'tgt'):
            match_unique(r, 'occ_rows', 's')
    for r in loose_siege_done:
        if not match_unique(r, 'siege_done_rows', 'tgt'):
            match_unique(r, 'siege_done_rows', 's')

    # Convert linked orders into normalized attempt dicts
    attempts = []
    for oid, rec in sorted(by_oid.items()):
        # Keep only combat-relevant orders (Military / siege / attack orders)
        is_combat = (
            rec['type'] == 'Military'
            or rec['sa'] in SIEGE_ACTIONS
            or rec['act'] in ('ArmySiege', 'ArmyFight')
            or bool(rec['sact_rows'] or rec['sfire_rows'] or rec['sdmg_rows'])
        )
        if not is_combat:
            continue
        o = rec['order_rows'][0] if rec['order_rows'] else None
        e = rec['end_rows'][0] if rec['end_rows'] else None
        st = rec['stop_rows'][0] if rec['stop_rows'] else None
        end_row = e or st
        tgt = (o or end_row or (rec['sact_rows'][0] if rec['sact_rows'] else None)
               or (rec['sfire_rows'][0] if rec['sfire_rows'] else {})).get('tgt')
        tid = _ent_id(tgt)
        if tid is None or not rec['f']:
            continue

        all_src = (rec['sfc_rows'] + rec['join_rows'] + rec['order_rows'] + rec['phase_rows']
                   + rec['sact_rows'] + rec['sdmg_rows'] + rec['sfire_rows'] + rec['release_rows']
                   + rec['dstop_rel_rows'] + rec['sinc_rows'] + rec['sxfail_rows'] + rec['apay_rows']
                   + rec['occ_rows'] + rec['siege_done_rows'] + rec['end_rows'] + rec['stop_rows'])
        gs = [r['g'] for r in all_src if _num(r.get('g'))]
        g_start = o['g'] if o else (min(gs) if gs else None)
        g_end = end_row['g'] if end_row else (max(gs) if gs else g_start)

        force_ids = set()
        for sr in [o, e, st] + rec['phase_rows']:
            if sr:
                force_ids.update(logdata.arm_ids(sr.get('arm')))
        for dr in rec['dstop_rel_rows']:
            aid_u = _ent_id(dr.get('a'))
            if aid_u is not None:
                force_ids.add(aid_u)
        for orow in rec['occ_rows']:
            for uid in (orow.get('occ') or ()):
                iv = _int(uid)
                if iv is not None and iv > 0:
                    force_ids.add(iv)

        phases = []
        if o and _int(o.get('ph')) is not None:
            phases.append(_int(o['ph']))
        for p in rec['phase_rows']:
            pv = _int(p.get('to')) if p.get('to') is not None else _int(p.get('ph'))
            if pv is not None:
                phases.append(pv)
        if end_row and _int(end_row.get('ph')) is not None:
            phases.append(_int(end_row['ph']))
        max_phase = max(phases) if phases else None

        sfire_prs = [r['pr'] for r in rec['sfire_rows'] if _num(r.get('pr'))]
        max_pr = max(sfire_prs) if sfire_prs else None
        apay_prs = [r['pr'] for r in rec['apay_rows'] if _num(r.get('pr'))]
        if apay_prs:
            max_pr = max(apay_prs) if max_pr is None else max(max_pr, max(apay_prs))
        rel_prs = [r['pr'] for r in rec['release_rows'] if _num(r.get('pr'))]
        if rel_prs:
            max_pr = max(rel_prs) if max_pr is None else max(max_pr, max(rel_prs))
        occ_prs = []
        occ_states = []
        occ_contested = False
        occ_occupied = False
        for orow in rec['occ_rows']:
            opr = orow.get('pr%') if _num(orow.get('pr%')) and orow['pr%'] >= 0 else (
                orow.get('pr') if _num(orow.get('pr')) and orow['pr'] >= 0 else None
            )
            if opr is not None:
                occ_prs.append(float(opr))
            ost = orow.get('st') or orow.get('state')
            pwhy = orow.get('pwhy') or orow.get('why')
            dur = orow.get('dur') if _num(orow.get('dur')) and orow['dur'] >= 0 else None
            o_ids = [int(x) for x in (orow.get('occ') or ()) if _num(x) and int(x) > 0]
            c_ids = [int(x) for x in (orow.get('con') or ()) if _num(x) and int(x) > 0]
            if pwhy == 'contested' or c_ids:
                occ_contested = True
            if ost in ('advancing', 'paused', 'restarted') or o_ids:
                occ_occupied = True
            occ_states.append({
                'g': orow['g'], 'state': ost, 'pwhy': pwhy, 'pr': opr, 'dur': dur,
                'sa': orow.get('sa'), 'occ': o_ids, 'con': c_ids,
                'hb': bool(orow.get('hb')), 'line': _line(orow),
            })
        if occ_prs:
            max_pr = max(occ_prs) if max_pr is None else max(max_pr, max(occ_prs))

        sfire_contested = any(bool(r.get('ct')) for r in rec['sfire_rows']) or occ_contested
        sfire_occupied = any(bool(r.get('od')) or (_num(r.get('oc')) and r['oc'] > 0) for r in rec['sfire_rows']) or occ_occupied
        sfire_ns = [_int(r.get('n')) for r in rec['sfire_rows'] if _int(r.get('n')) is not None]
        sfire_ocs = [_int(r.get('oc')) for r in rec['sfire_rows'] if _int(r.get('oc')) is not None]
        sfire_dns = [_int(r.get('dn')) for r in rec['sfire_rows'] if _int(r.get('dn')) is not None]
        sfire_cvs = [float(r['cv']) for r in rec['sfire_rows'] if _num(r.get('cv'))]
        sfire_mb = any(bool(r.get('mb')) for r in rec['sfire_rows'])

        # sdmg summary: explicitly distinguish self harm (ah - ah0) from target life (tl - tl0)
        sdmg_summary = None
        if rec['sdmg_rows']:
            ah_deltas = [r['ah'] - r['ah0'] for r in rec['sdmg_rows'] if _num(r.get('ah')) and _num(r.get('ah0'))]
            tl_deltas = [r['tl'] - r['tl0'] for r in rec['sdmg_rows'] if _num(r.get('tl')) and _num(r.get('tl0'))]
            sdmg_summary = {
                'samples': len(rec['sdmg_rows']),
                'self_hp_delta_min': min(ah_deltas) if ah_deltas else None,
                'target_life_delta_min': min(tl_deltas) if tl_deltas else None,
                'proves_unit_hit': False,
            }

        # Authority payments / refunds
        au_paid = sum(float(r['ref']) for r in rec['apay_rows'] if r.get('why') == 'paid' and _num(r.get('ref')))
        au_refunded = sum(float(r['ref']) for r in rec['apay_rows'] if r.get('why') == 'retreat' and _num(r.get('ref')))

        # Release tracking (exact released army IDs + nearby check at sinc cancellation)
        released_ids = sorted({_ent_id(r.get('a')) for r in rec['dstop_rel_rows'] if _ent_id(r.get('a')) is not None})
        release_info = None
        if rec['release_rows'] or released_ids:
            rel_n = sum(_int(r.get('n')) or 0 for r in rec['release_rows']) or len(released_ids)
            rel_of = max((_int(r.get('of')) or 0 for r in rec['release_rows']), default=None)
            if not rel_of and rec['dstop_rel_rows']:
                rel_of = max((_int(r.get('n')) or 0 for r in rec['dstop_rel_rows']), default=None)
            rel_g = min(r['g'] for r in (rec['release_rows'] + rec['dstop_rel_rows']))
            release_info = {
                'g': rel_g,
                'released_n': rel_n,
                'of_n': rel_of,
                'pr': max(rel_prs) if rel_prs else None,
                'army_ids': released_ids,
                'lines': _lines([_line(r) for r in rec['release_rows'] + rec['dstop_rel_rows']]),
            }

        stop_rc = st.get('rc') if st else None
        if not stop_rc and rec['sinc_rows']:
            stop_rc = 'sinc'
        sinc_info = None
        if rec['sinc_rows']:
            sr_last = rec['sinc_rows'][-1]
            sinc_info = {
                'g': sr_last['g'], 'raw': sr_last.get('raw'), 'fc': sr_last.get('fc'),
                'n': _int(sr_last.get('n')), 'line': _line(sr_last),
            }

        # Nearby released soldiers at sinc cancel (strictly checking exact released_ids via micro!)
        nearby_released = []
        if release_info and released_ids and (stop_rc == 'sinc' or sinc_info) and g_end is not None:
            tinfo = _ent_info(tgt) or eidx.meta.get(tid) or {}
            tx, ty = tinfo.get('x'), tinfo.get('y')
            for uid in released_ids:
                for ag, aln, asrc, ax, ay, ato in eidx.alive_obs.get(uid, ()):
                    if asrc != 'micro':
                        continue
                    if abs(ag - g_end) <= NEARBY_RELEASE_S:
                        d = _dist(tx, ty, ax, ay)
                        if d is None or d <= NEARBY_RELEASE_DIST:
                            nearby_released.append({
                                'id': uid,
                                'kind': (eidx.meta.get(uid) or {}).get('k'),
                                'to': ato,
                                'dist': round(d, 1) if d is not None else None,
                                'g': ag,
                                'line': aln,
                            })
                            break

        attr = attr_by_oid.get((session, oid))
        outcome_why = (end_row or {}).get('why') or 'open'
        if rec['siege_done_rows'] and outcome_why == 'open':
            outcome_why = 'Success'
        reached_action = bool(
            (max_phase is not None and max_phase >= 5)
            or rec['sact_rows']
            or sfire_occupied
            or (max_pr is not None and max_pr > 0)
            or bool(rec['occ_rows'])
        )

        # Target owner at order start vs order end
        o_tgt = o.get('tgt') if o and isinstance(o.get('tgt'), dict) else {}
        e_tgt = end_row.get('tgt') if end_row and isinstance(end_row.get('tgt'), dict) else {}
        start_owner = o_tgt.get('o') if 'o' in o_tgt else (tgt.get('o') if isinstance(tgt, dict) else None)
        end_owner = e_tgt.get('o') if 'o' in e_tgt else start_owner

        attempts.append({
            'attempt_id': f'oid:{session}:{oid}',
            'path': 'order',
            'oid': oid,
            'aid': rec['aid'],
            'cid': rec['cid'],
            'actor': rec['f'],
            'target_id': tid,
            'target_name': (tgt.get('p') or tgt.get('k')) if isinstance(tgt, dict) else None,
            'target_kind': tgt.get('k') if isinstance(tgt, dict) else None,
            'is_main_base': sfire_mb or (tgt.get('k') in MAIN_BASE_KINDS if isinstance(tgt, dict) else False),
            'objective': rec['sa'] or rec['act'] or 'Military',
            'starting_owner': start_owner,
            'ending_owner': end_owner,
            'g_start': g_start,
            'g_end': g_end,
            'elapsed_s': round(g_end - g_start, 1) if (g_start is not None and g_end is not None) else None,
            'outcome': outcome_why,
            'reached_action': reached_action,
            'max_phase': max_phase,
            'n_start': _int(o.get('n')) if o else None,
            'n_end': _int(end_row.get('n')) if end_row else None,
            'force_ids': sorted(force_ids),
            'sfire': {
                'samples': len(rec['sfire_rows']),
                'missing': len(rec['sfire_rows']) == 0,
                'max_pr': max_pr,
                'occupied': sfire_occupied,
                'contested': sfire_contested,
                'min_n': min(sfire_ns) if sfire_ns else None,
                'max_n': max(sfire_ns) if sfire_ns else None,
                'max_oc': max(sfire_ocs) if sfire_ocs else None,
                'max_dn': max(sfire_dns) if sfire_dns else None,
                'max_cv': max(sfire_cvs) if sfire_cvs else None,
                'proves_unit_hit': False,
            },
            'sdmg': sdmg_summary,
            'authority_paid': au_paid if au_paid > 0 else None,
            'authority_refunded': au_refunded if au_refunded > 0 else None,
            'release': release_info,
            'nearby_released_at_cancel': nearby_released,
            'sinc': sinc_info,
            'stop_rc': stop_rc,
            'stop_src': attr['stop_src'] if attr else (st.get('src') if st else None),
            'observed_cause': attr['observed_cause'] if attr else None,
            'possible_interference': attr['possible_interference'] if attr else [],
            'occ_states': occ_states,
            'siege_done': [{'g': r['g'], 'sa': r.get('sa') or r.get('act'), 'f': r.get('f'), 'rk': r.get('rk'),
                            'o0': r.get('o0'), 'o1': r.get('o1'), 'reward': r.get('reward'), 'line': _line(r)}
                           for r in rec['siege_done_rows']],
            'source_lines': _lines([_line(r) for r in all_src],
                                   attr['lines'] if attr else [],
                                   [u['line'] for u in nearby_released]),
        })

    # Rejected launches: sfc/sfca with pass==False (or unlinked) that never turned into an order
    rej_seq = 0
    for (fac, aid), srows in sorted(sfc_by_aid.items()):
        if (fac, aid) in used_aids:
            continue
        r0 = srows[0]
        tgt = r0.get('tgt')
        tid = _ent_id(tgt)
        if tid is None:
            continue
        rej_seq += 1
        jrows = joins_by_aid.get((fac, aid), [])
        attempts.append({
            'attempt_id': f'sfc:{session}:{fac}:{aid}',
            'path': 'order',
            'stage': 'rejected_launch',
            'oid': None,
            'aid': aid,
            'cid': _int(r0.get('cid')),
            'actor': fac,
            'target_id': tid,
            'target_name': tgt.get('p') or tgt.get('k'),
            'target_kind': tgt.get('k'),
            'is_main_base': tgt.get('k') in MAIN_BASE_KINDS,
            'objective': r0.get('k') or 'Siege',
            'starting_owner': tgt.get('o'),
            'ending_owner': tgt.get('o'),
            'g_start': r0['g'],
            'g_end': srows[-1]['g'],
            'elapsed_s': round(srows[-1]['g'] - r0['g'], 1),
            'outcome': 'rejected' if r0.get('pass') is False else 'no_order',
            'reached_action': False,
            'max_phase': None,
            'n_start': _int(r0.get('n')),
            'n_end': _int(srows[-1].get('n')),
            'force_ids': [],
            'sfc_detail': {'fc': r0.get('fc'), 'bar': r0.get('bar'), 'ours': r0.get('ours'),
                           'theirs': r0.get('theirs'), 'pass': r0.get('pass')},
            'sfire': {'samples': 0, 'missing': True, 'max_pr': None, 'occupied': False, 'contested': False,
                      'proves_unit_hit': False},
            'source_lines': _lines([_line(r) for r in srows + jrows]),
        })
    for r0 in unlinked_sfc:
        tgt = r0.get('tgt')
        tid = _ent_id(tgt)
        if tid is None or not r0.get('f'):
            continue
        # If pass is True on an older log without `aid`, attach to a co-timed order on the same (f, tid) instead of creating a phantom attempt
        if r0.get('pass') is True:
            matched_ord = [rec for rf, rtid, g0, g1, rec in inflight
                           if rf == r0['f'] and rtid == tid and abs(g0 - r0['g']) <= 2.0]
            if len(matched_ord) == 1:
                matched_ord[0]['sfc_rows'].append(r0)
                continue
            continue  # passing forecast without an order link is not a rejected launch
        rej_seq += 1
        attempts.append({
            'attempt_id': f'sfc:{session}:{r0["f"]}:u{rej_seq}',
            'path': 'order',
            'stage': 'rejected_launch',
            'oid': None, 'aid': None, 'cid': None,
            'actor': r0['f'], 'target_id': tid,
            'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
            'is_main_base': tgt.get('k') in MAIN_BASE_KINDS,
            'objective': r0.get('k') or 'Siege',
            'starting_owner': tgt.get('o'), 'ending_owner': tgt.get('o'),
            'g_start': r0['g'], 'g_end': r0['g'], 'elapsed_s': 0.0,
            'outcome': 'rejected' if r0.get('pass') is False else 'no_order',
            'reached_action': False, 'max_phase': None, 'n_start': _int(r0.get('n')), 'n_end': _int(r0.get('n')),
            'force_ids': [],
            'sfc_detail': {'fc': r0.get('fc'), 'bar': r0.get('bar'), 'ours': r0.get('ours'),
                           'theirs': r0.get('theirs'), 'pass': r0.get('pass')},
            'sfire': {'samples': 0, 'missing': True, 'max_pr': None, 'occupied': False, 'contested': False,
                      'proves_unit_hit': False},
            'source_lines': _lines(_line(r0)),
        })

    return attempts, unmatched_sfire


# ---- Other paths reconstruction (orderless / campaign / peaceful / focus / strike / direct) ----------------------

def _reconstruct_other_paths(rows, session, eidx):
    """Reconstruct non-order attempts and selector refusals without ever manufacturing an order or merging by proximity."""
    attempts = []
    refusals = []  # selector refusals that may stand alone as zero-attempt openings
    seq_counter = Counter()

    def next_id(prefix, fac, tid):
        seq_counter[(prefix, fac, tid)] += 1
        return f'{prefix}:{session}:{fac}:{tid}:{seq_counter[(prefix, fac, tid)]}'

    # 1. Campaign foothold direct captures & fallbacks (footgo / footcap / footsg / footann / footalt / footx / cmode / vstrike)
    camp_groups = {}   # (fac, tid, gen_key) -> accumulator
    pending_footann_fail = {}  # (fac, tid) -> row
    vstrike_refs = defaultdict(list)  # (fac, tid) -> [rows]
    footx_by_fg = defaultdict(list)   # (fac, round_g) -> [rows]
    base_waves = {}    # (fac, tid) -> accumulator

    # 2. Peaceful annex (pstart / pannex)
    peaceful_by_ft = {}  # (fac, tid) -> accumulator

    # 3. Group focus (fgrp / fhit)
    active_fgrp = {}     # (fac, tid) -> accumulator

    # 4. Strike
    active_strike = {}   # (fac, tid) -> accumulator

    # 5. Direct ArmyFight calls (dact k=='ArmyFight' with explicit tgt.id)
    direct_fight = {}    # (fac, tid) -> list of grouped attempt dicts

    # Coverage counters
    dact_owned_total = 0
    dact_owned_no_result = 0
    dact_bldg_no_result = 0
    footalt_omitted_action = 0
    fgrp_gone_count = 0

    for r in rows:
        k = r.get('e')
        g = r.get('g')
        ln = _line(r)
        f = r.get('f')
        if not f or not _num(g):
            continue

        if k == 'bcamp':
            act = r.get('act')
            tgt = r.get('tgt')
            tid = _ent_id(tgt)
            if tid is None:
                continue
            gen = _int(r.get('cid')) if _int(r.get('cid')) is not None else _int(r.get('vd'))
            is_mb = tgt.get('k') in MAIN_BASE_KINDS

            if is_mb and act in ('state', 'phase', 'bcp', 'muster', 'press', 'wave'):
                bw = base_waves.get((f, tid))
                if bw is None:
                    bw = {
                        'attempt_id': next_id('base', f, tid), 'path': 'base_wave', 'actor': f,
                        'target_id': tid, 'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                        'is_main_base': True, 'objective': 'EliminateBase',
                        'starting_owner': tgt.get('o') or r.get('tf'), 'ending_owner': tgt.get('o') or r.get('tf'),
                        'g_start': g, 'g_end': g, 'cid': gen, 'max_phase': _int(r.get('ph')),
                        'wave_lines': [], 'direct': False, 'force_ids': set(), 'lines': [],
                    }
                    base_waves[(f, tid)] = bw
                bw['g_end'] = max(bw['g_end'], g)
                ph = _int(r.get('to')) if act == 'phase' else _int(r.get('ph'))
                if ph is not None:
                    bw['max_phase'] = ph if bw['max_phase'] is None else max(bw['max_phase'], ph)
                # raze.py emits one wave row per departure. Phase 2 includes gathering and
                # bcp samples the base repeatedly, even before anyone has left the ring.
                if act == 'wave':
                    bw['wave_lines'].append(ln)
                bw['lines'].append(ln)
                continue

            if act in ('footgo', 'footcap', 'footsg', 'footann', 'footalt'):
                key = (f, tid, gen)
                cg = camp_groups.get(key)
                # Close previous campaign group on same (f, tid, gen) if target owner changed
                if cg is not None and cg.get('starting_owner') != tgt.get('o') and act == 'footgo':
                    attempts.append(_finalize_camp_group(cg))
                    cg = None
                if cg is None and act in ('footgo', 'footann', 'footalt'):
                    cg = {
                        'attempt_id': next_id('camp', f, tid), 'path': 'campaign', 'actor': f,
                        'target_id': tid, 'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                        'is_main_base': is_mb, 'objective': 'Annex',
                        'starting_owner': tgt.get('o'), 'ending_owner': tgt.get('o'),
                        'g_start': g, 'g_end': g, 'cid': gen, 'acts': [], 'footann_results': [],
                        'footalt_results': [], 'fallback_action': None, 'fallback_action_omitted': False,
                        'lines': [],
                    }
                    camp_groups[key] = cg
                if cg is not None:
                    cg['g_end'] = max(cg['g_end'], g)
                    cg['acts'].append(act)
                    cg['lines'].append(ln)
                    if act == 'footann':
                        res = r.get('r')
                        cg['footann_results'].append({'g': g, 'r': res, 'line': ln})
                        if res != 'Success':
                            pending_footann_fail[(f, tid)] = (g, res, ln)
                    elif act == 'footalt':
                        res = r.get('r')
                        alt_act = r.get('sa') or r.get('k')
                        alt_ok = r.get('ok')
                        succeeded = (alt_ok is True) or (alt_ok is None and res == 'Success')
                        cg['footalt_results'].append({'g': g, 'r': res, 'action': alt_act, 'ok': alt_ok, 'line': ln})
                        if alt_act:
                            if succeeded:
                                cg['fallback_action'] = alt_act
                                cg['objective'] = alt_act
                                cg['fallback_action_omitted'] = False
                        elif succeeded:
                            cg['fallback_action'] = 'unknown'
                            cg['fallback_action_omitted'] = True
                            footalt_omitted_action += 1
                        prev_fail = pending_footann_fail.pop((f, tid), None)
                        if prev_fail and abs(g - prev_fail[0]) <= 5.0:
                            cg['footann_refusal'] = {'g': prev_fail[0], 'r': prev_fail[1], 'line': prev_fail[2]}
                continue

            if act in ('vstrike', 'cmode'):
                vstrike_refs[(f, tid)].append(r)
                continue

            if act == 'footx':
                footx_by_fg[(f, round(g))].append(r)
                vstrike_refs[(f, tid)].append(r)
                continue

        elif k in ('pstart', 'pannex'):
            tgt = r.get('tgt')
            tid = _ent_id(tgt)
            if tid is None:
                continue
            if k == 'pannex' and r.get('r') not in (None, 'Success'):
                refusals.append({
                    'path': 'peaceful', 'actor': f, 'target_id': tid,
                    'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                    'starting_owner': tgt.get('o'), 'objective': 'Annex',
                    'g': g, 'reason': str(r.get('r')), 'line': ln,
                })
                continue
            pa = peaceful_by_ft.get((f, tid))
            if pa is None or g - pa['g_end'] > RETRY_GAP_S:
                if pa is not None:
                    attempts.append(_finalize_peaceful(pa))
                pa = {
                    'attempt_id': next_id('peace', f, tid), 'path': 'peaceful', 'actor': f,
                    'target_id': tid, 'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                    'is_main_base': False, 'objective': 'Annex', 'starting_owner': tgt.get('o'),
                    'ending_owner': tgt.get('o'), 'g_start': g, 'g_end': g,
                    'cost_au': r.get('cost') if _num(r.get('cost')) else None,
                    'cost_inf': r.get('ic') if _num(r.get('ic')) else None,
                    'days': r.get('days') if _num(r.get('days')) else None,
                    'outcome': 'Success' if (k == 'pannex' and r.get('r') == 'Success') else 'started',
                    'lines': [ln],
                }
                peaceful_by_ft[(f, tid)] = pa
            else:
                pa['g_end'] = max(pa['g_end'], g)
                pa['lines'].append(ln)
                if k == 'pannex' and r.get('r') == 'Success':
                    pa['outcome'] = 'Success'

        elif k == 'raid':
            tgt = r.get('tgt')
            tid = _ent_id(tgt)
            if tid is None:
                continue
            if r.get('act') == 'start':
                obj = 'Liberate' if r.get('lib') else 'Pillage'
                attempts.append({
                    'attempt_id': next_id('raid', f, tid), 'path': 'raid', 'actor': f,
                    'target_id': tid, 'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                    'is_main_base': False, 'objective': obj, 'starting_owner': tgt.get('o'),
                    'ending_owner': tgt.get('o'), 'g_start': g, 'g_end': g, 'elapsed_s': 0.0,
                    'outcome': 'started' if r.get('ok', True) else 'refused', 'reached_action': False,
                    'n_start': _int(r.get('n')), 'n_end': _int(r.get('n')), 'force_ids': [],
                    'source_lines': [ln],
                })
            elif r.get('act') in ('skip', 'refuse'):
                ref = {
                    'path': 'raid', 'actor': f, 'target_id': tid,
                    'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                    'starting_owner': tgt.get('o'), 'objective': 'Pillage',
                    'g': g, 'reason': str(r.get('why') or r.get('act')), 'line': ln,
                }
                if r.get('arw') is not None:
                    ref['army_why'] = str(r.get('arw'))
                if r.get('sw') is not None:
                    ref['sup_why'] = str(r.get('sw'))
                refusals.append(ref)

        elif k == 'strat' and r.get('act') == 'rej':
            tgt = r.get('tgt')
            tid = _ent_id(tgt)
            if tid is None:
                continue
            refusals.append({
                'path': 'strat_selector', 'actor': f, 'target_id': tid,
                'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                'starting_owner': tgt.get('o'), 'objective': str(r.get('sa') or 'any'),
                'g': g, 'reason': str(r.get('why') or 'rej'), 'clear': str(r.get('clr') or 'none'),
                'committed_pw': r.get('pm') if _num(r.get('pm')) else None,
                'timely_pw': r.get('pt') if _num(r.get('pt')) else None,
                'defender_cover': r.get('dc') if _num(r.get('dc')) else None,
                'their_pw': r.get('th') if _num(r.get('th')) else None,
                'line': ln,
            })

        elif k == 'hunt':
            tgt = r.get('tgt')
            tid = _ent_id(tgt)
            if tid is None:
                continue
            if r.get('act') == 'start':
                attempts.append({
                    'attempt_id': next_id('hunt', f, tid), 'path': 'hunt', 'actor': f,
                    'target_id': tid, 'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                    'is_main_base': False, 'objective': 'Kill', 'starting_owner': tgt.get('o'),
                    'ending_owner': tgt.get('o'), 'g_start': g, 'g_end': g, 'elapsed_s': 0.0,
                    'outcome': 'started' if r.get('ok', True) else 'refused', 'reached_action': False,
                    'n_start': _int(r.get('n')), 'n_end': _int(r.get('n')), 'force_ids': [],
                    'source_lines': [ln],
                })
            elif r.get('act') == 'nogo':
                refusals.append({
                    'path': 'hunt', 'actor': f, 'target_id': tid,
                    'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                    'starting_owner': tgt.get('o'), 'objective': 'Kill',
                    'g': g, 'reason': str(r.get('why') or 'nogo'), 'line': ln,
                })

        elif k == 'strike':
            en = r.get('en')
            tid = _ent_id(en)
            if tid is None:
                continue
            act = r.get('act')
            aid_u = _ent_id(r.get('a'))
            st_rec = active_strike.get((f, tid))
            if act == 'start':
                if st_rec is not None:
                    attempts.append(_finalize_strike(st_rec))
                st_rec = {
                    'attempt_id': next_id('strike', f, tid), 'path': 'strike', 'actor': f,
                    'target_id': tid, 'target_name': en.get('p') or en.get('k'), 'target_kind': en.get('k'),
                    'is_main_base': False, 'objective': 'Kill', 'starting_owner': en.get('o'),
                    'ending_owner': en.get('o'), 'g_start': g, 'g_end': g,
                    'n_start': _int(r.get('n')), 'force_ids': {aid_u} if aid_u is not None else set(),
                    'why': r.get('why'), 'outcome': 'started', 'disappearance_kind': None, 'lines': [ln],
                }
                active_strike[(f, tid)] = st_rec
            elif st_rec is not None:
                st_rec['g_end'] = max(st_rec['g_end'], g)
                st_rec['lines'].append(ln)
                if aid_u is not None:
                    st_rec['force_ids'].add(aid_u)
                if act == 'done':
                    # Separate strike `done` from confirmed death!
                    st_rec['outcome'] = 'strike_done'
                    st_rec['disappearance_kind'] = 'strike_done'
                    attempts.append(_finalize_strike(active_strike.pop((f, tid))))
                elif act in ('stop', 'abort', 'cancel'):
                    st_rec['outcome'] = 'Cancel'
                    attempts.append(_finalize_strike(active_strike.pop((f, tid))))

        elif k == 'fgrp':
            tgt = r.get('tgt')
            tid = _ent_id(tgt)
            if tid is None:
                continue
            act = r.get('act')
            m_info = _ent_info(r.get('M'))
            m_ref = {'id': m_info['id'], 'name': m_info['p'] or m_info['k'], 'kind': m_info['k']} if m_info else None
            fg = active_fgrp.get((f, tid))
            if act == 'set' or fg is None:
                if fg is not None and act == 'set':
                    attempts.append(_finalize_fgrp(fg))
                fg = {
                    'attempt_id': next_id('fgrp', f, tid), 'path': 'focus', 'actor': f,
                    'target_id': tid, 'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                    'is_main_base': False, 'objective': 'Kill', 'starting_owner': tgt.get('o'),
                    'ending_owner': tgt.get('o'), 'parent_structure': m_ref,
                    'g_start': g, 'g_end': g, 'n_start': _int(r.get('n')), 'na': _int(r.get('na')),
                    'why': r.get('why'), 'ttk': r.get('ttk'), 'hits': [], 'outcome': 'active',
                    'disappearance_kind': None, 'lines': [ln],
                }
                active_fgrp[(f, tid)] = fg
            else:
                fg['g_end'] = max(fg['g_end'], g)
                fg['lines'].append(ln)
                if m_ref and not fg['parent_structure']:
                    fg['parent_structure'] = m_ref
            if act == 'end':
                why = r.get('why')
                fg['outcome'] = f'fgrp_end:{why}' if why else 'fgrp_end'
                if why == 'gone':
                    fg['disappearance_kind'] = 'fgrp_gone'
                    fgrp_gone_count += 1
                attempts.append(_finalize_fgrp(active_fgrp.pop((f, tid))))

        elif k == 'fhit':
            tgt = r.get('tgt')
            tid = _ent_id(tgt)
            if tid is None:
                continue
            fg = active_fgrp.get((f, tid))
            if fg is not None:
                fg['g_end'] = max(fg['g_end'], g)
                fg['hits'].append({'g': g, 'tf': r.get('tf'), 'dl': r.get('dl'), 'line': ln})
                fg['lines'].append(ln)

        elif k == 'dact' and r.get('k') == 'ArmyFight':
            tgt = r.get('tgt')
            tid = _ent_id(tgt)
            if tid is None:
                continue
            t_owner = tgt.get('o')
            t_kind = tgt.get('k')
            t_type = _classify_target_type(t_kind)
            res_val = r.get('result') if r.get('result') is not None else r.get('r')
            has_res = res_val is not None
            if t_owner is not None:
                dact_owned_total += 1
                if not has_res:
                    dact_owned_no_result += 1
                    if t_type == 'Building':
                        dact_bldg_no_result += 1
            aid_u = _ent_id(r.get('a'))

            # If targeting a main base, fold into base_waves if active or start direct base wave
            if t_type == 'MainBase':
                bw = base_waves.get((f, tid))
                if bw is None:
                    bw = {
                        'attempt_id': next_id('base', f, tid), 'path': 'base_wave', 'actor': f,
                        'target_id': tid, 'target_name': tgt.get('p') or t_kind, 'target_kind': t_kind,
                        'is_main_base': True, 'objective': 'EliminateBase',
                        'starting_owner': t_owner, 'ending_owner': t_owner,
                        'g_start': g, 'g_end': g, 'cid': None, 'max_phase': None,
                        'wave_lines': [], 'direct': False, 'force_ids': set(), 'lines': [],
                    }
                    base_waves[(f, tid)] = bw
                bw['g_end'] = max(bw['g_end'], g)
                if res_val == 'Success':
                    bw['direct'] = True
                if aid_u is not None:
                    bw['force_ids'].add(aid_u)
                bw['lines'].append(ln)
                continue

            # Group consecutive ArmyFight calls on the exact same (f, tid) within DIRECT_GROUP_GAP_S
            lst = direct_fight.setdefault((f, tid), [])
            if lst and g - lst[-1]['g_end'] <= DIRECT_GROUP_GAP_S and lst[-1]['starting_owner'] == t_owner:
                da = lst[-1]
                da['g_end'] = max(da['g_end'], g)
                da['call_count'] += 1
                if has_res:
                    da['calls_with_result'] += 1
                    da['results'].append(res_val)
                if aid_u is not None:
                    da['force_ids'].add(aid_u)
                da['lines'].append(ln)
            else:
                obj = 'DestroyBuilding' if t_type == 'Building' else 'Kill'
                lst.append({
                    'attempt_id': next_id('dact', f, tid), 'path': 'direct_attack', 'actor': f,
                    'target_id': tid, 'target_name': tgt.get('p') or t_kind, 'target_kind': t_kind,
                    'target_type': t_type, 'is_main_base': False, 'objective': obj,
                    'starting_owner': t_owner, 'ending_owner': t_owner,
                    'g_start': g, 'g_end': g, 'call_count': 1,
                    'calls_with_result': 1 if has_res else 0,
                    'results': [res_val] if has_res else [],
                    'force_ids': {aid_u} if aid_u is not None else set(),
                    'lines': [ln],
                })

    # Finalize open accumulators
    for cg in camp_groups.values():
        attempts.append(_finalize_camp_group(cg))
    for bw in base_waves.values():
        attempts.append({
            'attempt_id': bw['attempt_id'], 'path': 'base_wave', 'actor': bw['actor'],
            'target_id': bw['target_id'], 'target_name': bw['target_name'], 'target_kind': bw['target_kind'],
            'is_main_base': True, 'objective': 'EliminateBase',
            'starting_owner': bw['starting_owner'], 'ending_owner': bw['ending_owner'],
            'g_start': bw['g_start'], 'g_end': bw['g_end'],
            'elapsed_s': round(bw['g_end'] - bw['g_start'], 1),
            'cid': bw['cid'], 'max_phase': bw['max_phase'], 'wave_go_count': len(bw['wave_lines']),
            'wave_lines': _lines(bw['wave_lines']),
            'outcome': 'active', 'reached_action': bool(bw['wave_lines']) or bw['direct'],
            'force_ids': sorted(bw['force_ids']), 'source_lines': _lines(bw['lines']),
        })
    for pa in peaceful_by_ft.values():
        attempts.append(_finalize_peaceful(pa))
    for fg in active_fgrp.values():
        attempts.append(_finalize_fgrp(fg))
    for st_rec in active_strike.values():
        attempts.append(_finalize_strike(st_rec))
    for lst in direct_fight.values():
        for da in lst:
            attempts.append({
                'attempt_id': da['attempt_id'], 'path': 'direct_attack', 'actor': da['actor'],
                'target_id': da['target_id'], 'target_name': da['target_name'], 'target_kind': da['target_kind'],
                'target_type': da['target_type'], 'is_main_base': False, 'objective': da['objective'],
                'starting_owner': da['starting_owner'], 'ending_owner': da['ending_owner'],
                'g_start': da['g_start'], 'g_end': da['g_end'],
                'elapsed_s': round(da['g_end'] - da['g_start'], 1),
                'call_count': da['call_count'], 'calls_with_result': da['calls_with_result'],
                'result_known': da['calls_with_result'] > 0,
                'outcome': 'unknown' if da['calls_with_result'] == 0 else str(da['results'][-1]),
                'reached_action': False,
                'force_ids': sorted(da['force_ids']),
                'source_lines': _lines(da['lines']),
            })

    # Summarize vstrike/cmode + footx refusal bottlenecks (never claiming target was exposed!)
    for (fac, tid), vrows in vstrike_refs.items():
        fx = [r for r in vrows if r.get('act') == 'footx']
        vs = [r for r in vrows if r.get('act') in ('vstrike', 'cmode')]
        if not fx and not vs:
            continue
        r0 = (vs or fx)[0]
        tgt = r0.get('tgt') or {}
        # Pair nearby footx rows for same faction if not directly on tid
        matched_fx = list(fx)
        if not matched_fx:
            for r in vs:
                matched_fx.extend(footx_by_fg.get((fac, round(r['g'])), ()))
        if matched_fx:
            fx0 = matched_fx[0]
            refusals.append({
                'path': 'campaign_selector', 'actor': fac, 'target_id': tid,
                'target_name': tgt.get('p') or tgt.get('k'), 'target_kind': tgt.get('k'),
                'starting_owner': tgt.get('o'), 'objective': 'Siege',
                'g': r0['g'], 'g_end': (vs or fx)[-1]['g'],
                'vstrike_samples': len(vs), 'footx_samples': len(matched_fx),
                'nc': _int(fx0.get('nc')), 'np': _int(fx0.get('np')), 'ncost': _int(fx0.get('ncost')),
                'pb': fx0.get('pb'), 'pn': fx0.get('pn'),
                'reason': 'power_rejection' if (_int(fx0.get('np')) or 0) > 0 else (
                    'cost_rejection' if (_int(fx0.get('ncost')) or 0) > 0 else 'selector_refusal'),
                'note': 'footx records highest available power (pb) and lowest required power (pn) independently across candidates; ratio need not describe this village',
                'lines': _lines([_line(r) for r in (vs[:3] + matched_fx[:3])]),
            })

    cov = {
        'dact_owned_total': dact_owned_total,
        'dact_owned_no_result': dact_owned_no_result,
        'dact_bldg_no_result': dact_bldg_no_result,
        'footalt_omitted_action': footalt_omitted_action,
        'fgrp_gone_count': fgrp_gone_count,
    }
    return attempts, refusals, cov


def _finalize_camp_group(cg):
    outcome = 'started'
    if cg['footalt_results']:
        outcome = str(cg['footalt_results'][-1]['r'])
    elif cg['footann_results']:
        outcome = str(cg['footann_results'][-1]['r'])
    return {
        'attempt_id': cg['attempt_id'], 'path': 'campaign', 'actor': cg['actor'],
        'target_id': cg['target_id'], 'target_name': cg['target_name'], 'target_kind': cg['target_kind'],
        'is_main_base': cg['is_main_base'], 'objective': cg['objective'],
        'starting_owner': cg['starting_owner'], 'ending_owner': cg['ending_owner'],
        'g_start': cg['g_start'], 'g_end': cg['g_end'],
        'elapsed_s': round(cg['g_end'] - cg['g_start'], 1),
        'cid': cg['cid'], 'acts': list(cg['acts']),
        'footann_results': cg['footann_results'], 'footalt_results': cg['footalt_results'],
        'footann_refusal': cg.get('footann_refusal'),
        'fallback_action': cg['fallback_action'],
        'fallback_action_omitted': cg['fallback_action_omitted'],
        'outcome': outcome, 'reached_action': bool(cg['footann_results'] or cg['footalt_results']),
        'force_ids': [], 'source_lines': _lines(cg['lines']),
    }


def _finalize_peaceful(pa):
    return {
        'attempt_id': pa['attempt_id'], 'path': 'peaceful', 'actor': pa['actor'],
        'target_id': pa['target_id'], 'target_name': pa['target_name'], 'target_kind': pa['target_kind'],
        'is_main_base': False, 'objective': 'Annex',
        'starting_owner': pa['starting_owner'], 'ending_owner': pa['ending_owner'],
        'g_start': pa['g_start'], 'g_end': pa['g_end'],
        'elapsed_s': round(pa['g_end'] - pa['g_start'], 1),
        'authority_paid': pa['cost_au'], 'influence_paid': pa['cost_inf'], 'days': pa['days'],
        'outcome': pa['outcome'], 'reached_action': True, 'force_ids': [],
        'source_lines': _lines(pa['lines']),
    }


def _finalize_fgrp(fg):
    first_hit = fg['hits'][0] if fg['hits'] else None
    return {
        'attempt_id': fg['attempt_id'], 'path': 'focus', 'actor': fg['actor'],
        'target_id': fg['target_id'], 'target_name': fg['target_name'], 'target_kind': fg['target_kind'],
        'target_type': 'Unit', 'is_main_base': False, 'objective': 'Kill',
        'starting_owner': fg['starting_owner'], 'ending_owner': fg['ending_owner'],
        'parent_structure': fg['parent_structure'],
        'g_start': fg['g_start'], 'g_end': fg['g_end'],
        'elapsed_s': round(fg['g_end'] - fg['g_start'], 1),
        'n_start': fg['n_start'], 'na': fg['na'], 'why': fg['why'],
        'hits': len(fg['hits']),
        'time_to_first_hit_s': round(first_hit['g'] - fg['g_start'], 1) if first_hit else None,
        'outcome': fg['outcome'], 'disappearance_kind': fg['disappearance_kind'],
        'reached_action': len(fg['hits']) > 0, 'force_ids': [],
        'source_lines': _lines(fg['lines']),
    }


def _finalize_strike(st_rec):
    return {
        'attempt_id': st_rec['attempt_id'], 'path': 'strike', 'actor': st_rec['actor'],
        'target_id': st_rec['target_id'], 'target_name': st_rec['target_name'], 'target_kind': st_rec['target_kind'],
        'target_type': 'Unit', 'is_main_base': False, 'objective': 'Kill',
        'starting_owner': st_rec['starting_owner'], 'ending_owner': st_rec['ending_owner'],
        'g_start': st_rec['g_start'], 'g_end': st_rec['g_end'],
        'elapsed_s': round(st_rec['g_end'] - st_rec['g_start'], 1),
        'n_start': st_rec['n_start'], 'why': st_rec['why'],
        'outcome': st_rec['outcome'], 'disappearance_kind': st_rec['disappearance_kind'],
        'reached_action': st_rec['outcome'] == 'strike_done',
        'force_ids': sorted(st_rec['force_ids']),
        'source_lines': _lines(st_rec['lines']),
    }


# ---- Opening grouping & global deduplicated outcome construction -------------------------------------------------

def _outcome_class_for(att, eidx):
    tid = att['target_id']
    meta = eidx.meta.get(tid) or {}
    t_type = att.get('target_type') or meta.get('type') or _classify_target_type(att.get('target_kind'), mb=att.get('is_main_base', False))
    obj = att.get('objective') or ''
    if t_type == 'MainBase' or att.get('is_main_base') or obj in ('EliminateBase', 'Raze'):
        return 'base_elim', 'MainBase' if t_type == 'MainBase' or att.get('is_main_base') else t_type
    if t_type == 'Building' or obj == 'DestroyBuilding':
        return 'building', 'Building'
    if t_type == 'Unit' or att['path'] in ('focus', 'strike', 'hunt') or obj == 'Kill':
        return 'unit_fight', 'Unit'
    if obj in ('Liberate', 'Pillage', 'PillageSietch', 'Dismantle') or att.get('fallback_action_omitted'):
        return 'liberate', t_type
    return 'annex', t_type


def _intended_effect(outcome_class, obj):
    if outcome_class == 'annex':
        return 'owner_becomes_actor'
    if outcome_class == 'liberate':
        return 'pillage_reward' if obj == 'Pillage' else ('unknown_fallback' if obj == 'unknown' else 'owner_loses_control_to_neutral')
    if outcome_class == 'unit_fight':
        return 'target_removed'
    if outcome_class == 'building':
        return 'building_destroyed'
    return 'base_destroyed_or_eliminated'


def _opening_type(outcome_class, att_list, start_owner, owner_changed, actor):
    if outcome_class == 'annex':
        if any(a['path'] == 'peaceful' for a in att_list):
            return 'annex_peaceful'
        if start_owner is None and owner_changed:
            return 'annex_changed_owner'
        if start_owner is None:
            return 'annex_neutral'
        return 'annex_hostile'
    if outcome_class == 'liberate':
        if any(a.get('objective') == 'Pillage' for a in att_list):
            return 'pillage_hostile' if start_owner not in (None, actor) else 'pillage_neutral'
        return 'liberate_hostile' if start_owner not in (None, actor) else 'liberate_other'
    if outcome_class == 'unit_fight':
        paths = {a['path'] for a in att_list}
        if 'focus' in paths:
            return 'unit_focus'
        if 'strike' in paths:
            return 'unit_strike'
        if 'hunt' in paths:
            return 'unit_hunt'
        return 'unit_direct'
    if outcome_class == 'building':
        return 'building_attack'
    return 'base_push'


def _build_openings_and_outcomes(attempts, refusals, eidx, session, archive_hash, ai_off, day_s, cut_g):
    """Group attempts into openings per (actor, target_id, history, outcome_class) and deduplicate global outcomes."""
    # Sort attempts chronologically
    attempts_sorted = sorted(attempts, key=lambda a: (a['g_start'] if _num(a.get('g_start')) else 0.0, a['attempt_id']))

    # Track per (actor, target_id) opening sequence
    seq_by_at = Counter()
    openings = []
    # Active opening bucket per (actor, target_id, history_id, outcome_class)
    active = {}

    for att in attempts_sorted:
        actor = att['actor']
        tid = att['target_id']
        g0 = att['g_start']
        oc, t_type = _outcome_class_for(att, eidx)
        hist = eidx.history_at(tid, g0, att.get('starting_owner'))
        h_id = hist['history_id']
        prev_h_id = hist['prev_history_id']
        key = (actor, tid, h_id, oc)

        op = active.get(key)
        # Keep retries within one opening until target history changes, previous attempt succeeded, or long idle gap
        if op is not None:
            prev_succeeded = any(a.get('outcome') == 'Success' for a in op['attempts'])
            gap = (g0 - op['g_end']) if (_num(g0) and _num(op['g_end'])) else 0.0
            if prev_succeeded or gap > RETRY_GAP_S:
                op = None

        if op is None:
            seq_by_at[(actor, tid)] += 1
            oseq = seq_by_at[(actor, tid)]
            meta = eidx.meta.get(tid) or {}
            start_owner = att.get('starting_owner')
            if start_owner is None and hist.get('owner') is not None and att['path'] != 'order':
                start_owner = hist['owner']
            op = {
                'opening_key': f'{archive_hash[:12]}:s{session}:{actor}:{tid}:{oseq}',
                'archive_hash': archive_hash,
                'session': session,
                'actor': actor,
                'target_id': tid,
                'opening_seq': oseq,
                'history_id': h_id,
                'prev_history_id': prev_h_id,
                'target_name': att.get('target_name') or meta.get('p') or meta.get('k') or f'#{tid}',
                'target_kind': att.get('target_kind') or meta.get('k'),
                'target_type': t_type,
                'outcome_class': oc,
                'starting_owner': start_owner,
                'ending_owner': att.get('ending_owner', start_owner),
                'owner_changed_during_opening': False,
                'parent_structure': att.get('parent_structure') or meta.get('parent'),
                'force_ids': set(att.get('force_ids') or ()),
                'objective': att.get('objective'),
                'intended_effect': _intended_effect(oc, att.get('objective')),
                'g_start': g0,
                'g_end': att.get('g_end', g0),
                'attempts': [att],
                'refusals': [],
                'source_lines': list(att.get('source_lines') or ()),
            }
            openings.append(op)
            active[key] = op
        else:
            op['attempts'].append(att)
            if _num(att.get('g_end')):
                op['g_end'] = max(op['g_end'], att['g_end']) if _num(op['g_end']) else att['g_end']
            op['force_ids'].update(att.get('force_ids') or ())
            op['source_lines'].extend(att.get('source_lines') or ())
            if att.get('parent_structure') and not op['parent_structure']:
                op['parent_structure'] = att['parent_structure']
            if att.get('ending_owner') is not None:
                op['ending_owner'] = att['ending_owner']
            if op['objective'] in (None, 'Siege', 'Military') and att.get('objective'):
                op['objective'] = att['objective']

    # Attach selector refusals to matching openings or create zero-attempt openings (e.g. Gur-nun vstrike/footx)
    for ref in refusals:
        actor = ref['actor']
        tid = ref['target_id']
        g = ref['g']
        matched = None
        for op in openings:
            if op['actor'] == actor and op['target_id'] == tid and _num(op['g_start']) and _num(op['g_end']):
                if op['g_start'] - 60.0 <= g <= op['g_end'] + 60.0:
                    matched = op
                    break
        if matched is not None:
            matched['refusals'].append(ref)
            matched['source_lines'].extend(ref.get('lines') or ([ref['line']] if ref.get('line') else []))
        elif ref['path'] == 'campaign_selector':
            # Zero-attempt opening showing selector bottleneck (e.g., vstrike + footx)
            seq_by_at[(actor, tid)] += 1
            oseq = seq_by_at[(actor, tid)]
            hist = eidx.history_at(tid, g, ref.get('starting_owner'))
            meta = eidx.meta.get(tid) or {}
            openings.append({
                'opening_key': f'{archive_hash[:12]}:s{session}:{actor}:{tid}:{oseq}',
                'archive_hash': archive_hash,
                'session': session,
                'actor': actor,
                'target_id': tid,
                'opening_seq': oseq,
                'history_id': hist['history_id'],
                'prev_history_id': hist['prev_history_id'],
                'target_name': ref.get('target_name') or meta.get('p') or meta.get('k') or f'#{tid}',
                'target_kind': ref.get('target_kind') or meta.get('k'),
                'target_type': _classify_target_type(ref.get('target_kind') or meta.get('k')),
                'outcome_class': 'liberate' if ref.get('starting_owner') not in (None, actor) else 'annex',
                'starting_owner': ref.get('starting_owner'),
                'ending_owner': ref.get('starting_owner'),
                'owner_changed_during_opening': False,
                'parent_structure': meta.get('parent'),
                'force_ids': set(),
                'objective': ref.get('objective') or 'Siege',
                'intended_effect': 'selector_refusal_no_dispatch',
                'g_start': g,
                'g_end': ref.get('g_end', g),
                'attempts': [],
                'refusals': [ref],
                'source_lines': list(ref.get('lines') or ()),
            })

    # Global deduplicated outcomes dictionary
    global_outcomes = {}  # outcome_id -> dict

    def register_outcome(oid_key, template, contributor, extra_lines=()):
        out = global_outcomes.get(oid_key)
        if out is None:
            out = dict(template, outcome_id=oid_key, contributors=[])
            global_outcomes[oid_key] = out
        if contributor and contributor not in out['contributors']:
            out['contributors'].append(contributor)
            out['contributors'].sort()
        out['source_lines'] = _lines(out.get('source_lines', ()), extra_lines)
        return oid_key

    # Precompute next opening start per (target_id) so an earlier opening never steals a later opening's transfer
    starts_by_tid = defaultdict(list)
    for op in openings:
        if _num(op.get('g_start')):
            starts_by_tid[op['target_id']].append((op['g_start'], op['actor'], op['opening_key']))
    for lst in starts_by_tid.values():
        lst.sort(key=lambda x: x[0])

    # Finalize measures and outcomes for every opening across all 5 outcome classes
    for op in openings:
        actor = op['actor']
        tid = op['target_id']
        oc = op['outcome_class']
        g0 = op['g_start']
        g1 = op['g_end']
        start_o = op['starting_owner']
        atts = op['attempts']

        op['force_ids'] = sorted(op['force_ids'])
        op['ai_off_overlap'] = _ai_off_overlaps(ai_off, actor, g0, g1)

        # Check ownership transitions during and after opening
        trans_after = eidx.owner_transitions_after(tid, g0) if _num(g0) else []
        # Bound transfer attribution window: cancelled/rejected/zero-attempt openings cannot claim a transfer much later;
        # dispatched direct/peaceful/Success attempts allow up to 360s observation lag (bounded before actor's next opening).
        has_live_dispatch = any(
            a.get('outcome') in ('Success', 'started', 'open', 'active')
            and a.get('stage') != 'rejected_launch'
            for a in atts
        )
        tail_s = 360.0 if has_live_dispatch else 5.0
        next_same_actor_g = next(
            (ng for ng, nact, nok in starts_by_tid.get(tid, ())
             if nact == actor and nok != op['opening_key'] and _num(g1) and ng > g1 + 1e-6),
            None,
        )
        attr_hi = (g1 + tail_s) if _num(g1) else float('inf')
        if next_same_actor_g is not None:
            attr_hi = min(attr_hi, next_same_actor_g)
        trans_window = [t for t in trans_after if t['first_new_g'] <= attr_hi + 1e-6]

        end_o_obs = eidx.owner_at_or_before(tid, g1) if _num(g1) else None
        if end_o_obs is not None:
            op['ending_owner'] = end_o_obs[2]
        if start_o is None and op['ending_owner'] not in (None, actor):
            op['owner_changed_during_opening'] = True
        elif start_o is not None and op['ending_owner'] not in (start_o, actor, None):
            op['owner_changed_during_opening'] = True

        op['opening_type'] = _opening_type(oc, atts, start_o, op['owner_changed_during_opening'], actor)
        op['outcome_id'] = None

        if oc == 'annex':
            op['measures'], op['outcome_id'] = _measure_annex(op, eidx, trans_window, trans_after, register_outcome, day_s, cut_g)
        elif oc == 'liberate':
            op['measures'], op['outcome_id'] = _measure_liberate(op, eidx, trans_window, trans_after, register_outcome, cut_g)
        elif oc == 'unit_fight':
            op['measures'], op['outcome_id'] = _measure_unit_fight(op, eidx, register_outcome)
        elif oc == 'building':
            op['measures'], op['outcome_id'] = _measure_building(op, eidx, register_outcome)
        else:
            op['measures'], op['outcome_id'] = _measure_base_elim(op, eidx, register_outcome)

        op['source_lines'] = _lines(op['source_lines'], op['measures'].get('evidence_lines', ()))

    # Also register any unlinked global `elim` events (so elimination is always tracked once globally)
    for fac, elist in eidx.elims.items():
        if not elist:
            continue
        e0 = elist[0]
        key = f'elim:{session}:{fac}'
        if key not in global_outcomes:
            global_outcomes[key] = {
                'outcome_id': key, 'outcome_class': 'base_elim', 'transition_kind': 'elimination',
                'target_id': None, 'target_name': fac, 'target_type': 'Faction',
                'from_owner': fac, 'to_owner': None, 'status': 'confirmed',
                'elimination_reason': e0['v'], 'contributors': [], 'beneficiary': None,
                'final_blow': None,
                'interval': {'last_old_g': e0['g'], 'last_old_line': e0['line'],
                             'first_new_g': e0['g'], 'first_new_line': e0['line'], 'exact': True},
                'source_lines': _lines(e0['line']),
            }

    return openings, list(global_outcomes.values())


def _retention_check(eidx, tid, actor, transfer_g, horizon_s, cut_g):
    """Check whether actor still holds `tid` at transfer_g + horizon_s without fabricating permanent control."""
    target_g = transfer_g + horizon_s
    if cut_g is not None and target_g > cut_g + 1e-6:
        return 'unknown'
    obs_after = eidx.owner_obs_after(tid, transfer_g)
    if not obs_after:
        return 'unknown'
    # If an observation between transfer_g and target_g already shows loss of ownership -> False
    for og, _, owner, _, _ in obs_after:
        if og <= target_g + 1e-6 and owner != actor:
            return False
    # To confirm True, we need an observation AT OR AFTER target_g showing actor still owns it (with no loss before it)
    for og, _, owner, _, _ in obs_after:
        if og >= target_g - 1e-6:
            return True if owner == actor else False
    return 'unknown'


def _measure_annex(op, eidx, trans_window, trans_after, register_outcome, day_s, cut_g):
    actor = op['actor']
    tid = op['target_id']
    atts = op['attempts']
    g0 = op['g_start']

    # Find transfer to actor within this opening's attribution window (never stealing a much later opening's capture)
    gain_tr = next((t for t in trans_window if t['to_owner'] == actor), None)
    # Also check direct confirmation on `end`/`sdone`/`siege_done` (including orderless captures confirmed by `sdone`)
    g1 = op['g_end']
    sdone_hits = [
        sd for sd in eidx.siege_dones.get(tid, ())
        if sd.get('sa') == 'Annex' and sd.get('f') == actor
        and _num(g0) and g0 - 1.0 <= sd['g'] <= (g1 + 360.0 if _num(g1) else float('inf'))
    ]
    end_conf = bool(sdone_hits) or any(
        (a.get('outcome') == 'Success' and a.get('ending_owner') == actor)
        or any(sd.get('sa') == 'Annex' for sd in a.get('siege_done') or ())
        for a in atts
    )
    owner_became_actor = gain_tr is not None or end_conf
    transfer_g = gain_tr['first_new_g'] if gain_tr else (
        sdone_hits[0]['g'] if sdone_hits else next(
            (a['g_end'] for a in atts if a.get('outcome') == 'Success' and a.get('ending_owner') == actor), None
        )
    )

    retaken_tr = None
    if transfer_g is not None:
        retaken_tr = next((t for t in trans_after if t['first_new_g'] > transfer_g + 1e-6 and t['to_owner'] != actor), None)

    held_1d = _retention_check(eidx, tid, actor, transfer_g, 1 * day_s, cut_g) if transfer_g is not None else 'unknown'
    held_6d = _retention_check(eidx, tid, actor, transfer_g, 6 * day_s, cut_g) if transfer_g is not None else 'unknown'

    time_held_s = None
    censored_hold = False
    if transfer_g is not None:
        if retaken_tr is not None:
            time_held_s = round(retaken_tr['first_new_g'] - transfer_g, 1)
        elif cut_g is not None:
            # Only report observed hold up to last observation confirming actor, marked censored
            last_actor_obs = [o for o in eidx.owner_obs_after(tid, transfer_g) if o[2] == actor]
            if last_actor_obs:
                time_held_s = round(max(o[0] for o in last_actor_obs) - transfer_g, 1)
                censored_hold = True

    sfire_samples = sum((a.get('sfire') or {}).get('samples', 0) for a in atts)
    prs = [(a.get('sfire') or {}).get('max_pr') for a in atts if (a.get('sfire') or {}).get('max_pr') is not None]
    max_pr = max(prs) if prs else None
    aborted = [a for a in atts if a.get('outcome') in ('Cancel', 'rejected')]
    lost_prs = [(a.get('sfire') or {}).get('max_pr') for a in aborted
                if (a.get('sfire') or {}).get('max_pr') is not None and (a.get('sfire') or {}).get('max_pr') > 0]
    au_paid = sum(a['authority_paid'] for a in atts if _num(a.get('authority_paid')))
    au_ref = sum(a['authority_refunded'] for a in atts if _num(a.get('authority_refunded')))
    # Check deadline cut short (e.g. direct footann Success without transfer before match cut)
    footann_ok = any(any(r.get('r') == 'Success' for r in a.get('footann_results') or ()) for a in atts)
    cut_short = bool(
        not owner_became_actor
        and (footann_ok or any(a.get('outcome') == 'open' for a in atts))
        and cut_g is not None and _num(op['g_end']) and (cut_g - op['g_end']) <= 180.0
    )

    subtype = op['opening_type'].replace('annex_', '')
    ev_lines = []
    outcome_id = None
    if gain_tr is not None:
        ev_lines.extend([gain_tr['last_old_line'], gain_tr['first_new_line']])
        ok_key = f'owner:{op["session"]}:{tid}:{gain_tr["from_owner"]}->{gain_tr["to_owner"]}@{int(gain_tr["first_new_g"])}'
        outcome_id = register_outcome(ok_key, {
            'outcome_class': 'annex', 'transition_kind': 'owner_change',
            'target_id': tid, 'target_name': op['target_name'], 'target_type': op['target_type'],
            'from_owner': gain_tr['from_owner'], 'to_owner': gain_tr['to_owner'],
            'status': 'confirmed', 'beneficiary': actor, 'final_blow': None,
            'interval': {k: gain_tr[k] for k in ('last_old_g', 'last_old_line', 'first_new_g', 'first_new_line', 'exact')},
            'source_lines': _lines(gain_tr['last_old_line'], gain_tr['first_new_line']),
        }, actor, op['source_lines'])
    elif end_conf and transfer_g is not None:
        ok_key = f'owner:{op["session"]}:{tid}:{op["starting_owner"]}->{actor}@{int(transfer_g)}'
        outcome_id = register_outcome(ok_key, {
            'outcome_class': 'annex', 'transition_kind': 'owner_change',
            'target_id': tid, 'target_name': op['target_name'], 'target_type': op['target_type'],
            'from_owner': op['starting_owner'], 'to_owner': actor,
            'status': 'confirmed', 'beneficiary': actor, 'final_blow': None,
            'interval': {'last_old_g': g0, 'last_old_line': None, 'first_new_g': transfer_g, 'first_new_line': None, 'exact': False},
            'source_lines': _lines(op['source_lines']),
        }, actor, op['source_lines'])

    if retaken_tr is not None:
        ev_lines.extend([retaken_tr['last_old_line'], retaken_tr['first_new_line']])

    return {
        'annex_subtype': subtype,
        'attempts_total': len(atts),
        'aborted_attempts': len(aborted),
        'reached_action': any(a.get('reached_action') for a in atts),
        'occupied_observed': any((a.get('sfire') or {}).get('occupied') for a in atts),
        'contested_observed': any((a.get('sfire') or {}).get('contested') for a in atts),
        'sfire_samples': sfire_samples,
        'stage_unknown_no_sfire': bool(atts and sfire_samples == 0 and any(a['path'] == 'order' and a.get('oid') is not None for a in atts)),
        'max_pr': max_pr,
        'lost_pr': max(lost_prs) if lost_prs else None,
        'authority_paid': au_paid if au_paid > 0 else None,
        'authority_refunded': au_ref if au_ref > 0 else None,
        'owner_became_actor': owner_became_actor,
        'transfer_interval': ({k: gain_tr[k] for k in ('last_old_g', 'last_old_line', 'first_new_g', 'first_new_line', 'exact')}
                              if gain_tr else None),
        'held_at_1d': held_1d,
        'held_at_6d': held_6d,
        'time_held_s': time_held_s,
        'hold_censored': censored_hold,
        'retaken_by': retaken_tr['to_owner'] if retaken_tr else None,
        'retaken_interval': ({k: retaken_tr[k] for k in ('last_old_g', 'last_old_line', 'first_new_g', 'first_new_line', 'exact')}
                             if retaken_tr else None),
        'cut_short_before_transfer': cut_short,
        'evidence_lines': _lines(ev_lines),
    }, outcome_id


def _measure_liberate(op, eidx, trans_window, trans_after, register_outcome, cut_g):
    actor = op['actor']
    tid = op['target_id']
    atts = op['attempts']
    start_o = op['starting_owner']
    is_pillage = op['opening_type'].startswith('pillage')

    # Liberate verifies former owner lost control and neutral appeared within this opening's attribution window
    neutral_tr = next((t for t in trans_window if t['to_owner'] is None and (start_o is None or t['from_owner'] == start_o)), None)
    if neutral_tr is None and not is_pillage:
        neutral_tr = next((t for t in trans_window if t['to_owner'] is None), None)
    g0, g1 = op['g_start'], op['g_end']
    sdone_lib = [
        sd for sd in eidx.siege_dones.get(tid, ())
        if sd.get('sa') == 'Liberate' and sd.get('f') == actor
        and _num(g0) and g0 - 1.0 <= sd['g'] <= (g1 + 360.0 if _num(g1) else float('inf'))
    ]
    end_neutral = bool(sdone_lib) or any(
        a.get('outcome') == 'Success' and a.get('objective') == 'Liberate' and a.get('ending_owner') is None
        for a in atts
    )
    neutral_observed = (neutral_tr is not None or end_neutral) and not is_pillage
    neutral_g = neutral_tr['first_new_g'] if neutral_tr else (
        sdone_lib[0]['g'] if sdone_lib else next(
            (a['g_end'] for a in atts if a.get('outcome') == 'Success' and a.get('ending_owner') is None), None
        )
    )

    next_owner_tr = None
    if neutral_g is not None:
        next_owner_tr = next((t for t in trans_after if t['first_new_g'] > neutral_g + 1e-6 and t['to_owner'] is not None), None)

    returned_to_old = bool(next_owner_tr and start_o and next_owner_tr['to_owner'] == start_o)
    third_party = next_owner_tr['to_owner'] if (next_owner_tr and next_owner_tr['to_owner'] not in (start_o, None)) else None
    denial_s = None
    if neutral_g is not None and next_owner_tr is not None:
        denial_s = round(next_owner_tr['first_new_g'] - neutral_g, 1)

    sfire_samples = sum((a.get('sfire') or {}).get('samples', 0) for a in atts)
    prs = [(a.get('sfire') or {}).get('max_pr') for a in atts if (a.get('sfire') or {}).get('max_pr') is not None]
    max_pr = max(prs) if prs else None
    aborted = [a for a in atts if a.get('outcome') in ('Cancel', 'rejected')]
    lost_prs = [(a.get('sfire') or {}).get('max_pr') for a in aborted
                if (a.get('sfire') or {}).get('max_pr') is not None and (a.get('sfire') or {}).get('max_pr') > 0]
    fallback_omitted = any(a.get('fallback_action_omitted') for a in atts)

    ev_lines = []
    outcome_id = None
    if neutral_tr is not None and not fallback_omitted:
        ev_lines.extend([neutral_tr['last_old_line'], neutral_tr['first_new_line']])
        ok_key = f'owner:{op["session"]}:{tid}:{neutral_tr["from_owner"]}->None@{int(neutral_tr["first_new_g"])}'
        outcome_id = register_outcome(ok_key, {
            'outcome_class': 'liberate', 'transition_kind': 'owner_change',
            'target_id': tid, 'target_name': op['target_name'], 'target_type': op['target_type'],
            'from_owner': neutral_tr['from_owner'], 'to_owner': None,
            'status': 'confirmed', 'beneficiary': actor, 'final_blow': None,
            'interval': {k: neutral_tr[k] for k in ('last_old_g', 'last_old_line', 'first_new_g', 'first_new_line', 'exact')},
            'source_lines': _lines(neutral_tr['last_old_line'], neutral_tr['first_new_line']),
        }, actor, op['source_lines'])
    elif end_neutral and neutral_g is not None and not fallback_omitted:
        ok_key = f'owner:{op["session"]}:{tid}:{start_o}->None@{int(neutral_g)}'
        outcome_id = register_outcome(ok_key, {
            'outcome_class': 'liberate', 'transition_kind': 'owner_change',
            'target_id': tid, 'target_name': op['target_name'], 'target_type': op['target_type'],
            'from_owner': start_o, 'to_owner': None,
            'status': 'confirmed', 'beneficiary': actor, 'final_blow': None,
            'interval': {'last_old_g': op['g_start'], 'last_old_line': None, 'first_new_g': neutral_g, 'first_new_line': None, 'exact': False},
            'source_lines': _lines(op['source_lines']),
        }, actor, op['source_lines'])

    if next_owner_tr is not None:
        ev_lines.extend([next_owner_tr['last_old_line'], next_owner_tr['first_new_line']])

    return {
        'is_pillage': is_pillage,
        'attempts_total': len(atts),
        'aborted_attempts': len(aborted),
        'reached_action': any(a.get('reached_action') for a in atts),
        'contested_observed': any((a.get('sfire') or {}).get('contested') for a in atts),
        'sfire_samples': sfire_samples,
        'stage_unknown_no_sfire': bool(atts and sfire_samples == 0 and any(a['path'] == 'order' and a.get('oid') is not None for a in atts)),
        'max_pr': max_pr,
        'lost_pr': max(lost_prs) if lost_prs else None,
        'former_owner_lost_control': neutral_observed if not fallback_omitted else 'unknown',
        'neutral_observed': neutral_observed,
        'neutral_interval': ({k: neutral_tr[k] for k in ('last_old_g', 'last_old_line', 'first_new_g', 'first_new_line', 'exact')}
                             if neutral_tr else None),
        'returned_to_former_owner': returned_to_old,
        'third_party_capture': third_party,
        'denial_duration_s': denial_s,
        'fallback_action_omitted': fallback_omitted,
        'evidence_lines': _lines(ev_lines),
    }, outcome_id


def _measure_unit_fight(op, eidx, register_outcome):
    actor = op['actor']
    tid = op['target_id']
    atts = op['attempts']
    g0 = op['g_start']
    g1 = op['g_end']

    # Confirmed removal ONLY via exact victim ID in `odead` or CF-2 `death_cause`
    death_ev = next((d for d in eidx.deaths.get(tid, ()) if d['g'] >= (g0 or 0) - 2.0), None)
    alive_after = eidx.seen_alive_after(tid, g1) if _num(g1) else None
    dmg_evs = [d for d in eidx.dmg_by_victim.get(tid, ()) if d['g'] >= (g0 or 0) - 2.0]

    # Separate disappearance kinds (`fgrp_gone`, `strike_done`) from confirmed death
    disapp = next((a['disappearance_kind'] for a in atts if a.get('disappearance_kind')), None)
    if death_ev is not None:
        confirmed_removal = True
        removal_g = death_ev['g']
        ci = death_ev.get('ci')
        if death_ev['kind'] in ('edead', 'death_cause'):
            if death_ev.get('killer') and death_ev.get('cause') in ('KilledBy', 'combat', None):
                killer_status = 'confirmed'
                final_blow = death_ev['killer']
            elif death_ev.get('killer'):
                killer_status = 'confirmed'
                final_blow = death_ev['killer']
            else:
                killer_status = f"cause:{death_ev.get('cause') or 'unknown'}"
                final_blow = None
        elif ci is not None and ci > 1:
            killer_status = 'unknown_multi_opponent'
            final_blow = None
        elif ci == 0:
            killer_status = 'unknown_no_opponent'
            final_blow = None
        else:
            killer_status = 'single_opponent_reported'
            final_blow = None
    elif alive_after is not None:
        confirmed_removal = False
        removal_g = None
        killer_status = 'not_removed'
        final_blow = None
    else:
        confirmed_removal = 'unknown'
        removal_g = None
        killer_status = 'unknown'
        final_blow = None

    # Target role: fleeing / blocker / open
    was_fleeing = any(
        isinstance(to, str) and to.startswith('Flee') and abs(ag - (g0 or ag)) <= 10.0
        for ag, _, _, _, _, to in eidx.alive_obs.get(tid, ())
    )
    role = 'fleeing' if was_fleeing else ('blocker' if op.get('parent_structure') else 'open')

    # Time to first damage (from fhit or CF-2 dmg_agg)
    hit_times = [a['time_to_first_hit_s'] for a in atts if _num(a.get('time_to_first_hit_s'))]
    if dmg_evs and _num(g0):
        hit_times.append(round(max(0.0, dmg_evs[0]['g0'] - g0), 1))

    # Friendly confirmed deaths among participating force_ids during the fight
    friendly_deaths = []
    for fid in op['force_ids']:
        fd = next((d for d in eidx.deaths.get(fid, ()) if (g0 or 0) - 2.0 <= d['g'] <= (g1 or float('inf')) + 10.0), None)
        if fd:
            friendly_deaths.append({'id': fid, 'g': fd['g'], 'line': fd['line'], 'kind': fd['kind']})

    ev_lines = []
    outcome_id = None
    if death_ev is not None:
        ev_lines.append(death_ev['line'])
        ok_key = f'unit_death:{op["session"]}:{tid}'
        outcome_id = register_outcome(ok_key, {
            'outcome_class': 'unit_fight', 'transition_kind': 'unit_death',
            'target_id': tid, 'target_name': op['target_name'], 'target_type': 'Unit',
            'from_owner': op['starting_owner'], 'to_owner': None,
            'status': 'confirmed', 'beneficiary': actor,
            'final_blow': final_blow, 'killer_status': killer_status,
            'opponents_count': death_ev.get('ci'),
            'victim_order_id': death_ev.get('oid'),
            'interval': {'last_old_g': g0, 'last_old_line': None,
                         'first_new_g': death_ev['g'], 'first_new_line': death_ev['line'], 'exact': True},
            'source_lines': _lines(death_ev['line']),
        }, actor, op['source_lines'])
    if alive_after is not None:
        ev_lines.append(alive_after['line'])

    return {
        'role': role,
        'attempts_total': len(atts),
        'attackers_count': max((len(op['force_ids']), max((a.get('n_start') or 0 for a in atts), default=0))),
        'time_to_first_damage_s': min(hit_times) if hit_times else None,
        'confirmed_removal': confirmed_removal,
        'disappearance_kind': disapp,
        'seen_alive_after': alive_after,
        'time_to_removal_s': round(removal_g - g0, 1) if (removal_g is not None and _num(g0)) else None,
        'killer_status': killer_status,
        'death_cause': death_ev.get('cause') if death_ev else None,
        'death_assists': death_ev.get('assists') if death_ev else None,
        'death_opponents_count': death_ev.get('ci') if death_ev else None,
        'victim_order_id': death_ev.get('oid') if death_ev else None,
        'odead_partial_coverage': bool(death_ev is None or death_ev['kind'] == 'odead'),
        'friendly_confirmed_deaths': friendly_deaths,
        'evidence_lines': _lines(ev_lines),
    }, outcome_id


def _measure_building(op, eidx, register_outcome):
    actor = op['actor']
    tid = op['target_id']
    atts = op['attempts']
    g0 = op['g_start']

    bdeath = next((d for d in eidx.bldg_deaths.get(tid, ()) if d['g'] >= (g0 or 0) - 2.0), None)
    bdie = next((d for d in eidx.bldg_dies.get(tid, ()) if d['g'] >= (g0 or 0) - 2.0), None)
    dmg_evs = [d for d in eidx.dmg_by_victim.get(tid, ()) if d['g'] >= (g0 or 0) - 2.0]
    calls = sum(a.get('call_count', 1) for a in atts)
    calls_with_res = sum(a.get('calls_with_result', 0) for a in atts)

    states = []
    if bdeath is not None:
        states.append('destroyed')
        outcome_state = 'destroyed'
    elif bdie is not None:
        # `bdead act='die'` alone can be demolition, deficit or cleanup — do not claim combat destruction!
        states.append('removed_cause_unknown')
        outcome_state = 'removed_unconfirmed'
        if bdie.get('parent') and not op['parent_structure']:
            op['parent_structure'] = bdie['parent']
    elif dmg_evs:
        states.append('damaged')
        outcome_state = 'damaged_shutdown_unknown'
    else:
        outcome_state = 'unknown'

    ev_lines = [d['line'] for d in dmg_evs]
    if bdie is not None:
        ev_lines.append(bdie['line'])
    outcome_id = None
    if bdeath is not None:
        ev_lines.append(bdeath['line'])
        if bdeath.get('parent') and not op['parent_structure']:
            op['parent_structure'] = bdeath['parent']
        ok_key = f'bldg_dead:{op["session"]}:{tid}@{int(bdeath["g"])}'
        outcome_id = register_outcome(ok_key, {
            'outcome_class': 'building', 'transition_kind': 'building_destroyed',
            'target_id': tid, 'target_name': op['target_name'], 'target_type': 'Building',
            'from_owner': op['starting_owner'], 'to_owner': None,
            'status': 'confirmed', 'beneficiary': actor, 'final_blow': bdeath.get('src'),
            'interval': {'last_old_g': g0, 'last_old_line': None,
                         'first_new_g': bdeath['g'], 'first_new_line': bdeath['line'], 'exact': True},
            'source_lines': _lines(bdeath['line']),
        }, actor, op['source_lines'])

    return {
        'building_kind': op['target_kind'],
        'attempts_total': len(atts),
        'attack_calls': calls,
        'calls_with_result': calls_with_res,
        'attacker_count': len(op['force_ids']),
        'observed_states': states or ['unknown'],
        'outcome_state': outcome_state,
        'downstream_effect': 'unknown',
        'partial_damage_shutdown_note': 'Outpost_Building_DamagedHealthRatio is 0; partial damage alone cannot prove shutdown',
        'evidence_lines': _lines(ev_lines),
    }, outcome_id


def _measure_base_elim(op, eidx, register_outcome):
    actor = op['actor']
    tid = op['target_id']
    atts = op['attempts']
    g0 = op['g_start']
    target_owner = op['starting_owner']

    hp_rows = [h for h in eidx.base_hp.get(tid, ()) if h[0] >= (g0 or 0) - 5.0]
    first_hp = hp_rows[0][2] if hp_rows else None
    min_hp = min((h[2] for h in hp_rows), default=None)
    last_hp = hp_rows[-1][2] if hp_rows else None
    net_lost = round(first_hp - last_hp, 1) if (first_hp is not None and last_hp is not None) else None

    elim_list = eidx.elims.get(target_owner, ()) if target_owner else ()
    elim_ev = elim_list[0] if elim_list else None
    elim_confirmed = elim_ev is not None
    elim_reason = elim_ev['v'] if elim_ev else None
    base_destroyed = bool(elim_ev and elim_ev['v'] == 'Destroyed')

    ev_lines = [h[1] for h in hp_rows[:4]]
    outcome_id = None
    if elim_ev is not None:
        ev_lines.append(elim_ev['line'])
        ok_key = f'elim:{op["session"]}:{target_owner}'
        outcome_id = register_outcome(ok_key, {
            'outcome_class': 'base_elim', 'transition_kind': 'elimination',
            'target_id': tid, 'target_name': op['target_name'], 'target_type': 'MainBase',
            'from_owner': target_owner, 'to_owner': None,
            'status': 'confirmed', 'elimination_reason': elim_reason,
            'base_destroyed_confirmed': base_destroyed,
            'beneficiary': None, 'final_blow': None,
            'interval': {'last_old_g': hp_rows[-1][0] if hp_rows else g0,
                         'last_old_line': hp_rows[-1][1] if hp_rows else None,
                         'first_new_g': elim_ev['g'], 'first_new_line': elim_ev['line'], 'exact': True},
            'source_lines': _lines(elim_ev['line']),
        }, actor, op['source_lines'])

    return {
        'attempts_total': len(atts),
        'waves': sum(a.get('wave_go_count', 0) for a in atts),
        'wave_lines': _lines(*(a.get('wave_lines', ()) for a in atts)),
        'first_hp': first_hp,
        'min_hp': min_hp,
        'last_hp': last_hp,
        'net_life_lost_pp': net_lost,
        'elimination_confirmed': elim_confirmed,
        'elimination_reason': elim_reason,
        'base_destroyed_confirmed': base_destroyed,
        'post_cut_excluded': True,
        'evidence_lines': _lines(ev_lines),
    }, outcome_id


# ---- Incident detection, comparable successes, and coverage gaps -------------------------------------------------

def _is_successful_opening(op):
    oc = op['outcome_class']
    m = op['measures']
    if oc == 'annex':
        return bool(m.get('owner_became_actor'))
    if oc == 'liberate':
        return bool(m.get('neutral_observed')) and not m.get('fallback_action_omitted')
    if oc == 'unit_fight':
        return m.get('confirmed_removal') is True
    if oc == 'building':
        return m.get('outcome_state') == 'destroyed'
    if oc == 'base_elim':
        return bool(m.get('elimination_confirmed'))
    return False


def _attempt_released_n(att):
    """Return known release count for a tracked order attempt, or None when release data is absent/unsupported."""
    if not isinstance(att, dict):
        return None
    if att.get('path') != 'order' or att.get('oid') is None:
        return None
    if 'release' not in att:
        return None
    rel = att['release']
    if rel is None:
        return 0
    if isinstance(rel, dict):
        return _int(rel.get('released_n'))
    return None


def _attempt_contested(att):
    """Return observed opposition state for an attempt, or None when neither sfire nor occ observed it."""
    if not isinstance(att, dict):
        return None
    sfire = att.get('sfire')
    if not isinstance(sfire, dict):
        return None
    val = sfire.get('contested')
    if not isinstance(val, bool):
        return None
    if sfire.get('missing') and not val and not att.get('occ_states'):
        return None
    return val


def _best_cancel_attempt(atts):
    ord_atts = [a for a in (atts or ()) if isinstance(a, dict) and a.get('path') == 'order' and a.get('oid') is not None]
    cancels = [a for a in ord_atts if a.get('outcome') == 'Cancel']
    if not cancels:
        return None
    return max(cancels, key=lambda a: (
        1 if (a.get('release') and a.get('stop_rc') == 'sinc') else 0,
        (a.get('sfire') or {}).get('max_pr') or -1,
        1 if a.get('reached_action') else 0,
    ))


def _incident_metrics_from_opening(op, inc=None):
    """Recover incident comparison metrics from its opening record (leaving unsupported metrics None)."""
    if not isinstance(op, dict):
        return {}
    atts = op.get('attempts') or []
    m = op.get('measures') or {}
    kind = inc.get('incident_kind') if isinstance(inc, dict) else None
    ids = (inc.get('ids') or {}) if isinstance(inc, dict) else {}

    oid = ids.get('oid')
    if oid is not None:
        att = next((a for a in atts if isinstance(a, dict) and a.get('path') == 'order' and a.get('oid') == oid), None)
        if att is None:
            return {}
        return {
            'max_pr': (att.get('sfire') or {}).get('max_pr'),
            'n_end': att.get('n_end'),
            'contested': _attempt_contested(att),
            'released_n': _attempt_released_n(att),
            'max_dn': (att.get('sfire') or {}).get('max_dn'),
        }

    if kind in (
        'release_then_sinc_retreat',
        'diplomatic_truce_cancel',
        'sinc_retreat_with_unknown_building_outcome',
        'sinc_retreat_hostile',
        'hostile_owner_changed_cancel',
        'hostile_siege_cancel',
    ):
        att = _best_cancel_attempt(atts)
        if att is None:
            return {}
        return {
            'max_pr': (att.get('sfire') or {}).get('max_pr'),
            'n_end': att.get('n_end'),
            'contested': _attempt_contested(att),
            'released_n': _attempt_released_n(att),
            'max_dn': (att.get('sfire') or {}).get('max_dn'),
        }

    if kind == 'fallback_action_omitted' or (kind is None and m.get('fallback_action_omitted')):
        return {'max_pr': None, 'n_end': None, 'contested': None, 'released_n': None, 'max_dn': None}

    if kind == 'capture_cut_short_by_deadline' or (kind is None and m.get('cut_short_before_transfer')):
        ord_atts = [a for a in atts if isinstance(a, dict) and a.get('path') == 'order' and a.get('oid') is not None]
        open_ord = next((a for a in ord_atts if a.get('outcome') == 'open'), ord_atts[0] if ord_atts else None)
        if open_ord is not None:
            cont = _attempt_contested(open_ord)
            rel_n = _attempt_released_n(open_ord)
            max_dn = (open_ord.get('sfire') or {}).get('max_dn')
        else:
            cont = (
                True if m.get('contested_observed') is True
                else (False if m.get('contested_observed') is False and m.get('sfire_samples') else None)
            )
            rel_n = None
            max_dn = None
        return {
            'max_pr': m.get('max_pr'),
            'n_end': None,
            'contested': cont,
            'released_n': rel_n,
            'max_dn': max_dn,
        }

    if kind == 'rejected_hostile_launch':
        aid = ids.get('aid')
        r0 = next(
            (a for a in atts if isinstance(a, dict) and a.get('stage') == 'rejected_launch'
             and (aid is None or a.get('aid') == aid)),
            None,
        )
        if r0 is None:
            r0 = next((a for a in atts if isinstance(a, dict) and a.get('stage') == 'rejected_launch'), None)
        return {'max_pr': None, 'n_end': r0.get('n_start') if r0 else None, 'contested': None, 'released_n': None, 'max_dn': None}

    if kind == 'selector_refusal_bottleneck':
        return {'max_pr': None, 'n_end': None, 'contested': None, 'released_n': None, 'max_dn': None}

    if kind == 'target_survived_after_attack':
        return {'max_pr': None, 'n_end': m.get('attackers_count'), 'contested': None, 'released_n': None, 'max_dn': None}

    if kind == 'building_outcome_unknown':
        return {'max_pr': None, 'n_end': m.get('attacker_count'), 'contested': None, 'released_n': None, 'max_dn': None}

    if kind is None:
        att = _best_cancel_attempt(atts)
        if att is not None:
            return {
                'max_pr': (att.get('sfire') or {}).get('max_pr'),
                'n_end': att.get('n_end'),
                'contested': _attempt_contested(att),
                'released_n': _attempt_released_n(att),
                'max_dn': (att.get('sfire') or {}).get('max_dn'),
            }
        r0 = next((a for a in atts if isinstance(a, dict) and a.get('stage') == 'rejected_launch'), None)
        if r0 is not None:
            return {'max_pr': None, 'n_end': r0.get('n_start'), 'contested': None, 'released_n': None, 'max_dn': None}
        if op.get('outcome_class') == 'unit_fight':
            return {'max_pr': None, 'n_end': m.get('attackers_count'), 'contested': None, 'released_n': None, 'max_dn': None}
        if op.get('outcome_class') == 'building':
            return {'max_pr': None, 'n_end': m.get('attacker_count'), 'contested': None, 'released_n': None, 'max_dn': None}

    return {}


def _incident_from_opening(op, all_openings):
    """Evaluate one opening for a supported consequential incident (returns None if routine / unsupported)."""
    oc = op['outcome_class']
    atts = op['attempts']
    m = op['measures']
    actor = op['actor']
    start_o = op['starting_owner']
    is_hostile = start_o not in (None, actor)

    def _with_metrics(inc):
        inc['_metrics'] = _incident_metrics_from_opening(op, inc)
        return inc

    # 1. Hostile Annex/Liberate order cancelled after progress or via sinc / truce / release-then-sinc
    if oc in ('annex', 'liberate') and (is_hostile or op['opening_type'] == 'annex_changed_owner') and not _is_successful_opening(op):
        best_c = _best_cancel_attempt(atts)
        if best_c is not None:
            pr = (best_c.get('sfire') or {}).get('max_pr')
            ocause = best_c.get('observed_cause') or {}
            rel = best_c.get('release')
            nearby_rel = best_c.get('nearby_released_at_cancel') or []
            stop_rc = best_c.get('stop_rc')
            sinc = best_c.get('sinc')

            # Check if the same force also attacked a building with unknown outcome (Pelesek pattern)
            linked_bldg = [
                b for b in all_openings
                if b['actor'] == actor and b['outcome_class'] == 'building'
                and _num(b['g_start']) and _num(best_c['g_start']) and _num(best_c['g_end'])
                and best_c['g_start'] - 10.0 <= b['g_start'] <= best_c['g_end'] + 10.0
                and (set(b['force_ids']) & set(best_c.get('force_ids') or ()) or b['starting_owner'] == start_o)
            ]

            if rel and stop_rc == 'sinc':
                kind = 'release_then_sinc_retreat'
                priority = (95, pr or 0)
                first_break = (
                    f"Released {rel['released_n']}/{rel.get('of_n') or '?'} armies at {_fmt_g(rel['g'])}"
                    + (f" (pr {rel['pr']:.0f}%)" if _num(rel.get('pr')) else '')
                    + f", then cancelled via sinc at {_fmt_g(best_c['g_end'])}"
                    + (f" (pr {pr:.0f}%)" if _num(pr) else '')
                    + (f" with {best_c.get('n_end')} members" if best_c.get('n_end') is not None else '')
                    + (f"; {len(nearby_rel)} released units still had nearby micro transitions" if nearby_rel else '')
                )
                alt = 'Check which released nearby units could actually clear the contest before changing a retreat threshold.'
                disprove = 'Proof that the released units were committed elsewhere, unable to arrive/contest in time, or that staying would still lose.'
                uncertainty = 'Released soldiers\' availability and the outcome of staying remain unproven.'
            elif ocause.get('kind') == 'diplomatic_truce':
                kind = 'diplomatic_truce_cancel'
                priority = (90 if (pr or 0) > 0 else 60, pr or 0)
                cn = ocause.get('council')
                cn_txt = (f" (DiplomaticCongresses winner {cn['winner']})" if cn else '')
                first_break = (
                    f"Order {best_c['oid']} cancelled via AIOrders.onEvent when War became Peace at {_fmt_g(best_c['g_end'])}"
                    + (f" at pr {pr:.0f}%" if _num(pr) else '') + cn_txt
                )
                alt = 'Check what was known about the ballot or truce timing before committing; fighting through peace would be wrong.'
                disprove = 'Evidence that the truce/ballot was unforeseeable at launch or that earlier pressure gained an independent advantage.'
                uncertainty = 'Individual faction ballot intent is not logged (cnv.w records winning side only).'
            elif stop_rc == 'sinc' and linked_bldg:
                b0 = linked_bldg[0]
                kind = 'sinc_retreat_with_unknown_building_outcome'
                priority = (85 if (pr or 0) > 0 else 62, pr or 0)
                first_break = (
                    f"Order {best_c['oid']} reached " + (f"pr {pr:.0f}%" if _num(pr) else 'unknown progress')
                    + f" and cancelled via sinc at {_fmt_g(best_c['g_end'])}; "
                    + f"{b0['measures']['attack_calls']} attack calls on {b0['target_name']} (#{b0['target_id']}) had unknown outcome"
                )
                alt = 'Check how much building fire actually landed before occupation and which defenders arrived.'
                disprove = 'Confirmed building damage/shutdown and defender arrival timing proving withdrawal saved the force.'
                uncertainty = 'Issued ArmyFight calls against the building lack result/damage telemetry; outcome unknown.'
            elif stop_rc == 'sinc':
                kind = 'sinc_retreat_hostile'
                priority = (75 if (pr or 0) > 0 else 55, pr or 0)
                first_break = (
                    f"Order {best_c['oid']} cancelled via sinc at {_fmt_g(best_c['g_end'])}"
                    + (f" (fc {sinc['fc']:.0f}%, n={sinc['n']})" if sinc and _num(sinc.get('fc')) else '')
                    + (f" after reaching pr {pr:.0f}%" if _num(pr) else ' with no sfire progress sample')
                )
                alt = 'Investigate approach, defender arrival, and incoming-force forecast inputs.'
                disprove = 'Confirmed opposing strength showing the fight was unwinnable or withdrawal preserved a higher-priority defense.'
                uncertainty = ('No matching sfire sample: stage unknown.' if (best_c.get('sfire') or {}).get('missing')
                               else 'Exact incoming defender force composition not fully confirmed.')
            else:
                kind = 'hostile_owner_changed_cancel' if op['opening_type'] == 'annex_changed_owner' else 'hostile_siege_cancel'
                priority = (65 if (pr or 0) > 0 else 45, pr or 0)
                cause_txt = ocause.get('kind') or best_c.get('stop_src') or 'unknown'
                first_break = (
                    f"Order {best_c['oid']} cancelled ({cause_txt}) at {_fmt_g(best_c['g_end'])}"
                    + (f" after pr {pr:.0f}%" if _num(pr) else ' with stage unknown (no sfire)')
                )
                alt = 'Re-evaluate target feasibility and price/owner changes before committing.'
                disprove = 'Evidence that cancellation prevented a worse loss or redirected armies to a higher-value fight.'
                uncertainty = ('No sfire sample recorded.' if (best_c.get('sfire') or {}).get('missing') else 'Causal effect of alternative action unproven offline.')

            cost = {}
            if m.get('lost_pr') is not None:
                cost['lost_pr'] = m['lost_pr']
            if m.get('authority_paid'):
                cost['authority_paid'] = m['authority_paid']
            if m.get('authority_refunded'):
                cost['authority_refunded'] = m['authority_refunded']
            if best_c.get('elapsed_s') is not None:
                cost['elapsed_s'] = best_c['elapsed_s']

            src_lines = _lines(op['source_lines'], *(b['source_lines'] for b in linked_bldg))
            return _with_metrics({
                'incident_kind': kind,
                'priority': priority,
                'archive_hash': op['archive_hash'],
                'session': op['session'],
                'faction': actor,
                'opening_key': op['opening_key'],
                'opening_type': op['opening_type'],
                'outcome_class': oc,
                'interval': {'g0': op['g_start'], 'g1': op['g_end']},
                'ids': {
                    'target_id': op['target_id'], 'target_name': op['target_name'],
                    'oid': best_c.get('oid'), 'aid': best_c.get('aid'),
                    'force_ids': op['force_ids'],
                    'released_ids': rel['army_ids'] if rel else [],
                    'nearby_released_ids': [u['id'] for u in nearby_rel],
                    'linked_building_ids': [b['target_id'] for b in linked_bldg],
                },
                'objective': op['objective'],
                'first_supported_break': first_break,
                'alternative': alt,
                'observed_effect': 'cancelled_no_transfer',
                'cost': cost,
                'uncertainty': uncertainty,
                'what_would_disprove': disprove,
                'source_lines': src_lines,
            })

        # Campaign fallback omitted or cut short before transfer
        if m.get('fallback_action_omitted'):
            return _with_metrics({
                'incident_kind': 'fallback_action_omitted',
                'priority': (50, 0),
                'archive_hash': op['archive_hash'], 'session': op['session'], 'faction': actor,
                'opening_key': op['opening_key'], 'opening_type': op['opening_type'], 'outcome_class': oc,
                'interval': {'g0': op['g_start'], 'g1': op['g_end']},
                'ids': {'target_id': op['target_id'], 'target_name': op['target_name'], 'force_ids': op['force_ids']},
                'objective': op['objective'],
                'first_supported_break': f"footann refused and footalt succeeded at {_fmt_g(op['g_end'])} without logging which action ran",
                'alternative': 'Emit the chosen fallback action and refusal reason at the footalt call site.',
                'observed_effect': 'neutral_later_unattributed' if m.get('neutral_observed') else 'unknown',
                'cost': {},
                'uncertainty': 'Cannot attribute the fallback to Liberate vs Pillage without the action field.',
                'what_would_disprove': 'Explicit siege completion event naming the action.',
                'source_lines': op['source_lines'],
            })

        if m.get('cut_short_before_transfer'):
            return _with_metrics({
                'incident_kind': 'capture_cut_short_by_deadline',
                'priority': (55, 0),
                'archive_hash': op['archive_hash'], 'session': op['session'], 'faction': actor,
                'opening_key': op['opening_key'], 'opening_type': op['opening_type'], 'outcome_class': oc,
                'interval': {'g0': op['g_start'], 'g1': op['g_end']},
                'ids': {'target_id': op['target_id'], 'target_name': op['target_name'], 'force_ids': op['force_ids']},
                'objective': op['objective'],
                'first_supported_break': f"Capture started at {_fmt_g(op['g_start'])} with insufficient time before match end; transfer never observed",
                'alternative': 'Check remaining race deadline before committing to a long Annex action.',
                'observed_effect': 'cut_short_before_transfer',
                'cost': {},
                'uncertainty': 'Earlier occupation benefit or interrupted transfer cannot be observed after cut.',
                'what_would_disprove': 'Observed ownership transfer before the match ended.',
                'source_lines': op['source_lines'],
            })

        # Rejected launch on hostile target
        if any(a.get('stage') == 'rejected_launch' for a in atts):
            r0 = next(a for a in atts if a.get('stage') == 'rejected_launch')
            return _with_metrics({
                'incident_kind': 'rejected_hostile_launch',
                'priority': (35, 0),
                'archive_hash': op['archive_hash'], 'session': op['session'], 'faction': actor,
                'opening_key': op['opening_key'], 'opening_type': op['opening_type'], 'outcome_class': oc,
                'interval': {'g0': op['g_start'], 'g1': op['g_end']},
                'ids': {'target_id': op['target_id'], 'target_name': op['target_name'], 'aid': r0.get('aid'), 'force_ids': []},
                'objective': op['objective'],
                'first_supported_break': f"Forecast rejected launch ({op['objective']} on {op['target_name']}) at {_fmt_g(r0['g_start'])}",
                'alternative': 'Compare forecast inputs (ours vs theirs) with actual reachable forces.',
                'observed_effect': 'no_order_launched',
                'cost': {},
                'uncertainty': 'Whether a stronger detachment could have succeeded is unproven offline.',
                'what_would_disprove': 'Observed defender strength confirming the attack would have failed.',
                'source_lines': op['source_lines'],
            })

        # Selector refusal bottleneck (vstrike + footx without dispatch)
        if not atts and op['refusals']:
            rf = op['refusals'][0]
            return _with_metrics({
                'incident_kind': 'selector_refusal_bottleneck',
                'priority': (30, 0),
                'archive_hash': op['archive_hash'], 'session': op['session'], 'faction': actor,
                'opening_key': op['opening_key'], 'opening_type': op['opening_type'], 'outcome_class': oc,
                'interval': {'g0': op['g_start'], 'g1': op['g_end']},
                'ids': {'target_id': op['target_id'], 'target_name': op['target_name'], 'force_ids': []},
                'objective': op['objective'],
                'first_supported_break': (
                    f"{rf.get('vstrike_samples', 0)} vstrike/cmode samples with {rf.get('footx_samples', 0)} footx rejections "
                    f"({rf.get('reason')}, nc={rf.get('nc')}, np={rf.get('np')})"
                ),
                'alternative': 'Inspect per-candidate available vs required power before assuming inactivity.',
                'observed_effect': 'no_dispatch',
                'cost': {},
                'uncertainty': rf.get('note') or 'footx pb/pn are independent extremes; does not prove target was exposed or armies idle.',
                'what_would_disprove': 'Per-village candidate readiness showing insufficient power for this specific target.',
                'source_lines': op['source_lines'],
            })

    # 2. Unit fight where target escaped alive (possible finishing opportunity, e.g. #8768)
    if oc == 'unit_fight' and m.get('confirmed_removal') is False and m.get('seen_alive_after'):
        alive = m['seen_alive_after']
        return _with_metrics({
            'incident_kind': 'target_survived_after_attack',
            'priority': (40, 0),
            'archive_hash': op['archive_hash'], 'session': op['session'], 'faction': actor,
            'opening_key': op['opening_key'], 'opening_type': op['opening_type'], 'outcome_class': oc,
            'interval': {'g0': op['g_start'], 'g1': op['g_end']},
            'ids': {'target_id': op['target_id'], 'target_name': op['target_name'], 'force_ids': op['force_ids']},
            'objective': op['objective'],
            'first_supported_break': (
                f"Target {op['target_name']} (#{op['target_id']}) was targeted at {_fmt_g(op['g_start'])} "
                f"and later observed alive at {_fmt_g(alive['g'])} ({alive['src']})"
            ),
            'alternative': 'Flag as a possible finishing opportunity for inspection; never merge ID-less aw sightings by kind+proximity.',
            'observed_effect': 'target_survived',
            'cost': {},
            'uncertainty': 'Target health during withdrawal is not tied to entity ID in aw rows.',
            'what_would_disprove': 'Evidence that pursuing would have sacrificed a higher-value objective or been unreachable.',
            'source_lines': op['source_lines'],
        })

    # 3. Building attack with completely unknown result (when not already folded into a hostile siege incident)
    if oc == 'building' and m.get('outcome_state') == 'unknown' and m.get('attack_calls', 0) > 0:
        return _with_metrics({
            'incident_kind': 'building_outcome_unknown',
            'priority': (25, m['attack_calls']),
            'archive_hash': op['archive_hash'], 'session': op['session'], 'faction': actor,
            'opening_key': op['opening_key'], 'opening_type': op['opening_type'], 'outcome_class': oc,
            'interval': {'g0': op['g_start'], 'g1': op['g_end']},
            'ids': {'target_id': op['target_id'], 'target_name': op['target_name'], 'force_ids': op['force_ids']},
            'objective': op['objective'],
            'first_supported_break': f"{m['attack_calls']} ArmyFight calls on {op['target_name']} (#{op['target_id']}) with no result or destruction telemetry",
            'alternative': 'Verify whether building fire was actually silenced or destroyed before judging attack value.',
            'observed_effect': 'unknown',
            'cost': {},
            'uncertainty': 'Issued attacks lack result/damage confirmation; downstream effect unknown.',
            'what_would_disprove': 'CF-2 damage/destruction telemetry confirming the building fell or remained intact.',
            'source_lines': op['source_lines'],
        })

    return None


_SAME_MATCH_CAVEAT = 'different opposition and timing; descriptive comparison only'
_CROSS_MATCH_CAVEAT = 'cross-match comparison; scenario, opposition, and timing equivalence not verified'


def _primary_success_attempt(op):
    satts = op.get('attempts') or []
    return next(
        (a for a in satts if a.get('path') == 'order' and a.get('outcome') == 'Success'),
        satts[0] if satts else {},
    )


def _diff_against_success(inc, succ, inc_opening=None):
    """Build concrete `what_first_differed` list comparing an incident against a comparable successful opening."""
    diffs = []
    im = inc.get('_metrics')
    if not isinstance(im, dict):
        im = _incident_metrics_from_opening(inc_opening, inc) if isinstance(inc_opening, dict) else {}
    sm = succ.get('measures') or {}
    s_ord = _primary_success_attempt(succ)

    i_rel = _int(im.get('released_n'))
    s_rel = _attempt_released_n(s_ord)
    if i_rel is not None and s_rel is not None and i_rel != s_rel:
        diffs.append(f"release: incident released {i_rel} vs success released {s_rel}")

    i_cont = im.get('contested') if isinstance(im.get('contested'), bool) else None
    s_cont = _attempt_contested(s_ord)
    if i_cont is not None and s_cont is not None and i_cont != s_cont:
        diffs.append(f"opposition: incident {'contested' if i_cont else 'uncontested'} vs success {'contested' if s_cont else 'uncontested'}")

    i_n = _int(im.get('n_end'))
    s_n = _int(s_ord.get('n_end'))
    if i_n is not None and s_n is not None and i_n != s_n:
        diffs.append(f"end_members: incident {i_n} vs success {s_n}")

    i_pr = im.get('max_pr') if _num(im.get('max_pr')) else None
    s_pr = sm.get('max_pr') if _num(sm.get('max_pr')) else None
    if i_pr is not None and s_pr is not None:
        diffs.append(f"progress: incident max_pr {i_pr:.0f}% vs success max_pr {s_pr:.0f}%")

    i_g0 = (inc.get('interval') or {}).get('g0')
    s_g0 = succ.get('g_start')
    if _num(s_g0) and _num(i_g0):
        diffs.append(f"timing: incident at {_fmt_g(i_g0)} vs success at {_fmt_g(s_g0)}")

    if not diffs:
        diffs.append(f"outcome: incident {inc['observed_effect']} vs success on {succ['target_name']} ({succ['opening_type']})")
    return diffs


def _build_comparable_success(inc, best, *, inc_opening=None, cross_match=False):
    """Build a `comparable_success` record for a selected same-match or cross-match opening."""
    s_ord = _primary_success_attempt(best)
    comp = {
        'archive_hash': best['archive_hash'],
        'session': best['session'],
        'faction': best['actor'],
        'opening_key': best['opening_key'],
        'opening_type': best['opening_type'],
        'target_id': best['target_id'],
        'target_name': best['target_name'],
        'oid': s_ord.get('oid'),
        'interval': {'g0': best['g_start'], 'g1': best['g_end']},
        'max_pr': best['measures'].get('max_pr'),
        'n_end': s_ord.get('n_end'),
        'contested': (s_ord.get('sfire') or {}).get('contested'),
    }
    if cross_match:
        comp['cross_match'] = True
        comp['caveat'] = _CROSS_MATCH_CAVEAT
    else:
        comp['same_faction'] = best['actor'] == inc['faction']
        comp['same_opening_type'] = best['opening_type'] == inc['opening_type']
        comp['caveat'] = _SAME_MATCH_CAVEAT
    comp['what_first_differed'] = _diff_against_success(inc, best, inc_opening=inc_opening)
    comp['source_lines'] = best['source_lines']
    return comp


def _pick_comparable_success(inc, openings):
    """Find best comparable successful opening in the same session (preferring same faction, same class/hostility)."""
    cands = [
        o for o in openings
        if _is_successful_opening(o)
        and o['outcome_class'] == inc['outcome_class']
        and o['opening_key'] != inc['opening_key']
    ]
    if not cands:
        return None
    # Prefer same faction, same opening_type (hostile vs hostile), then same target, then highest progress/members
    best = max(cands, key=lambda o: (
        1 if o['actor'] == inc['faction'] else 0,
        1 if o['opening_type'] == inc['opening_type'] else 0,
        1 if o['target_id'] == inc['ids'].get('target_id') else 0,
        1 if o['starting_owner'] not in (None, o['actor']) else 0,
        (o['measures'].get('max_pr') or 0),
    ))
    inc_op = next((o for o in openings if isinstance(o, dict) and o.get('opening_key') == inc.get('opening_key')), None)
    return _build_comparable_success(inc, best, inc_opening=inc_op, cross_match=False)


def _analyze_preselector_openings(rows, eidx, session, archive_hash, ai_off, cut_g):
    """Ingest CF-4 `open` rows, join against subsequent selector/dispatch rows, compute conservative vs optimistic
    latest useful departure offline, and classify into acted / rejected_by_selector / justified_skip / coverage_gap /
    probable_miss."""
    open_rows = []
    last_seq = {}
    seq_gaps = 0
    capped_total = 0

    # Index selector, dispatch, home-defense, trap, Authority/Annex state, traits, and aw enemy rows in one pass
    actions_by_ft = defaultdict(list)      # (f, tid) -> [(g, line, tag, actor_ids)]
    other_actions_by_f = defaultdict(list)  # f -> [(g, line, tid, tag, actor_ids)]
    rejects_by_ft = defaultdict(list)      # (f, tid) -> [(g, line, tag, reason)]
    rejects_by_fo = defaultdict(list)      # (f, owner) -> [(g, line, tag, reason)]
    home_def_by_f = defaultdict(list)      # f -> [(g, line, tag)]
    def_starts_by_f = defaultdict(list)    # f -> [(g, line, oid)]
    annex_starts_by_f = defaultdict(list)  # f -> [(g, line, oid, tid)]
    order_end_by_fo = {}                   # (f, oid) -> earliest stop/end g
    annex_busy_by_f = defaultdict(list)    # f -> [(g, line, tid, tag)]
    ares_by_f = defaultdict(list)          # f -> [(g, line, tid, au, need)]
    snaps_by_f = defaultdict(list)         # f -> [(g, au)]
    pannex_spend_by_f = defaultdict(list)  # f -> [g]
    acand_by_ft = defaultdict(list)        # (f, tid) -> [(g, c, cmin, s)]
    ascore_by_f = defaultdict(list)        # f -> [(g, line, best_tid, c, cmin, s)]
    untargetable_by_t = defaultdict(list)  # tid -> [(g, line, trait)]
    traps_by_f = defaultdict(list)         # f -> [(g, line, src)]
    aw_by_f = defaultdict(list)            # f -> [(g, enemies)]

    for r in rows:
        k = r.get('e')
        g = r.get('g')
        if not _num(g):
            continue
        ln = _line(r)
        f = r.get('f')

        if k == 'open' and f:
            seq = _int(r.get('seq'))
            prev = last_seq.get(f)
            has_seq_gap = bool(seq is not None and prev is not None and seq > prev + 1)
            if has_seq_gap:
                seq_gaps += 1
            if seq is not None:
                last_seq[f] = seq
            sk = _int(r.get('sk')) or 0
            if sk > 0:
                capped_total += sk
            open_rows.append((r, g, ln, seq, has_seq_gap))
            continue

        if k == 'aw' and f and isinstance(r.get('a'), list):
            aw_by_f[f].append((g, r['a']))
            continue

        if k in ('rfail', 'trap') and f:
            traps_by_f[f].append((g, ln, str(r.get('r') or r.get('src') or k)))
            continue

        if not f:
            continue

        if k == 'snap' and f:
            if _num(r.get('au')):
                snaps_by_f[f].append((g, float(r['au'])))
            continue

        if k == 'acand' and f:
            tid = _ent_id(r.get('tgt'))
            c_val = r.get('c')
            if tid is not None and _num(c_val):
                cmin_val = float(r['cmin']) if _num(r.get('cmin')) else None
                s_val = float(r['s']) if _num(r.get('s')) else None
                acand_by_ft[(f, tid)].append((g, float(c_val), cmin_val, s_val))
            continue

        if k == 'ascore' and f:
            tid = _ent_id(r.get('tgt'))
            c_val = float(r['c']) if _num(r.get('c')) else None
            cmin_val = float(r['cmin']) if _num(r.get('cmin')) else None
            s_val = float(r['s']) if _num(r.get('s')) else None
            ascore_by_f[f].append((g, ln, tid, c_val, cmin_val, s_val))
            continue

        if k == 'ares' and f:
            ares_by_f[f].append((g, ln, _ent_id(r.get('tgt')), r.get('au'), r.get('need')))
            continue

        if k == 'untgt' and f:
            sid = _ent_id(r.get('s'))
            if sid is not None:
                uk = str(r.get('k') or 'block')
                rejects_by_ft[(f, sid)].append((g, ln, f'untgt:{uk}', 'untargetable'))
                untargetable_by_t[sid].append((g, ln, 'untgt'))
            continue

        if k in ('stop', 'end') and f:
            oid = _int(r.get('oid'))
            if oid is not None:
                prev_eg = order_end_by_fo.get((f, oid))
                if prev_eg is None or g < prev_eg:
                    order_end_by_fo[(f, oid)] = g
            if _base_type(r.get('type')) == 'Defense':
                home_def_by_f[f].append((g, ln, f'{k}:Defense'))
            continue

        # Home defense indicators
        if k in ('sgnear', 'sphold', 'dkeep2'):
            home_def_by_f[f].append((g, ln, k))
        elif k == 'rally' and r.get('act') in ('rally', 'commit', 'here'):
            home_def_by_f[f].append((g, ln, f"rally:{r.get('act')}"))
        elif k == 'strat' and r.get('post') == 'defend':
            home_def_by_f[f].append((g, ln, 'strat:defend'))
        elif k == 'order' and _base_type(r.get('type')) == 'Defense':
            home_def_by_f[f].append((g, ln, 'order:Defense'))
            def_starts_by_f[f].append((g, ln, _int(r.get('oid'))))

        # Selector dispatches / actions
        if k == 'order':
            otype = _base_type(r.get('type'))
            act = r.get('act')
            if r.get('sa') == 'Annex':
                annex_starts_by_f[f].append((g, ln, _int(r.get('oid')), _ent_id(r.get('tgt'))))
            if otype in ('Military', 'Defense') or act in ('ArmySiege', 'ArmyFight'):
                tid = _ent_id(r.get('tgt'))
                tag = f"order:{r.get('sa') or act or otype}"
                aids = logdata.arm_ids(r.get('arm'))
                if tid is not None:
                    actions_by_ft[(f, tid)].append((g, ln, tag, aids))
                # addOrder logs the proposed units even if it did not return an order.
                if logdata.identity(r.get('oid')):
                    other_actions_by_f[f].append((g, ln, tid, tag, aids))
            continue

        if k == 'raid':
            act = r.get('act')
            tid = _ent_id(r.get('tgt'))
            why = str(r.get('why') or act)
            if act == 'start':
                if tid is not None:
                    actions_by_ft[(f, tid)].append((g, ln, 'raid:start', []))
                other_actions_by_f[f].append((g, ln, tid, 'raid:start', []))
            elif act in ('refuse', 'skip'):
                if act == 'refuse' and why == 'dfn':
                    home_def_by_f[f].append((g, ln, 'raid:dfn'))
                elif act == 'refuse' and why == 'annexwait':
                    annex_busy_by_f[f].append((g, ln, None, 'raid:annexwait'))
                if tid is not None:
                    rejects_by_ft[(f, tid)].append((g, ln, f'raid:{act}', why))
            continue

        if k == 'hunt':
            if r.get('act') == 'start':
                tids = {x for x in (_ent_id(r.get('tgt')), _ent_id(r.get('anc'))) if x is not None}
                for tid in tids:
                    actions_by_ft[(f, tid)].append((g, ln, 'hunt:start', []))
                other_actions_by_f[f].append((g, ln, next(iter(tids), None), 'hunt:start', []))
            continue

        if k == 'bcamp':
            act = r.get('act')
            tid = _ent_id(r.get('tgt'))
            is_act = (
                act in ('footgo', 'footann', 'raze', 'direct', 'kstrike', 'approach')
                or (act == 'footalt' and r.get('ok') is True)
                or (act in ('cmode', 'vstrike') and _int(r.get('run')) == 1)
            )
            is_rej = (
                act in ('footx', 'vswait', 'vsrel', 'nogo', 'nowar', 'skip', 'footcap')
                or (act == 'footalt' and r.get('ok') is False)
                or (act in ('cmode', 'vstrike') and _int(r.get('run')) != 1)
            )
            if is_act:
                if tid is not None:
                    actions_by_ft[(f, tid)].append((g, ln, f'bcamp:{act}', []))
                other_actions_by_f[f].append((g, ln, tid, f'bcamp:{act}', []))
            elif is_rej and tid is not None:
                rejects_by_ft[(f, tid)].append((g, ln, f'bcamp:{act}', str(r.get('why') or r.get('r') or act)))
            continue

        if k == 'pstart':
            tid = _ent_id(r.get('tgt'))
            if tid is not None:
                actions_by_ft[(f, tid)].append((g, ln, k, []))
            other_actions_by_f[f].append((g, ln, tid, k, []))
            continue

        if k == 'pannex':
            tid = _ent_id(r.get('tgt'))
            rv = r.get('r')
            if rv in (None, 'Success'):
                if tid is not None:
                    actions_by_ft[(f, tid)].append((g, ln, k, []))
                other_actions_by_f[f].append((g, ln, tid, k, []))
                pannex_spend_by_f[f].append(g)
            elif tid is not None:
                rs = str(rv)
                matched_tr = next((tr for tr in OPEN_UNTARGETABLE_TRAITS if rs.startswith(tr)), None)
                if matched_tr is not None:
                    untargetable_by_t[tid].append((g, ln, matched_tr))
                    rejects_by_ft[(f, tid)].append((g, ln, 'pannex:trait', matched_tr))
                elif rs.startswith(OPEN_PANNEX_REJ_PREFIXES):
                    rejects_by_ft[(f, tid)].append((g, ln, 'pannex:fail', rs.split('(')[0]))
            continue

        if k == 'fgrp':
            act = r.get('act')
            if act in ('set', 'keep'):
                tids = {x for x in (_ent_id(r.get('tgt')), _ent_id(r.get('M'))) if x is not None}
                for tid in tids:
                    actions_by_ft[(f, tid)].append((g, ln, f'fgrp:{act}', []))
                other_actions_by_f[f].append((g, ln, next(iter(tids), None), f'fgrp:{act}', []))
            continue

        if k == 'dact':
            dk = r.get('k')
            res = r.get('result')
            if dk in ('ArmyFight', 'ArmySiege') and res != 'Invalid':
                tid = _ent_id(r.get('tgt'))
                aid = _ent_id(r.get('a'))
                aids = [aid] if aid is not None else []
                if tid is not None:
                    actions_by_ft[(f, tid)].append((g, ln, f'dact:{dk}', aids))
                other_actions_by_f[f].append((g, ln, tid, f'dact:{dk}', aids))
            continue

        if k in ('sfc', 'sfca'):
            tid = _ent_id(r.get('tgt'))
            if tid is not None and r.get('pass') is False:
                rejects_by_ft[(f, tid)].append((g, ln, f'{k}:fail', f"fc={r.get('fc')}/{r.get('bar')}"))
            continue

        if k in ('space', 'nolaunch', 'apower', 'jwait', 'areach', 'nlarm'):
            tid = _ent_id(r.get('tgt'))
            why = str(r.get('why') or r.get('r') or k)
            if tid is not None:
                rejects_by_ft[(f, tid)].append((g, ln, k, why))
            if k in ('space', 'nolaunch') and r.get('k') == 'Annex':
                annex_busy_by_f[f].append((g, ln, tid, f'{k}:Annex:{why}'))
            continue

        if k == 'strat' and r.get('act') == 'drop':
            tid = _ent_id(r.get('tgt'))
            if tid is not None:
                rejects_by_ft[(f, tid)].append((g, ln, 'strat:drop', str(r.get('why') or 'drop')))
            continue

        if k == 'strat' and r.get('act') == 'rej':
            tid = _ent_id(r.get('tgt'))
            if tid is not None:
                sa = str(r.get('sa') or 'any')
                why = str(r.get('why') or 'rej')
                clr = str(r.get('clr') or 'none')
                rejects_by_ft[(f, tid)].append((g, ln, f'strat:rej:{sa}', f'{why}:{clr}'))
            continue

        if k == 'pdec' and r.get('act') in ('blocked', 'wait'):
            why = str(r.get('why') or r.get('r') or r.get('act'))
            sid = _ent_id(r.get('s'))
            if sid is not None:
                rejects_by_ft[(f, sid)].append((g, ln, f"pdec:{r.get('act')}", why))
            if r.get('to'):
                rejects_by_fo[(f, r.get('to'))].append((g, ln, f"pdec:{r.get('act')}", why))
            continue

        if k == 'rpblk':
            why = f"rpblk:{r.get('src') or 'ban'}"
            sid = _ent_id(r.get('s'))
            if sid is not None:
                rejects_by_ft[(f, sid)].append((g, ln, 'rpblk', why))
            if r.get('to'):
                rejects_by_fo[(f, r.get('to'))].append((g, ln, 'rpblk', why))
            continue

    if not open_rows:
        return [], {c: 0 for c in OPEN_CLASSIFICATIONS}, {
            'preselector_open_absent': True,
            'open_seq_gaps': 0,
            'open_targets_capped': 0,
            'open_coverage_gaps': 0,
        }

    def _window_close(tid, ps, g0):
        closes = []
        if _num(cut_g):
            closes.append(float(cut_g))
        for eid in (tid, ps):
            if eid is None or eid <= 0:
                continue
            for tr in eidx.transitions.get(eid, ()):
                tg = tr.get('first_new_g')
                if _num(tg) and tg > g0:
                    closes.append(float(tg))
            for dt in eidx.deaths.get(eid, ()):
                dg = dt.get('g')
                if _num(dg) and dg > g0:
                    closes.append(float(dg))
            for bd in eidx.bldg_deaths.get(eid, ()):
                dg = bd.get('g')
                if _num(dg) and dg > g0:
                    closes.append(float(dg))
        return min(closes) if closes else None

    def _already_dead(tid, g0):
        for dt in eidx.deaths.get(tid, ()):
            if _num(dt.get('g')) and dt['g'] <= g0:
                return True
        for bd in eidx.bldg_deaths.get(tid, ()):
            if _num(bd.get('g')) and bd['g'] <= g0:
                return True
        return False

    def _relief_times(f, tid, ps, tgt_owner, g0):
        if tgt_owner is None:
            return 180.0, 300.0
        meta = eidx.meta.get(tid) or (eidx.meta.get(ps) if ps and ps > 0 else None) or {}
        tx, ty = meta.get('x'), meta.get('y')
        if _num(tx) and _num(ty):
            best_d = None
            for ag, enemies in aw_by_f.get(f, ()):
                if abs(ag - g0) > 15.0:
                    continue
                for en in enemies:
                    if not isinstance(en, dict) or en.get('o') != tgt_owner:
                        continue
                    dist = _dist(tx, ty, en.get('x'), en.get('y'))
                    if dist is not None and dist > 250.0:
                        if best_d is None or dist < best_d:
                            best_d = dist
            if best_d is not None:
                return best_d / OPEN_RELIEF_FAST_SPD, best_d / OPEN_RELIEF_SLOW_SPD
        return max(90.0, OPEN_DEFAULT_REACH / OPEN_WALK_CONS_SPD), 180.0

    # Build bounded Defense and Annex order intervals from order -> stop/end
    def_intervals_by_f = defaultdict(list)
    for f, starts in def_starts_by_f.items():
        for sg, ln, oid in starts:
            eg = order_end_by_fo.get((f, oid)) if oid is not None else None
            if eg is None or eg < sg:
                eg = sg + OPEN_DEF_FALLBACK_DUR_S
            def_intervals_by_f[f].append((sg, eg, ln, 'order:Defense'))

    annex_intervals_by_f = defaultdict(list)
    for f, starts in annex_starts_by_f.items():
        for sg, ln, oid, atid in starts:
            eg = order_end_by_fo.get((f, oid)) if oid is not None else None
            if eg is None or eg < sg:
                eg = sg + OPEN_ANNEX_FALLBACK_DUR_S
            annex_intervals_by_f[f].append((sg, eg, ln, atid))

    def _faction_authority(f, open_row, g0):
        if _num(open_row.get('au')):
            return float(open_row['au'])
        snaps = snaps_by_f.get(f)
        if not snaps:
            return None
        prev_s = None
        next_s = None
        for sg, sau in snaps:
            if sg <= g0 + 5.0:
                if (g0 - sg) <= 35.0:
                    prev_s = (sg, sau)
            elif (sg - g0) <= 35.0:
                next_s = (sg, sau)
                break
        if prev_s is not None:
            pg_spent = any(prev_s[0] < pg <= g0 for pg in pannex_spend_by_f.get(f, ()))
            if pg_spent and next_s is not None:
                return next_s[1]
            return prev_s[1]
        return next_s[1] if next_s is not None else None

    def _neutral_annex_skip(f, tid, open_row, g0, g_win):
        # 1) Authority affordability (exact acand cost for tid, else faction minimum Annex cost cmin, or active ares reserve)
        au_est = _faction_authority(f, open_row, g0)
        best_ac = None
        for ag, c_val, cmin_val, s_val in acand_by_ft.get((f, tid), ()):
            if abs(ag - g0) <= OPEN_AUTH_SCAN_WINDOW_S:
                if best_ac is None or abs(ag - g0) < abs(best_ac[0] - g0):
                    best_ac = (ag, c_val, cmin_val, s_val)
        best_as = None
        for ag, aln, btid, c_val, cmin_val, s_val in ascore_by_f.get(f, ()):
            if (g0 - OPEN_AUTH_SCAN_WINDOW_S) <= ag <= g_win:
                if best_as is None or abs(ag - g0) < abs(best_as[0] - g0):
                    best_as = (ag, aln, btid, c_val, cmin_val, s_val)
        req_au = None
        if best_ac is not None:
            req_au = best_ac[1]
        elif best_as is not None and best_as[4] is not None:
            req_au = best_as[4]
        if au_est is not None and req_au is not None and au_est < req_au:
            return 'no_authority', []
        for ag, aln, atid, a_au, a_need in ares_by_f.get(f, ()):
            if (g0 - 30.0) <= ag <= g_win and (_num(a_au) and _num(a_need) and float(a_au) < float(a_need)):
                return 'no_authority:ares', ['ares']

        # 2) Active Annex order already running on another village
        for sg, eg, aln, atid in annex_intervals_by_f.get(f, ()):
            if atid != tid and sg <= g_win and eg >= (g0 - 5.0):
                return 'annex_already_active', ['order:Annex']

        # 3) Annexation gauge already busy / waiting on another village (`annexwait` / `space:Annex` / `nolaunch:Annex`)
        for ag, aln, atid, tag in annex_busy_by_f.get(f, ()):
            if (g0 - OPEN_REJ_LOOKBACK_S) <= ag <= g_win and (atid is None or atid != tid):
                return f'annex_gauge_busy:{tag}', [tag]

        # 4) Annex selector explicitly scored expansion candidates and preferred another village
        if best_as is not None and best_as[2] is not None and best_as[2] != tid:
            if (g0 - 30.0) <= best_as[0] <= g_win:
                return 'annex_other_preferred', ['ascore']
        return None, []

    raw_records = []
    for r, g0, ln, seq, has_seq_gap in open_rows:
        f = r['f']
        actors = logdata.id_list(r.get('a'))
        actor_set = set(actors)
        tgts = r.get('tgts') if isinstance(r.get('tgts'), list) else []
        # Map village militia/turret in the same `open` row so legacy building rows (mil=0) inherit parent village defense
        vil_def_by_id = {}
        for vt in tgts:
            if isinstance(vt, dict) and str(vt.get('cls') or 'vil') == 'vil':
                vid = _int(vt.get('id'))
                if vid is not None:
                    vil_def_by_id[vid] = (
                        float(vt['mil']) if _num(vt.get('mil')) else 0.0,
                        float(vt['tur']) if _num(vt.get('tur')) else 0.0,
                    )
        n_grp = _int(r.get('n')) or 0
        nr = _int(r.get('nr')) if _num(r.get('nr')) else n_grp
        nc = _int(r.get('nc')) or 0
        our_pw = float(r['pw']) if _num(r.get('pw')) else None
        hp = float(r['hp']) if _num(r.get('hp')) else 100.0
        sup = float(r['sup']) if _num(r.get('sup')) else 100.0
        g_win = g0 + OPEN_JOIN_WINDOW_S

        for t in tgts:
            if not isinstance(t, dict):
                continue
            tid = _int(t.get('id'))
            if tid is None:
                continue
            ps = _int(t.get('ps'))
            match_ids = {tid}
            if ps is not None and ps > 0:
                match_ids.add(ps)
            cls = str(t.get('cls') or 'vil')
            tgt_owner = t.get('o')
            d_val = float(t['d']) if _num(t.get('d')) else None
            tru = bool(t.get('tru'))
            cba = True if t.get('cba') is None else bool(t.get('cba'))
            fire = bool(t.get('fire'))
            wrk = True if t.get('wrk') is None else bool(t.get('wrk'))
            en_pw = float(t['en']) if _num(t.get('en')) else 0.0
            mil_pw = float(t['mil']) if _num(t.get('mil')) else 0.0
            tur_pw = float(t['tur']) if _num(t.get('tur')) else 0.0
            vh = float(t['vh']) if _num(t.get('vh')) else 0.0
            if cls == 'vil':
                their_pw = en_pw + mil_pw + tur_pw
            else:
                p_mil, p_tur = vil_def_by_id.get(ps, (0.0, 0.0)) if (ps is not None and ps > 0) else (0.0, 0.0)
                eff_mil = max(mil_pw, p_mil)
                eff_tur = max(tur_pw, p_tur)
                their_pw = en_pw + eff_mil + (eff_tur if eff_tur > 0 else (50000.0 if fire else 0.0))

            # Timing bounds (conservative vs optimistic latest useful departure)
            if d_val is not None:
                t_walk_cons = d_val / OPEN_WALK_CONS_SPD
                t_walk_opt = d_val / OPEN_WALK_OPT_SPD
                t_eff_cons = 90.0 if cls == 'vil' else 35.0
                t_eff_opt = 45.0 if cls == 'vil' else 15.0
                t_rel_cons, t_rel_opt = _relief_times(f, tid, ps, tgt_owner, g0)
                t_close = _window_close(tid, ps, g0)
                avail_s = (t_close - g0) if t_close is not None else None
                eff_rel_cons = min(t_rel_cons, avail_s) if avail_s is not None else t_rel_cons
                eff_rel_opt = min(t_rel_opt, avail_s) if avail_s is not None else t_rel_opt
                latest_dep_cons = g0 + eff_rel_cons - (t_walk_cons + 0.5 * t_eff_cons)
                latest_dep_opt = g0 + eff_rel_opt - (t_walk_opt + 0.5 * t_eff_opt)
                slack_cons = round(latest_dep_cons - g0, 1)
                slack_opt = round(latest_dep_opt - g0, 1)
                rem_match = (float(cut_g) - g0) if _num(cut_g) else None
                has_time = slack_cons > 0.0 and (rem_match is None or rem_match >= t_walk_cons + 15.0)
                timing = {
                    't_walk_cons': round(t_walk_cons, 1),
                    't_walk_opt': round(t_walk_opt, 1),
                    't_relief_cons': round(eff_rel_cons, 1),
                    't_relief_opt': round(eff_rel_opt, 1),
                    'latest_dep_cons': round(latest_dep_cons, 1),
                    'latest_dep_opt': round(latest_dep_opt, 1),
                    'slack_cons': slack_cons,
                    'slack_opt': slack_opt,
                }
            else:
                has_time = False
                timing = None

            # 1) Acted?
            matched_acts = []
            for mid in match_ids:
                for ag, aln, tag, _ in actions_by_ft.get((f, mid), ()):
                    if g0 <= ag <= g_win:
                        matched_acts.append((ag, aln, tag))
            matched_acts.sort()

            # 2) Rejected by selector? (include brief lookback for rejections emitted just before an open chg/end row)
            matched_rejs = []
            for mid in match_ids:
                for rg, rln, tag, why in rejects_by_ft.get((f, mid), ()):
                    if (g0 - OPEN_REJ_LOOKBACK_S) <= rg <= g_win:
                        matched_rejs.append((rg, rln, tag, why))
            if tgt_owner:
                for rg, rln, tag, why in rejects_by_fo.get((f, tgt_owner), ()):
                    if g0 <= rg <= g_win:
                        matched_rejs.append((rg, rln, tag, why))
            matched_rejs.sort(key=lambda x: (0 if x[0] >= g0 else 1, abs(x[0] - g0), x[1]))

            # 3) Coverage gaps?
            gap_reasons = []
            if _ai_off_overlaps(ai_off, f, g0, g_win):
                gap_reasons.append('ai_off')
            if _num(cut_g) and (float(cut_g) - g0) < 10.0:
                gap_reasons.append('match_cut_before_window')
            if has_seq_gap:
                gap_reasons.append('seq_gap')
            trap_hits = [tr for tr in traps_by_f.get(f, ()) if g0 <= tr[0] <= g_win]
            if trap_hits:
                gap_reasons.append(f'trap:{trap_hits[0][2]}')
            if d_val is None or our_pw is None:
                gap_reasons.append('missing_metrics')

            # 4) Justified skip checks
            home_hits = [hd for hd in home_def_by_f.get(f, ()) if (g0 - 10.0) <= hd[0] <= g_win]
            if not home_hits:
                for sg, eg, dln, dtag in def_intervals_by_f.get(f, ()):
                    if sg <= g_win and eg >= (g0 - 10.0):
                        home_hits.append((sg, dln, dtag))
                        break
            trait_hits = []
            for mid in match_ids:
                for tg, tln, tr in untargetable_by_t.get(mid, ()):
                    win_s = OPEN_STORM_WINDOW_S if tr == 'Storm_Village' else OPEN_TRAIT_WINDOW_S
                    if abs(tg - g0) <= win_s:
                        trait_hits.append((abs(tg - g0), tln, tr))
            trait_hits.sort()
            neutral_skip_reason, neutral_skip_sels = (None, [])
            if cls == 'vil' and tgt_owner is None:
                neutral_skip_reason, neutral_skip_sels = _neutral_annex_skip(f, tid, r, g0, g_win)
            other_sel = []
            for ag, aln, otid, tag, oaids in other_actions_by_f.get(f, ()):
                if g0 <= ag <= g_win and otid not in match_ids:
                    if actor_set and oaids:
                        if not actor_set.isdisjoint(oaids):
                            other_sel.append((tag, aln))
                    elif nc >= n_grp > 0 and tag.startswith(('order:', 'raid:', 'hunt:', 'bcamp:')):
                        other_sel.append((tag, aln))

            adv_ok = bool(
                n_grp >= 1 and nr >= 1 and hp >= OPEN_MIN_HP and sup >= OPEN_MIN_SUP
                and our_pw is not None and our_pw > 0
                and (their_pw <= 0 or our_pw >= OPEN_MIN_ADV_RATIO * their_pw)
            )

            src_lines = _lines(ln, [x[1] for x in matched_acts], [x[1] for x in matched_rejs])
            if matched_acts:
                classification = 'acted'
                reason = matched_acts[0][2]
                selectors = sorted({x[2] for x in matched_acts})
                response_dt = round(matched_acts[0][0] - g0, 1)
            elif matched_rejs:
                classification = 'rejected_by_selector'
                reason = f'{matched_rejs[0][2]}:{matched_rejs[0][3]}'
                selectors = sorted({x[2] for x in matched_rejs})
                response_dt = round(matched_rejs[0][0] - g0, 1)
            elif gap_reasons:
                classification = 'coverage_gap'
                reason = ','.join(gap_reasons)
                selectors = []
                response_dt = None
            elif tru:
                classification = 'justified_skip'
                reason = 'truce'
                selectors = []
                response_dt = None
            elif not cba:
                classification = 'justified_skip'
                reason = 'unattackable'
                selectors = []
                response_dt = None
            elif trait_hits:
                classification = 'justified_skip'
                reason = f'untargetable_trait:{trait_hits[0][2]}'
                selectors = []
                response_dt = None
            elif (cls != 'vil' and not fire and not wrk) or _already_dead(tid, g0):
                classification = 'justified_skip'
                reason = 'silenced_or_inactive'
                selectors = []
                response_dt = None
            elif home_hits:
                classification = 'justified_skip'
                reason = f'home_defense:{home_hits[0][2]}'
                selectors = [home_hits[0][2]]
                response_dt = None
            elif other_sel:
                classification = 'justified_skip'
                reason = f'force_committed_elsewhere:{other_sel[0][0]}'
                selectors = sorted({tag for tag, _ in other_sel})
                src_lines = _lines(src_lines, [line for _, line in other_sel])
                response_dt = None
            elif not adv_ok:
                classification = 'justified_skip'
                reason = 'insufficient_force'
                selectors = []
                response_dt = None
            elif not has_time:
                classification = 'justified_skip'
                reason = 'no_time_to_act'
                selectors = []
                response_dt = None
            elif neutral_skip_reason is not None:
                classification = 'justified_skip'
                reason = neutral_skip_reason
                selectors = neutral_skip_sels
                response_dt = None
            elif cls == 'eco':
                classification = 'justified_skip'
                reason = 'non_combat_building'
                selectors = []
                response_dt = None
            else:
                classification = 'probable_miss'
                reason = 'silent_with_advantage_and_time'
                selectors = []
                response_dt = None

            raw_records.append({
                'archive_hash': archive_hash,
                'session': session,
                'f': f,
                'seq_start': seq,
                'seq_end': seq,
                'g0': g0,
                'g1': g0,
                'trg': r.get('trg'),
                'target_id': tid,
                'parent_id': ps if ps is not None and ps > 0 else None,
                'target_class': cls,
                'target_kind': t.get('k'),
                'target_name': t.get('p') or t.get('k') or f'#{tid}',
                'target_owner': tgt_owner,
                'distance': d_val,
                'our_pw': our_pw,
                'their_pw': round(their_pw, 1),
                'vh': vh,
                'n': n_grp,
                'nr': nr,
                'hp': hp,
                'sup': sup,
                'actors': actors,
                'classification': classification,
                'reason': reason,
                'matched_selectors': selectors,
                'response_dt': response_dt,
                'timing': timing,
                'source_lines': src_lines,
            })

    # Deduplicate consecutive observations of the same (f, target_id, target_owner) episode
    prio = {'acted': 5, 'rejected_by_selector': 4, 'coverage_gap': 3, 'justified_skip': 2, 'probable_miss': 1}
    by_key = defaultdict(list)
    for rec in raw_records:
        by_key[(rec['f'], rec['target_id'], rec['target_owner'])].append(rec)

    episodes = []
    for key_recs in by_key.values():
        key_recs.sort(key=lambda x: (x['g0'], x['seq_start'] or 0))
        cur = None
        for rec in key_recs:
            if cur is not None and (rec['g0'] - cur['g1']) <= OPEN_EPISODE_GAP_S:
                cur['g1'] = rec['g0']
                if rec['seq_end'] is not None:
                    cur['seq_end'] = rec['seq_end']
                cur['source_lines'] = _lines(cur['source_lines'], rec['source_lines'])
                if prio[rec['classification']] > prio[cur['classification']]:
                    cur['classification'] = rec['classification']
                    cur['reason'] = rec['reason']
                    cur['matched_selectors'] = rec['matched_selectors']
                    cur['response_dt'] = rec['response_dt']
            else:
                if cur is not None:
                    episodes.append(cur)
                cur = dict(rec)
        if cur is not None:
            episodes.append(cur)

    episodes.sort(key=lambda x: (x['g0'], x['f'], x['target_id']))
    counts = {c: 0 for c in OPEN_CLASSIFICATIONS}
    for ep in episodes:
        counts[ep['classification']] += 1
    cov_meta = {
        'preselector_open_absent': False,
        'open_seq_gaps': seq_gaps,
        'open_targets_capped': capped_total,
        'open_coverage_gaps': counts['coverage_gap'],
    }
    return episodes, counts, cov_meta


def _collect_coverage_gaps(rows, openings, other_cov, unmatched_sfire, ai_off, open_cov=None):
    present_kinds = {r.get('e') for r in rows if isinstance(r, dict)}
    cf2_absent = [k for k in CF2_KINDS if not any(alias in present_kinds for alias in CF2_ALIASES[k])]
    odeads = [r for r in rows if r.get('e') == 'odead']
    odead_multi = sum(1 for r in odeads if (_int(r.get('ci')) or 0) > 1)
    odead_zero = sum(1 for r in odeads if (_int(r.get('ci')) or 0) == 0)

    hostile_orders = []
    hostile_no_sfire = 0
    for op in openings:
        if op['outcome_class'] in ('annex', 'liberate') and op['starting_owner'] not in (None, op['actor']):
            for a in op['attempts']:
                if a['path'] == 'order' and a.get('oid') is not None:
                    hostile_orders.append(a)
                    if (a.get('sfire') or {}).get('missing'):
                        hostile_no_sfire += 1

    interval_only_transfers = sum(
        1 for op in openings
        if op['outcome_class'] in ('annex', 'liberate')
        and ((op['measures'].get('transfer_interval') or op['measures'].get('neutral_interval') or {}).get('exact') is False)
    )
    ai_off_openings = sum(1 for op in openings if op.get('ai_off_overlap'))

    open_cov = open_cov or {
        'preselector_open_absent': True,
        'open_seq_gaps': 0,
        'open_targets_capped': 0,
        'open_coverage_gaps': 0,
    }
    return {
        'hostile_orders_total': len(hostile_orders),
        'sfire_missing_on_hostile_orders': hostile_no_sfire,
        'unmatched_sfire_rows': unmatched_sfire,
        'dact_owned_total': other_cov['dact_owned_total'],
        'dact_owned_without_result': other_cov['dact_owned_no_result'],
        'dact_building_without_result': other_cov['dact_bldg_no_result'],
        'odead_total': len(odeads),
        'odead_multi_opponent': odead_multi,
        'odead_zero_opponent': odead_zero,
        'odead_partial_coverage_note': 'odead covers only units assigned to an order; field kl is only the first opponent',
        'fallback_action_omitted': other_cov['footalt_omitted_action'],
        'fgrp_gone_unconfirmed': other_cov['fgrp_gone_count'],
        'ownership_interval_only': interval_only_transfers,
        'ai_off_overlapping_openings': ai_off_openings,
        'cf2_outcome_events_absent': cf2_absent,
        'preselector_open_absent': open_cov['preselector_open_absent'],
        'open_seq_gaps': open_cov['open_seq_gaps'],
        'open_targets_capped': open_cov['open_targets_capped'],
        'open_coverage_gaps': open_cov['open_coverage_gaps'],
    }


def _class_summary(openings, outcomes):
    """Side-by-side summary counts across all 5 outcome classes."""
    out = {}
    for oc in OUTCOME_CLASSES:
        ops = [o for o in openings if o['outcome_class'] == oc]
        atts = [a for o in ops for a in o['attempts']]
        aborted = [a for a in atts if a.get('outcome') in ('Cancel', 'rejected')]
        out[oc] = {
            'openings': len(ops),
            'attempts': len(atts),
            'aborted_attempts': len(aborted),
            'confirmed_outcomes': sum(1 for u in outcomes if u['outcome_class'] == oc and u['status'] == 'confirmed'),
        }
    # Annex split: peaceful / neutral / hostile / changed_owner
    annex_ops = [o for o in openings if o['outcome_class'] == 'annex']
    out['annex']['by_subtype'] = {
        sub: {
            'openings': sum(1 for o in annex_ops if o['measures'].get('annex_subtype') == sub),
            'confirmed': sum(1 for o in annex_ops if o['measures'].get('annex_subtype') == sub and o['measures'].get('owner_became_actor')),
        }
        for sub in ('peaceful', 'neutral', 'hostile', 'changed_owner')
    }
    return out


# ---- Public entry points & formatting ----------------------------------------------------------------------------

def analyze(cut_rows, session=1, source_sha256=None, factions=None, outcome=None, ai_off=(), day_s=30):
    """Reconstruct combat openings, attempts, deduplicated outcomes, lead incidents, and coverage gaps once."""
    archive_hash = source_sha256 or 'unarchived'
    usable_rows = [r for r in cut_rows if logdata.usable(r) and _num(r.get('g'))]
    cut_g = (outcome or {}).get('g')
    if not _num(cut_g) and usable_rows:
        cut_g = max(r['g'] for r in usable_rows)

    # Reuse existing readers cleanly
    attrs = strategypush.attribute_orders(usable_rows)
    attr_by_oid = {(a['session'], a['oid']): a for a in attrs if a.get('oid') is not None}
    vchains = benchmetrics.village_chains(usable_rows)
    siege_counts, odead_counts = scorecard.siege_outcomes(usable_rows)

    eidx = _EntityIndex(usable_rows)
    ord_attempts, unmatched_sfire = _reconstruct_order_attempts(usable_rows, session, attr_by_oid, eidx)
    other_attempts, refusals, other_cov = _reconstruct_other_paths(usable_rows, session, eidx)

    all_attempts = ord_attempts + other_attempts
    openings, outcomes = _build_openings_and_outcomes(
        all_attempts, refusals, eidx, session, archive_hash, ai_off, day_s, cut_g
    )
    obs_openings, obs_counts, obs_cov = _analyze_preselector_openings(
        usable_rows, eidx, session, archive_hash, ai_off, cut_g
    )

    # All factions seen
    seen_facs = list(factions or ())
    for op in openings:
        if op['actor'] and op['actor'] not in seen_facs:
            seen_facs.append(op['actor'])
    for ep in obs_openings:
        if ep['f'] and ep['f'] not in seen_facs:
            seen_facs.append(ep['f'])

    # Per-faction ranked incidents (authoritative) + derived lead view
    incidents_by_faction = {}
    for f in seen_facs:
        f_ops = [o for o in openings if o['actor'] == f]
        f_incs = []
        for op in f_ops:
            inc = _incident_from_opening(op, openings)
            if inc is not None:
                f_incs.append(inc)
        f_incs.sort(key=lambda x: (-x['priority'][0], -x['priority'][1], x['interval']['g0'] or 0.0))
        cleaned = []
        for inc in f_incs:
            comp = _pick_comparable_success(inc, openings)
            item = {k: v for k, v in inc.items() if k not in ('_metrics', 'priority')}
            item['comparable_success'] = comp
            item['what_first_differed'] = comp['what_first_differed'] if comp else []
            cleaned.append(item)
        incidents_by_faction[f] = cleaned
    lead_incidents = derive_lead_incidents(incidents_by_faction, seen_facs)

    # Deduplicated confirmed effects across ALL opponents (extending beyond strategypush._takes leader-only view)
    confirmed_effects = [u for u in outcomes if u['status'] == 'confirmed']
    confirmed_by_faction = {
        f: [u for u in confirmed_effects if f in u['contributors'] or u.get('beneficiary') == f]
        for f in seen_facs
    }

    coverage_gaps = _collect_coverage_gaps(usable_rows, openings, other_cov, unmatched_sfire, ai_off, obs_cov)
    probable_misses = sorted(
        [ep for ep in obs_openings if ep['classification'] == 'probable_miss'],
        key=lambda x: (-x.get('vh', 0), -(x.get('timing') or {}).get('slack_cons', 0), x['g0']),
    )
    probable_misses_by_faction = {
        f: [ep for ep in probable_misses if ep['f'] == f]
        for f in seen_facs
    }
    obs_summary = {
        'total': len(obs_openings),
        **obs_counts,
        'by_faction': {
            f: {c: sum(1 for ep in obs_openings if ep['f'] == f and ep['classification'] == c)
                for c in OPEN_CLASSIFICATIONS}
            for f in seen_facs
        },
    }
    order_stats = {
        f: {f'{act}:{kind}': n for (act, kind), n in sorted(cnt.items())}
        for f, cnt in sorted(siege_counts.items())
    }

    return {
        'version': VERSION,
        'archive_hash': archive_hash,
        'session': session,
        'factions': seen_facs,
        'summary': _class_summary(openings, outcomes),
        'lead_incidents': lead_incidents,
        'incidents_by_faction': incidents_by_faction,
        'confirmed_effects': confirmed_effects,
        'confirmed_by_faction': confirmed_by_faction,
        'openings': openings,
        'outcomes': outcomes,
        'observed_openings': obs_openings,
        'observed_openings_summary': obs_summary,
        'probable_misses': probable_misses,
        'probable_misses_by_faction': probable_misses_by_faction,
        'coverage_gaps': coverage_gaps,
        'order_stats': order_stats,
        'odead_counts': dict(odead_counts),
        'village_chains_count': len(vchains),
    }


def analyze_session(session_rows, session=1, source_sha256=None, schema=None, launch=None, last_session=True, day_s=30):
    """Standalone session entry point applying the same matchoutcome cut and AI-off intervals as strategyreview."""
    rec = matchoutcome.session_record(session_rows, schema, launch, last_session)
    cut_all = matchoutcome.cut_rows(session_rows, rec)
    ai_off = matchoutcome.ai_off_periods(cut_all)
    outcome = {'category': rec['category'], 'g': rec['cut_g'], 'line': rec['cut_line'], 'faction': rec['winner']}
    return analyze(cut_all, session=session, source_sha256=source_sha256, outcome=outcome, ai_off=ai_off, day_s=day_s)


def derive_lead_incidents(incidents_by_faction, factions=None):
    """Derive the per-faction lead view from the authoritative `incidents_by_faction` mapping, preserving empty factions."""
    by_fac = incidents_by_faction if isinstance(incidents_by_faction, dict) else {}
    order = list(factions or ())
    for fac in by_fac:
        if fac not in order:
            order.append(fac)
    return {fac: (by_fac[fac][0] if by_fac.get(fac) else None) for fac in order}


def attach_cross_match_comparisons(combat, other_revs):
    """Attach a comparable successful opening from other cached reviews when a lead incident has no same-match success."""
    if not combat:
        return combat
    by_fac = combat.get('incidents_by_faction')
    if isinstance(by_fac, dict):
        # incidents_by_faction is authoritative: rebuild lead_incidents before attaching on both fresh and cached paths.
        combat['lead_incidents'] = derive_lead_incidents(by_fac, combat.get('factions'))
    leads = combat.get('lead_incidents')
    if not leads:
        return combat
    other_openings = []
    for orev in other_revs:
        oc = (orev or {}).get('combat')
        if not oc:
            continue
        if oc.get('archive_hash') == combat.get('archive_hash') and oc.get('session') == combat.get('session'):
            continue
        other_openings.extend(oc.get('openings') or ())
    if not other_openings:
        return combat

    openings_by_key = {
        o['opening_key']: o
        for o in (combat.get('openings') or ())
        if isinstance(o, dict) and o.get('opening_key') is not None
    }

    for fac, inc in leads.items():
        if not inc or inc.get('comparable_success') is not None:
            continue
        cands = [
            o for o in other_openings
            if _is_successful_opening(o) and o['outcome_class'] == inc['outcome_class']
        ]
        if not cands:
            continue
        best = max(cands, key=lambda o: (
            1 if o['actor'] == fac else 0,
            1 if o['opening_type'] == inc['opening_type'] else 0,
            1 if o['target_name'] == inc['ids'].get('target_name') else 0,
            (o['measures'].get('max_pr') or 0),
        ))
        inc_op = openings_by_key.get(inc.get('opening_key'))
        comp = _build_comparable_success(inc, best, inc_opening=inc_op, cross_match=True)
        if isinstance(by_fac, dict) and by_fac.get(fac):
            auth = by_fac[fac][0]
            auth['comparable_success'] = comp
            auth['what_first_differed'] = comp['what_first_differed']
            leads[fac] = auth
        else:
            inc['comparable_success'] = comp
            inc['what_first_differed'] = comp['what_first_differed']
    return combat


def format_short_lines(combat):
    """Concise lines for `mod log` default strategy section: lead incidents, comparable success, coverage gaps."""
    if not combat:
        return []
    lines = []
    s = combat.get('summary') or {}
    an = s.get('annex') or {}
    sub = an.get('by_subtype') or {}
    lines.append(
        'Combat outcomes (not health): '
        f"annex {an.get('openings', 0)} (hostile {sub.get('hostile', {}).get('confirmed', 0)}/{sub.get('hostile', {}).get('openings', 0)}, "
        f"neutral {sub.get('neutral', {}).get('confirmed', 0)}/{sub.get('neutral', {}).get('openings', 0)}, "
        f"changed-owner {sub.get('changed_owner', {}).get('openings', 0)}, peaceful {sub.get('peaceful', {}).get('confirmed', 0)}/{sub.get('peaceful', {}).get('openings', 0)}), "
        f"liberate {(s.get('liberate') or {}).get('confirmed_outcomes', 0)}/{(s.get('liberate') or {}).get('openings', 0)}, "
        f"unit fights {(s.get('unit_fight') or {}).get('confirmed_outcomes', 0)}/{(s.get('unit_fight') or {}).get('openings', 0)}, "
        f"buildings {(s.get('building') or {}).get('confirmed_outcomes', 0)}/{(s.get('building') or {}).get('openings', 0)}, "
        f"base/elim {(s.get('base_elim') or {}).get('confirmed_outcomes', 0)}/{(s.get('base_elim') or {}).get('openings', 0)}."
    )
    leads = combat.get('lead_incidents') or {}
    for fac in combat.get('factions') or sorted(leads):
        inc = leads.get(fac)
        if not inc:
            continue
        iv = inc['interval']
        tgt = inc['ids'].get('target_name') or f"#{inc['ids'].get('target_id')}"
        line = (
            f"Combat lead {fac} [{inc['incident_kind']}] {tgt} ({_fmt_g(iv['g0'])}-{_fmt_g(iv['g1'])}): "
            f"{inc['first_supported_break']}. Next: {inc['alternative']} Disprove: {inc['what_would_disprove']}"
        )
        comp = inc.get('comparable_success')
        if comp:
            tag = f"other match {str(comp['archive_hash'])[:10]} " if comp.get('cross_match') else ''
            diffs = '; '.join(comp.get('what_first_differed') or ())
            line += f" | Compare: {tag}{comp['faction']} {comp['target_name']} ({comp['opening_type']}; {diffs})"
        lines.append(line)

    obs_sum = combat.get('observed_openings_summary') or {}
    if obs_sum.get('total', 0) > 0:
        lines.append(
            f"Pre-selector openings: {obs_sum['total']} "
            f"(acted {obs_sum.get('acted', 0)}, rejected {obs_sum.get('rejected_by_selector', 0)}, "
            f"justified {obs_sum.get('justified_skip', 0)}, probable_miss {obs_sum.get('probable_miss', 0)}, "
            f"gap {obs_sum.get('coverage_gap', 0)})."
        )
    pm_by_f = combat.get('probable_misses_by_faction') or {}
    for fac in combat.get('factions') or sorted(pm_by_f):
        pms = pm_by_f.get(fac) or []
        if not pms:
            continue
        pm = pms[0]
        tm = pm.get('timing') or {}
        seq_txt = f"seq {pm['seq_start']}..{pm['seq_end']}" if pm['seq_start'] != pm['seq_end'] else f"seq {pm['seq_start']}"
        lines.append(
            f"Combat probable miss {fac} [{pm['target_class']}] {pm['target_name']} "
            f"({_fmt_g(pm['g0'])}-{_fmt_g(pm['g1'])}, {seq_txt}): "
            f"pw {int(pm['our_pw'] or 0)} vs {int(pm['their_pw'] or 0)}, d={int(pm['distance'] or 0)}, "
            f"slack_cons={tm.get('slack_cons')}s (opt {tm.get('slack_opt')}s); no selector acted or rejected."
        )

    cg = combat.get('coverage_gaps') or {}
    gaps = []
    if cg.get('sfire_missing_on_hostile_orders'):
        gaps.append(f"{cg['sfire_missing_on_hostile_orders']}/{cg.get('hostile_orders_total', 0)} hostile orders without sfire")
    if cg.get('dact_owned_without_result'):
        gaps.append(f"{cg['dact_owned_without_result']}/{cg.get('dact_owned_total', 0)} ArmyFight calls without result ({cg.get('dact_building_without_result', 0)} on buildings)")
    if cg.get('odead_multi_opponent') or cg.get('odead_zero_opponent'):
        gaps.append(f"odead partial ({cg.get('odead_multi_opponent', 0)} multi-opponent, {cg.get('odead_zero_opponent', 0)} no-opponent of {cg.get('odead_total', 0)})")
    if cg.get('fallback_action_omitted'):
        gaps.append(f"{cg['fallback_action_omitted']} footalt fallbacks omitted action")
    if cg.get('ownership_interval_only'):
        gaps.append(f"{cg['ownership_interval_only']} transfers inferred from intervals (no owner_chg)")
    if cg.get('cf2_outcome_events_absent'):
        gaps.append(f"absent outcome events: {', '.join(cg['cf2_outcome_events_absent'])}")
    if cg.get('open_seq_gaps'):
        gaps.append(f"{cg['open_seq_gaps']} pre-selector open seq gaps")
    if cg.get('open_coverage_gaps'):
        gaps.append(f"{cg['open_coverage_gaps']} open episodes with incomplete coverage")
    if gaps:
        lines.append('Combat coverage gaps (missing evidence, not mistakes): ' + '; '.join(gaps) + '.')
    return lines


def format_detail_lines(combat):
    """Detailed per-opening and deduplicated global outcome lines for `mod log --details`."""
    if not combat:
        return []
    lines = ['Combat openings and deduplicated outcomes:']
    for u in combat.get('confirmed_effects') or ():
        iv = u.get('interval') or {}
        lines.append(
            f"  Effect [{u['outcome_class']}/{u['transition_kind']}] {u.get('target_name')} "
            f"{u.get('from_owner')} -> {u.get('to_owner')} ({_fmt_g(iv.get('last_old_g'))}..{_fmt_g(iv.get('first_new_g'))}, "
            f"exact={iv.get('exact')}) contributors={u.get('contributors')} lines={u.get('source_lines', [])[:6]}"
        )
    for fac in combat.get('factions') or ():
        incs = (combat.get('incidents_by_faction') or {}).get(fac) or []
        for inc in incs[:5]:
            lines.append(
                f"  Incident {fac} {inc['incident_kind']} {inc['ids'].get('target_name')} "
                f"({_fmt_g(inc['interval']['g0'])}-{_fmt_g(inc['interval']['g1'])}): {inc['first_supported_break']} "
                f"[lines {inc.get('source_lines', [])[:6]}]"
            )
        pms = (combat.get('probable_misses_by_faction') or {}).get(fac) or []
        for pm in pms[:10]:
            tm = pm.get('timing') or {}
            lines.append(
                f"  Probable miss {fac} [{pm['target_class']}] {pm['target_name']} "
                f"({_fmt_g(pm['g0'])}-{_fmt_g(pm['g1'])}, seq {pm['seq_start']}..{pm['seq_end']}): "
                f"pw {int(pm['our_pw'] or 0)} vs {int(pm['their_pw'] or 0)}, d={int(pm['distance'] or 0)}, "
                f"dep_cons={_fmt_g(tm.get('latest_dep_cons'))} / dep_opt={_fmt_g(tm.get('latest_dep_opt'))}, "
                f"actors={pm.get('actors', [])[:6]} [lines {pm.get('source_lines', [])[:6]}]"
            )
    return lines
