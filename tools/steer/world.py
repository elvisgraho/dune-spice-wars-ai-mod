"""The one record of who owns which village, as the steered faction's own rows show it. The digest (candidate list)
and the event detector (taken / lost / target_lost) both read this; neither keeps an owner of its own, so they cannot
disagree about a village."""

VILLAGE_KEYS = ('tgt', 'mission', 's')   # row fields that carry a village entity with its current owner `o`


def village_id(ent):
    v = ent.get('id') if isinstance(ent, dict) else None
    return int(v) if isinstance(v, (int, float)) else None


class Ownership:
    def __init__(self):
        self.owner = {}   # village id -> owner (None: neutral)

    def get(self, vid):
        return self.owner.get(vid)

    def observe(self, row):
        """Fold the villages one row carries in. Returns [(vid, known, prev, now)] for each village the row names;
        `known` is False the first time the village is seen."""
        out = []
        for key in VILLAGE_KEYS:
            ent = row.get(key)
            vid = village_id(ent)
            if vid is None or ent.get('k') != 'Village':
                continue
            known, prev, now = vid in self.owner, self.owner.get(vid), ent.get('o')
            self.owner[vid] = now
            out.append((vid, known, prev, now))
        return out
