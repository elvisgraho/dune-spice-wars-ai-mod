"""Keep low-health damage dealers in the base assault while their bonuses are strongest."""
from rules.common import _has_trait, _uid

ROT_HARK_LOW_HP = 0.20   # Harkonnen low-HP peak-DPS units (H_Demo/H_Trooper/H_Elite): stay in at peak DPS
ROT_HARK_KINDS = ('H_Demo', 'H_Trooper', 'H_Elite')


def rotation_limits(fb, b, cx, a, uk, r_life, r_crit, r_hk, u_life, u_crit, head):
    """Skip active Combat Drugs and reset both thresholds for each army in a mixed force."""
    hk_hit, hk_done = _uid('rthk'), _uid('rthd')
    _has_trait(fb, b, cx, a, 'TCombatDrugs_Armies', head)
    fb.op('Mov', dst=u_life, src=r_life)
    fb.op('Mov', dst=u_crit, src=r_crit)
    fb.op('Mov', dst=uk, src=b.cast(fb.get(a, 'kind'), 'String'))
    fb.op('JNull', reg=uk, offset=hk_done)
    for hkid in ROT_HARK_KINDS:
        fb.op('JEq', a=b.call('String.__compare', uk, fb.dyn(fb.string(hkid))), b=b.const('i32', 0), offset=hk_hit)
    fb.op('JAlways', offset=hk_done)
    fb.label(hk_hit)
    fb.op('Mov', dst=u_life, src=r_hk)
    fb.op('Mov', dst=u_crit, src=r_hk)
    fb.label(hk_done)
