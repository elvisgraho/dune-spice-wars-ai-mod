"""Research requests (rules/research.py): the effective-tree tables read from the data resolve. The wrapper itself is
built by bcheck / every boot build and smoke-run in test_emitted_sections_run.py; no AI choice is tested here."""
import unittest

from rules.research import BONUS, CAP_STAGES, KEYS, REACH_KEY, REACH_ORDER, Key, candidates, effect_gain, factions, plan


class ResearchTree(unittest.TestCase):
    def test_effect_resolves_per_faction(self):
        self.assertGreater(effect_gain(BONUS), 1.0)
        for fac in factions():
            for target, chain in candidates(fac, KEYS[0]):
                self.assertEqual(chain[-1][0], target, fac)
                self.assertTrue(all(g > 1.0 for _, g in chain), fac)

    def test_replaced_source_is_no_source(self):
        """Atreides replace Siege Incentives with a development without the effect: the campaign key has no candidate, not an
        id match. (The route keys' sources are the data facts of the next test.)"""
        self.assertEqual(candidates('Atreides', KEYS[0]), [])
        self.assertTrue(plan('Fremen'))

    def test_annex_cost_effect_has_no_source_where_replaced(self):
        """Outpost Logistics is replaced by rows without the Annex cost effect for Atreides and Smugglers."""
        self.assertEqual(candidates('Atreides', KEYS[1]), [])
        self.assertEqual(candidates('Smugglers', KEYS[1]), [])
        self.assertTrue(plan('Fremen'))

    def test_grow_sources_follow_each_faction_tree(self):
        """Data facts only (the keys of GROW_ORDER: 2 Local Dialect Studies, 6 Lay of the Land's Knowledge per village, 1
        Outpost Logistics, 3 Embrace Culture): Atreides keep the first two and have Embrace Culture in place of Outpost
        Logistics; Smugglers keep only Lay of the Land (their Local Dialect and Outpost Logistics replacements carry no Annex
        cost effect); Corrino lose the first two (Imperial Researchers: Knowledge per district, not per village); Fremen's
        Freedom Fighters carry the per-village attribute on Solari, not Knowledge, so Fremen have no Knowledge source;
        Vernius lose Local Dialect Studies only."""
        self.assertTrue(candidates('Atreides', KEYS[2]))
        self.assertEqual([t for t, _ in candidates('Atreides', KEYS[3])], ['EmbraceCulture'])
        want = {'Atreides': [2, 6, 3], 'Smugglers': [6], 'Corrino': [1], 'Fremen': [2, 1], 'Vernius': [6, 1],
                'Harkonnen': [2, 6, 1], 'Ecaz': [2, 6, 1]}
        for fac, ks in want.items():
            self.assertEqual([k for k in (1, 2, 3, 6) if candidates(fac, KEYS[k])], sorted(ks), fac)  # data, not GROW_ORDER's order

    def test_cap_stages_resolve_for_every_faction(self):
        """Data fact: each faction has one source per cap stage (Command Post unlock slot, HighCommand slot) and the second
        chain contains the first's target."""
        for fac in factions():
            (t1, c1), = candidates(fac, KEYS[CAP_STAGES[0]])
            (t2, c2), = candidates(fac, KEYS[CAP_STAGES[1]])
            self.assertIn(t1, [i for i, _ in c2], fac)

    def test_water_source_follows_each_faction_tree(self):
        """Data fact: the reach owner's key (a development with a Water production attribute) resolves to the Military T1 slot's
        row of each faction that has one: Desert Trekkers for Fremen, Araakis Butchers for Harkonnen, Guerrilla Tactics for
        Smugglers; Corrino and Vernius replace it with rows without water."""
        want = {'Fremen': 'DesertTrekkers', 'Harkonnen': 'AraakisButchers', 'Smugglers': 'GuerrillaTactics', 'Atreides': 'ArmyLogistics'}
        for fac, tgt in want.items():
            self.assertEqual([t for t, _ in candidates(fac, KEYS[REACH_KEY])], [tgt], fac)
        for fac in ('Corrino', 'Vernius'):
            self.assertEqual(candidates(fac, KEYS[REACH_KEY]), [], fac)

    def test_water_ladder_follows_each_faction_tree(self):
        """Data fact: the reach owner's later keys. Local Dialect Studies' water per village is every tree's Expansion T0 row but
        Smugglers' and Vernius' (replaced by rows without it); Smugglers' replacement, Criminal Past, carries Water per Underworld
        HQ instead. So Smugglers' ladder is Guerrilla Tactics then Criminal Past, and research has no other water source."""
        first, village, hq = (KEYS[k] for k in REACH_ORDER)
        self.assertEqual(first, KEYS[REACH_KEY])
        self.assertEqual([t for t, _ in candidates('Smugglers', village)], [])
        self.assertEqual([t for t, _ in candidates('Smugglers', hq)], ['CriminalPast'])
        self.assertEqual([t for t, _ in candidates('Atreides', village)], ['LocalDialectStudies'])
        self.assertEqual(candidates('Atreides', hq), [])

    def test_dev_key_maps_the_slot_to_the_faction_row(self):
        (target, chain), = candidates('Vernius', Key('dev', 'HighCommand'))
        self.assertEqual(target, 'AutomatedManufacture')
        self.assertEqual(chain[-1][0], target)
        (target, _), = candidates('Fremen', Key('dev', 'HighCommand'))
        self.assertEqual(target, 'HighCommand')


    def test_craft_unlock_source_follows_each_faction_tree(self):
        """Data fact: the Crafts Workshop unlock is Valuable Trinkets, Harkonnen's replacement Symbols of Authority (behind
        Instill Fear and Monitoring Networks); every faction has one source."""
        key = Key('unlock', 'CraftsWorkshop')
        (target, chain), = candidates('Harkonnen', key)
        self.assertEqual((target, [i for i, _ in chain][-3:]), ('SymbolsOfAuthority', ['InstillFear', 'MonitoringNetworks', 'SymbolsOfAuthority']))
        for fac in factions():
            self.assertEqual(len(candidates(fac, key)), 1, fac)


if __name__ == '__main__':
    unittest.main()

