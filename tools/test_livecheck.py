"""scorecard.livecheck parses the 19805a6 rows without crashing (older logs, missing fields, junk values). No thresholds."""
import unittest

import aireport
import logfeedback
import scorecard

LINES = '''AIMOD {e : wflee, f : Atreides, a : {id : 7, k : Army, o : Atreides}, rock : 1, d : 50.0, pl : 120.0, still : true, w : 3, ok : true, t : 1.0, g : 100.0}
AIMOD {e : wsafe, f : Atreides, a : {id : 7, k : Army, o : Atreides}, dt : 20.0, n : 2, pl : 130.0, sd : 5, ord0 : 4, ord1 : 4, t : 2.0, g : 130.0}
AIMOD {e : weaten, o : Atreides, a : 0, fled : -1, moves : 0, t : 3.0, g : 200.0}
AIMOD {e : weaten, o : null, a : {id : 8, k : Renegades_Trooper, o : null}, fled : -1, moves : -1, t : 3.0, g : 201.0}
AIMOD {e : rot, f : Atreides, act : out, a : 3, hp% : 40.0, hp0 : 40.0, t : 4.0, g : 300.0}
AIMOD {e : rot, f : Atreides, act : back, a : 3, hp% : 80.0, hp0 : 40.0, t : 4.0, g : 400.0}
AIMOD {e : bcamp, f : Harkonnen, act : skip, why : busy, t : 5.0, g : 500.0}
AIMOD {e : bcamp, f : Harkonnen, act : kstrike, why : ring, arr : 4, sup : 5, hold : 0, ring : 9000.0, t : 5.0, g : 510.0}
AIMOD {e : bcamp, f : Harkonnen, act : kabort, ring : 100.0, need : 400.0, t : 5.0, g : 520.0}
AIMOD {e : bcamp, f : Harkonnen, act : wave, K : 3, A : 4, since : 30.0, nw : 2, hp% : 55, t : 5.0, g : 530.0}
AIMOD {e : bcamp, f : Harkonnen, act : direct, n : 4, ns : 3, dmin : 20.0, age : 12.0, t : 5.0, g : 540.0}
AIMOD {e : vplan, f : Harkonnen, kd : 10.5, hp% : 60, mode : run, why : disrupt, lvl : 1, elr : 9, en : 7, need : villages, gap : -, fb : deny, imm : 0, rev : 720, soon : Atreides, sd : 9, t : 6.0, g : 600.0}
AIMOD {e : vplan, f : Fremen, lead : Atreides, plan : deny, why : deny, lvl : 0, need : market, gap : market, imm : 1, en : 7, t : 6.0, g : 600.0}
AIMOD {e : bkill, f : Harkonnen, act : level, lvl : 2, why : intervene, t : 6.0, g : 601.0}
AIMOD {e : opick, f : Harkonnen, s : {id : 9, k : Village}, p : 5.0, pay : 1.5, bn : 0.0, mv : 30, cr : 1, fy : 0, t : 7.0, g : 700.0}
AIMOD {e : oppress, f : Harkonnen, r : 1, t : 7.0, g : 701.0}
AIMOD {e : bstall, f : Harkonnen, s : {id : 9, k : Village}, k : 1, r : 157, for : 1.0, t : 8.0, g : 800.0}
AIMOD {e : bstall, f : Harkonnen, s : {id : 9, k : Village}, k : 1, r : 157, for : 2.0, t : 8.0, g : 810.0}
AIMOD {e : esteer, f : Harkonnen, s : {id : 9, k : Village}, k : 1, sc : 1.0, why : full, new : 0, t : 8.0, g : 820.0}
AIMOD {e : sfc, f : Fremen, k : 1, tgt : {id : 11, k : Village}, fc% : 10, ours : 5.0, theirs : 6.0, pc : 0, t : 9.0, g : 900.0}
AIMOD {e : end, f : Fremen, sa : Liberate, why : Cancel, ph : 1, tgt : {id : 11, k : Village}, t : 9.0, g : 910.0}
AIMOD {e : sact, f : Fremen, sa : Liberate, tgt : {id : 11, k : Village}, H : 100.0, M : 200.0, fo : 150.0, ft : 80.0, t : 9.0, g : 905.0}
AIMOD {e : wfail, f : Fremen, tgt : {id : 11, k : Village}, r : 1, oid : 5, sa : Liberate, t : 9.0, g : 912.0}
AIMOD {e : dmz, f : Fremen, act : war, vs : Harkonnen, r : 3, t : 10.0, g : 1000.0}
AIMOD {e : opfail, f : Fremen, op : MGearSabotage, why : basekill, r : -1, t : 10.0, g : 1010.0}'''

DIP_ETC = [
    {'e': 'dsend', 'f': 'Atreides', 'to': 'Fremen', 'r': 1, 'stl': 2, 'ot': 5.0, 'g': 1000.0},
    {'e': 'dsend', 'f': 'Atreides', 'to': 'Fremen', 'r': 2, 'stl': 2, 'ot': 6.0, 'g': 1010.0},
    {'e': 'dans', 'f': 'Fremen', 'from': 'Atreides', 'act': 'confirm', 'r': 1, 'ot': 5.0, 'g': 1001.0},
    {'e': 'dans', 'f': 'Fremen', 'from': 'Atreides', 'act': 'refuse', 'exp': True, 'ot': 6.0, 'g': 1011.0},
    {'e': 'dans', 'f': 'Fremen', 'from': 'Atreides', 'act': 'confirm', 'r': 2, 'ot': 7.0, 'g': 1020.0},
    {'e': 'dans', 'f': 'Fremen', 'from': 'Atreides', 'act': 'confirm', 'r': 2, 'ot': 7.0, 'g': 1021.0},
    {'e': 'dans', 'f': 'Fremen', 'from': 'Atreides', 'act': 'refuse', 'why': 'confirm', 'r': 1, 'fr': 2, 'ot': 7.0, 'g': 1021.0},
    {'e': 'dwar', 'f': 'Harkonnen', 'to': 'Atreides', 'r': 1, 'g': 1020.0},
    {'e': 'dtrt', 'f': 'Atreides', 'to': 'Fremen', 'k': 1, 're': 0, 'g': 1002.0},
    {'e': 'dtend', 'f': 'Atreides', 'to': 'Fremen', 'k': 1, 'age': 3000.0, 'g': 1500.0},
    {'e': 'choam', 'f': 'Atreides', 'why': 'seed', 'sh': 10, 'bp': 500, 'tot': 200, 'eta': 40.0, 'lim': 'money', 'g': 900.0},
    {'e': 'choam', 'f': 'Atreides', 'why': 'buy', 'sh': 30, 'bp': 1400, 'tot': 210, 'eta': 20.0, 'lim': 'cd', 'g': 990.0},
    {'e': 'chbuy', 'f': 'Atreides', 'why': 'build', 'm': 'bid', 'px': 90, 'ceil': 1000, 'n': 5, 'bp1': 5100, 'g': 991.0},
    {'e': 'chbuy', 'f': 'Atreides', 'why': 'price', 'm': 'route', 'px': 500, 'ceil': 450, 'n': 0, 'bp1': 4000, 'g': 992.0},
    {'e': 'econ', 'f': 'Atreides', 'sres': 100.0, 'sfr': 50.0, 'dsolf': 7.0, 'g': 995.0},
    {'e': 'cnf', 'f': 'Atreides', 'n': 1, 'inf': 10.5, 'cv': 500.0, 'us': 15, 'pl': 3, 'g': 600.0},
    {'e': 'cnf', 'f': 'Fremen', 'n': 1, 'inf': 10.0, 'cv': 0.0, 'us': 12, 'pl': 3, 'g': 600.0},
    {'e': 'cnr', 'n': 1, 'r': 'Governor', 'v0': 20, 'v1': 5, 'wi': 0, 'wk': 'Atreides', 'gov': 'Atreides', 'grem': 3000, 'g': 600.0},
    {'e': 'cnv', 'n': 1, 'r': 'Governor', 'f': 'Atreides', 'v': 20, 'fr': 0, 'w': True, 'g': 600.0},
    {'e': 'cnest', 'f': 'Fremen', 'why': 'seed', 'lim': 'inel', 'd': 0, 'g': 610.0},
    {'e': 'opsurv', 'f': 'Fremen', 'p': 0, 'm': 1, 'det': 1, 'by': 'Harkonnen', 'g': 1000.0},
    {'e': 'opsurv', 'f': 'Fremen', 'p': 1, 'm': 3, 'det': 1, 'g': 1010.0},
    {'e': 'opsurv', 'f': 'Fremen', 'p': 3, 'm': 4, 'det': 0, 'g': 1100.0},
    {'e': 'opcell', 'f': 'Fremen', 'why': 'det', 'drop': 'X', 'g': 1005.0},
    {'e': 'opcfail', 'f': 'Fremen', 'why': 'det', 'drop': 'X', 'er': 2, 'g': 1006.0},
    {'e': 'rsteer', 'f': 'Fremen', 'why': 'pick', 'pick': 'SupportStructures', 'g': 700.0},
    {'e': 'cfire', 'f': 'Fremen', 'choice': 'wait', 'why': 'short', 'g': 800.0},
    {'e': 'opcast', 'f': 'Fremen', 'op': 'MToxicVapors', 'why': 'x', 'g': 900.0},
]


class LiveCheck(unittest.TestCase):
    def test_every_area_reports(self):
        out = '\n'.join(scorecard.livecheck(aireport.parse_lines(LINES.splitlines())))
        for word in ('worm:', 'rotation:', 'base kill:', 'victory:', 'oppression:', 'construction:', 'liberation:',
                     'war/ops refusals:'):
            self.assertIn(word, out)
        self.assertNotIn('summary failed', out)

    def test_new_rows_report(self):
        out = '\n'.join(scorecard.livecheck(DIP_ETC))
        for word in ('diplomacy:', 'accepted 1', 'expired 1', 'confirm failed 1 offers (2 rows,', 'refused after a failed confirm 1', 'choam:', 'share 14.0%', 'chbuy: rows 2', 'Atreides 51.0%', 'council:', 'mismatch 1 of 2', 'governor Atreides',
                     'survival ops:', 'opcfail 1', 'HELD SEARCH NOT RELEASED', 'research steering:', 'cease fire:', 'toxic vapors:'):
            self.assertIn(word, out)
        self.assertNotIn('summary failed', out)

    def test_choam_missing_after_day_30(self):
        out = scorecard.livecheck([{'e': 'econ', 'f': 'Atreides', 'g': 1200.0}])
        self.assertTrue(any('choam: NO row' in x for x in out))

    def test_market_uses_final_settlement_and_survives_event_filters(self):
        pre = dict(e='choam', f='Corrino', g=1200., sh=701, tot=1411, bp=4968, eta=1)
        buy = dict(e='chbuy', f='Corrino', g=1200., sh1=706, tot=1411, bp1=5003, n=5)
        rows = [pre, buy, dict(buy, n=0, g=1201., sh1=0)]
        self.assertIn('share 50.03% sh 706/1411 after buy', '\n'.join(scorecard.livecheck(rows)))
        self.assertIn('sh 701/1411 eta', '\n'.join(scorecard.livecheck(rows + [dict(pre, g=1202.)])))
        self.assertIn('bought 1 lots', '\n'.join(scorecard.livecheck([buy], session_rows=rows)))
        filtered = scorecard.livecheck([dict(e='econ', g=1202.)], session_rows=rows)
        self.assertNotIn('choam: NO row', '\n'.join(filtered))

    def test_old_or_junk_rows_do_not_crash(self):
        self.assertNotIn('summary failed', '\n'.join(scorecard.livecheck([])))
        junk = [{'e': k, 'act': x, 'f': None, 'r': 'x', 'ph': {}, 'pl': 'nan', 'hp': None, 'why': None}
                for k in scorecard.LIVE_KINDS for x in ('war', 'level', 'skip', 'out', 'wave', None)]
        self.assertNotIn('summary failed', '\n'.join(scorecard.livecheck(junk)))

    def test_batch_lines(self):
        ev = [{'e': 'snap', 'f': 'Atreides', 'sol': 1000, 'spi': 100, 'g': 600.0},
              {'e': 'snap', 'f': 'Atreides', 'sol': 10, 'spi': 100, 'g': 660.0},
              {'e': 'dsend', 'f': 'Atreides', 'to': 'Fremen', 'r': 1, 'stl': 'Normal', 'g': 630.0, 'stre': '[ImproveRelations]',
               'sres': [{'qty': 800.0, 'res': 'Solari'}, {'qty': 40.0, 'res': 'Spice'}]},
              {'e': 'dwar', 'f': 'Atreides', 'to': 'Fremen', 'r': 1, 'g': 700.0},
              {'e': 'pdec', 'f': 'Atreides', 'to': 'Fremen', 'act': 'war', 'why': 'x', 'g': 700.0},
              {'e': 'vheg', 'f': 'Atreides', 'fin': 20.0, 'fin0': 25.0, 'cn': 1, 'cm': 0, 'sv': 5, 'td': 0, 'g': 1530.0},
              {'e': 'hadd', 'f': 'Atreides', 'src': 'ImperialTaxPaid', 'v': 100000, 'g': 1500.0},
              {'e': 'afocus', 'f': 'Atreides', 'st': 'set', 'g': 100.0},
              {'e': 'gfx', 'f': 'Atreides', 'st': 'boost', 'g': 101.0},
              {'e': 'opvan', 'f': 'Fremen', 'op': 'CellSearch', 's': None, 'g': 5.0},
              {'e': 'opvan', 'f': 'Fremen', 'op': 'CellSearch', 's': 3, 'g': 6.0}]
        out = '\n'.join(scorecard.livecheck(ev))
        for word in ('dsend with resources 1 (qty/stock-at-offer pairs 2', 'qty > ceil(0.5 x stock at offer) 1 (stl Normal 1; vs the snap before alone 1', 'below 10% of the stock before 1'.replace('below', '<').replace('< 10%', '< 10%'),
                     'vheg 1 rows, factions 1', 'rows cn>0 1 cm>0 0 sv>0 1', 'tax times from the rows (hadd ImperialTaxPaid): g1500): 1 of 1', 'afocus Atreides set 1',
                     'gfx 1 (st boost 1; boost 1 wait 0 done 0 holdend 0)', 'pdec 1 act war 1', 'dwar 1: on a partner 0, within 120 s of our dsend 1',
                     'with s 1, without s 1'):
            self.assertIn(word, out)
        zero = '\n'.join(scorecard.livecheck([{'e': 'econ', 'f': 'Atreides', 'g': 1.0}]))
        self.assertIn('vheg 0 rows', zero)
        self.assertIn('afocus 0 rows, gfx 0 rows', zero)

    def test_offer_cap_allows_growth_within_a_snap_interval(self):
        # Plascrete 110 at the snap, 169 at the offer (growth), 76 given = ceil(169 / 2) - 9: capped, not over; a whole-stock offer is
        snap = lambda g, pc: {'e': 'snap', 'f': 'Atreides', 'pc': pc, 'g': g}
        give = lambda g, q: {'e': 'dsend', 'f': 'Atreides', 'to': 'Fremen', 'r': 1, 'stl': None, 'g': g, 'sres': [{'qty': q, 'res': 'Plascrete'}]}
        out = '\n'.join(scorecard.livecheck([snap(0.0, 110.0), give(20.0, 76.0), snap(30.0, 93.0)]))
        self.assertIn('qty > ceil(0.5 x stock at offer) 0 (stl Normal 0; vs the snap before alone 1', out)
        out = '\n'.join(scorecard.livecheck([snap(0.0, 110.0), give(20.0, 150.0), snap(30.0, 3.0)]))
        self.assertIn('qty > ceil(0.5 x stock at offer) 1 (stl Normal 0; vs the snap before alone 1', out)

    def test_leader_funding_line(self):
        row = lambda g, **kw: {'e': 'dlead', 'f': 'Fremen', 'to': 'Atreides', 'act': 'send', 'dn': True, 'dfc': False, 'fed': 'Spice',
                               'rt': 'heg', 'rsp': 'disrupt', 'g': g, **kw}
        out = '\n'.join(scorecard.livecheck([row(10.0), row(20.0), row(30.0), row(40.0, act='answer', dn=False, dfc=True)]))
        for word in ('dlead 4 act', 'refused 3', 'allowed (own deficit) 1', 'refused sends repeat: 3'):
            self.assertIn(word, out)

    def test_plan_consistency_line(self):
        tgt = lambda o: {'id': 1, 'k': 'Village', 'o': o}
        ev = [{'e': 'dtrt', 'f': 'Atreides', 'to': 'Fremen', 'k': 'ImproveRelations', 'g': 100.0},
              {'e': 'dans', 'f': 'Fremen', 'from': 'Atreides', 'act': 'confirm', 'r': 1, 'ot': 5.0, 'stre': ['ImproveRelations'], 'g': 100.0},
              {'e': 'dans', 'f': 'Fremen', 'from': 'Atreides', 'act': 'cancel', 'ot': 5.0, 'g': 101.0},
              {'e': 'pdec', 'f': 'Atreides', 'to': 'Fremen', 'act': 'war', 'why': 'dmz', 'st': 0, 'g': 150.0},
              {'e': 'pdec', 'f': 'Fremen', 'to': 'Atreides', 'act': 'truce', 'g': 150.0},
              {'e': 'dtend', 'f': 'Atreides', 'to': 'Fremen', 'k': 'ImproveRelations', 'age': 5000, 'g': 150.0},
              {'e': 'dwar', 'f': 'Atreides', 'to': 'Fremen', 'r': 1, 'st0': 'Peace', 'g': 150.0},
              {'e': 'dwar', 'f': 'Fremen', 'to': 'Smugglers', 'r': 1, 'st0': 'Peace', 'g': 160.0},
              {'e': 'dbrk', 'f': 'Fremen', 'to': 'Harkonnen', 'k': 'ImproveRelations', 'r': 2, 'st0': 'War', 'g': 170.0},
              {'e': 'order', 'oid': 1, 'f': 'Atreides', 'tgt': tgt('Fremen'), 'act': 'ArmySiege', 'g': 90.0},
              {'e': 'order', 'oid': 2, 'f': 'Atreides', 'tgt': tgt('Fremen'), 'act': 'ArmySiege', 'g': 120.0},
              {'e': 'order', 'oid': None, 'f': 'Atreides', 'tgt': tgt('Fremen'), 'act': 'ArmyFight', 'g': 121.0},
              {'e': 'stop', 'oid': 1, 'g': 400.0},
              {'e': 'strike', 'act': 'start', 'a': {'o': 'Atreides'}, 'en': {'o': 'Fremen'}, 'g': 130.0}]
        out = '\n'.join(scorecard.livecheck(ev, {'setup': {'controls': {'Fremen': 'mod', 'Atreides': 'mod'}}}))
        for word in ('double response 1 (offer answered twice 1, pair acted twice in a pass 0)', 'contradictory declaration 2 (after an offer sent/accepted 1, on a partner 0, no pair decision 1)', 'unrouted war 1',
                     'treaty broken for war 1 (info) [Atreides->Fremen g150 dmz age 50s bought n]',
                     'stale offensive command 3 (order kept after peace 1, issued under peace 1, strike under peace 1)'):
            self.assertIn(word, out)
        self.assertNotIn('plan consistency', '\n'.join(scorecard.livecheck([{'e': 'econ', 'f': 'Atreides', 'g': 1.0}])))
        self.assertIn('pair acted twice in a pass 1', '\n'.join(scorecard.livecheck(ev + [ev[3]])))

    def test_declaration_context_survives_filters_and_respects_control(self):
        launch = {'setup': {'controls': {'Corrino': 'mod', 'Fremen': 'vanilla'}}}
        war = dict(e='dwar', f='Corrino', to='Ecaz', r=1, g=99.)
        wars = [war, dict(war, f='Fremen'), dict(war, f='Vernius'), dict(war, g=110.), dict(war, g=120.)]
        toggle = dict(e='call', f='Corrino', fn='Faction.set_isAI', a1=False, g=100.)
        context = wars + [dict(war, e='pdec', act='war'), toggle, dict(toggle, a1=True, g=120.)]
        out = scorecard.scorecard(wars, launch, context)
        self.assertIn('contradictory declaration 1', out)
        self.assertIn('AI off 1, unknown 1, vanilla 1', out)
        self.assertIn('[war Corrino->Ecaz g120]', out)

    def test_order_of_the_war_that_ended_the_treaty_is_not_issued_under_peace(self):
        # the war ends the treaty inside its own call (dtend first), and the same pass issues the siege: an order row after the dtend
        # of that second is a war order; one before it was issued under peace. An old truce whose treaty ended is no partner.
        tgt = {'id': 1, 'k': 'Village', 'o': 'Fremen'}
        pair = {'f': 'Smugglers', 'to': 'Fremen'}
        order = lambda oid, line: {'e': 'order', 'oid': oid, 'f': 'Smugglers', 'tgt': tgt, 'act': 'ArmySiege', 'g': 500.0, '_line': line}
        ev = [{'e': 'pdec', 'f': 'Fremen', 'to': 'Smugglers', 'act': 'truce', 'r': 1, 'g': 100.0},
              {'e': 'dtrt', **pair, 'k': 'ImproveRelations', 'g': 101.0},
              order(1, 10),
              {'e': 'dtend', **pair, 'k': 'ImproveRelations', 'age': 40000, 'g': 500.0, '_line': 20},
              {'e': 'dwar', **pair, 'r': 1, 'st0': 'Peace', 'bk': 0, 'g': 500.0, '_line': 21},
              {'e': 'pdec', **pair, 'act': 'war', 'why': 'dmz', 'st': 0, 'g': 500.0},
              order(2, 22)]
        out = '\n'.join(scorecard.livecheck(ev))
        self.assertIn('issued under peace 1', out)
        self.assertIn('dwar 1: on a partner 0', out)
        out = '\n'.join(scorecard.livecheck([e for e in ev if e.get('oid') != 1]))
        self.assertIn('issued under peace 0', out)  # the war order after the dtend alone is no case

    def test_diplomacy_cases_line(self):
        tgt = lambda o: {'id': 1, 'k': 'Village', 'o': o}
        pact = {'stre': '[ImproveRelations]', 'rtre': '[ImproveRelations]'}
        ev = [{'e': 'dsend', 'f': 'Fremen', 'to': 'Smugglers', 'r': 16, **pact, 'ot': 0.0, 'g': 100.0},
              {'e': 'dsend', 'f': 'Smugglers', 'to': 'Fremen', 'r': 1, **pact, 'ot': 105.0, 'g': 105.0},
              {'e': 'dtrt', 'f': 'Smugglers', 'to': 'Fremen', 'k': 'ImproveRelations', 'st0': 'War', 'st1': 'Peace', 'g': 106.0},
              {'e': 'order', 'oid': 1, 'f': 'Harkonnen', 'tgt': tgt('Fremen'), 'act': 'ArmySiege', 'g': 50.0},
              {'e': 'order', 'oid': 2, 'f': 'Smugglers', 'tgt': tgt('Fremen'), 'act': 'ArmySiege', 'g': 50.0},
              {'e': 'stop', 'oid': 2, 'src': 'AIOrders.onEvent', 'g': 106.0},
              {'e': 'stop', 'oid': 1, 'src': 'AIOrders.onEvent', 'g': 106.0},
              {'e': 'vplan', 'f': 'Fremen', 'lead': None, 'g': 90.0}, {'e': 'vplan', 'f': 'Fremen', 'lead': 'Atreides', 'g': 130.0},
              {'e': 'dsend', 'f': 'Harkonnen', 'to': 'Fremen', 'r': 1, 'ot': 120.0, 'g': 120.0},
              {'e': 'dans', 'f': 'Fremen', 'from': 'Harkonnen', 'act': 'refuse', 'ot': 120.0, 'g': 135.0}]
        out = next(x for x in scorecard.livecheck(ev) if x.startswith('diplomacy cases'))
        for word in ('both sides offered 1 (one sent 1)', 'unaffordable pact offer 1 (pair signed within 120 s 1)',
                     'third-party treaty 1 (live order of a third faction on a party 1, stopped by it 1)',
                     'war->peace 1 (live offensive order of the pair 1, alive 1 s later 0)', 'offers spanning a leader change 1 (refuse 1)'):
            self.assertIn(word, out)
        self.assertEqual([x for x in scorecard.livecheck([{'e': 'econ', 'f': 'Atreides', 'g': 1.0}]) if x.startswith('diplomacy cases')], [])

    def test_vanilla_offer_and_ended_order_are_not_contradictions(self):
        pair = {'f': 'Harkonnen', 'to': 'Atreides'}
        trade = {'e': 'dsend', **pair, 'r': 1, 'stl': None, 'stre': '[TradeAgreement,PoliticalAgreement]', 'rtre': '[TradeAgreement,PoliticalAgreement]', 'g': 100.0}
        war = [{'e': 'dwar', **pair, 'r': 1, 'st0': 'Peace', 'bk': 0, 'g': 200.0},
               {'e': 'pdec', **pair, 'act': 'war', 'why': 'dmz', 'st': 0, 'g': 200.0}]
        # a refused vanilla trade-agreement offer 100 s before a decided war is no contradiction; our own pact offer is
        out = '\n'.join(scorecard.livecheck([trade] + war))
        self.assertIn('contradictory declaration 0 (after an offer sent/accepted 0', out)
        self.assertIn('within 120 s of our dsend 0', out)
        out = '\n'.join(scorecard.livecheck([{**trade, 'stre': '[ImproveRelations]', 'rtre': '[ImproveRelations]'}] + war))
        self.assertIn('contradictory declaration 1 (after an offer sent/accepted 1', out)
        self.assertIn('within 120 s of our dsend 1', out)
        # an order that ended with an `end` row (units dead) before a later treaty is not kept after it
        tgt = {'id': 1, 'k': 'Village', 'o': 'Atreides'}
        order = {'e': 'order', 'oid': 7, 'f': 'Harkonnen', 'tgt': tgt, 'act': 'ArmySiege', 'g': 50.0}
        peace = {'e': 'dtrt', **pair, 'k': 'ImproveRelations', 'g': 150.0}
        self.assertIn('order kept after peace 1', '\n'.join(scorecard.livecheck([order, peace])))
        self.assertIn('order kept after peace 0', '\n'.join(scorecard.livecheck([order, {'e': 'end', 'oid': 7, 'f': 'Harkonnen', 'g': 120.0}, peace])))

    def test_stale_reconfirm_is_noise_not_a_failed_confirm(self):
        row = lambda r, ot, g: {'e': 'dans', 'f': 'Atreides', 'from': 'Fremen', 'act': 'confirm', 'why': 'orig', 'r': r, 'ot': ot, 'g': g}
        ev = [row(2, 9.0, 10.0)] + [row(64, None, 11.0 + i) for i in range(5)]
        out = '\n'.join(scorecard.livecheck(ev))
        self.assertIn('confirm failed 1 offers (1 rows, Invalid 1)', out)
        self.assertIn('stale re-confirm 5 rows', out)

    def test_unrouted_war_counts_from_dstat_and_falls_back_to_dbrk(self):
        war = lambda f, to, g: {'e': 'dwar', 'f': f, 'to': to, 'r': 1, 'st0': 'Peace', 'g': g}
        stat = lambda f, to, st0, st1, g: {'e': 'dstat', 'f': f, 'to': to, 'st0': st0, 'st1': st1, 'g': g}
        brk = {'e': 'dbrk', 'f': 'Fremen', 'to': 'Harkonnen', 'k': 'ImproveRelations', 'r': 2, 'st0': 'War', 'g': 170.0}
        ev = [war('Atreides', 'Fremen', 150.0), stat('Atreides', 'Fremen', 'Peace', 'War', 150.0),  # routed
              stat('Fremen', 'Harkonnen', 'Neutral', 'War', 170.0),  # treason with no treaty: only dstat sees it
              stat('Fremen', 'Smugglers', 'War', 'Peace', 180.0),  # a truce is not a war
              {'e': 'econ', 'f': 'Atreides', 'g': 1.0}]
        self.assertIn('unrouted war 1', '\n'.join(scorecard.livecheck(ev)))
        self.assertIn('unrouted war 1', '\n'.join(scorecard.livecheck([dict(ev[0], r=16), ev[1]])))
        self.assertIn('unrouted war 0', '\n'.join(scorecard.livecheck([ev[1]], session_rows=ev)))
        self.assertIn('unrouted war 1', '\n'.join(scorecard.livecheck([war('Atreides', 'Fremen', 150.0), brk])))
        self.assertIn('unrouted war 0', '\n'.join(scorecard.livecheck(
            [war('Atreides', 'Fremen', 150.0), stat('Fremen', 'Atreides', 'Peace', 'War', 150.0)])))
        # a log with dstat does not also count its dbrk (the same treason would be two)
        self.assertIn('unrouted war 1', '\n'.join(scorecard.livecheck(
            [stat('Fremen', 'Harkonnen', 'Peace', 'War', 170.0), brk])))

    def test_default_report_carries_the_section(self):
        events = aireport.parse_lines(LINES.splitlines())
        text = logfeedback.format_feedback(logfeedback.analyze(events))
        self.assertIn('Live checks', text)

    def test_roleplay_verdicts(self):
        on = [{'e': 'rpon', 'f': 'Atreides', 'to': 'Fremen', 'until': None, 'rule': 0, 'g': 0.0},
              {'e': 'rpon', 'f': 'Fremen', 'to': 'Atreides', 'until': 2400.0, 'rule': 0, 'g': 0.0}]
        blk = lambda f, to, src, g: {'e': 'rpblk', 'f': f, 'to': to, 'src': src, 'M': 900.0, 'E': 400.0, 'g': g}  # noqa: E731
        line = lambda ev, pair: next(x for x in scorecard.livecheck(ev) if x.startswith(f'roleplay {pair}'))  # noqa: E731
        self.assertEqual([x for x in scorecard.livecheck([{'e': 'econ', 'f': 'Atreides', 'g': 1.0}]) if 'roleplay' in x], [])
        # blocked choices, a refusal-free match: ok; nothing blocked: inconclusive
        ok = on + [blk('Atreides', 'Fremen', 'pguard', 1490.0), blk('Atreides', 'Fremen', 'dmz', 3305.0)]
        out = line(ok, 'Atreides->Fremen')
        self.assertIn(': ok', out)
        self.assertIn('blocked 2 [dmz x1', out)
        self.assertIn('inconclusive', line(ok, 'Fremen->Atreides'))
        self.assertIn('expired at g 2400', line(ok, 'Fremen->Atreides'))
        # dtru on the pair counts as the ban having bitten
        self.assertIn(': ok', line(on + [{'e': 'dtru', 'f': 'Fremen', 'to': 'Atreides', 'src': 'action', 'g': 500.0}], 'Fremen->Atreides'))
        # a declaration before until is a violation, after until it is allowed
        self.assertIn('VIOLATION | voluntary dwar 1', line(on + [{'e': 'dwar', 'f': 'Fremen', 'to': 'Atreides', 'r': 1, 'g': 1190.0}], 'Fremen->Atreides'))
        self.assertNotIn('VIOLATION', line(on + [blk('Fremen', 'Atreides', 'bk', 1000.0), {'e': 'dwar', 'f': 'Fremen', 'to': 'Atreides', 'r': 1, 'g': 2500.0}],
                                           'Fremen->Atreides'))
        # War without a same-pair dwar is treason or an effect; a routed one is not counted twice, a refused dwar still counts
        stat = {'e': 'dstat', 'f': 'Atreides', 'to': 'Fremen', 'st0': 'Peace', 'st1': 'War', 'g': 700.0}
        self.assertIn('VIOLATION | voluntary dwar 0 | War without dwar (treason or an effect, unattributed) 1', line(on + [stat], 'Atreides->Fremen'))
        self.assertIn('voluntary dwar 1 | War without dwar (treason or an effect, unattributed) 0',
                      line(on + [stat, {'e': 'dwar', 'f': 'Atreides', 'to': 'Fremen', 'r': 3, 'g': 700.0}], 'Atreides->Fremen'))
        # the op veto row has no `to`: counted per actor on each of its lines, never as a pair block
        veto = {'e': 'rpblk', 'f': 'Atreides', 'src': 'op', 'op': 'MMaraudersRaid', 'g': 800.0}
        out = line(on + [veto, veto], 'Atreides->Fremen')
        self.assertIn('ops vetoed 2 [', out)
        self.assertIn('MMaraudersRaid', out)
        self.assertIn('inconclusive', out)
        self.assertNotIn('ops vetoed', line(on + [veto], 'Fremen->Atreides'))
        # rpblk after until is an expiry bug
        self.assertIn('EXPIRY BUG: 1 rpblk rows after until', line(on + [blk('Fremen', 'Atreides', 'bk', 2500.0)], 'Fremen->Atreides'))
        self.assertIn('VIOLATION', line(on + [blk('Fremen', 'Atreides', 'bk', 2500.0)], 'Fremen->Atreides'))

    def test_roleplay_adviser_entries_report_on_their_own_lines(self):
        scn = {'e': 'rpon', 'f': 'Atreides', 'to': 'Fremen', 'until': None, 'rule': 0, 'src': 'scn', 'g': 0.0}
        adv = {'e': 'rpon', 'f': 'Harkonnen', 'to': 'Fremen', 'until': 900, 'rule': -1, 'src': 'adv', 'g': 100.0}
        blk = lambda g, f='Harkonnen': {'e': 'rpblk', 'f': f, 'to': 'Fremen', 'src': 'bk', 'by': 'adv', 'g': g}  # noqa: E731
        war = lambda g: {'e': 'dwar', 'f': 'Harkonnen', 'to': 'Fremen', 'r': 1, 'g': g}  # noqa: E731
        off = {'e': 'rpoff', 'f': 'Harkonnen', 'to': 'Fremen', 'why': 'removed', 'g': 400.0}
        lines = lambda ev: [x for x in scorecard.livecheck(ev) if x.startswith('roleplay')]  # noqa: E731
        out = lines([scn, adv, blk(200.0), blk(250.0, f='Atreides'), war(500.0)])
        self.assertEqual(len(out), 2)  # the scenario rule keeps its line, the adviser entry gets its own
        self.assertTrue(out[0].startswith('roleplay Atreides->Fremen') and 'blocked 1 [bk x1' in out[0])
        self.assertIn('roleplay adviser Harkonnen->Fremen from g 100, expires g 900: VIOLATION | voluntary dwar 1', out[1])
        # removed at g 400: the war at g 500 is outside the episode, the block inside it counts
        out = lines([adv, off, blk(200.0), blk(450.0), war(500.0)])
        self.assertEqual(len(out), 1)
        self.assertIn('ended g 400 (removed): ok | voluntary dwar 0', out[0])
        self.assertIn('blocked 1 [bk 1]', out[0])
        self.assertIn('inconclusive', lines([adv])[0])
        self.assertIn('to match end', lines([{**adv, 'until': None}])[0])
        replaced = lines([adv, {**off, 'why': 'replaced'}, {**adv, 'g': 400.0, 'until': 1200}, war(500.0)])
        self.assertNotIn('VIOLATION', replaced[0])
        self.assertIn('VIOLATION', replaced[1])


if __name__ == '__main__':
    unittest.main()
