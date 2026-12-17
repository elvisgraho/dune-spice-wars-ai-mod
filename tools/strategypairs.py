"""Six pair histories of one session, with both perspectives (docs/STRATEGY-FEEDBACK.md section 4).

`pair_histories(rows)` takes the prepared, usable rows of ONE session (tools/logdata.py `load_events` / `prepare` +
`usable`) and returns plain data (dicts, lists, strings, numbers); `format_pairs(result)` is its short text.

Rows read (every emitter was read first, docs/LOG-CONTRACT.md "Diplomacy rows"):
  dsend   rules/dipobs.py  sendTrade returned: f sender, to recipient, r EReason (1 = sent), ot offer id (0 when nothing left)
  dans    rules/dipobs.py  confirmTrade / refuseTrade / cancelTrade: f ANSWERER (the recipient), from SENDER, ot, why, exp
  dstat   rules/dipobs.py  State.setDiplomaticStatus changed the pair's status, whoever caused it (the anchor of a change)
  dtrt / dtend / dbrk / dwar   startTreaty / endTreaty / breakTreaty attempt / declareWar (r 1 = declared)
  peace   rules/peace.py   our peace gate's answer (accept coalition / refuse leader or siege), from = the sender
  pdec / fpeace   rules/pairs.py  one decision per directed pair (act war / truce / force / blocked / wait)
  dlead   rules/dipobs.py  the leader gate (a deal that would feed the leader)
  cnr / cnv   rules/council.py  resolution results / ballots (DiplomaticCongresses = Faction_ForceTruce)
  stop    a cancelled order (who paid with a lost order); vheg / bthreat / cnf / rpblk / win for the assessments.

Attribution never reads file order: rows of one game second are joined by (pair, g within TOL) and offers by
(sender, recipient, ot), so a confirmation before its send row (ForcePeace logs dans first) or any other order works.

Grace rule (docs/REVERSING.md "Declare war" / "Grace windows", cdb Diplomacy_DiplomaticStatusChange_GracePeriod_Days 10):
a treaty start stamps the pair's `lastPeaceOfferingTime`, a declared war `lastDeclareWarTime`; for 10 days afterwards
declareWar on that pair is refused (PeaceGracePeriod, EReason 28) and a ForcePeace is refused (WarGracePeriod, 29).
Days are `day_s` seconds (30 in the shipped build); both are parameters, not read from the log.

The review stops at matchoutcome's cut row (`classify` -> `cut_line`: the first win-looking row, damaged or not, win or
blocked milestone): this module has no win logic of its own, so it cannot disagree with the race review.

Never inferred here: a player's belief (always "unknown"), a preferred winner, a loyalty score, a lie.
"""
import bisect
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchoutcome  # noqa: E402

VERSION = 2
TOL = 0.01                    # game seconds: rows of one tick carry the same g (ticks are >= 0.04 s apart)
GRACE_DAYS = 10.0             # Diplomacy_DiplomaticStatusChange_GracePeriod_Days
DAY_S = 30.0                  # game seconds per game day (tools/rules/bkstate.py DAY)
R_SUCCESS, R_PEACE_GRACE, R_WAR_GRACE = 1, 28, 29
DIPLO_KINDS = ('dsend', 'dans', 'dstat', 'dtrt', 'dtend', 'dbrk', 'dwar', 'peace', 'pdec', 'fpeace', 'dlead', 'cnr', 'cnv',
               'cnf', 'stop', 'vheg', 'bthreat', 'rpblk', 'win')
FACTIONS = ('Atreides', 'Harkonnen', 'Fremen', 'Smugglers', 'Corrino')


def _load_reasons():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ereason.json'), encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return []


_REASONS = _load_reasons()


def reason_name(r):
    r = _int(r)
    return _REASONS[r] if r is not None and 0 <= r < len(_REASONS) else (None if r is None else 'r%d' % r)


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _name(v):
    return v if isinstance(v, str) and v else None


def _treaties(v):
    """Treaty ids of an `stre` / `rtre` field: a list, or Std.string text such as "[A,B]"."""
    if isinstance(v, list):
        return [str(x) for x in v]
    if isinstance(v, str):
        return [x.strip() for x in v.strip('[]').split(',') if x.strip()]
    return []


def _nonempty(v):
    return bool(v) and v not in ('[]', '')


def _pair(a, b):
    return '|'.join(sorted((a, b)))


def _ev(row):
    return {'e': row.get('e'), 'line': row.get('_line'), 'g': _num(row.get('g'))}


class _Index:
    """Rows of the wanted kinds, each kind sorted by g (stable: file order inside a tick)."""

    def __init__(self, rows, extra=()):
        self.kinds = DIPLO_KINDS + tuple(extra)  # extra: row kinds a caller (tools/tradeledger.py) reads from the same index
        self.by = defaultdict(list)
        self.skipped = Counter()
        self.sessions = set()
        self.cut = None
        cut_line = None
        if len({r.get('_session', 1) for r in rows if isinstance(r, dict)}) == 1:
            out = matchoutcome.classify([r for r in rows if isinstance(r, dict)])
            cut_line = out['cut_line']
            if cut_line is not None:
                self.cut = {'line': cut_line, 'g': out['cut_g'], 'category': out['category'], 'blk': out['blk'], 'v': out['victory'],
                            'f': out['winner'], 'reason': out['reason']}
        order = 0
        for row in rows:
            order += 1
            if not isinstance(row, dict) or 'e' not in row:
                self.skipped['not a row'] += 1
                continue
            if row.get('_parse', 'full') != 'full' or row.get('_validation_errors'):
                self.skipped['unusable'] += 1
                continue
            self.sessions.add(row.get('_session', 1))
            if row['e'] not in self.kinds:
                continue
            if _num(row.get('g')) is None:
                self.skipped['no g (%s)' % row['e']] += 1
                continue
            if cut_line is not None and row.get('_line') is not None and row['_line'] > cut_line:
                self.skipped['after the cut row'] += 1
                continue
            self.by[row['e']].append(dict(row, _ord=order))
        for k in self.by:
            self.by[k].sort(key=lambda r: (r['g'], r['_ord']))
        self.gs = {k: [r['g'] for r in v] for k, v in self.by.items()}
        self.last_g = max([v[-1]['g'] for v in self.by.values()] or [None], default=None) if self.by else None

    def near(self, kind, g, tol=TOL):
        rows, gs = self.by.get(kind, ()), self.gs.get(kind, ())
        return rows[bisect.bisect_left(gs, g - tol):bisect.bisect_right(gs, g + tol)]

    def after(self, kind, g):
        rows, gs = self.by.get(kind, ()), self.gs.get(kind, ())
        return rows[bisect.bisect_left(gs, g - TOL):]

    def latest(self, kind, g, pred):
        """The last row of kind at or before g (within TOL) that pred accepts."""
        rows, gs = self.by.get(kind, ()), self.gs.get(kind, ())
        for i in range(bisect.bisect_right(gs, g + TOL) - 1, -1, -1):
            if pred(rows[i]):
                return rows[i]
        return None


def _is_pair(row, a_key, b_key, x, y):
    return {row.get(a_key), row.get(b_key)} == {x, y}


# ---------------------------------------------------------------- offers

def _build_offers(ix, trade_days, day_s, keep_rows=False):
    """Offers joined on (sender, recipient, ot) from `dsend` and `dans` in any order, plus refused drafts and noise.
    keep_rows: each record also carries `rows` = {'send', 'answers', 'final'} (the raw rows, for tools/tradeledger.py)."""
    offers, drafts, noise = {}, [], Counter()

    def slot(s, r, ot):
        return offers.setdefault((s, r, round(ot, 4)), {'sender': s, 'recipient': r, 'ot': ot, 'send': None, 'answers': [],
                                                        'ambiguous': []})

    for row in ix.by.get('dsend', ()):
        s, r, ot = _name(row.get('f')), _name(row.get('to')), _num(row.get('ot'))
        if not s or not r:
            noise['dsend without faction'] += 1
        elif _int(row.get('r')) != R_SUCCESS or not ot:
            drafts.append(row)                  # refused locally: nothing left, no offer id
        else:
            o = slot(s, r, ot)
            if o['send'] is not None:
                o['ambiguous'].append('two dsend rows with the same offer id')
            o['send'] = o['send'] or row
    for row in ix.by.get('dans', ()):
        r, s, ot = _name(row.get('f')), _name(row.get('from')), _num(row.get('ot'))
        if not s or not r:
            noise['dans without faction'] += 1
        elif not ot:
            noise['dans without offer id (stale re-confirm or cancel)'] += 1
        elif row.get('act') == 'confirm' and _int(row.get('r')) != R_SUCCESS and reason_name(row.get('r')) == 'TradeExpired':
            noise['stale re-confirm (TradeExpired)'] += 1
        else:
            slot(s, r, ot)['answers'].append(row)

    out = []
    last_g = ix.last_g
    for o in offers.values():
        send, answers = o['send'], sorted(o['answers'], key=lambda a: (a['g'], a['_ord']))
        style = 'ForcePeace' if 'ForcePeace' in [(send or {}).get('stl')] + [a.get('stl') for a in answers] else (
            'Normal' if any(x in ('Normal', None) for x in [(send or {}).get('stl')] + [a.get('stl') for a in answers]) else None)
        terms = send or (answers[0] if answers else {})
        tre = sorted(set(_treaties(terms.get('stre'))) | set(_treaties(terms.get('rtre'))))
        kind = ('force_peace' if style == 'ForcePeace' else 'truce_pact' if 'ImproveRelations' in tre else
                'agreement' if tre else 'resources' if _nonempty(terms.get('sres')) or _nonempty(terms.get('rres')) else 'other')
        final = None
        for a in answers:
            if a.get('act') == 'confirm' and _int(a.get('r')) == R_SUCCESS:
                final = a
        outcome = 'accepted' if final else None
        if not final:
            for a in answers:
                if a.get('act') == 'refuse':
                    final, outcome = a, ('expired' if a.get('exp') else 'refused_after_failed_confirm' if a.get('why') == 'confirm' else 'refused')
                elif a.get('act') == 'cancel' and not final:
                    final, outcome = a, 'cancelled'
            if not final and answers:
                final, outcome = answers[-1], 'confirm_failed'
        if not answers:
            outcome = 'unanswered' if send else 'unknown'
        rec = {'sender': o['sender'], 'recipient': o['recipient'], 'ot': o['ot'], 'style': style, 'kind': kind,
               'treaties': tre, 'sent': _ev(send) if send else None,
               'sent_r': _int(send.get('r')) if send else None,
               'confirmed_before_send': bool(send and final and (final['g'], final['_ord']) < (send['g'], send['_ord'])),
               'send_row_missing': send is None, 'outcome': outcome,
               'answer': None, 'gives': {o['sender']: terms.get('sres') if send or terms else None,
                                         o['recipient']: terms.get('rres') if send or terms else None},
               'cost': (send or {}).get('cost'), 'ambiguous': o['ambiguous'], 'gates': [], 'change': None,
               'open_at_cutoff': None}
        if keep_rows:
            rec['rows'] = {'send': send, 'answers': answers, 'final': final}
        if final:
            rec['answer'] = dict(_ev(final), act=final.get('act'), why=final.get('why'), age_s=(_num(final.get('age')) or 0) / 100.0
                                 if final.get('age') is not None else None, expired=bool(final.get('exp')), r=_int(final.get('r')),
                                 sw=final.get('sw'), rw=final.get('rw'))
            if outcome == 'refused':
                for p in ix.near('peace', final['g']):
                    if p.get('f') == o['recipient'] and p.get('from') == o['sender'] and p.get('act') == 'refuse':
                        rec['gates'].append(dict(_ev(p), gate='peace', why=p.get('why') or 'siege'))
                for d in ix.by.get('dlead', ()):
                    if _num(d.get('ot')) and abs(d['ot'] - o['ot']) < 1e-4 and {d.get('f'), d.get('to')} == {o['sender'], o['recipient']}:
                        rec['gates'].append(dict(_ev(d), gate='dlead', denied=bool(d.get('dn')), route=d.get('rt')))
                if not rec['gates']:
                    rec['gates'].append({'gate': 'none logged: the receiver\'s own value judgement or a check without a row '
                                                 '(weights sw/rw on the answer)'})
        if outcome == 'unanswered' and trade_days is not None and last_g is not None and o['ot']:
            rec['open_at_cutoff'] = last_g < o['ot'] + trade_days * day_s
        out.append(rec)
    out.sort(key=lambda r: (r['ot'], r['sender']))
    draft_rows = [{'sender': d.get('f'), 'recipient': d.get('to'), 'g': d['g'], 'line': d.get('_line'), 'r': _int(d.get('r')),
                   'reason': reason_name(d.get('r')), 'style': d.get('stl'), 'cost': d.get('cost'),
                   'treaties': sorted(set(_treaties(d.get('stre'))) | set(_treaties(d.get('rtre'))))} for d in drafts]
    return out, draft_rows, noise


# ---------------------------------------------------------------- status changes

def _raw_changes(ix):
    """One record per status change: every `dstat` row, plus a war / truce that only its `dwar` / `dtrt` row shows."""
    ch, seen = [], set()
    for row in ix.by.get('dstat', ()):
        a, b = _name(row.get('f')), _name(row.get('to'))
        if a and b:
            ch.append({'g': row['g'], 'row': row, 'f': a, 'to': b, 'st0': row.get('st0'), 'st1': row.get('st1'), 'derived': False})
            seen.add((_pair(a, b), round(row['g'], 2), row.get('st1')))
    for row in ix.by.get('dwar', ()):
        a, b = _name(row.get('f')), _name(row.get('to'))
        if a and b and _int(row.get('r')) == R_SUCCESS and not any(abs(c['g'] - row['g']) <= TOL and _pair(c['f'], c['to']) == _pair(a, b)
                                                                    and c['st1'] == 'War' for c in ch):
            ch.append({'g': row['g'], 'row': row, 'f': a, 'to': b, 'st0': row.get('st0'), 'st1': 'War', 'derived': True})
    for row in ix.by.get('dtrt', ()):
        a, b = _name(row.get('f')), _name(row.get('to'))
        if a and b and row.get('k') == 'ImproveRelations' and not row.get('re') and not any(
                abs(c['g'] - row['g']) <= TOL and _pair(c['f'], c['to']) == _pair(a, b) and c['st1'] != 'War' for c in ch):
            ch.append({'g': row['g'], 'row': row, 'f': a, 'to': b, 'st0': row.get('st0'), 'st1': row.get('st1') or 'Peace', 'derived': True})
    ch.sort(key=lambda c: (c['g'], c['row']['_ord']))
    return ch


def _barred(x, y, what, reason, g, grace_s, last_g):
    return {'faction': x, 'against': y, 'barred': what, 'reason': reason, 'from_g': g, 'until_g': g + grace_s,
            'open_at_cutoff': last_g is not None and g + grace_s > last_g,
            'basis': 'rule: pair stamp + %g game s (docs/REVERSING.md grace windows); not read from a row' % grace_s}


def _classify(ix, c, offers_by_pair, grace_s, last_g):
    g, a, b = c['g'], c['f'], c['to']
    pair = _pair(a, b)
    war = c['st1'] == 'War'
    rec = {'g': g, 'line': c['row'].get('_line'), 'pair': pair, 'named_first': a, 'st0': c['st0'], 'st1': c['st1'],
           'direction': 'war' if war else 'peace', 'derived_from_dtrt_dwar': c['derived'], 'category': 'unattributed',
           'actor': None, 'target': None, 'voluntary': {a: None, b: None}, 'paid': {}, 'constrained': [], 'offer': None,
           'evidence': [], 'ambiguity': [], 'detail': {}, 'cancelled_orders': []}

    def same(kind, ka='f', kb='to'):
        return [r for r in ix.near(kind, g) if _is_pair(r, ka, kb, a, b)]

    ev = rec['evidence']
    if war:
        dws = [r for r in same('dwar') if _int(r.get('r')) == R_SUCCESS]
        tend = [r for r in same('dtend') if r.get('k') == 'ImproveRelations']
        if dws:
            d = dws[0]
            rec.update(category='explicit_declaration', actor=d['f'], target=d['to'])
            rec['voluntary'] = {d['f']: True, d['to']: False}
            rec['paid'] = {d['f']: [{'res': 'Influence', 'qty': None, 'note': 'engine war-declaring quote; not in the row'}]}
            ev.append(_ev(d))
            if len(dws) > 1:
                rec['ambiguity'].append('several dwar rows at this tick')
            pd = [r for r in ix.near('pdec', g) if r.get('f') == d['f'] and r.get('to') == d['to'] and r.get('act') == 'war']
            if pd:
                rec['detail']['decision'] = {'why': pd[0].get('why'), 'stance': pd[0].get('st'), 'line': pd[0].get('_line')}
                ev.append(_ev(pd[0]))
            if tend:
                rec['detail']['broke_truce_age_s'] = (_num(tend[0].get('age%')) or 0) / 100.0
                ev.append(_ev(tend[0]))
            rec['constrained'] = [_barred(x, y, 'force_peace', 'WarGracePeriod', g, grace_s, last_g)
                                  for x, y in ((a, b), (b, a))]
        else:
            rec['detail']['note'] = ('war with no dwar at this tick: treason (Faction.onHostileAction), an effect or a console '
                                     'call; `named_first` is only the faction the engine call names first')
            if tend:
                rec['detail']['ended_truce_age_s'] = (_num(tend[0].get('age%')) or 0) / 100.0
                rec['detail']['note'] += '; ImproveRelations has no duration in the data, so this is no expiry'
                ev.append(_ev(tend[0]))
            rec['constrained'] = [_barred(x, y, 'force_peace', 'WarGracePeriod (stamp not proven: no dwar)', g, grace_s, last_g)
                                  for x, y in ((a, b), (b, a))]
    else:
        confirms = [r for r in ix.near('dans', g) if r.get('act') == 'confirm' and _int(r.get('r')) == R_SUCCESS
                    and _is_pair(r, 'f', 'from', a, b)]
        forced = [r for r in confirms if r.get('stl') == 'ForcePeace']
        pacts = [r for r in confirms if r.get('stl') != 'ForcePeace' and 'ImproveRelations' in
                 (set(_treaties(r.get('stre'))) | set(_treaties(r.get('rtre'))))]
        cong = [r for r in ix.near('cnr', g) if r.get('r') == 'DiplomaticCongresses' and (_num(r.get('v0')) or 0) > 0]
        chosen = forced or pacts
        if chosen:
            r = chosen[0]
            sender, recip = r['from'], r['f']
            if len(chosen) > 1:
                rec['ambiguity'].append('several confirmations of the pair at this tick')
            if forced and pacts:
                rec['ambiguity'].append('a ForcePeace and a pact confirmation at the same tick')
            rec.update(actor=sender, target=recip, offer=[sender, recip, _num(r.get('ot'))])
            ev.append(_ev(r))
            offer = offers_by_pair.get((sender, recip, round(_num(r.get('ot')) or 0, 4)))
            if forced:
                rec['category'] = 'forced_peace'
                rec['voluntary'] = {sender: True, recip: False}
                cost = (offer or {}).get('cost')
                rec['paid'] = {sender: cost if cost else [{'res': 'Influence', 'qty': None, 'note': 'send row missing: forceCost 100 by data'}]}
                rec['detail'].update(age_s=(_num(r.get('age')) or 0) / 100.0, offer_send_row=bool(offer and offer.get('sent')),
                                     send_logged_after_confirm=bool(offer and offer.get('confirmed_before_send')))
                for p in ix.near('pdec', g):
                    if p.get('f') == sender and p.get('to') == recip and p.get('act') == 'force':
                        rec['detail']['decision'] = {'why': p.get('why'), 'r': _int(p.get('r')), 'structure': p.get('s'),
                                                     'line': p.get('_line')}
                        ev.append(_ev(p))
                for p in ix.near('fpeace', g):
                    if p.get('f') == sender and p.get('to') == recip:
                        rec['detail']['fpeace'] = {'s': p.get('s'), 'r': _int(p.get('r')), 'line': p.get('_line')}
            else:
                rec['category'] = 'voluntary_deal'
                rec['voluntary'] = {sender: True, recip: True}
                rec['paid'] = {sender: (offer or {}).get('gives', {}).get(sender), recip: (offer or {}).get('gives', {}).get(recip)}
                rec['detail']['treaty_cost_note'] = 'ImproveRelations lists 150 Influence in the data; a charge is not observed in any row'
                gate = [p for p in ix.near('peace', g) if p.get('f') == recip and p.get('from') == sender]
                rec['detail']['receiver_gate'] = ([dict(_ev(p), act=p.get('act'), why=p.get('why')) for p in gate] if gate else
                                                  'no peace-gate row: vanilla value judgement accepted')
                for p in ix.near('pdec', g):
                    if p.get('f') == sender and p.get('to') == recip and p.get('act') == 'truce':
                        rec['detail']['decision'] = {'why': p.get('why'), 'stance': p.get('st'), 'line': p.get('_line')}
        elif cong:
            w = cong[0]
            win = w.get('wk') if w.get('wk') in (a, b) else None
            rec.update(category='council_effect', actor=win, target=(b if win == a else a) if win else None)
            ev.append(_ev(w))
            rec['detail'].update(resolution='DiplomaticCongresses', winner=w.get('wk'), votes=[w.get('v0'), w.get('v1')], council=w.get('n'))
            rec['voluntary'] = {x: (None if win is None else x == win) for x in (a, b)}
            if win is None:
                rec['ambiguity'].append('the winner is not a party of the pair (the truce is with every faction the winner is at war with)')
            rec['detail']['ballots'] = [{'f': v.get('f'), 'v': v.get('v'), 'on_winning_side': v.get('w')} for v in ix.near('cnv', g)
                                        if v.get('r') == 'DiplomaticCongresses' and v.get('f') in (a, b)]
        else:
            other = [r for r in ix.near('dans', g) if r.get('act') == 'confirm' and _is_pair(r, 'f', 'from', a, b)]
            if other:
                rec['ambiguity'].append('a confirmed offer of the pair at this tick carries no ImproveRelations: not proven to be this truce')
                ev.extend(_ev(r) for r in other)
            res = [r.get('r') for r in ix.near('cnr', g)]
            if res:
                rec['ambiguity'].append('council results at this tick (%s), none is DiplomaticCongresses with votes' % ','.join(map(str, res[:4])))
        rec['constrained'] = [_barred(x, y, 'declare_war', 'PeaceGracePeriod', g, grace_s, last_g) for x, y in ((a, b), (b, a))]
    ev.append(_ev(c['row']))
    for s in ix.near('stop', g):
        t = s.get('tgt') if isinstance(s.get('tgt'), dict) else {}
        if s.get('why') == 'Cancel' and s.get('f') in (a, b) and t.get('o') in (a, b) and t.get('o') != s.get('f'):
            rec['cancelled_orders'].append({'oid': s.get('oid'), 'faction': s.get('f'), 'act': s.get('act'), 'sa': s.get('sa'),
                                            'target_owner': t.get('o'), 'line': s.get('_line')})
    return rec


def _followups(ix, rec, last_g):
    """For each barred side: the first later attempt of the barred action, and whether the grace explains a refusal."""
    for c in rec['constrained']:
        x, y, g0 = c['faction'], c['against'], rec['g']
        war_side = c['barred'] == 'declare_war'
        first = None
        for kind in ('pdec', 'dwar'):
            for r in ix.after(kind, g0):
                if r.get('f') != x or r.get('to') != y:
                    continue
                refused = _int(r.get('r'))
                if kind == 'pdec':
                    isw = r.get('act') == 'war' or (r.get('act') == 'blocked' and refused == R_PEACE_GRACE)
                    isf = r.get('act') == 'force' or (r.get('act') == 'blocked' and refused == R_WAR_GRACE)
                    if not (isw if war_side else isf):
                        continue
                elif not war_side:
                    continue
                if first is None or (r['g'], r['_ord']) < (first['g'], first['_ord']):
                    first = r
                break
        c['first_attempt_after'] = (dict(_ev(first), kind=first['e'], r=_int(first.get('r')), reason=reason_name(first.get('r')),
                                         inside_window=first['g'] < c['until_g']) if first else None)


def _grace_check(ix, changes, grace_s):
    """Every PeaceGracePeriod / WarGracePeriod refusal against the latest stamp of its pair: does the rule explain it?"""
    out = []
    for kind in ('pdec', 'dwar'):
        for r in ix.by.get(kind, ()):
            code = _int(r.get('r'))
            if code not in (R_PEACE_GRACE, R_WAR_GRACE) or (kind == 'pdec' and r.get('act') not in ('blocked', 'war', 'truce', 'force')):
                continue
            x, y = _name(r.get('f')), _name(r.get('to'))
            if not x or not y:
                continue
            want = 'Peace' if code == R_PEACE_GRACE else 'War'
            stamp = None
            for c in changes:
                if c['pair'] == _pair(x, y) and (c['direction'] == 'war') == (want == 'War') and c['g'] <= r['g'] + TOL:
                    stamp = c
            ok = None if stamp is None else (r['g'] - stamp['g']) < grace_s + 1.0
            out.append({'g': r['g'], 'line': r.get('_line'), 'f': x, 'to': y, 'reason': reason_name(code),
                        'stamp_g': stamp['g'] if stamp else None, 'explained': ok})
    return out


# ---------------------------------------------------------------- assessments

def assess_actor(ix, faction, g, others):
    """Three separate, evidence-scoped assessments of `faction` at game second g. Every field is an observation with its
    age or a count of rows; none is a verdict. `belief` is always 'unknown': no row records what a player believes."""
    def latest(kind, **kv):
        row = ix.latest(kind, g, lambda r: all(r.get(k) == v for k, v in kv.items()))
        return None if row is None else dict(_ev(row), age_s=round(g - row['g'], 2))

    vh = ix.latest('vheg', g, lambda r: r.get('f') == faction)
    bt = ix.latest('bthreat', g, lambda r: r.get('f') == faction)
    cnf = ix.latest('cnf', g, lambda r: r.get('f') == faction)
    can = {'belief': 'unknown', 'verdict': 'unknown',
           'observed': {'vheg': None if vh is None else {'h': vh.get('h'), 'fin_forecast': vh.get('fin'), 'line': vh.get('_line'),
                                                         'age_s': round(g - vh['g'], 1)},
                        'bthreat': None if bt is None else {'rt': bt.get('rt'), 'eta': bt.get('eta'), 'line': bt.get('_line'),
                                                            'age_s': round(g - bt['g'], 1)}},
           'eliminated': 'unobserved (no elimination row kind in the log)',
           'note': 'forecast fields are not outcomes; "can still win" needs the four-player review (tools/strategyreview.py)'}
    help_, harm = defaultdict(list), defaultdict(list)
    for r in ix.by.get('dsend', ()):
        if r['g'] > g + TOL or r.get('f') != faction or _int(r.get('r')) != R_SUCCESS:
            continue
        to = r.get('to')
        if r.get('stl') == 'ForcePeace':
            harm[to].append(dict(_ev(r), what='forced peace on them'))
        elif _nonempty(r.get('sres')):
            help_[to].append(dict(_ev(r), what='offered resources', sres=r.get('sres'), rres=r.get('rres')))
    for r in ix.by.get('dans', ()):
        if r['g'] > g + TOL or r.get('f') != faction:
            continue
        who = r.get('from')
        if r.get('act') == 'refuse' and not r.get('exp'):
            harm[who].append(dict(_ev(r), what='refused their offer', why=r.get('why')))
        elif r.get('act') == 'confirm' and _int(r.get('r')) == R_SUCCESS and r.get('stl') != 'ForcePeace':
            help_[who].append(dict(_ev(r), what='accepted their offer'))
    for r in ix.by.get('dwar', ()):
        if r['g'] <= g + TOL and r.get('f') == faction and _int(r.get('r')) == R_SUCCESS:
            harm[r.get('to')].append(dict(_ev(r), what='declared war'))
    pref = {'belief': 'unknown', 'ranking': None,
            'observed_toward': {o: {'help': help_[o][-3:], 'help_n': len(help_[o]), 'harm': harm[o][-3:], 'harm_n': len(harm[o])}
                                for o in others},
            'roleplay_rows': [dict(_ev(r), src=r.get('src'), to=r.get('to')) for r in ix.by.get('rpblk', ())
                              if r['g'] <= g + TOL and r.get('f') == faction][-3:],
            'note': 'tallies of observed acts with times; no allegiance, preferred winner or motive is inferred; a trade alone '
                    'establishes none, and refusals may be value judgement'}
    inf = ix.latest('pdec', g, lambda r: r.get('f') == faction and _num(r.get('inf')) is not None)
    swing = {'votes_capacity': None if cnf is None else {'us': cnf.get('us'), 'inf': cnf.get('inf'), 'acc': cnf.get('acc'),
                                                          'council': cnf.get('n'), 'age_s': round(g - cnf['g'], 1), 'line': cnf.get('_line')},
             'influence_at_last_decision': None if inf is None else {'inf': inf.get('inf'), 'age_s': round(g - inf['g'], 1),
                                                                    'line': inf.get('_line')},
             'note': 'what each of these would change if withheld is not computed here (needs the ballot choices, '
                     'which cnv does not record for the losing side)'}
    return {'faction': faction, 'at_g': g, 'can_still_win': can, 'preferred_outcome': pref, 'can_swing_now': swing}


def _responses(ix, third, g, window_s):
    """What a third party did in the window after a change: its diplomacy rows, nothing interpreted."""
    out = []
    for kind in ('dsend', 'dans', 'dwar', 'pdec', 'dstat'):
        for r in ix.after(kind, g):
            if r['g'] > g + window_s:
                break
            if r['g'] < g - TOL:
                continue
            actor = r.get('f')
            if actor != third and not (kind == 'dstat' and third in (r.get('to'),)):
                continue
            if kind == 'pdec' and r.get('act') == 'wait':
                continue
            if kind == 'dsend' and _int(r.get('r')) != R_SUCCESS:
                continue
            out.append(dict(_ev(r), kind=kind, act=r.get('act'), to=r.get('to') or r.get('from'), r=_int(r.get('r'))))
    out.sort(key=lambda d: (d['g'], d['line'] or 0))
    return out[:12]


# ---------------------------------------------------------------- entry points

def pair_histories(rows, day_s=DAY_S, grace_days=GRACE_DAYS, trade_days=None, response_s=None):
    """The pair histories of one session. rows: prepared usable rows of ONE session (extra kinds are ignored).
    trade_days: HTrade.getTradeDuration in days, if known; without it an unanswered offer never reads as expired.
    Returns {'version', 'session', 'coverage', 'params', 'pairs': {'A|B': {...}}, 'changes': [...], 'noise': {...}}."""
    rows = list(rows)
    ix = _Index(rows)
    if len(ix.sessions) > 1:
        raise ValueError('pair_histories takes the rows of ONE session; got sessions %s' % sorted(ix.sessions))
    grace_s = grace_days * day_s
    window = response_s if response_s is not None else grace_s
    offers, drafts, noise = _build_offers(ix, trade_days, day_s)
    by_key = {(o['sender'], o['recipient'], round(o['ot'], 4)): o for o in offers}
    raw = _raw_changes(ix)
    changes = [_classify(ix, c, by_key, grace_s, ix.last_g) for c in raw]
    for i, c in enumerate(changes):
        c['id'] = i
        if c['offer']:
            o = by_key.get((c['offer'][0], c['offer'][1], round(c['offer'][2] or 0, 4)))
            if o:
                o['change'] = i
        _followups(ix, c, ix.last_g)
    facs = sorted({x for r in ix.by.get('dstat', []) + ix.by.get('dsend', []) + ix.by.get('dans', []) + ix.by.get('pdec', [])
                   for x in (r.get('f'), r.get('to'), r.get('from')) if x in FACTIONS})
    pairs = {_pair(a, b): {'a': a, 'b': b, 'offers': [], 'draft_refusals': [], 'changes': [], 'attempts': [], 'waits': 0,
                           'treaties': [], 'views': {a: [], b: []}} for i, a in enumerate(facs) for b in facs[i + 1:]}
    for o in offers:
        p = pairs.get(_pair(o['sender'], o['recipient']))
        if p is not None:
            p['offers'].append(o)
    for d in drafts:
        p = pairs.get(_pair(d['sender'] or '', d['recipient'] or ''))
        if p is not None:
            p['draft_refusals'].append(d)
    for c in changes:
        p = pairs.get(c['pair'])
        if p is None:
            continue
        p['changes'].append(c['id'])
        for x in (p['a'], p['b']):
            y = p['b'] if x == p['a'] else p['a']
            role = 'actor' if c['actor'] == x else 'target' if c['target'] == x else 'party'
            mine = [k for k in c['constrained'] if k['faction'] == x]
            p['views'][x].append({'change': c['id'], 'g': c['g'], 'against': y, 'category': c['category'], 'role': role,
                                  'chose': c['voluntary'].get(x), 'paid': c['paid'].get(x),
                                  'barred_until_g': mine[0]['until_g'] if mine else None,
                                  'barred_from': mine[0]['barred'] if mine else None})
    for kind in ('pdec', 'dwar'):
        last = {}
        for r in ix.by.get(kind, ()):
            x, y = _name(r.get('f')), _name(r.get('to'))
            p = pairs.get(_pair(x, y)) if x and y else None
            if p is None:
                continue
            if kind == 'pdec' and r.get('act') == 'wait':
                p['waits'] += 1
                continue
            sig = (kind, x, y, r.get('act'), r.get('why'), _int(r.get('r')))
            if sig in last and last[sig] in p['attempts']:
                rec = last[sig]
                rec['repeats'] += 1
                rec['last_g'] = r['g']
                continue
            rec = dict(_ev(r), kind=kind, f=x, to=y, act=r.get('act') or 'declare', why=r.get('why'), r=_int(r.get('r')),
                       reason=reason_name(r.get('r')), repeats=1, last_g=r['g'])
            last[sig] = rec
            p['attempts'].append(rec)
    for r in list(ix.by.get('dtrt', ())) + list(ix.by.get('dtend', ())):
        a, b = _name(r.get('f')), _name(r.get('to'))
        p = pairs.get(_pair(a, b)) if a and b else None
        if p is not None and r.get('k') != 'ImproveRelations':
            p['treaties'].append(dict(_ev(r), kind=r['e'], k=r.get('k'), renewed=r.get('re'), age_s=_num(r.get('age%')) / 100.0 if _num(r.get('age%')) is not None else None))
    for p in pairs.values():
        mine = [changes[i] for i in p['changes']]
        p['status_after_last_change'] = mine[-1]['st1'] if mine else None
        p['status_before_first_change'] = mine[0]['st0'] if mine else None
        p['offer_outcomes'] = dict(Counter(o['outcome'] for o in p['offers']))
    for c in changes:
        a, b = c['pair'].split('|')
        for t in (x for x in facs if x not in (a, b)):
            c.setdefault('third_parties', {})[t] = {
                'assessment': assess_actor(ix, t, c['g'], [x for x in facs if x != t]),
                'response_after': _responses(ix, t, c['g'], window)}
    grace = _grace_check(ix, changes, grace_s)
    kinds = Counter({k: len(v) for k, v in ix.by.items()})
    return {'version': VERSION, 'session': min(ix.sessions) if ix.sessions else None,
            'coverage': {'rows_by_kind': dict(kinds), 'skipped': dict(ix.skipped), 'first_g': min([v[0]['g'] for v in ix.by.values()], default=None),
                         'last_g': ix.last_g, 'cut': ix.cut, 'factions': facs,
                         'missing_kinds': [k for k in ('dsend', 'dans', 'dstat', 'pdec') if not kinds.get(k)],
                         'changes_derived_without_dstat': sum(1 for c in changes if c['derived_from_dtrt_dwar'])},
            'params': {'day_s': day_s, 'grace_days': grace_days, 'grace_s': grace_s, 'trade_days': trade_days, 'response_s': window},
            'pairs': pairs, 'changes': changes, 'grace_check': grace, 'noise': dict(noise)}


def offer_records(rows, trade_days=None, day_s=DAY_S, extra=()):
    """The offer join of `pair_histories` without the pair assessments, for tools/tradeledger.py: (index, offers, drafts,
    noise) of the prepared usable rows of ONE session, `_build_offers` over `_Index(rows, extra)` (rows of `extra` kinds
    are indexed too, `dsend` / `dans` / `win` always; rows after the first usable `win` row are left out)."""
    ix = _Index(list(rows), extra)
    if len(ix.sessions) > 1:
        raise ValueError('offer_records takes the rows of ONE session; got sessions %s' % sorted(ix.sessions))
    offers, drafts, noise = _build_offers(ix, trade_days, day_s, keep_rows=True)
    return ix, offers, drafts, noise


def by_session(rows):
    """{session: rows} of prepared rows, for a caller holding a multi-session file."""
    out = defaultdict(list)
    for r in rows:
        out[r.get('_session', 1)].append(r)
    return dict(out)


def _res(v):
    if isinstance(v, list):
        return ', '.join(('%s %s' % (x.get('qty'), x.get('res')) if x.get('qty') is not None else '%s (amount not logged)' % x.get('res'))
                         if isinstance(x, dict) else str(x) for x in v) or 'nothing'
    return 'nothing' if v in (None, '', '[]') else str(v)


def _who(c):
    return {'forced_peace': 'forced peace by %s on %s' % (c['actor'], c['target']),
            'voluntary_deal': 'voluntary truce, offered by %s accepted by %s' % (c['actor'], c['target']),
            'council_effect': 'council effect (DiplomaticCongresses won by %s)' % c['detail'].get('winner'),
            'explicit_declaration': 'war declared by %s on %s' % (c['actor'], c['target']),
            'expiry': 'expiry'}.get(c['category'], 'UNATTRIBUTED %s' % c['direction'])


def _bar(c):
    bar = c['constrained'][0] if c['constrained'] else None
    return 'both barred from %s until g%.0f%s' % (bar['barred'], bar['until_g'], ', open at cutoff' if bar['open_at_cutoff'] else '') if bar else None


def short_lines(result, max_changes=4):
    """One line per pair that had a status change or an offer, naming each change (forced peaces by buyer, target, price and bar).
    The compact form for the short review; `format_pairs` is the full text."""
    chs, out = result['changes'], []
    for key, p in result['pairs'].items():
        if not p['changes'] and not p['offers']:
            continue
        parts = []
        for i in p['changes'][:max_changes]:
            c = chs[i]
            paid = '; '.join('%s gave %s' % (f, _res(v)) for f, v in c['paid'].items() if v is not None)
            parts.append('g%.0f %s (%s)' % (c['g'], _who(c), '; '.join(x for x in (paid, _bar(c)) if x) or 'payer unobserved'))
        more = ' +%d more' % (len(p['changes']) - max_changes) if len(p['changes']) > max_changes else ''
        oc = ', '.join('%d %s' % (n, k) for k, n in sorted(p['offer_outcomes'].items())) or 'no offers'
        out.append('%s: %s | %s%s | offers: %s' % (key.replace('|', ' - '), p['status_after_last_change'] or 'no change observed',
                                                  '; '.join(parts) or 'no status change', more, oc))
    return out


def format_pairs(result, max_changes=12):
    """Short text of a `pair_histories` result: per pair the offers and the status changes with who chose, who paid,
    who is barred until when."""
    cov = result['coverage']
    lines = ['Pair histories (session %s, last g %s%s)' % (result['session'], cov['last_g'],
                                                         ', cut at %s row g %s' % (cov['cut']['category'], cov['cut']['g']) if cov['cut'] else '')]
    if cov['missing_kinds']:
        lines.append('  no rows of: %s (attribution limited)' % ', '.join(cov['missing_kinds']))
    chs = result['changes']
    for key, p in result['pairs'].items():
        oc = ', '.join('%d %s' % (n, k) for k, n in sorted(p['offer_outcomes'].items())) or 'no offers'
        lines.append('%s: %s | offers: %s | %d war/peace changes' % (key.replace('|', ' - '), p['status_after_last_change'] or 'no change observed', oc, len(p['changes'])))
        for i in p['changes'][:max_changes]:
            c = chs[i]
            who = _who(c)
            paid = '; '.join('%s gave %s' % (f, _res(v)) for f, v in c['paid'].items() if v is not None) or 'payer unobserved'
            lines.append('  g%.0f line %s: %s (%s; %s%s)%s' % (c['g'], c['line'], who, paid, _bar(c) or 'no bar derived',
                '; cancelled orders: %s' % ', '.join('%s %s' % (o['faction'], o['oid']) for o in c['cancelled_orders']) if c['cancelled_orders'] else '',
                '; AMBIGUOUS: ' + ' / '.join(c['ambiguity']) if c['ambiguity'] else ''))
            for k in c['constrained']:
                fa = k.get('first_attempt_after')
                if fa:
                    lines.append('      %s next tried %s at g%.0f line %s (%s%s)' % (k['faction'], 'the barred action' if fa['inside_window'] else 'an action of that kind', fa['g'], fa['line'], fa['reason'], ', inside the window' if fa['inside_window'] else ', after it'))
            for t, v in sorted(c.get('third_parties', {}).items()):
                lines.append('      %s: belief unknown; %d diplomacy rows within the window after' % (t, len(v['response_after'])))
        if len(p['changes']) > max_changes:
            lines.append('  ... %d more' % (len(p['changes']) - max_changes))
    gc = result['grace_check']
    if gc:
        lines.append('Grace refusals: %d, explained by a recorded stamp: %d, unexplained: %d' % (
            len(gc), sum(1 for x in gc if x['explained']), sum(1 for x in gc if x['explained'] is False)))
    return '\n'.join(lines)
