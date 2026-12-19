"""CHOAM strategy contract tests (`rules/choam.py`, `rules/chstake.py`).

Checks structural invariants only (README "What offline tests may check"):
- Minor Houses supply is counted in both `chfin` (`dp`) and the line-2 (10% -> 30%) block test, while a
  depleted Minor Houses pool still produces `chlim == 'pool'` and holds line 1.
- Only active buyers (`>= CH_RIVAL_MIN`) contest `chtake` / `held`, uniformly across AIs and humans,
  bounded by the contender's own finish horizon and cooldown.
- Public `chfin` / `chlim` smooth Solari net through public `chne` without leaking private reserves or `solema` (§4).
- Level-1 `disrupt` does not reserve `CH_WAR_KIT_SOL`, and a one-tick Oppression trough does not add a multi-day war
  deficit when structural net is positive (while a sustained deficit does).
- Strict bonus threshold completion (`floor(total * num / den) + 1`, §3b) remains intact."""
import unittest

from campaign_probe import Obj, Probe
from test_emitted_sections_run import Arr
from rules import bkstate as bks
from rules.thresholds import CH_FINISH, CH_LIMIT, CH_NONE, CH_TAKE, CH_WAR_CP_SOL, CH_WAR_KIT_SOL


class ChoamStrategyContracts(unittest.TestCase):
    def _setup(self, state, *, calls=None, quote=40.0, sres=0.0, buy_res=1):
        p = Probe.shared()
        frame = p.frames['build_choam_tick']
        p.setup('build_choam_tick')
        p.logs = []
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=state))
        bought = calls if calls is not None else []

        def buy(m, n, f, ref):
            bought.append((f, n))
            if buy_res == 1:
                f['shares'] += n
                f['sol'] -= n * quote
                m['openShares'] -= n
            return buy_res

        by_name = {
            'logic.state.ChoamMarket.isMarketOpen': lambda m: True,
            'logic.state.ChoamMarket.getHolder': lambda m, f: f,
            'logic.state.ChoamMarket.getFactionSharesRatio': lambda m, f: f['shares'] / m['totalShares'],
            'logic.state.ChoamMarket.getShareBuyPrice': lambda m, f: quote,
            'logic.state.ChoamMarket.getShareSellPrice': lambda m, f: quote * 0.57,
            'logic.state.ChoamMarket.getTimeToNextTransaction': lambda m, f, sign: 0.0,
            'logic.state.ChoamMarket.checkBuyShares': lambda m, n, f, ref: 1,
            'logic.state.ChoamMarket.buyShares': buy,
            'logic.state.ChoamMarket.sellShares': lambda m, n, f, ref: 1,
            'logic.ai.ResourceManager.getReservedResources': lambda rm, k, prio: sres,
            'ent.Faction.get_mainBase': lambda f: f['mainBase'],
            'ent.Faction.getResource': lambda f, i: f['shares'] if i == 46 else f['sol'],
            'ent.Faction.getCachedResNetProd': lambda f, i: f['net'],
            'ent.Faction.getCachedResProd': lambda f, i: f.get('cp', 50.0),
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        return p, bought

    def _tick(self, p):
        p.setup('build_choam_tick')
        p.regs.update({0: Obj(), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')

    def test_minor_houses_supply_counted_in_chfin_and_line2(self):
        """With openShares below the shortfall (`80 < 101`) but Minor Houses holding the rest, chfin is finite (not
        capped at CH_NONE by pool-only generation) and a funded line-1 holder advances toward line 2; with mh == 0,
        pool limits both."""
        us = Obj(kind='Harkonnen', mainBase=Obj(), shares=200.0, sol=25000.0, net=300.0,
                 aiController=Obj(resourceManager=Obj()))
        market = Obj(totalShares=1000, openShares=80, minorHousesShares=720)
        state = Obj(time=100.0, factions=Arr([us]), choamMarket=market)
        p, calls = self._setup(state, quote=40.0)
        self._tick(p)
        fin = p.maps[p.map_ids[CH_FINISH]][us]
        self.assertLess(fin, CH_NONE)
        self.assertTrue(len(calls) == 1 and calls[0][1] > 0)

        # Depleted Minor Houses + small open pool: chfin is pool-limited at CH_NONE and line 2 holds line 1 (no buy).
        us2 = Obj(kind='Harkonnen', mainBase=Obj(), shares=120.0, sol=25000.0, net=300.0,
                  aiController=Obj(resourceManager=Obj()))
        market2 = Obj(totalShares=1000, openShares=50, minorHousesShares=0)
        state2 = Obj(time=200.0, factions=Arr([us2]), choamMarket=market2)
        p2, calls2 = self._setup(state2, quote=40.0)
        self._tick(p2)
        self.assertEqual(p2.maps[p2.map_ids[CH_FINISH]][us2], CH_NONE)
        self.assertEqual(p2.maps[p2.map_ids[CH_LIMIT]][us2], 'pool')
        self.assertEqual(calls2, [])

    def test_zero_share_rivals_do_not_mark_contender_held(self):
        """A 0-share CH_STAKE rival with high Solari/income must not set chtake > 0 or chlim == 'held';
        only an active rival holding >= CH_RIVAL_MIN contests the pool within the contender's horizon."""
        contender = Obj(kind='Harkonnen', mainBase=Obj(), shares=250.0, sol=20000.0, net=300.0,
                        aiController=Obj(resourceManager=Obj()))
        idle_rival = Obj(kind='Smugglers', mainBase=Obj(), shares=0.0, sol=20000.0, net=500.0,
                         aiController=Obj(resourceManager=Obj()))
        market = Obj(totalShares=1000, openShares=180, minorHousesShares=570)
        state = Obj(time=100.0, factions=Arr([contender, idle_rival]), choamMarket=market)
        p, _ = self._setup(state, quote=40.0)
        self._tick(p)
        self.assertEqual(p.maps[p.map_ids[CH_TAKE]][contender], 0.0)
        self.assertNotEqual(p.maps[p.map_ids[CH_LIMIT]][contender], 'held')
        self.assertLess(p.maps[p.map_ids[CH_FINISH]][contender], CH_NONE)

        # Once the rival actually holds >= 10% with enough cash & cooldown capacity over a longer horizon, it contests.
        slow = Obj(kind='Harkonnen', mainBase=Obj(), shares=120.0, sol=1000.0, net=250.0,
                   aiController=Obj(resourceManager=Obj()))
        active_rival = Obj(kind='Smugglers', mainBase=Obj(), shares=250.0, sol=30000.0, net=300.0,
                           aiController=Obj(resourceManager=Obj()))
        market2 = Obj(totalShares=1000, openShares=180, minorHousesShares=450)
        state2 = Obj(time=200.0, factions=Arr([slow, active_rival]), choamMarket=market2)
        p2, _ = self._setup(state2, quote=40.0)
        self._tick(p2)
        self.assertGreater(p2.maps[p2.map_ids[CH_TAKE]][slow], 0.0)
        self.assertEqual(p2.maps[p2.map_ids[CH_LIMIT]][slow], 'held')

    def test_public_ema_survives_single_tick_trough_and_preserves_visibility(self):
        """After positive production, a single-tick negative Solari dip must not wipe chfin to CH_NONE,
        and private reservations / solema must not change published chfin/chlim (§4)."""
        def run_seq(sres, held_sol, seed_solema):
            us = Obj(kind='Harkonnen', mainBase=Obj(), shares=250.0, sol=8000.0, net=300.0,
                     aiController=Obj(resourceManager=Obj()))
            market = Obj(totalShares=1000, openShares=200, minorHousesShares=550)
            state = Obj(time=100.0, factions=Arr([us]), choamMarket=market)
            p, _ = self._setup(state, quote=40.0, sres=sres, buy_res=16)  # refuse buy: keep sol/shares identical across variants
            if held_sol > 0:
                p.maps[p.map_ids['rvc']][us] = {'Solari': held_sol}
                p.maps[p.map_ids['rvt']][us] = {'Solari': 100.0}
            if seed_solema is not None:
                p.maps[p.map_ids['solema']][us] = seed_solema
                p.maps[p.map_ids['solemf']][us] = seed_solema
                p.maps[p.map_ids['solemt']][us] = 100.0
            self._tick(p)
            # Single 10 s trough (Oppression rebellion dip): EMA stays positive, chfin stays finite.
            state['time'] = 110.0
            us['net'] = -150.0
            if held_sol > 0:
                p.maps[p.map_ids['rvt']][us] = {'Solari': 110.0}
            self._tick(p)
            return p.maps[p.map_ids[CH_FINISH]][us], p.maps[p.map_ids[CH_LIMIT]][us]

        base = run_seq(0.0, 0.0, None)
        mut = run_seq(5000.0, 5000.0, -900.0)
        self.assertEqual(base, mut)
        self.assertLess(base[0], CH_NONE)

    def test_war_reserve_disrupt_excludes_kit_and_ignores_transient_dip(self):
        """Level-1 disrupt omits CH_WAR_KIT_SOL, and a one-tick dip while slow structural net is positive
        does not inflate `war`; level-2 intervene includes CH_WAR_KIT_SOL, and a sustained deficit reserves it."""
        def war_for(lvl, inst_net, slow_ema, fast_ema):
            us = Obj(kind='Harkonnen', mainBase=Obj(), shares=10.0, sol=2000.0, net=inst_net, cp=50.0,
                     aiController=Obj(resourceManager=Obj()))
            ldr = Obj(kind='Atreides', mainBase=Obj(), shares=10.0, sol=2000.0, net=50.0)
            market = Obj(totalShares=1000, openShares=200, minorHousesShares=780)
            state = Obj(time=100.0, factions=Arr([us, ldr]), choamMarket=market)
            p, _ = self._setup(state, quote=60.0)
            p.maps[p.map_ids[bks.PLAN_LEVEL]][us] = lvl
            p.maps[p.map_ids[bks.V_TGT]][us] = ldr
            p.maps[p.map_ids[bks.ROUTE_NAME]][ldr] = 'heg'
            p.maps[p.map_ids[bks.REAL_ETA]][ldr] = 20.0
            p.maps[p.map_ids['solema']][us] = slow_ema
            p.maps[p.map_ids['solemf']][us] = fast_ema
            p.maps[p.map_ids['solemt']][us] = 100.0
            self._tick(p)
            rows = [r for r in p.logs if r.get('e') == 'chbuy' and r.get('f') == 'Harkonnen']
            self.assertEqual(len(rows), 1)
            return rows[0]['war']

        cp_refill = 50.0 * CH_WAR_CP_SOL
        self.assertAlmostEqual(war_for(1, -200.0, 100.0, -50.0), cp_refill, places=3)
        self.assertAlmostEqual(war_for(2, -200.0, 100.0, -50.0), cp_refill + CH_WAR_KIT_SOL, places=3)
        self.assertGreater(war_for(2, -100.0, -100.0, -100.0), cp_refill + CH_WAR_KIT_SOL)

    def test_strict_bonus_threshold_contract_preserved(self):
        """§3b strict inequality (`floor(tot * num / den) + 1`): equality buys exact 1 share, +1 above buys 0."""
        for shares, want in ((100.0, [1]), (101.0, []), (300.0, [1]), (301.0, [])):
            with self.subTest(shares=shares):
                us = Obj(kind='Harkonnen', mainBase=Obj(), shares=shares, sol=9000.0, net=40.0,
                         aiController=Obj(resourceManager=Obj()))
                market = Obj(totalShares=1000, openShares=150, minorHousesShares=550)
                state = Obj(time=100.0, factions=Arr([us]), choamMarket=market)
                p, calls = self._setup(state, quote=40.0)
                self._tick(p)
                self.assertEqual([n for _, n in calls], want)


if __name__ == '__main__':
    unittest.main()
