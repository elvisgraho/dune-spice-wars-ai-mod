"""Contract tests for coalition-partner war protection (`rules/bkill.py`, `rules/victory.py`, `rules/pairs.py`).

Verifies the root-cause fixes for matches 20261219-125941 (g5340) and 20261219-120413 (g7300), where
Harkonnen and Smugglers declared `bkill` war on coalition partner Fremen while fighting #1 Atreides:
1. `build_bkill_tick` (`lv -> rv_w`): `bkrv` (RIVAL) enters only within the contender band
   (`LEAD_HEG * LEAD_KEEP`), keeps with `RIVAL_KEEP` hysteresis on that band, and clears past it.
2. `build_victory_tick` (`v_tgd -> v_t2d`): `vtg2` does NOT backstab a `bkrv` rival that is publicly
   at war with our primary target `tg` while trailing `tg` in Hegemony and finishing strictly slower
   than `tg` (or without a finite finish) and outside `BK_URG_ETA`; still activates `vtg2` for a
   free-riding rival, a rival that catches/overtakes `tg` in Hegemony, a rival finishing at least as
   fast as `tg`, an urgent rival (`<= BK_URG_ETA`), or a newly crowned `bkl` during a `VP_CLOSE` hold.
3. `build_pair_stance` + `build_bkill_propose` (`war2 -> warb`): with `vtg2` unset, an active
   coalition partner reads `ST_PARTNER` and receives no `PK_BKWAR` proposal; with `vtg2` set, a
   genuine second racer reads `ST_LEADER` and receives `PK_BKWAR`."""
import unittest

from campaign_probe import Obj, Probe
from rules import bkstate as bks
from rules.pairs import PK_BKWAR, ST_LEADER, ST_PARTNER
from rules.thresholds import BK_URG_ETA


def _fresh():
    p = Probe.shared()
    p.maps = {i: {} for i in p.map_ids.values()}
    p.logs = []
    p.wars = set()
    p.handlers = {}
    return p


def _heg_handler(p):
    by_name = {'ent.Faction.getResource': lambda f, i: f['h'] if i == 7 else 0.0}
    p.handlers.update({fid: by_name[n] for fid, n in p.names.items() if n in by_name})


class RivalBandContract(unittest.TestCase):
    """`bkill.py` `bkrv` enters on the contender band (`LEAD_HEG * LEAD_KEEP`) and keeps x `RIVAL_KEEP`."""

    def _run_rival(self, *, h_lead, h_other, prev_rival=False):
        p = _fresh()
        m = p.map_ids
        actor = Obj(kind='Harkonnen', h=15000.0)
        lead = Obj(kind='Atreides', h=h_lead)
        other = Obj(kind='Fremen', h=h_other)
        st = Obj()
        if prev_rival:
            p.maps[m[bks.RIVAL]][st] = other
        hl1, hb1, hl2, hb2 = (lead, h_lead, other, h_other) if h_lead >= h_other else (other, h_other, lead, h_lead)
        p.setup('build_bkill_tick', fac=actor, sk=st, eh=True, cur=lead, hl1=hl1, hb1=hb1, hl2=hl2, hb2=hb2)
        _heg_handler(p)
        self.assertEqual(p.run('lv', {'rv_w'}), 'rv_w')
        return p.maps[m[bks.RIVAL]].get(st), p.logs

    def test_outside_contender_band_never_crowns_rival(self):
        # 125941 (gap 2145) and 120413 (gap 3485): both outside LEAD_HEG * LEAD_KEEP (1750)
        for h_lead, h_other in ((23737.0, 21592.0), (26529.0, 23044.0)):
            with self.subTest(gap=h_lead - h_other):
                rv, logs = self._run_rival(h_lead=h_lead, h_other=h_other, prev_rival=False)
                self.assertIsNone(rv)
                self.assertFalse(any(r.get('act') == 'rival' for r in logs))

    def test_inside_contender_band_crowns_rival_and_hysteresis_keeps_then_clears(self):
        enter = bks.LEAD_HEG * bks.LEAD_KEEP
        keep = enter * bks.RIVAL_KEEP
        # 153731 shape (gap 328 < enter): crowns rival
        rv, logs = self._run_rival(h_lead=20410.0, h_other=20082.0, prev_rival=False)
        self.assertIsNotNone(rv)
        self.assertEqual(rv['kind'], 'Fremen')
        self.assertTrue(any(r.get('act') == 'rival' for r in logs))
        # Sitting rival kept between enter and keep
        mid_gap = (enter + keep) / 2.0
        rv_keep, _ = self._run_rival(h_lead=22000.0 + mid_gap, h_other=22000.0, prev_rival=True)
        self.assertIsNotNone(rv_keep)
        # Sitting rival clears past keep
        rv_off, logs_off = self._run_rival(h_lead=22000.0 + keep + 100.0, h_other=22000.0, prev_rival=True)
        self.assertIsNone(rv_off)
        self.assertTrue(any(r.get('act') == 'rival_off' for r in logs_off))


class CoalitionPartnerVtg2Contract(unittest.TestCase):
    """`victory.py` `v_tgd -> v_t2d` protects an active trailing coalition partner while preserving genuine racers."""

    def _run_vtg2(self, *, h_tg, h_c2, d_tg, d_c2, c2_wars_tg=True, lvl=2, swap_bkl=False):
        p = _fresh()
        m = p.map_ids
        us = Obj(kind='Harkonnen', h=15000.0)
        tg = Obj(kind='Atreides', h=h_tg)
        c2 = Obj(kind='Fremen', h=h_c2)
        st = Obj()
        if swap_bkl:
            p.maps[m['bkl']][st] = c2
        else:
            p.maps[m['bkl']][st] = tg
            p.maps[m[bks.RIVAL]][st] = c2
        if d_tg is not None:
            p.maps[m[bks.REAL_ETA]][tg] = d_tg
        if d_c2 is not None:
            p.maps[m[bks.REAL_ETA]][c2] = d_c2
        if c2_wars_tg:
            p.wars = {frozenset({c2, tg})}
        p.setup('build_victory_tick', fac=us, st=st, sk=st, tg=tg, lvl=lvl, bkd=p.maps[m[bks.REAL_ETA]])
        _heg_handler(p)
        self.assertEqual(p.run('v_tgd', {'v_t2d'}), 'v_t2d')
        return p.maps[m[bks.V_TGT2]].get(us)

    def test_active_trailing_coalition_partner_is_not_marked_vtg2(self):
        # Trailing tg in both Hegemony and real finish, outside BK_URG_ETA, and fighting tg -> protected
        self.assertIsNone(self._run_vtg2(h_tg=22500.0, h_c2=21000.0, d_tg=65.0, d_c2=115.0, c2_wars_tg=True))
        # No finite finish (ETA_MAX or absent) while trailing and fighting tg -> protected
        self.assertIsNone(self._run_vtg2(h_tg=22500.0, h_c2=21000.0, d_tg=65.0, d_c2=float(bks.ETA_MAX), c2_wars_tg=True))
        self.assertIsNone(self._run_vtg2(h_tg=22500.0, h_c2=21000.0, d_tg=65.0, d_c2=None, c2_wars_tg=True))

    def test_genuine_second_racer_still_sets_vtg2(self):
        # Free-riding at peace with tg
        self.assertEqual(self._run_vtg2(h_tg=22500.0, h_c2=21000.0, d_tg=65.0, d_c2=115.0, c2_wars_tg=False)['kind'], 'Fremen')
        # Overtaken tg in Hegemony (153731 g4730-6200)
        self.assertEqual(self._run_vtg2(h_tg=24846.0, h_c2=25715.0, d_tg=11.0, d_c2=35.0, c2_wars_tg=True)['kind'], 'Fremen')
        # Faster real finish than tg
        self.assertEqual(self._run_vtg2(h_tg=22500.0, h_c2=21000.0, d_tg=40.0, d_c2=30.0, c2_wars_tg=True)['kind'], 'Fremen')
        # Urgent real finish (<= BK_URG_ETA)
        self.assertEqual(self._run_vtg2(h_tg=28800.0, h_c2=28200.0, d_tg=4.0, d_c2=float(BK_URG_ETA), c2_wars_tg=True)['kind'], 'Fremen')
        # New consensus leader `bkl` during a VP_CLOSE hold on previous target `tg`
        self.assertEqual(self._run_vtg2(h_tg=24000.0, h_c2=23500.0, d_tg=20.0, d_c2=25.0, c2_wars_tg=True, swap_bkl=True)['kind'], 'Fremen')


class StanceAndProposeCoalitionContract(unittest.TestCase):
    """End-to-end stance + `PK_BKWAR` proposal contract for coalition partner vs genuine second racer."""

    def _run_stance_and_propose(self, *, h_lead, h_other, set_vtg2):
        p = _fresh()
        m = p.map_ids
        us = Obj(kind='Harkonnen', h=15000.0, aiController=None)
        lead = Obj(kind='Atreides', h=h_lead)
        other = Obj(kind='Fremen', h=h_other)
        st = Obj(time=5340.0)
        p.wars = {frozenset({us, lead}), frozenset({other, lead})}
        p.maps[m[bks.PLAN_LEVEL]][us] = 2
        p.maps[m[bks.V_TGT]][us] = lead
        if set_vtg2:
            p.maps[m[bks.V_TGT2]][us] = other
        frame = p.frames['build_pair_stance']
        p.setup('build_pair_stance')
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=st))
        _heg_handler(p)
        p.handlers[frame['defend']] = lambda f: None
        p.regs.update({0: us, 1: other})
        self.assertEqual(p.run(0, {'end'}), 'end')
        stance = p.regs[frame['res']]

        p.setup('build_bkill_propose', fac=us, st=st, t=5340.0)
        self.assertEqual(p.run('war2', {'warb'}), 'warb')
        bkwar = p.maps[m[f'pp{PK_BKWAR}']].get(us, {}).get(other)
        return stance, bkwar

    def test_coalition_partner_reads_partner_and_gets_no_bkwar(self):
        stance, bkwar = self._run_stance_and_propose(h_lead=23794.0, h_other=21640.0, set_vtg2=False)
        self.assertEqual(stance, ST_PARTNER)
        self.assertIsNone(bkwar)

    def test_genuine_second_racer_reads_leader_and_gets_bkwar(self):
        stance, bkwar = self._run_stance_and_propose(h_lead=21925.0, h_other=22332.0, set_vtg2=True)
        self.assertEqual(stance, ST_LEADER)
        self.assertEqual(bkwar, 5340.0)


if __name__ == '__main__':
    unittest.main()
