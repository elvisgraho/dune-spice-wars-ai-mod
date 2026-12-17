"""Research requests (rules/research.py): the effective-tree tables read from the data resolve. The wrapper itself is
built by bcheck / every boot build and smoke-run in test_emitted_sections_run.py; no AI choice is tested here."""
import unittest

from rules.research import BONUS, KEYS, ROUTE_ORDER, Key, candidates, effect_gain, factions, plan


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

    def test_route_sources_follow_each_faction_tree(self):
        """Data facts only: Atreides keep Local Dialect Studies and have Embrace Culture (peaceful Annex) in place of
        Outpost Logistics; Smugglers have none of the three (their Local Dialect and Outpost Logistics replacements carry
        no Annex cost effect); Corrino and Vernius lose Local Dialect Studies only."""
        self.assertTrue(candidates('Atreides', KEYS[2]))
        self.assertEqual([t for t, _ in candidates('Atreides', KEYS[3])], ['EmbraceCulture'])
        self.assertEqual([k for k in ROUTE_ORDER if candidates('Smugglers', KEYS[k])], [])
        for fac in ('Corrino', 'Vernius'):
            self.assertEqual([k for k in ROUTE_ORDER if candidates(fac, KEYS[k])], [1], fac)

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

