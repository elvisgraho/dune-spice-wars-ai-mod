"""Offline attempt ledger of one match: every `dsend` row, what the engine did with it and what changed hands
(docs/AUTONOMOUS-DIPLOMACY.md section 5 step 1, docs/REVERSING.md "Diplomacy transactions").

    tradeledger.py LOG... [--json] [--attempts]     one summary per session of each archive (the review is cut at the first win row)

`ledger(rows)` takes the prepared usable rows of ONE session (tools/logdata.py `prepare`, `usable`; the cut at the first
win row is applied here through tools/matchoutcome.py `classify` / `cut_rows` when the caller did not) and returns plain
data. The offer join (sender, recipient, offer time `ot`, any file order) is tools/strategypairs.py `offer_records`; this
module adds the attempt per `dsend` row, the class, the failed check, the term match, collisions and the stock
reconciliation. Rows read: `dsend`, `dans`, `dchk` (rules/dipobs.py), `dtrt`, `snap` (stocks every ~30 game s), `win`.

Classes of an attempt (`class`):
  local_failure        the draft was refused by `sendTrade` (r not Success): nothing left. `check` names the failed check.
  pending              sent, no answer yet and still inside the request's lifetime at the end of the reviewed rows.
  refused              the receiver refused it (its own value judgement, a gate row, ...).
  expired              refused by `TradeManager.regularUpdate` after the lifetime (`dans` exp).
  failed_confirmation  the receiver's confirm returned an error (MissingResources, an agent check ...) and the offer was refused after it.
  cancelled            the request was removed without an answer (`dans` act cancel; the engine refunds nothing).
  settled              confirmed with r Success: the engine's settlement (escrow, then both lists swapped).
  unknown              anything else: no answer after the lifetime, an answer without its send row, a duplicate offer id.
`flags` lists collisions and mismatches: duplicate_offer_id, terms_differ, several_confirms, send_row_missing,
answer_before_send, same_tick_multi (the sender made another send in the same game second), settled_without_dtrt,
truncated_terms, unreadable_result (no EReason), sent_without_offer_id.

Reconciliation (`recon`): per faction and pair of consecutive `snap` rows, the stock change is compared with the flows the
ledger knows: the sender's list leaves at the send (escrow: it is already out of the stock, so it is never subtracted
again at the settlement), the sender gets the receiver's list and the receiver swaps at the confirm, a refusal or expiry
refunds the sender, a cancel refunds nothing. Production, spending and the other trades of the interval are in the
residual; `verdict` only says whether the modelled flow is visible in the residual (consistent) or not (residual). Intel,
Authority and the treaty costs are not in the snap rows (unmodelled).
"""
import argparse
import bisect
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import logdata
import matchoutcome
import strategypairs as sp

KINDS = ('dsend', 'dans', 'dchk', 'dtrt', 'snap', 'win')
EXTRA = ('dchk', 'snap')           # indexed on top of strategypairs.DIPLO_KINDS
AGREEMENTS = ('ResearchAgreement', 'TradeAgreement', 'PoliticalAgreement')
# rules/dipobs.py CHK_*: bit i of the `dchk` masks
CHK_TREATIES = ('ResearchAgreement', 'TradeAgreement', 'PoliticalAgreement', 'ImproveRelations')
CHK_RES = ('Spice', 'Solari', 'Plascrete', 'Intel', 'Influence', 'Water')
ITEM_LIMIT = 5                     # constant valueCache[236] Trading_MaxConcurrentItems
TRADE_DAYS = 2.0                   # Trading_TradeRequestDuration (days); `trade_days` of strategypairs
SNAP = {'Spice': 'spi', 'Solari': 'sol', 'Plascrete': 'pc', 'Influence': 'inf', 'Water': 'wat', 'Manpower': 'mp',
        'FuelCell': 'fc'}           # resource -> snap column
REL_TOL, ABS_TOL = 0.25, 40.0      # `consistent`: |residual| <= REL_TOL x |modelled flow| + ABS_TOL (production, other spending)
TEXT_CUT = 240                     # dipobs cuts a term text here
_ENTRY = re.compile(r'qty : (-?[\d.eE+-]+), res : (\w+)')


def _items(v):
    """([(res, qty)], truncated) of a term field: a parsed list of {res, qty}, or the Std.string text (cut at 240 chars)."""
    if isinstance(v, list):
        out = [(str(x.get('res')), sp._num(x.get('qty'))) for x in v if isinstance(x, dict) and x.get('res')]
        return out, False
    if isinstance(v, str):
        out = [(m.group(2), float(m.group(1))) for m in _ENTRY.finditer(v)]
        return out, len(v) >= TEXT_CUT and not v.endswith(']')
    return [], False


def _count(res, tre, ag):
    """HTrade.getItemCount of one side: list entries + treaty entries + 1 when the agent list is not empty."""
    return len(res) + len(tre) + (1 if (sp._int(ag) or 0) > 0 else 0)


def _same_terms(a, b):
    """True when the send row and an answer row carry the same terms (the offer is the same trade)."""
    for k in ('sres', 'rres'):
        if _items(a.get(k))[0] != _items(b.get(k))[0]:
            return False
    return all(sp._treaties(a.get(k)) == sp._treaties(b.get(k)) for k in ('stre', 'rtre')) and \
        (sp._int(a.get('sag')), sp._int(a.get('rag'))) == (sp._int(b.get('sag')), sp._int(b.get('rag')))


def failed_check(row, chk):
    """(check, detail) of a locally refused send: the engine's refusal order (docs/REVERSING.md "Send") applied to the row's
    terms and, for Invalid, to the `dchk` facts. The checks are named: item_limit, resource_not_tradable, treaty_not_unlocked,
    propose_style, or the EReason itself when the row carries no more than that."""
    reason = sp.reason_name(row.get('r')) or 'unknown'
    sres, st1 = _items(row.get('sres')), _items(row.get('rres'))
    stre, rtre = sp._treaties(row.get('stre')), sp._treaties(row.get('rtre'))
    ns, nr = _count(sres[0], stre, row.get('sag')), _count(st1[0], rtre, row.get('rag'))
    detail = {'items_send': ns, 'items_recv': nr, 'limit': ITEM_LIMIT, 'reason': reason}
    if reason == 'TradeMaxItems':
        side = [s for s, n in (('send', ns), ('receive', nr)) if n > ITEM_LIMIT]
        return 'item_limit', dict(detail, over=side)
    if reason != 'Invalid':
        return reason, detail
    if row.get('stl') == 'ForcePeace':
        detail['style'] = 'ForcePeace'
    if not chk:
        return 'invalid_unobserved', dict(detail, note='no `dchk` row: the build predates the observation')
    detail['facts'] = {k: chk.get(k) for k in ('ic', 'ir', 'uks', 'ukr', 'tds', 'tdr', 'ad', 'mo')}
    miss = []
    for who, lst, mask in (('sender', sres[0], chk.get('tds')), ('receiver', st1[0], chk.get('tdr'))):
        for res, _ in lst:
            if res in CHK_RES and isinstance(mask, int) and not mask >> CHK_RES.index(res) & 1:
                miss.append('%s:%s' % (who, res))
    if miss:
        return 'resource_not_tradable', dict(detail, missing=miss)
    lock = [t for t in stre if t in CHK_TREATIES and isinstance(chk.get('uks'), int) and not chk['uks'] >> CHK_TREATIES.index(t) & 1]
    if lock:
        return 'treaty_not_unlocked', dict(detail, missing=lock)
    if detail.get('style') == 'ForcePeace':
        return 'propose_style', detail
    return 'invalid_unexplained', dict(detail, note='every observed check passed (resources outside CHK_RES are not observed)')


def _snap_index(ix):
    """{faction: ([ord], [row])} of the `snap` rows in file order."""
    by = defaultdict(list)
    for r in ix.by.get('snap', ()):
        if r.get('f') in sp.FACTIONS:
            by[r['f']].append(r)
    return {f: ([r['_ord'] for r in sorted(v, key=lambda r: r['_ord'])], sorted(v, key=lambda r: r['_ord'])) for f, v in by.items()}


def _add(flows, fac, ord_, items, sign, aid, kind):
    for res, qty in items:
        if res in SNAP and qty:
            flows.append({'f': fac, 'ord': ord_, 'res': res, 'qty': sign * qty, 'attempt': aid, 'kind': kind})


def reconcile(ix, attempts):
    """Compare each faction's stock between consecutive snaps with the ledger's flows; sets `recon` on every attempt that
    moved stock and returns the intervals. Flows: send (sender, minus its list), settle (sender plus the receiver's list,
    receiver plus the sender's list minus its own), refund (sender plus its list) at a refusal / expiry / failed confirmation."""
    flows = []
    for a in attempts:
        if a['class'] == 'local_failure' or a['send_ord'] is None:
            continue
        s, r = a['sender'], a['recipient']
        sres, rres = a['terms']['sres_items'], a['terms']['rres_items']
        _add(flows, s, a['send_ord'], sres, -1, a['id'], 'send')
        end = a.get('end_ord')
        if a['class'] == 'settled' and end is not None:
            _add(flows, s, end, rres, +1, a['id'], 'settle')
            _add(flows, r, end, sres, +1, a['id'], 'settle')
            _add(flows, r, end, rres, -1, a['id'], 'settle')
        elif a['class'] in ('refused', 'expired', 'failed_confirmation') and end is not None:
            _add(flows, s, end, sres, +1, a['id'], 'refund')
    snaps = _snap_index(ix)
    groups = defaultdict(list)
    for fl in flows:
        ords = snaps.get(fl['f'], ([], []))[0]
        i = bisect.bisect_left(ords, fl['ord'])  # snap i-1 is before the flow, snap i after
        groups[(fl['f'], i)].append(fl)
    intervals = []
    by_id = {a['id']: a for a in attempts}
    for (fac, i), fls in sorted(groups.items()):
        ords, rows = snaps.get(fac, ([], []))
        iv = {'f': fac, 'attempts': sorted({x['attempt'] for x in fls}), 'flows': len(fls), 'verdict': 'no_snap', 'res': {}}
        if 0 < i < len(rows):
            a0, a1 = rows[i - 1], rows[i]
            iv.update(g0=a0['g'], g1=a1['g'], verdict='consistent')
            for res in sorted({x['res'] for x in fls}):
                net = sum(x['qty'] for x in fls if x['res'] == res)
                obs = (sp._num(a1.get(SNAP[res])) or 0) - (sp._num(a0.get(SNAP[res])) or 0)
                resid = obs - net
                ok = abs(resid) <= REL_TOL * abs(net) + ABS_TOL
                iv['res'][res] = {'net': round(net, 2), 'observed': round(obs, 2), 'residual': round(resid, 2), 'ok': ok}
                if not ok:
                    iv['verdict'] = 'residual'
        intervals.append(iv)
        for aid in iv['attempts']:
            by_id[aid].setdefault('recon', []).append({k: iv[k] for k in iv if k != 'attempts'} | {'shared_with': [x for x in iv['attempts'] if x != aid]})
    return intervals


def ledger(rows, trade_days=TRADE_DAYS, day_s=sp.DAY_S, schema=None):
    """The attempt ledger of one session (module doc). Returns {'attempts': [...], 'counts': {...}, 'orphans': [...],
    'intervals': [...], 'cut': {...}, 'noise': {...}}. An attempt: id, sender, recipient, g, line, ot, r, reason, style,
    class, check / detail (a local failure), flags, treaties, agreement, mirrored, items {send, receive, limit}, terms,
    dchk, answer, recon."""
    rows = list(rows)
    out = matchoutcome.classify(rows, schema=schema) if rows else {'cut_line': None}
    if rows and all('_line' in e for e in rows):
        rows = matchoutcome.cut_rows(rows, out)
    ix, offers, _drafts, noise = sp.offer_records(rows, trade_days, day_s, EXTRA)
    by_key = {(o['sender'], o['recipient'], round(o['ot'], 4)): o for o in offers}
    sends, chks, trts = ix.by.get('dsend', []), ix.by.get('dchk', []), ix.by.get('dtrt', [])
    same_tick = Counter((r.get('f'), round(r['g'], 2)) for r in sends)
    used, seen, attempts = set(), set(), []
    for n, row in enumerate(sends):
        s, rc, ot = sp._name(row.get('f')), sp._name(row.get('to')), sp._num(row.get('ot'))
        sres, t1 = _items(row.get('sres'))
        rres, t2 = _items(row.get('rres'))
        stre, rtre = sp._treaties(row.get('stre')), sp._treaties(row.get('rtre'))
        a = {'id': n, 'sender': s, 'recipient': rc, 'g': row['g'], 'line': row.get('_line'), 'ot': ot, 'r': sp._int(row.get('r')),
             'reason': sp.reason_name(row.get('r')), 'style': row.get('stl') or 'Normal', 'class': 'unknown', 'check': None,
             'detail': None, 'flags': ['truncated_terms'] if t1 or t2 else [], 'treaties': sorted(set(stre) | set(rtre)),
             'agreement': bool((set(stre) | set(rtre)) & set(AGREEMENTS)), 'mirrored': bool(stre) and set(stre) == set(rtre),
             'items': {'send': _count(sres, stre, row.get('sag')), 'receive': _count(rres, rtre, row.get('rag')), 'limit': ITEM_LIMIT},
             'terms': {'sres': row.get('sres'), 'rres': row.get('rres'), 'stre': stre, 'rtre': rtre, 'sw': row.get('sw'),
                       'rw': row.get('rw'), 'cost': row.get('cost'), 'sres_items': sres, 'rres_items': rres},
             'send_ord': row['_ord'], 'end_ord': None, 'answer': None, 'dchk': None}
        if same_tick[(row.get('f'), round(row['g'], 2))] > 1:
            a['flags'].append('same_tick_multi')
        chk = next((c for c in chks if c['_ord'] > row['_ord'] and c['_ord'] not in used and c.get('f') == row.get('f')
                    and c.get('to') == row.get('to') and abs(c['g'] - row['g']) <= sp.TOL), None)
        if chk is not None:
            used.add(chk['_ord'])
            a['dchk'] = {k: chk.get(k) for k in ('ic', 'ir', 'uks', 'ukr', 'tds', 'tdr', 'ad', 'mo')}
        attempts.append(a)
        if a['r'] is None:
            a['flags'].append('unreadable_result')
        elif a['r'] != sp.R_SUCCESS:
            a['class'] = 'local_failure'
            a['check'], a['detail'] = failed_check(row, chk)
        elif not ot or not s or not rc:
            a['flags'].append('sent_without_offer_id')
        elif (s, rc, round(ot, 4)) in seen:
            a['flags'].append('duplicate_offer_id')
        else:
            seen.add((s, rc, round(ot, 4)))
            _classify_offer(a, row, by_key[(s, rc, round(ot, 4))], trts)
    orphans = [{'sender': o['sender'], 'recipient': o['recipient'], 'ot': o['ot'], 'outcome': o['outcome'], 'terms': o['gives']}
               for o in offers if o['send_row_missing']]
    intervals = reconcile(ix, attempts)
    for a in attempts:
        a['terms'].pop('sres_items'), a['terms'].pop('rres_items')
        a.pop('send_ord'), a.pop('end_ord')
    agr = [a for a in attempts if a['agreement']]
    counts = {'attempts': len(attempts), 'by_class': dict(Counter(a['class'] for a in attempts)),
              'agreement_attempts': len(agr), 'agreement_by_class': dict(Counter(a['class'] for a in agr)),
              'agreement_by_reason': dict(Counter(a['reason'] for a in agr)),
              'invalid_by_check': dict(Counter(a['check'] for a in attempts if a['reason'] == 'Invalid')),
              'flags': dict(Counter(f for a in attempts for f in a['flags'])), 'orphan_offers': len(orphans),
              'recon': dict(Counter(i['verdict'] for i in intervals))}
    return {'attempts': attempts, 'orphans': orphans, 'intervals': intervals, 'noise': dict(noise),
            'cut': ix.cut or {'line': out.get('cut_line')}, 'counts': counts}


def _classify_offer(a, row, o, trts):
    """Fill class, answer, flags and the stock-moving answer of attempt a (send row `row`) from its joined offer o."""
    mine = o['rows']
    outcome = o['outcome']
    a['class'] = {'accepted': 'settled', 'refused': 'refused', 'expired': 'expired', 'refused_after_failed_confirm': 'failed_confirmation',
                  'confirm_failed': 'failed_confirmation', 'cancelled': 'cancelled'}.get(outcome, 'unknown')
    if outcome == 'unanswered':
        a['class'] = 'pending' if o.get('open_at_cutoff') else 'unknown'
        if a['class'] == 'unknown':
            a['detail'] = {'note': 'no answer, and the request lifetime ended (or is unknown) before the reviewed rows did'}
    if o.get('ambiguous'):
        a['flags'].append('duplicate_offer_id')
    if o.get('confirmed_before_send'):
        a['flags'].append('answer_before_send')
    final = mine['final']
    if final is not None:
        a['answer'] = o['answer']
        a['end_ord'] = final['_ord']
        if not _same_terms(row, final):
            a['flags'].append('terms_differ')
    if sum(1 for x in mine['answers'] if x.get('act') == 'confirm' and sp._int(x.get('r')) == sp.R_SUCCESS) > 1:
        a['flags'].append('several_confirms')
    if a['class'] == 'settled':
        pair = {a['sender'], a['recipient']}
        started = {t.get('k') for t in trts if {t.get('f'), t.get('to')} == pair and abs(t['g'] - final['g']) <= sp.TOL}
        want = [t for t in a['treaties']]
        gone = [t for t in want if t not in started]
        a['settlement'] = {'treaties_started': sorted(started & set(want)), 'treaties_missing': gone}
        if gone:
            a['flags'].append('settled_without_dtrt')


def summarize(results):
    """Totals over several sessions' ledgers (each from `ledger`)."""
    tot = Counter()
    for r in results:
        c = r['counts']
        tot['attempts'] += c['attempts']
        tot['agreement_attempts'] += c['agreement_attempts']
        for k, v in c['by_class'].items():
            tot['class:' + k] += v
        for k, v in c['agreement_by_reason'].items():
            tot['agreement:' + str(k)] += v
        for k, v in c['agreement_by_class'].items():
            tot['agreement_class:' + k] += v
        for k, v in c['flags'].items():
            tot['flag:' + k] += v
        for k, v in c['invalid_by_check'].items():
            tot['invalid:' + str(k)] += v
        tot['orphan_offers'] += c['orphan_offers']
    return dict(sorted(tot.items()))


def load_rows(path):
    """(prepared rows of KINDS, schema) of one archive or log, with `mod log`'s line numbering and session split."""
    import aireport
    import logarchive
    path = Path(path)
    raw = path.read_bytes()
    schema = logarchive.log_schema(path, logarchive.inspect_archive(path, raw))
    want = tuple('AIMOD {e : %s,' % k for k in KINDS)
    lines = [ln if any(w in ln for w in want) else '' for ln in raw.decode('utf-8', errors='replace').splitlines()]
    rows = logdata.prepare(aireport.parse_lines(lines), schema)
    return [e for e in rows if logdata.usable(e)], schema


def format_ledger(res, attempts=False):
    c = res['counts']
    lines = ['attempts %d  by class %s' % (c['attempts'], dict(sorted(c['by_class'].items()))),
             'agreement attempts %d  by class %s  by reason %s' % (c['agreement_attempts'], dict(sorted(c['agreement_by_class'].items())),
                                                                 dict(sorted(c['agreement_by_reason'].items(), key=str))),
             'invalid by check %s' % c['invalid_by_check'], 'flags %s  orphan offers %d  recon %s' % (c['flags'], c['orphan_offers'], c['recon'])]
    if attempts:
        for a in res['attempts']:
            lines.append('  %8.1f %-9s -> %-9s %-19s %-22s %s %s' % (a['g'], a['sender'], a['recipient'], a['class'], a['check'] or a['reason'],
                                                                     ','.join(a['treaties']), ','.join(a['flags'])))
    return '\n'.join(lines)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('logs', nargs='+')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--attempts', action='store_true', help='one line per attempt')
    args = ap.parse_args(argv)
    results = []
    for path in args.logs:
        rows, schema = load_rows(path)
        for sid, srows in matchoutcome.split_sessions(rows).items():
            res = ledger(srows, schema=schema)
            res['path'], res['session'] = str(path), sid
            results.append(res)
            if not args.json:
                print('%s session %s' % (Path(path).name, sid))
                print(format_ledger(res, args.attempts))
    if args.json:
        json.dump(results, sys.stdout, indent=1, default=str)
    else:
        print('TOTAL', summarize(results))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
