"""Conservative club identity groups for leakage checks, never for account attribution."""
from __future__ import annotations

from collections import defaultdict
import unicodedata

from siege_engine.store import table
from .protocol import require


def normalized(raw):
    return " ".join(unicodedata.normalize("NFKC", str(raw or "")).casefold().split())


class Clubs:
    """Connect aliases through exact VPG metadata. No edit distance or roster guessing.

    A club can play in several leagues. League and season corroborate a fixture's
    membership but never split one persistent slug into artificial new teams.
    Shared provider names and historical ids join candidate aliases conservatively.
    """

    def __init__(self, db, stop_utc, supplied=None):
        self.parents = {}
        self.ids = defaultdict(set)
        self.names = defaultdict(set)
        self.scopes = defaultdict(set)
        self.uncertain = set()
        self.repairs = defaultdict(set)
        if table(db, "lineup_team_repairs"):
            for old, new in db.execute("SELECT DISTINCT original,replacement FROM lineup_team_repairs"):
                if normalized(old) and normalized(new):
                    self.repairs[normalized(old)].add(normalized(new))
        seasonal = defaultdict(set)
        by_name = {}
        by_id = {}

        def add(slug, name, season=None, league=None):
            key, label = normalized(slug), self._name(name)
            if not key or not label:
                return
            self.names[key].add(label)
            self._join(key, by_name.setdefault(label, key))
            if normalized(season) and normalized(league):
                self.scopes[key].add((normalized(season), normalized(league), label))
                seasonal[key, normalized(season)].add(label)

        for home, away, a, b, season, league in db.execute("""SELECT DISTINCT home_slug,away_slug,
                home_team,away_team,season,league_slug FROM fixtures
                WHERE julianday(kickoff_utc)<julianday(?)""", (stop_utc,)):
            add(home, a, season, league)
            add(away, b, season, league)
        if table(db, "clubs"):
            for row in db.execute("SELECT team_slug,team_name FROM clubs"):
                add(*row)
        if table(db, "league_tables"):
            for row in db.execute("SELECT team_slug,team_name,season,league_slug FROM league_tables"):
                add(*row)
        ids = {normalized(s): n for s, n in db.execute("SELECT team_slug,vpg_team_id FROM studio_club_ids")}
        for slug, number in (supplied or {}).items():
            slug = normalized(slug)
            require(ids.setdefault(slug, number) == number, "Club id conflicts with the local VPG cache")
        for slug, number in ids.items():
            if slug and type(number) is int and number > 0:
                self._join(slug, by_id.setdefault(number, slug))
        for slug, number in ids.items():
            if slug in self.parents:
                self.ids[self._find(slug)].add(number)
        # One case-insensitive slug representing two clubs in the same season
        # is unsafe, even if the current league table contains only one name.
        for (slug, _), names in seasonal.items():
            if len(names) != 1:
                self.uncertain.add(self._find(slug))
        self.uncertain.update(root for root, values in self.ids.items() if len(values) != 1)

    def _name(self, raw):
        name = normalized(raw)
        choices = self.repairs.get(name, set())
        if len(choices) > 1:
            return ""
        return next(iter(choices), name)

    def _find(self, slug):
        root = self.parents.setdefault(slug, slug)
        while root != self.parents[root]:
            root = self.parents[root]
        self.parents[slug] = root
        return root

    def _join(self, slug, other):
        a, b = self._find(slug), self._find(other)
        self.parents[max(a, b)] = min(a, b)

    def resolve(self, slug, name, season, league):
        key = normalized(slug)
        scope = normalized(season), normalized(league), self._name(name)
        if not key or scope not in self.scopes.get(key, set()):
            return None
        root = self._find(key)
        if root in self.uncertain:
            return None
        return "slug:" + root

    def bind(self, row):
        for side in "ab":
            row["club_" + side] = self.resolve(row["slug_" + side], row[side], row["season"], row["league"])
        return row

    def summary(self, slugs):
        roots = {self._find(s) for s in {normalized(x) for x in slugs} if s and s in self.parents}
        safe = roots - self.uncertain
        return dict(clubs=len(roots), via_provider_id=sum(bool(self.ids.get(r)) for r in safe),
                    via_stable_slug=sum(not self.ids.get(r) for r in safe),
                    ambiguous_groups=len(roots & self.uncertain))
