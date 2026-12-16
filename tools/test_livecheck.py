"""scorecard.livecheck parses the 19805a6 rows without crashing (older logs, missing fields, junk values). No thresholds."""
import unittest

import aireport
import logfeedback
import scorecard

LINES = '''AIMOD {e : wflee, f : Atreides, a : {id : 7, k : Army, o : Atreides}, rock : 1, d : 50.0, pl : 120.0, still : true, w : 3, ok : true, t : 1.0, g : 100.0}
AIMOD {e : wsafe, f : Atreides, a : {id : 7, k : Army, o : Atreides}, dt : 20.0, n : 2, pl : 130.0, sd : 5, ord0 : 4, ord1 : 4, t : 2.0, g : 130.0}
AIMOD {e : weaten, o : Atreides, a : 0, fled : -1, moves : 0, t : 3.0, g : 200.0}
AIMOD {e : rot, f : Atreides, act : out, a : 3, hp% : 40.0, hp0 : 40.0, t : 4.0, g : 300.0}
AIMOD {e : rot, f : Atreides, act : back, a : 3, hp% : 80.0, hp0 : 40.0, t : 4.0, g : 400.0}
AIMOD {e : bcamp, f : Harkonnen, act : skip, why : busy, t : 5.0, g : 500.0}
AIMOD {e : bcamp, f : Harkonnen, act : kstrike, why : ring, arr : 4, sup : 5, hold : 0, ring : 9000.0, t : 5.0, g : 510.0}
AIMOD {e : bcamp, f : Harkonnen, act : kabort, ring : 100.0, need : 400.0, t : 5.0, g : 520.0}
AIMOD {e : bcamp, f : Harkonnen, act : wave, K : 3, A : 4, since : 30.0, nw : 2, hp% : 55, t : 5.0, g : 530.0}
AIMOD {e : bcamp, f : Harkonnen, act : direct, n : 4, ns : 3, dmin : 20.0, age : 12.0, t : 5.0, g : 540.0}
AIMOD {e : vplan, f : Harkonnen, kd : 10.5, hp% : 60, mode : run, why : disrupt, lvl : 1, t : 6.0, g : 600.0}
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


class LiveCheck(unittest.TestCase):
    def test_every_area_reports(self):
        out = '\n'.join(scorecard.livecheck(aireport.parse_lines(LINES.splitlines())))
        for word in ('worm:', 'rotation:', 'base kill:', 'victory:', 'oppression:', 'construction:', 'liberation:',
                     'war/ops refusals:'):
            self.assertIn(word, out)
        self.assertNotIn('summary failed', out)

    def test_old_or_junk_rows_do_not_crash(self):
        self.assertEqual(scorecard.livecheck([]), [])
        junk = [{'e': k, 'act': x, 'f': None, 'r': 'x', 'ph': {}, 'pl': 'nan', 'hp%': None, 'why': None}
                for k in scorecard.LIVE_KINDS for x in ('war', 'level', 'skip', 'out', 'wave', None)]
        self.assertNotIn('summary failed', '\n'.join(scorecard.livecheck(junk)))

    def test_default_report_carries_the_section(self):
        events = aireport.parse_lines(LINES.splitlines())
        text = logfeedback.format_feedback(logfeedback.analyze(events))
        self.assertIn('Live checks', text)


if __name__ == '__main__':
    unittest.main()
