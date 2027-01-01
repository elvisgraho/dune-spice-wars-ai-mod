"""Base-kill ops: Communication Jamming (Smugglers, MCommunicationJamming) on the target base's zone while it holds a Cease Fire.

Jamming removes every operation trait from the zone, the Cease Fire's `TCeaseFire` included, and blocks every cast there for
`Operation_Block` (REVERSING "Communication Jamming"), so the base can be hit again at once and the defender cannot recast. It is the
counter the user named ("Comms Jam cancels its ceasefire"). Without it the campaign holds the go until the block ends (bkcamp/cfhold.py).
Cast for a faction that holds the mission (only Smugglers) while its campaign's go (phase 2) on base B is live (`bcseen` within
BK_LIVE_T) and B's zone carries TCeaseFire: the jam also clears our own traits there (Defense Sabotage / Breaches cast later). One
cast ends the trait, so the next pass finds none: no recast. Row `opcast` op MCommunicationJamming why cfbase; refusals `opfail`.
Section of the ops tick (casting.py `build_ops`, after the base-kill kit ops); the cast helper is casting.py's `o_.cast`."""
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.common import BK_LIVE_T, _fac_map, _global_map, _uid


def _bk_cf_jam(fb, b, cx, o_, lst, fac, t):
    g = fb.try_()
    kl = _bk_target(fb, b, cx, fac, 'cj_end')
    kbe = bks.camp_base(fb, b, cx, fac, kl, 'cj_end')  # the base this faction's campaign is bound to
    mj = o_.held(lst, 'MCommunicationJamming', 'cj_end')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(kbe))
    fb.op('JNull', reg=pv, offset='cj_end')
    pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=pi, src=pv)
    fb.op('JNotEq', a=pi, b=b.const('i32', 2), offset='cj_end')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SEEN), fb.dyn(kbe))
    fb.op('JNull', reg=sv, offset='cj_end')
    ct = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ct, src=sv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', BK_LIVE_T), offset='cj_end')
    kz = b.call('ent.Entity.get_zone', kbe)
    fb.op('JNull', reg=kz, offset='cj_end')
    o_.ztrait(kz, 'TCeaseFire', 'cj_go')
    fb.op('JAlways', offset='cj_end')
    fb.label('cj_go')
    o_.cast('MCommunicationJamming', mj, 'cfbase', 'cj_end', zone=kz, extra=[('tgt', kbe)])
    fb.label('cj_end')
    fb.end_try(g)


BASEDEF_JAM_ZONE_TRAITS = (
    'TGearSabotage', 'OrbitalStrike', 'TToxicVapors', 'TSleeperAgents', 'TCombatDrugs', 'TSupplyDrop',
)


def _basedef_jam(fb, b, cx, o_, mjam, fac, t, se, bz, hpow, n_host, lr, miss, casted):
    """Defensive Communication Jamming on our own Main Base when under heavy hostile attack with active enemy
    debuff/support ops (`TDefenseSabotage_MainBase` on the base, or enemy regional ops in `bz`). Never jams our
    own active Supply Drop (`bks.DROP_ZONES`). Sets `casted = True` on cast; jumps to `miss` otherwise."""
    u = _uid('bdj')
    fb.op('JNull', reg=mjam, offset=miss)
    sdv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, fac), fb.dyn(bz))
    fb.op('JNull', reg=sdv, offset=u + 'chk')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=sdv)
    fb.op('JSGt', a=q, b=t, offset=miss)
    fb.label(u + 'chk')
    o_.ztrait(se, 'TDefenseSabotage_MainBase', u + 'go')
    # The zone can also hold our own EMP. Only jam if the base guns are affected.
    o_.ztrait(se, 'TEMPBomb_Turrets', u + 'go')
    for tid in BASEDEF_JAM_ZONE_TRAITS:
        o_.ztrait(bz, tid, u + 'go')
    fb.op('JAlways', offset=miss)
    fb.label(u + 'go')
    o_.cast('MCommunicationJamming', mjam, 'basedef', miss, zone=bz,
            extra=[('s', se), ('H', hpow), ('nh', fb.dyn(n_host)), ('hp%', lr)])
    fb.op('Bool', dst=casted, value=True)
