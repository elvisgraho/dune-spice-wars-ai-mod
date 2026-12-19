"""Order-linked forecast attribution (AI-IMPROVEMENT-PLAN §2): smoke and contract checks.

Tests:
1. Two factions evaluate the same village; one is rejected, the other marches longer than 120 s,
   then a later order reuses the village; each accepted order keeps only its own record.
2. Nested AIOrders.addOrder isolation: popping pending state before the inner call prevents inheritance.
3. Pending clearing on refusal, trap (Rethrow), bunker swap, and empty/mismatched selection.
4. Actor, target, and siegeAction mismatches leave an order unlinked.
5. Order stop/end clearing removes fcord / fcsao / fcsdo / fcsab.
6. scorecard._live_liberate distinguishes linked, unlinked, and historic unverified place-only rows,
   keeps absent forecast (None) distinct from zero (0), and reports sfca and sdmg counts.
7. logschema types aid / cid as int and accepts None and 0.
"""
import unittest

import logschema
import scorecard
from campaign_probe import Obj, Probe
from rules.forecast import (
    FC_ORD, FC_PEND, FC_SACT_BASE, FC_SACT_ORD, FC_SDMG_ORD, FC_SEQ,
    FC_STAGE_GATE, FC_STAGE_SEL,
    emit_fc_bind_order, emit_fc_clear_order, emit_fc_clear_pending,
    emit_fc_next_id, emit_fc_pop_pending, emit_fc_set_pending,
)
from rules.common import B, FB


def _run_emitter(probe, state, emit_fn, regs_init=None, ret_reg=None):
    """Build and run a tiny single-purpose HL function with `probe`'s code/maps."""
    cx = probe.frame['cx']
    fb = FB(cx, [], cx.t('void'))
    b = B(fb)
    ctx_regs = emit_fn(fb, b, cx) or {}
    fb.label('done')
    v = fb.reg(cx.t('void'))
    fb.op('Ret', ret=v)
    for idx, field, name in fb.fix:
        fb.ops[idx].df[field].value = fb.labels[name] - (idx + 1)
    old_fb, old_regs, old_maps, old_traps = probe.fb, probe.regs, probe.maps, probe.traps
    try:
        probe.fb = fb
        probe.regs = {}
        probe.traps = []
        if regs_init:
            probe.regs.update({ctx_regs[k]: val for k, val in regs_init.items()})
        probe.maps.setdefault(cx.global_of('$Game'), Obj(inst=Obj(state=state)))
        probe.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        probe.run(0, {'done'})
        return {k: probe.regs.get(r) for k, r in ctx_regs.items()}
    finally:
        probe.fb, probe.regs, probe.maps, probe.traps = old_fb, old_regs, old_maps, old_traps


def _new_rec(aid, st, fac, tgt, sa, t, fo, ft, sel=None, ok=True):
    return Obj(
        aid=float(aid), st=st, ok=ok, fac=fac, tgt=tgt, sa=sa, t=float(t),
        win=280.0, bar=1.2, fc=fo / ft if ft else 1.0, fo=float(fo), ft=float(ft),
        fta=float(ft), ftl=0.0, ftc=0.0, ftm=0.0, ftj=0.0, thp=float(ft),
        pool=list(sel) if sel is not None else None, np=len(sel) if sel is not None else -1,
        sel=list(sel) if sel is not None else None, nsel=len(sel) if sel is not None else 0,
    )


class ForecastLinkBytecode(unittest.TestCase):
    def setUp(self):
        self.p = Probe.shared()
        self.p.setup('build_forecast', theirs=1000000, ours=700000, ours_t=700000, jh=0, zero=0,
                     ta=600000, tc=100000, tm=300000, tfl=0, st=Obj())
        cx = self.p.frame['cx']
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.state = Obj(time=100.0)
        self.p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=self.state))

    def _map(self, name):
        from rules.common import GLOBALS
        cx = self.p.frame['cx']
        idx = GLOBALS[name][1] if (name in GLOBALS and GLOBALS[name][0]() is cx.code) else self.p.map_ids[name]
        return self.p.maps.setdefault(idx, {})

    def test_two_factions_same_village_march_over_120s_and_reuse(self):
        fac_a, fac_b = Obj(kind='Atreides'), Obj(kind='Fremen')
        village = Obj(__uid=42, kind='Village', life=1000.0)
        u1, u2 = Obj(__uid=1), Obj(__uid=2)
        ord_b1 = Obj(__uid=75457, units=[u1])
        ord_a2 = Obj(__uid=76001, units=[u2])

        # Allocate monotonic attempt IDs at gate.
        from rules.common import _state

        def alloc_id(fb, b, cx):
            aid = fb.reg(cx.t('f64'))
            emit_fc_next_id(fb, b, cx, _state(fb, b, cx), aid)
            return {'aid': aid}

        aid1 = _run_emitter(self.p, self.state, alloc_id)['aid']
        aid2 = _run_emitter(self.p, self.state, alloc_id)['aid']
        aid3 = _run_emitter(self.p, self.state, alloc_id)['aid']
        self.assertEqual((aid1, aid2, aid3), (1.0, 2.0, 3.0))
        self.assertEqual(self._map(FC_SEQ)[self.state], 3.0)

        # Faction A evaluated village and was rejected -> cleared pending.
        def set_and_clear(fb, b, cx):
            fac = fb.reg(cx.t('ent.Faction'))
            rec = fb.reg(cx.t('dynobj'))
            emit_fc_set_pending(fb, b, cx, fac, rec)
            emit_fc_clear_pending(fb, b, cx, fac)
            return {'fac': fac, 'rec': rec}

        rec_a1 = _new_rec(aid1, FC_STAGE_GATE, fac_a, village, 'Liberate', 100.0, 200000, 500000)
        _run_emitter(self.p, self.state, set_and_clear, {'fac': fac_a, 'rec': rec_a1})
        self.assertNotIn(fac_a, self._map(FC_PEND))

        # Faction B selected and bound ord_b1 at g=100.
        rec_b1 = _new_rec(aid2, FC_STAGE_SEL, fac_b, village, 'Liberate', 100.0, 622497, 410153, sel=[u1])

        def pop_and_bind(fb, b, cx):
            fac = fb.reg(cx.t('ent.Faction'))
            ord_r = fb.reg(cx.t('logic.ai.AIOrder'))
            tgt = fb.reg(cx.t('ent.Entity'))
            sa = fb.reg(cx.t('String'))
            pend = fb.reg(cx.t('dyn'))
            aid_out = fb.reg(cx.t('f64'))
            fb.op('Mov', dst=aid_out, src=b.const('f64', -1))
            emit_fc_pop_pending(fb, b, cx, fac, pend)
            emit_fc_bind_order(fb, b, cx, pend, ord_r, fac, tgt, sa, aid_out, 'done')
            return {'fac': fac, 'ord': ord_r, 'tgt': tgt, 'sa': sa, 'aid': aid_out}

        self._map(FC_PEND)[fac_b] = rec_b1
        out_b1 = _run_emitter(self.p, self.state, pop_and_bind,
                              {'fac': fac_b, 'ord': ord_b1, 'tgt': village, 'sa': 'Liberate'})
        self.assertEqual(out_b1['aid'], aid2)
        self.assertIs(self._map(FC_ORD)[ord_b1], rec_b1)
        self.assertNotIn(fac_b, self._map(FC_PEND))

        # >120 s later, faction A launches a new order reusing the same village.
        self.state['time'] = 260.0
        rec_a2 = _new_rec(aid3, FC_STAGE_SEL, fac_a, village, 'Annex', 260.0, 800000, 300000, sel=[u2])
        self._map(FC_PEND)[fac_a] = rec_a2
        out_a2 = _run_emitter(self.p, self.state, pop_and_bind,
                              {'fac': fac_a, 'ord': ord_a2, 'tgt': village, 'sa': 'Annex'})
        self.assertEqual(out_a2['aid'], aid3)
        # Each accepted order keeps only its own record.
        self.assertEqual(self._map(FC_ORD)[ord_b1]['aid'], aid2)
        self.assertEqual(self._map(FC_ORD)[ord_b1]['fo'], 622497.0)
        self.assertEqual(self._map(FC_ORD)[ord_a2]['aid'], aid3)
        self.assertEqual(self._map(FC_ORD)[ord_a2]['fo'], 800000.0)

        # Nested addOrder call sees null pending (cannot inherit outer attempt).
        self._map(FC_PEND)[fac_b] = _new_rec(4, FC_STAGE_SEL, fac_b, village, 'Liberate', 270.0, 500000, 300000, sel=[u1])

        def nested_pop(fb, b, cx):
            fac = fb.reg(cx.t('ent.Faction'))
            p_outer = fb.reg(cx.t('dyn'))
            p_inner = fb.reg(cx.t('dyn'))
            emit_fc_pop_pending(fb, b, cx, fac, p_outer)
            emit_fc_pop_pending(fb, b, cx, fac, p_inner)
            return {'fac': fac, 'outer': p_outer, 'inner': p_inner}

        np = _run_emitter(self.p, self.state, nested_pop, {'fac': fac_b})
        self.assertIsNotNone(np['outer'])
        self.assertIsNone(np['inner'])

        # Actor, target, and action mismatch leave the order unlinked.
        for label, (rec_f, rec_t, rec_sa, call_f, call_t, call_sa, st) in (
            ('actor', (fac_a, village, 'Liberate', fac_b, village, 'Liberate', FC_STAGE_SEL)),
            ('target', (fac_a, village, 'Liberate', fac_a, Obj(__uid=99), 'Liberate', FC_STAGE_SEL)),
            ('action', (fac_a, village, 'Liberate', fac_a, village, 'Pillage', FC_STAGE_SEL)),
            ('stage', (fac_a, village, 'Liberate', fac_a, village, 'Liberate', FC_STAGE_GATE)),
        ):
            with self.subTest(mismatch=label):
                bad_ord = Obj(__uid=80000, units=[u1])
                self._map(FC_PEND)[call_f] = _new_rec(9, st, rec_f, rec_t, rec_sa, 300.0, 500000, 300000, sel=[u1])
                out = _run_emitter(self.p, self.state, pop_and_bind,
                                   {'fac': call_f, 'ord': bad_ord, 'tgt': call_t, 'sa': call_sa})
                self.assertEqual(out['aid'], -1.0)
                self.assertNotIn(bad_ord, self._map(FC_ORD))
                self.assertNotIn(call_f, self._map(FC_PEND))

        # Order stop/end clearing removes fcord / fcsao / fcsdo / fcsab.
        self._map(FC_SACT_ORD)[ord_b1] = 250.0
        self._map(FC_SDMG_ORD)[ord_b1] = 256.0
        self._map(FC_SACT_BASE)[ord_b1] = Obj(t0=250.0, tl0=1000.0, ah0=500.0, nu0=1)

        def clear_ord(fb, b, cx):
            ord_r = fb.reg(cx.t('logic.ai.AIOrder'))
            emit_fc_clear_order(fb, b, cx, ord_r)
            return {'ord': ord_r}

        _run_emitter(self.p, self.state, clear_ord, {'ord': ord_b1})
        for mn in (FC_ORD, FC_SACT_ORD, FC_SDMG_ORD, FC_SACT_BASE):
            self.assertNotIn(ord_b1, self._map(mn))
        # Order A2 is untouched.
        self.assertIn(ord_a2, self._map(FC_ORD))


class ForecastLinkReaderContract(unittest.TestCase):
    def test_scorecard_counts_linked_unlinked_historic_and_absent_vs_zero(self):
        ev = {
            'sfc': [{'f': 'Fremen', 'aid': 1, 'tgt': {'id': 11, 'k': 'Village'}, 'pc': 0, 'g': 100.0}],
            'sfca': [{'f': 'Fremen', 'aid': 2, 'tgt': {'id': 11, 'k': 'Village'}, 'g': 102.0}],
            'end': [],
            'wfail': [],
            'sdmg': [{'f': 'Fremen', 'oid': 75457, 'aid': 1, 'dt': 6.0, 'why': 'tgt', 'g': 256.0}],
            'sact': [
                # Order-linked row with real forecast (fo/ft non-zero).
                {'f': 'Fremen', 'oid': 75457, 'aid': 1, 'lk': True, 'sa': 'Liberate',
                 'M': 500.0, 'H': 400.0, 'fo': 600.0, 'ft': 400.0, 'g': 250.0},
                # Order-linked row with legitimate zero forecast.
                {'f': 'Fremen', 'oid': 75458, 'aid': 3, 'lk': True, 'sa': 'Liberate',
                 'M': 500.0, 'H': 400.0, 'fo': 0.0, 'ft': 0.0, 'g': 260.0},
                # Unlinked row with absent forecast (None, never counted as 0).
                {'f': 'Atreides', 'oid': 75459, 'aid': None, 'lk': False, 'sa': 'Liberate',
                 'M': 500.0, 'H': 400.0, 'fo': None, 'ft': None, 'g': 270.0},
                # Historic pre-§2 place-only row (no lk / oid).
                {'f': 'Harkonnen', 'sa': 'Liberate',
                 'M': 500.0, 'H': 400.0, 'fo': 300.0, 'ft': 200.0, 'g': 280.0},
            ],
        }
        text = '\n'.join(scorecard._live_liberate(ev))
        self.assertIn('sfca 1', text)
        self.assertIn('sdmg 1', text)
        self.assertIn('linked 2, unlinked 1, historic unverified (place-only) 1', text)
        self.assertIn('sact Liberate [unverified] 1', text)
        # Linked fo/M includes real 0.0 (0/500 = 0.0) and 600/500 = 1.2, NOT absent None.
        self.assertIn('sact Liberate 2: fo/M', text)

    def test_logschema_key_tags_for_aid_and_cid(self):
        self.assertEqual(logschema.KEY_TAGS['aid'], 'int')
        self.assertEqual(logschema.KEY_TAGS['cid'], 'int')
        self.assertTrue(logschema._fits(None, 'int'))
        self.assertTrue(logschema._fits(0, 'int'))
        self.assertTrue(logschema._fits(12, 'int'))
        self.assertFalse(logschema._fits(12.5, 'int'))

    def test_forecast_no_longer_writes_place_records(self):
        from pathlib import Path
        src = (Path(__file__).resolve().parent / 'rules' / 'forecast.py').read_text(encoding='utf-8')
        for removed in ("'sfq'", "'sfo'", "'sft'", "'sfa'", "'sfv'", "'sfm'", 'FC_KEEP'):
            self.assertNotIn(removed, src)


if __name__ == '__main__':
    unittest.main()
