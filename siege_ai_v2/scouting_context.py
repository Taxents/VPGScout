"""What a player could see at a fixed control, and what the cameras support.

An event is sampled because someone else got the ball. A later run or pass
cannot make a player eligible after the fact. Unknown responses stay in the
opportunity count. All distances are nominal pitch metres, attacking right.
"""


def scoreboard(cues, final, tick):
    """Match state from a complete, monotonically verified scoreboard only."""
    if len(cues) != sum(final):
        return
    score = [0, 0]
    prev = -1
    current = [0, 0]
    for cue in cues:
        new = [int(x) for x in cue["display"].split("-")]
        read = cue["i"]
        if (len(new) != 2 or read <= prev or
                [x-y for x, y in zip(new, score)] not in ([1, 0], [0, 1])):
            return
        score, prev = new, read
        # The HUD lags the goal. Do not assign game state in the preceding
        # 12 real seconds where a delayed update could reverse its meaning.
        if read-72 <= tick < read:
            return
        if read <= tick:
            current = new
    if score == list(final):
        return current


def score_context(info):
    tactics = info.get("tactics") or {}
    clubs = {p["uid"]: p["club"] for p in info["players"]}
    match = info["match"]
    final = [match["home_score"], match["away_score"]]
    if any(type(n) is not int or n < 0 for n in final):
        return
    for uid, record in tactics.get("details", {}).items():
        side = (match["home_team"], match["away_team"]).index(clubs[uid])
        for item in record["actions"] + record["positions"]:
            score = scoreboard(info.get("scoreboard") or [], final, item["at"])
            if score is not None:
                item["score"] = [score[side], score[1-side]]


def observed_path(pitch, people, uid, slot, carrier, t):
    """One named trigger, then nine measured ticks on an undisputed fragment.

    Use the original carrier's fixed starting point as the reference. This
    metric still makes sense if the carrier turns, passes or leaves the view.
    """
    from math import dist
    from .scouting_scout import location
    end, side = t+9, slot//11
    if not pitch.connected(t,end,slot):
        return
    track = pitch.track[t,slot]
    direction = pitch.sign_for(t,side)
    if not direction:
        return
    for j in range(t,end+1):
        clue = people.by_slot[slot].get(j)
        if ((j,slot) in people.disputes or (clue and clue[0]!=uid)
                or pitch.track[j,slot]!=track or not pitch.direct[j,slot]
                or pitch.sign_for(j,side)!=direction):
            return
    path = [location(pitch,slot,i,side) for i in (t+3,t+6,end)]
    if not all(path):
        return
    coords = pitch.oriented(t, side)
    current = pitch.oriented(end,side)[slot]
    initial = coords[slot]
    reference = coords[carrier]
    forward = float(current[0]-initial[0])
    approach = dist(initial,reference)-dist(current,reference)
    return dict(path=path, advance=round(forward,1), approach=round(approach,1),
                advanced=forward>=4, dropped=forward<=-3, approached=approach>=3)


class Context:
    def __init__(self, result, control):
        self.runs = {(r["spell"], r["slot"]): r for r in result["movement"]["observations"]}
        self.defence = {r["spell"]: r for r in result["cover"]}
        self.edges = {e["start"]: e for e in control["edges"]}
        self.changes = {e["received"] for e in control["edges"] if e["result"] == "change"}
        self.lanes = {}

    def add(self, pitch, sample, spell, i):
        t = sample["at"]
        slot, k = sample["slot"], spell["slot"]
        side = slot//11
        own = slice(side*11, (side+1)*11)
        rivals = slice((1-side)*11, (2-side)*11)
        coords = pitch.oriented(t, side)
        if pitch.direct[t, own].all():
            sample["deeper"] = int((coords[own, 0] < coords[slot, 0]-1).sum())
            sample["fromLine"] = round(float(coords[slot, 0]-sorted(coords[own, 0])[1]), 1)
        if t in self.changes:
            sample["transition"] = True
        if sample["phase"] == "support":
            if spell.get("pressure"):
                sample["carrierPressure"] = spell["pressure"]["state"]
            if (room := pitch.pressure(t, slot)):
                sample["room"] = room["metres"]
            if pitch.direct[t, rivals].all():
                sample["toLine"] = round(float(sorted(coords[rivals, 0])[-2]-coords[slot, 0]), 1)
            if i not in self.lanes:
                # The carrier’s later release may occur several seconds later.
                # Rerun the same ground-path test at the actual trigger.
                self.lanes[i] = {q["slot"]: q for q in (pitch.options(t, k) or ())}
            lane = self.lanes[i].get(slot)
            if lane:
                sample["lane"] = lane["state"]
                if lane.get("lead"):
                    sample["lead"] = lane["lead"]
            run = self.runs.get((i, slot))
            if run:
                sample["trigger"] = run["kind"]
                sample["response"] = run["outcome"]
                if run["outcome"] != "unobserved":
                    sample["progress"] = run["progress"]
            edge = self.edges.get(spell["start"])
            if edge and edge["result"] in ("transfer", "change"):
                if pitch.connected(t, edge["received"], slot):
                    sample["received"] = edge["target"] == slot
        else:
            d = self.defence.get(i)
            if d and slot in (d["primary"], d["cover"]):
                sample["trigger"] = "close" if slot == d["primary"] else "cover"
                r = d["response"]
                if not r:
                    sample["response"] = "unobserved"
                elif slot == d["primary"]:
                    sample["gapChange"] = round(r["first_gap"] - d["distance"], 1)
                    sample["response"] = "closed" if sample["gapChange"] <= -1 else "held or wider"
                    sample["switch"] = r["switch"]
                else:
                    sample["response"] = "goal-side" if r["remained_behind"] else "level or higher"
                    sample["switch"] = r["switch"]
