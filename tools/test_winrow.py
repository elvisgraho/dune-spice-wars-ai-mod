"""The runner's end of a match (tools/winrow.py, read by tools/match.ps1): a `win` row ends it with the message
`end: win <victory> <faction> g<g> blk<0|1>`, no row leaves the time cap (`end: time`)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import winrow

BTHREAT = 'AIMOD {e : bthreat, f : Atreides, h : 29000, r : 1, c : 1, gov : -1, eta : 3, d : 2, rt : heg, t : 33.4, g : 4500.2}\n'
WIN = 'AIMOD {e : win, v : Hegemony, f : Fremen, blk : 1, t : 99.5, g : 4540.75}\n'


class WinRow(unittest.TestCase):
    def test_a_win_row_ends_the_match_with_the_victory_faction_and_game_time(self):
        found = winrow.find(BTHREAT + WIN + BTHREAT)
        self.assertEqual(found, ('Hegemony', 'Fremen', 4540.75, 1))
        self.assertEqual(winrow.end_line(found), 'end: win Hegemony Fremen g4541 blk1')

    def test_a_victory_that_really_ends_the_game_reads_the_same(self):
        self.assertEqual(winrow.find(WIN.replace('blk : 1', 'blk : 0').replace('Hegemony', 'Economy'))[::3], ('Economy', 0))

    def test_no_row_means_the_time_cap(self):
        self.assertIsNone(winrow.find(BTHREAT * 3 + 'AIMOD {e : winner, v : x}\n'))

    def test_the_command_line_prints_the_end_line_only_for_rows_after_the_offset(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / 'game.log'
            log.write_text(BTHREAT + WIN, encoding='utf-8')
            run = lambda off: subprocess.run([sys.executable, '-I', str(Path(winrow.__file__)), str(log), str(off)],
                                             capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(run(0), 'end: win Hegemony Fremen g4541 blk1')
            self.assertEqual(run(len(BTHREAT)), 'end: win Hegemony Fremen g4541 blk1')
            self.assertEqual(run(len((BTHREAT + WIN).encode())), '')  # an earlier match's row is before the offset
            self.assertEqual(run(10 ** 9), 'end: win Hegemony Fremen g4541 blk1')  # a recreated log is shorter than the offset: read whole
            self.assertEqual(subprocess.run([sys.executable, '-I', str(Path(winrow.__file__)), str(Path(d) / 'none'), '0'],
                                            capture_output=True, text=True, check=True).stdout, '')


if __name__ == '__main__':
    unittest.main()
