"""`mod.cmd callers` (mod.find_callers) over the pristine boot: one known call is listed. Asserts the lookup runs,
not what any AI function should call."""
import re
import unittest

import boot
import mod


class CallersTests(unittest.TestCase):
    def test_raid_is_ally_calls_an_is_ally(self):
        code = boot.pristine(mod.BACKUP / 'hlboot.dat')
        rows = mod.find_callers(code, re.compile(r'isAlly', re.I), ['logic.state.Raid.'])
        self.assertIn('logic.state.Raid.isAlly', {caller for _, caller, _ in rows})

    def test_raid_is_ally_reads_owner(self):
        code = boot.pristine(mod.BACKUP / 'hlboot.dat')
        rows = mod.find_uses(code, re.compile(r'owner', re.I), {'read'}, ['logic.state.Raid.isAlly'])
        self.assertTrue(any(caller == 'logic.state.Raid.isAlly' and kind == 'read' for _, caller, kind, _ in rows))


if __name__ == '__main__':
    unittest.main()
