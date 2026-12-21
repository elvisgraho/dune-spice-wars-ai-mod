"""Research requests (rules/research): the effective-tree tables read from the data resolve. The wrapper itself is
built by bcheck / every boot build and smoke-run in test_emitted_sections_run.py; no AI choice is tested here."""
import importlib.util
from pathlib import Path
import unittest

from rules import research as _research_mod
from rules.research import BONUS, CAP_STAGES, KEYS, Key, candidates, effect_gain, factions, plan

if hasattr(_research_mod, 'candidates_steps'):
    _cat = _research_mod
else:
    _spec = importlib.util.spec_from_file_location(
        '_research_catalog',
        Path(__file__).resolve().parent / 'rules' / 'research' / 'catalog.py',
    )
    _cat = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_cat)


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

    def test_choam_support_slot_resolves_for_every_faction(self):
        """The choam owner's key (`dev` StructuredWarehouses) has a source in every tree; Corrino's replacement is CHOAM
        Manipulation, behind CHOAM Integration like the others (data facts)."""
        key = Key('dev', 'StructuredWarehouses')
        self.assertIn(key, KEYS)
        for fac in factions():
            self.assertTrue(candidates(fac, key), fac)
        self.assertEqual([t for t, _ in candidates('Corrino', key)], ['CHOAMManipulation'])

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


class ResearchCatalog(unittest.TestCase):
    """Static CDB data-fact checks for `rules/research/catalog.py`."""

    def test_auth_prop_trait_resolves_only_for_atreides_ecaz_fremen(self):
        key = _cat.KEYS[_cat.K_AUTH_PROP]
        self.assertEqual(key, _cat.Key('trait', 'TMilitaryPropaganda'))
        matched = {f for f in _cat.factions() if _cat.candidates(f, key)}
        self.assertEqual(matched, {'Atreides', 'Ecaz', 'Fremen'})
        for f in ('Corrino', 'Harkonnen', 'Smugglers', 'Vernius'):
            self.assertEqual(_cat.candidates(f, key), [], f)
            self.assertFalse(_cat.FACTION_CATALOG[f]['has_auth_prop'], f)
        for f in matched:
            self.assertEqual([t for t, _ in _cat.candidates(f, key)], ['HighCommand'], f)
            self.assertTrue(_cat.FACTION_CATALOG[f]['has_auth_prop'], f)

    def test_ecaz_cp5_splits_from_command_post_unlock(self):
        (cp5_t, _), = _cat.candidates('Ecaz', _cat.KEYS[_cat.K_CP5])
        (cmd_t, cmd_ch), = _cat.candidates('Ecaz', _cat.KEYS[_cat.K_CMD_POST])
        self.assertEqual(cp5_t, 'MartialPerfectionism')
        self.assertEqual(cmd_t, 'LogisticalFlourish')
        self.assertIn(cp5_t, [cid for cid, _ in cmd_ch])
        self.assertTrue(_cat.FACTION_CATALOG['Ecaz']['cp5_splits_cmd_post'])
        for f in _cat.factions():
            if f == 'Ecaz':
                continue
            (t_cp, _), = _cat.candidates(f, _cat.KEYS[_cat.K_CP5])
            (t_cmd, _), = _cat.candidates(f, _cat.KEYS[_cat.K_CMD_POST])
            self.assertEqual(t_cp, t_cmd, f)
            self.assertFalse(_cat.FACTION_CATALOG[f]['cp5_splits_cmd_post'], f)

    def test_corrino_monument_unlock_resolves_to_administrative_consolidation(self):
        key = _cat.KEYS[_cat.K_MONUMENT]
        self.assertEqual(key, _cat.Key('unlock', 'Main_Monument'))
        self.assertEqual([t for t, _ in _cat.candidates('Corrino', key)], ['AdministrativeConsolidation'])
        for f in _cat.factions():
            if f != 'Corrino':
                self.assertEqual(_cat.candidates(f, key), [], f)
        mon = _cat.FACTION_CATALOG['Corrino']['buildings']['Main_Monument']
        self.assertEqual(mon['unlocked_by'], 'AdministrativeConsolidation')
        self.assertGreater(mon['build_days'], 0)

    def test_candidates_steps_returns_positive_tier_steps_matching_growth(self):
        self.assertGreater(_cat.DEV_SCALE, 1.0)
        for fac in _cat.factions():
            for key in _cat.KEYS:
                c_growth = _cat.candidates(fac, key)
                c_steps = _cat.candidates_steps(fac, key)
                self.assertEqual([t for t, _ in c_growth], [t for t, _ in c_steps], (fac, key))
                for (_, ch_g), (_, ch_s) in zip(c_growth, c_steps):
                    self.assertEqual([cid for cid, _ in ch_g], [cid for cid, _ in ch_s], (fac, key))
                    for (cid, g), (_, st) in zip(ch_g, ch_s):
                        self.assertIsInstance(st, int, (fac, cid))
                        self.assertGreater(st, 0, (fac, cid))
                        self.assertAlmostEqual(g, _cat.DEV_SCALE ** st, places=9)

    def test_defense_slot_keys_resolve_faction_replacements(self):
        self.assertEqual([t for t, _ in _cat.candidates('Atreides', _cat.KEYS[_cat.K_SPEC_IMG])], ['VeteranMilitia'])
        self.assertEqual([t for t, _ in _cat.candidates('Fremen', _cat.KEYS[_cat.K_SPEC_IMG])], ['AdvancedThumpers'])
        self.assertEqual([t for t, _ in _cat.candidates('Ecaz', _cat.KEYS[_cat.K_SPEC_IMG])], ['PridefulCrown'])
        self.assertEqual([t for t, _ in _cat.candidates('Vernius', _cat.KEYS[_cat.K_BORDER_DEF])], ['AutomatedDefenses'])
        self.assertEqual([t for t, _ in _cat.candidates('Corrino', _cat.KEYS[_cat.K_COUNTER_M])], ['EmperorEyes'])
        self.assertEqual([t for t, _ in _cat.candidates('Smugglers', _cat.KEYS[_cat.K_COUNTER_M])], ['SecurityDetails'])
        for fac in _cat.factions():
            for k in (_cat.K_SPEC_IMG, _cat.K_BORDER_DEF, _cat.K_COUNTER_M):
                self.assertEqual(len(_cat.candidates(fac, _cat.KEYS[k])), 1, (fac, k))

    def test_combined_nodes_and_catalog_validation(self):
        _cat.check_catalog()
        self.assertEqual(set(_cat.FACTION_CATALOG['Harkonnen']['combined_nodes']['BloodCommand']), {'cp10', 'equip2'})
        self.assertEqual(set(_cat.FACTION_CATALOG['Smugglers']['combined_nodes']['IndustrialScavenging']), {'equip2', 'fusion'})
        for key in _cat.KEYS:
            if key.kind == 'dev' and key.res is not None:
                self.assertTrue(_cat.candidates(key.res, key), key)
                for f in _cat.factions():
                    if f != key.res:
                        self.assertEqual(_cat.candidates(f, key), [], (f, key))


if __name__ == '__main__':
    unittest.main()

