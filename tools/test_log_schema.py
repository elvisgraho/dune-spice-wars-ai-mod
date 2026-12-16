"""The log contract (docs/LOG-CONTRACT.md): the build declares every row it can write, and every declared row reads
back as valid. A field that reused the kind `e` (spos, strike, then pguard on 2026-12-15) failed a strict check only
after a 10-minute match; it now fails the build."""
import unittest

import aireport
import logdata
import logschema
from campaign_probe import Probe

SAMPLE = {'str': 'Atreides', 'int': '7', 'num': '1.5', 'bool': 'true', 'any': '7', 'list': '[{k : X, x : 1}]',
          'ent': '{id : 3, k : Village, o : null, p : Lamtah, x : 1.5, y : 2.5}'}


def line(kind, fields, words=()):
    """A row as the game writes it (Std.string of the row object, then the writer's clocks). An `any` field holds
    a number, or a word when it is in `words`; f holds a faction."""
    body = ', '.join(f'{k} : {"Fremen" if k == "f" else ("Word" if k in words else "7") if t == "any" else SAMPLE[t]}'
                     for k, t in fields.items())
    return f'AIMOD {{e : {kind}, {body + ", " if body else ""}t : 2.5, g : 4.5}}'


def best_row(kind, fields, schema):
    """The row of this shape with the fewest errors: each `any` field turns to a word when that removes errors (an
    id or a reason code is a number, an order type a word, as the game logs them)."""
    words = set()
    row = read(line(kind, fields), schema)
    for k in [k for k, t in fields.items() if t == 'any' and k != 'f']:
        other = read(line(kind, fields, words | {k}), schema)
        if len(other['_validation_errors']) < len(row['_validation_errors']):
            words, row = words | {k}, other
    return row


def read(text, schema):
    return logdata.prepare(aireport.parse_lines([text]), schema)[0]


class LogSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = Probe.shared()
        cls.schema, cls.declared = p.log_schema, p.log_declared
        log_fn = [fid for fid, v in p.built.items() if v[0].endswith('build_log')]
        cls.log_calls = sum(op.op.startswith('Call') and op.df.get('fun') is not None
                            and op.df['fun'].value in log_fn for f in p.code.functions for op in f.ops)

    @classmethod
    def tearDownClass(cls):
        # one build is ~1.1 GB: kept, every module's build stayed alive for the whole run (6-7 GB)
        cls.schema = cls.declared = None

    def test_every_log_call_of_the_build_declares_its_row(self):
        self.assertEqual(len(self.declared), self.log_calls)

    def test_a_numeric_faction_field_is_rejected_by_the_schema(self):
        # f is the faction's kind, an enum: it is logged as its constructor's name, so a number there is a defect
        tags = {v['fields']['f'] for vs in self.schema.values() for v in vs if 'f' in v['fields']}
        self.assertEqual(tags, {'str'})

    def test_a_hook_field_read_by_path_keeps_its_static_type_in_the_schema(self):
        # FB.get reads through Reflect.field, so its register is Dyn: 103 hook fields were `any` until it kept the
        # path's static type (an i32 phase, an enum type, an f64 cost); an entity read that way stays `any`
        from inject import FB
        cx = next(f['cx'] for f in Probe.shared().frames.values() if 'cx' in f)
        fb = FB(cx, [cx.t('logic.ai.AIOrder')], cx.t('void'))
        got = {name: logschema.reg_tag(fb, fb.get(0, name), f64='int')
               for name in ('phase', 'type', 'estimatedSupplyCost', 'units', 'noSuchField')}
        self.assertEqual(got, {'phase': 'int', 'type': 'str', 'estimatedSupplyCost': 'num', 'units': 'any',
                               'noSuchField': 'any'})
        self.assertEqual(logschema.reg_tag(fb, fb.get(0, 'targetFaction', 'kind'), f64='int'), 'str')

    def test_every_declared_row_reads_back_valid_in_the_strict_check(self):
        for kind, variants in self.schema.items():
            for v in variants:
                with self.subTest(kind=kind, src=v['src']):
                    row = best_row(kind, v['fields'], self.schema)
                    self.assertEqual(row['_parse'], 'full')
                    self.assertEqual(row['_validation_errors'], [])

    def test_a_row_the_build_does_not_declare_fails_the_strict_check(self):
        dmz = next(v for v in self.schema['dmz'] if 'cap' in v['fields'])
        bad = {'undeclared kind': line('nosuchkind', {}),
               'missing field': line('dmz', {k: t for k, t in dmz['fields'].items() if k != 'cap'}),
               'extra field': line('dmz', {**dmz['fields'], 'zz': 'int'}),
               'wrong type': line('dmz', {**dmz['fields'], 'cap': 'ent'}),
               'kind overwritten': line('dmz', dmz['fields']).replace('{e : dmz', '{e : 60835')}
        for why, text in bad.items():
            with self.subTest(why):
                self.assertNotEqual(read(text, self.schema)['_validation_errors'], [])

    def test_a_row_cannot_reuse_the_writers_keys_or_repeat_a_field(self):
        for fields in ([('e', 'int')], [('t', 'num')], [('g', 'num')], [('m', 'int'), ('m', 'int')]):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                logschema.declare('probe', fields, True, 'test')

    def test_a_hook_row_missing_a_field_still_reads_back_valid(self):
        micro = self.schema['micro'][0]
        self.assertFalse(micro['exact'])
        dropped = next(k for k in micro['fields'] if k not in logdata.CONTRACTS['micro'] and k != 'f')
        some = {k: t for k, t in micro['fields'].items() if k != dropped}
        self.assertEqual(best_row('micro', some, self.schema)['_validation_errors'], [])


if __name__ == '__main__':
    unittest.main()
