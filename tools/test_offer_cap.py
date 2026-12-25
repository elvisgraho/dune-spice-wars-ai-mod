"""rules/offercap.py: vanilla `Trading.doTrade` offers its own finalQty, not the whole stock. A build-level assertion
(a pure one-register op rewrite, no new section) plus the site finder on small fake functions."""
import types
import unittest
from unittest import mock

import boot
from campaign_probe import Probe
from rules import offercap
from rules.offercap import cap_site, DO_TRADE, ADD, GET

I32, F64, ADDF, GETF = 3, 6, 2453, 3375


def op(name, **df):
    return types.SimpleNamespace(op=name, df={k: types.SimpleNamespace(value=v) for k, v in df.items()})


def fake(extra=()):
    """regs: 0 stock F64, 1 finalQty I32, 2 finalQty F64, 3 gate limit F64; the read bytecode's shape."""
    ops = [op('Call4', dst=9, fun=ADDF, arg0=11, arg1=33, arg2=91, arg3=1),          # ask loop
           op('Call2', dst=0, fun=GETF, arg0=8, arg1=76),                            # stock
           op('ToSFloat', dst=2, src=1),
           op('JNotLt', a=3, b=2, offset=4),
           *extra,
           op('Call4', dst=9, fun=ADDF, arg0=11, arg1=33, arg2=0, arg3=8)]           # offer loop
    regs = [types.SimpleNamespace(value=t) for t in (F64, I32, F64, F64)]
    return types.SimpleNamespace(ops=ops, regs=regs)


class OfferCapTests(unittest.TestCase):
    def test_site_is_the_second_call_and_finalqty_the_gate_register(self):
        self.assertEqual(cap_site(fake(), ADDF, GETF, I32, F64), (4, 2))

    def test_a_changed_shape_raises(self):
        f = fake()
        f.ops[3] = op('JLt', a=3, b=2, offset=4)
        with self.assertRaises(ValueError):
            cap_site(f, ADDF, GETF, I32, F64)
        f = fake((op('Mov', dst=2, src=3),))
        with self.assertRaises(ValueError):
            cap_site(f, ADDF, GETF, I32, F64)
        f = fake()
        f.ops[1] = op('Call2', dst=0, fun=1, arg0=8, arg1=76)
        with self.assertRaises(ValueError):
            cap_site(f, ADDF, GETF, I32, F64)
        f = fake()
        del f.ops[0]
        with self.assertRaises(ValueError):
            cap_site(f, ADDF, GETF, I32, F64)

    def test_built_doTrade_offer_call_passes_the_gated_finalqty(self):
        code = Probe.shared().code
        f = boot.func_by_name(code, DO_TRADE)
        add = boot.func_by_name(code, ADD).findex.value
        get = boot.func_by_name(code, GET).findex.value
        sites = [i for i, o in enumerate(f.ops) if o.op == 'Call4' and o.df['fun'].value == add]
        self.assertEqual(len(sites), 2)
        ask, offer = (f.ops[i] for i in sites)
        # the ask loop is untouched: its quantity is not a getResource result
        offered = offer.df['arg2'].value
        self.assertEqual(f.regs[offered].value, 6)  # F64
        writers = [o for o in f.ops[:sites[1]] if o.df.get('dst') is not None and o.df['dst'].value == offered]
        self.assertEqual(writers[-1].op, 'ToSFloat')  # the last write is the I32 -> F64 of finalQty, not getResource
        # registers are reused: the ask side and the dump branch write this one from getResource on other paths, so only
        # the path into the call counts: the I32 finalQty -> F64 conversion, then the gate on it, nothing between
        j = f.ops.index(writers[-1])
        self.assertEqual(f.regs[writers[-1].df['src'].value].value, 3)  # I32
        self.assertEqual(f.ops[j + 1].op, 'JNotLt')
        self.assertEqual(f.ops[j + 1].df['b'].value, offered)
        self.assertNotIn(get, [o.df['fun'].value for o in f.ops[j:sites[1]] if o.op == 'Call2'])
        self.assertNotEqual(ask.df['arg2'].value, offered)

    def test_offercap_returns_zero_when_vanilla_factions_non_empty(self):
        def _forbid(*_a, **_kw):
            raise AssertionError('build_offer_cap must not inspect or mutate doTrade when VANILLA_FACTIONS is set')

        cx = types.SimpleNamespace(fn=_forbid)
        with mock.patch.object(offercap, 'VANILLA_FACTIONS', ('Atreides',)):
            self.assertEqual(offercap.build_offer_cap(cx), {'offer-cap': 0})


if __name__ == '__main__':
    unittest.main()
