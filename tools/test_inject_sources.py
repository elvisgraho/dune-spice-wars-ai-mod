"""Diagnostic identities stay stable while source locations follow moved code."""
import sys
import unittest

from inject import _src_mod, _trap_src


def probe():
    return _trap_src(), _src_mod(sys._getframe(1))


def source_of(name, group=None):
    namespace = {'probe': probe}
    if group is not None:
        namespace['RULE_LOG_GROUP'] = group
    exec(compile(f'def {name}():\n    return probe()\n', '/rules/casting.py', 'exec'), namespace)
    return namespace[name]()


class RuleSourceTests(unittest.TestCase):
    def test_trap_identity_is_stable_while_the_source_location_follows_the_code(self):
        for name, group, want in (('build_example', None, ('casting.build_example', 'casting')),
                                  ('build_example', 'opsbrain', ('opsbrain.build_example', 'casting')),
                                  ('ordinary', 'opsbrain', ('opsbrain.ordinary', 'casting'))):
            with self.subTest(name=name, group=group):
                self.assertEqual(source_of(name, group), want)


if __name__ == '__main__':
    unittest.main()
