"""One appearance per VPG ID across both matchday sides."""
from collections import Counter


def unique_members(roster):
    counts=Counter(p.get('uid') for p in roster)
    return {p['uid']:p for p in roster if p.get('uid') and counts[p['uid']]==1 and p.get('side') in (0,1)}


def member_on(members,side,uid):
    player=members.get(uid)
    if player and ('HOME','AWAY')[player['side']]==side:
        return player


def contact_tracks(world,identities):
    """Index only candidate samples with matching, observed camera control."""
    result={}
    for tid,actor in identities.items():
        for i in actor['samples']:
            f=world[i]
            if f.is_live and f.control_track==tid and f.ball and f.ball.source in ('both','camera_contact'):
                result[i]=(actor['vpg_user_id'],tid)
    return result


def linked_contact(evidence,contacts,recovery):
    samples=sorted(set(evidence.get('samples') or []))
    if len(samples)<2:return False
    anchor=samples[0] if recovery else samples[-1]
    match=contacts.get(anchor)
    return bool(match and match[0]==evidence.get('vpg_user_id') and
                sum(contacts.get(i)==match for i in samples)>=2)
