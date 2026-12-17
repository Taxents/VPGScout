"""Version-checked replay index. Visual evidence is separate from possession labels."""
import hashlib
import json
from .baseline import LAB,digest
from .review_store import encode
from .tag_evidence import normal


def build_index(groups,notes,roster):
    if (groups['run']!=notes['run'] or
            hashlib.sha256(encode(groups['groups']).encode()).hexdigest()!=notes['groups_hash']):
        raise ValueError('Tag labels refer to a different clustering')
    used = set()
    index = []
    for label in notes['notes']:
        samples = []
        sides = set()
        for i in label['groups']:
            if not isinstance(i,int) or i<0 or i in used or i>=len(groups['groups']):
                raise ValueError('Bad or duplicate label group')
            used.add(i)
            group = groups['groups'][i]
            sides.add(group['side'])
            samples.extend(group['samples'])
        if len(sides)!=1 or not samples:
            raise ValueError('Ambiguous team')
        side = sides.pop()
        uid = label['uid']
        if uid is not None:
            matches = [p for p in roster if normal(p['name'])==normal(label['reading'])]
            if len(matches)!=1 or matches[0]['uid']!=uid or matches[0]['side']!=side:
                raise ValueError('Unverified VPG name or club')
        intervals = []
        for half,t in sorted(samples):
            if intervals and intervals[-1][0]==half and t-intervals[-1][2]<=.5:
                intervals[-1][2]=t
                intervals[-1][3]+=1
            else:
                intervals.append([half,t,t,1])
        repeated = [s for s in intervals if s[3]>=2]
        index.append(dict(reading=label['reading'],uid=uid,side=side,samples=len(samples),
                          intervals=repeated or intervals))
    return sorted(index,key=lambda x:(x['side'],x['reading'].casefold()))


def load_index(run,roster):
    paths = [LAB/x for x in ('tag-groups.json','tag-notes.json')]
    if not all(p.is_file() for p in paths):
        return []
    groups,notes = [json.loads(p.read_text(encoding='utf8')) for p in paths]
    if groups['run']!=run or groups['manifest']!=digest(LAB/'pilot.json'):
        return []
    if notes['run']!=run or notes['groups_hash']!=hashlib.sha256(encode(groups['groups']).encode()).hexdigest():
        return []
    return build_index(groups,notes,roster)
