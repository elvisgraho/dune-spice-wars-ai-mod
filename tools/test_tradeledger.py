"""tools/tradeledger.py on fixture rows: the class of every attempt, the failed check of a local refusal, the join and its
flags, the cut at the first win row, the stock reconciliation and malformed rows. Rows only (no boot, no log files).
Nothing here pins an AI choice or a tuned number: only what the ledger reads from a row."""
import unittest

import tradeledger as tl

A, H, F, S = 'Atreides', 'Harkonnen', 'Fremen', 'Smugglers'
AGR = ['ResearchAgreement', 'TradeAgreement']


class Rows:
    """Rows in file order with line numbers."""

    def __init__(self):
        self.rows = []

    def add(self, e, g, **kw):
        self.rows.append(dict(kw, e=e, g=float(g), t=float(g), _line=len(self.rows) + 1, _session=1, _validation_errors=[]))
        return self

    def send(self, g, f, to, r=1, ot=None, sres=(), rres=(), stre=(), rtre=None, **kw):
        ot = g if ot is None and r == 1 else (ot or 0)
        return self.add('dsend', g, f=f, to=to, r=r, stl=None, ot=ot, sres=list(sres), rres=list(rres), stre=list(stre),
                        rtre=list(stre if rtre is None else rtre), sag=0, rag=0, sw=10.0, rw=5.0, cost=None, **kw)

    def answer(self, g, f, frm, ot, act='confirm', r=1, why='orig', sres=(), rres=(), stre=(), exp=False, **kw):
        return self.add('dans', g, f=f, **{'from': frm}, act=act, why=why, fr=-1, r=r, stl=None, ot=ot, age=100, exp=exp,
                        sres=list(sres), rres=list(rres), stre=list(stre), rtre=list(stre), sag=0, rag=0, **kw)

    def snap(self, g, f, **stock):
        base = dict(spi=0, sol=0, pc=0, inf=0, wat=0, mp=0, fc=0)
        return self.add('snap', g, f=f, **dict(base, **stock))


def res(**kw):
    return [{'res': k, 'qty': v} for k, v in kw.items()]


def only(r):
    out = tl.ledger(r.rows)
    return out, out['attempts']


class Classes(unittest.TestCase):
    def test_every_class_of_an_attempt(self):
        r = Rows()
        r.send(10, A, F, sres=res(Solari=100), rres=res(Spice=50))
        r.answer(10.1, F, A, 10, sres=res(Solari=100), rres=res(Spice=50))                          # settled
        r.send(20, A, H, sres=res(Solari=100), rres=res(Spice=50))
        r.answer(20.1, H, A, 20, act='refuse', sres=res(Solari=100), rres=res(Spice=50))            # refused
        r.send(30, A, S, sres=res(Solari=100), rres=res(Spice=50))
        r.answer(90, S, A, 30, act='refuse', exp=True, sres=res(Solari=100), rres=res(Spice=50))    # expired
        r.send(100, F, A, sres=res(Solari=100), rres=res(Spice=50))
        r.answer(100.1, A, F, 100, r=16, sres=res(Solari=100), rres=res(Spice=50))                  # confirm failed
        r.answer(100.1, A, F, 100, act='refuse', why='confirm', sres=res(Solari=100), rres=res(Spice=50))
        r.send(110, F, H, sres=res(Solari=100), rres=res(Spice=50))
        r.answer(111, H, F, 110, act='cancel', sres=res(Solari=100), rres=res(Spice=50))           # cancelled
        r.send(120, F, S, sres=res(Solari=100), rres=res(Spice=50))                                  # pending: no answer, lifetime open
        r.send(130, H, A, r=16, sres=res(Solari=100))                                                # local failure
        out, att = only(r)
        self.assertEqual([a['class'] for a in att], ['settled', 'refused', 'expired', 'failed_confirmation', 'cancelled', 'pending',
                                                     'local_failure'])
        self.assertEqual(att[-1]['check'], 'MissingResources')

    def test_an_answer_with_no_send_row_is_an_orphan_not_an_attempt(self):
        r = Rows()
        r.answer(10, F, A, 9.9, sres=res(Solari=1))
        out, att = only(r)
        self.assertEqual((att, len(out['orphans'])), ([], 1))

    def test_unanswered_after_its_lifetime_is_unknown(self):
        r = Rows()
        r.send(10, A, F, sres=res(Solari=100), rres=res(Spice=50))
        r.add('snap', 500, f=A)
        out, att = only(r)
        self.assertEqual(att[0]['class'], 'unknown')

    def test_the_review_stops_at_the_first_win_row(self):
        r = Rows()
        r.send(10, A, F, sres=res(Solari=1), rres=res(Spice=1))
        r.add('win', 20, f=A, v='Hegemony', blk=0)
        r.send(30, A, H, sres=res(Solari=1), rres=res(Spice=1))
        out, att = only(r)
        self.assertEqual(len(att), 1)


class Checks(unittest.TestCase):
    def test_item_limit_names_the_side(self):
        r = Rows()
        r.send(10, H, S, r=68, sres=res(Solari=1, Spice=1), rres=res(Plascrete=1, Intel=1, Influence=1, Water=1), stre=AGR)
        (a,) = only(r)[1]
        self.assertEqual((a['check'], a['detail']['over'], a['items']['send'], a['items']['receive']), ('item_limit', ['receive'], 4, 6))
        self.assertTrue(a['agreement'] and a['mirrored'])

    def test_a_count_of_five_per_side_is_not_over_the_limit(self):
        r = Rows()
        r.send(10, H, S, r=2, sres=res(Solari=1), rres=res(Plascrete=1, Intel=1, Influence=1), stre=AGR)
        (a,) = only(r)[1]
        self.assertEqual((a['items']['send'], a['items']['receive']), (3, 5))
        self.assertEqual(a['check'], 'invalid_unobserved')

    def _invalid(self, **chk):
        r = Rows()
        base = dict(ic=3, ir=5, uks=15, ukr=15, tds=63, tdr=63, ad=1, mo=1)
        r.send(10, H, S, r=2, sres=res(Solari=1), rres=res(Plascrete=1, Intel=1, Influence=1), stre=AGR)
        r.add('dchk', 10, f=H, to=S, r=2, ot=0, **dict(base, **chk))
        return only(r)[1][0]

    def test_invalid_names_the_first_failed_check_in_the_engines_order(self):
        a = self._invalid(uks=0b1100)                     # Research (bit 0) not unlocked, Trade (bit 1) not unlocked
        self.assertEqual((a['check'], a['detail']['missing']), ('treaty_not_unlocked', ['ResearchAgreement', 'TradeAgreement']))
        a = self._invalid(uks=0b1100, tdr=63 - (1 << 3))  # Intel (bit 3) not tradable for the receiver: checked before unlocks
        self.assertEqual((a['check'], a['detail']['missing']), ('resource_not_tradable', ['receiver:Intel']))
        a = self._invalid()
        self.assertEqual(a['check'], 'invalid_unexplained')
        self.assertEqual(a['dchk']['ic'], 3)

    def test_a_dchk_row_belongs_to_the_send_before_it_only(self):
        r = Rows()
        r.send(10, H, S, r=2, sres=res(Solari=1), rres=res(Spice=1), stre=AGR)
        r.send(10, H, F, r=2, sres=res(Solari=1), rres=res(Spice=1), stre=AGR)
        r.add('dchk', 10, f=H, to=F, r=2, ot=0, ic=3, ir=3, uks=15, ukr=15, tds=63, tdr=63, ad=1, mo=1)
        a, b = only(r)[1]
        self.assertEqual((a['dchk'], b['dchk']['ic']), (None, 3))


class Flags(unittest.TestCase):
    def test_collisions_and_mismatches_are_flagged(self):
        r = Rows()
        r.send(10, A, F, sres=res(Solari=100), rres=res(Spice=50))
        r.send(10, A, F, ot=10, sres=res(Solari=7), rres=res(Spice=3))                               # same offer id again
        r.answer(10.1, F, A, 10, sres=res(Solari=99), rres=res(Spice=50))                            # terms differ
        r.send(10, A, H, sres=res(Solari=1), rres=res(Spice=1))
        out, att = only(r)
        self.assertIn('duplicate_offer_id', att[1]['flags'])
        self.assertIn('terms_differ', att[0]['flags'])
        self.assertTrue(all('same_tick_multi' in a['flags'] for a in att))

    def test_a_confirmation_before_its_send_row_is_one_attempt(self):
        r = Rows()
        r.answer(10, F, A, 10, sres=[], rres=[], stre=['ImproveRelations'])
        r.send(10, A, F, ot=10, stre=['ImproveRelations'])
        (a,) = only(r)[1]
        self.assertEqual((a['class'], 'answer_before_send' in a['flags']), ('settled', True))

    def test_a_settled_agreement_needs_its_treaty_rows(self):
        r = Rows()
        r.send(10, A, F, sres=res(Solari=1), rres=res(Spice=1), stre=AGR)
        r.answer(10.1, F, A, 10, sres=res(Solari=1), rres=res(Spice=1), stre=AGR)
        r.add('dtrt', 10.1, f=A, to=F, k='ResearchAgreement', re=False)
        (a,) = only(r)[1]
        self.assertEqual(a['settlement']['treaties_missing'], ['TradeAgreement'])
        self.assertIn('settled_without_dtrt', a['flags'])


class Reconcile(unittest.TestCase):
    def _trade(self, final, cancel=False):
        r = Rows()
        r.snap(0, A, sol=1000, spi=0)
        r.snap(0, F, sol=0, spi=100)
        r.send(10, A, F, sres=res(Solari=100), rres=res(Spice=50))
        if cancel:
            r.answer(11, F, A, 10, act='cancel', sres=res(Solari=100), rres=res(Spice=50))
        else:
            r.answer(11, F, A, 10, act=final, sres=res(Solari=100), rres=res(Spice=50))
        r.snap(30, A, **({'sol': 900, 'spi': 50} if final == 'confirm' and not cancel else {'sol': 900 if cancel else 1000, 'spi': 0}))
        r.snap(30, F, **({'sol': 100, 'spi': 50} if final == 'confirm' and not cancel else {'sol': 0, 'spi': 100}))
        return only(r)

    def test_the_escrow_is_subtracted_once(self):
        out, (a,) = self._trade('confirm')
        for rec in a['recon']:
            self.assertEqual(rec['verdict'], 'consistent')
            self.assertTrue(all(abs(v['residual']) < 1e-6 for v in rec['res'].values()), rec)
        self.assertEqual(a['recon'][0]['res']['Solari']['net'], -100.0 if a['recon'][0]['f'] == A else 100.0)

    def test_a_refusal_refunds_and_a_cancel_does_not(self):
        out, (a,) = self._trade('refuse')
        self.assertTrue(all(abs(v['residual']) < 1e-6 for rec in a['recon'] for v in rec['res'].values()))
        out, (a,) = self._trade('refuse', cancel=True)
        self.assertEqual(a['class'], 'cancelled')
        self.assertTrue(all(abs(v['residual']) < 1e-6 for rec in a['recon'] for v in rec['res'].values()))

    def test_a_missing_snap_is_reported_not_guessed(self):
        r = Rows()
        r.send(10, A, F, sres=res(Solari=100), rres=res(Spice=50))
        r.answer(10.1, F, A, 10, sres=res(Solari=100), rres=res(Spice=50))
        out, (a,) = only(r)
        self.assertEqual({x['verdict'] for x in a['recon']}, {'no_snap'})


class Malformed(unittest.TestCase):
    def test_damaged_rows_never_raise(self):
        r = Rows()
        r.add('dsend', 10, f=A, to=F, r='x', ot='y', sres=None, rres='[{qty : 5, res : Spice', stre=None, rtre=7)
        r.add('dsend', 11, f=None, to=F, r=1, ot=5.0)
        r.add('dans', 12, f=F, ot=5.0, act='confirm', r=1)
        r.add('dchk', 12, f=A, to=F, ic='a')
        r.add('snap', 12, f=A, sol='lots')
        out, att = only(r)
        self.assertEqual(len(att), 2)
        self.assertEqual(att[0]['class'], 'unknown')

    def test_text_terms_are_read_like_lists(self):
        text = '[{qty : 5.5, res : Spice},{qty : 2, res : Solari}]'
        self.assertEqual(tl._items(text), ([('Spice', 5.5), ('Solari', 2.0)], False))
        self.assertEqual(tl._items(res(Spice=5.5, Solari=2))[0], [('Spice', 5.5), ('Solari', 2)])


if __name__ == '__main__':
    unittest.main()
