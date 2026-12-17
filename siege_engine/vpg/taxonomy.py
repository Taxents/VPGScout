"""Load the same Clubs position and league conventions as the native app."""
import json
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / "config/taxonomy.json"
_SPEC = json.loads(CONFIG.read_bytes())
if _SPEC["version"] != 1:
    raise RuntimeError("Unknown position taxonomy")
GROUP = _SPEC["positions"]
ROLES = frozenset(GROUP.values())
LEAGUES = {slug: dict(name=name, region=region, tier_rank=rank, tier_weight=weight,
                      short_name=short) for slug, name, region, rank, weight, short in _SPEC["leagues"]}


def norm_pos_group(raw):
    """Unknown and missing provider labels stay unclassified."""
    return GROUP.get(str(raw or "").strip().upper(), "")
