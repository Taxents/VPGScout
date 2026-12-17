"""Conservative teacher supervision from measured FC nameplates.

Each retained target must already be visible as the exact teacher spelling
on multiple source exposures. The roster may disqualify an unknown spelling.
It never corrects a transcript, assigns a person or supplies missing text.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import hashlib
import json

import numpy as np

from .ocr_corpus import HELD, sha
from .ocr_data import audit, weak


def selected(shard, table, *, cap=36):
    """Select complete teacher words on distinct presentations of one style."""
    if shard.meta["version"] != 1 or shard.ticks is None or shard.styles is None:
        raise ValueError("A confirmed teacher word requires the measured exposure clock")
    if len(shard.ticks)!=len(shard.ids) or len(shard.styles)!=len(shard.ids) or cap<3:
        raise ValueError("Mismatched teacher clock or sample cap")
    by_style = defaultdict(dict)
    seen = set()
    for i, key in enumerate(shard.ids):
        if key in seen:
            continue
        tags = shard.names[i]
        q = shard.confidence[i]
        label = weak(tags,q)
        if not label or not table.get(label):
            continue
        # A conflicting readable third view cannot be voted away.
        if any(tag and tag!=label and value>=.80 for tag,value in zip(tags,q,strict=True)):
            continue
        high = sorted((float(value) for tag,value in zip(tags,q,strict=True) if tag==label),reverse=True)
        if high[0]<.76:
            continue
        seen.add(key)
        group = by_style[int(shard.styles[i]),label]
        tick = int(shard.ticks[i])
        quality = high[1], high[0], -i
        if tick not in group or quality>group[tick][0]:
            group[tick] = quality,i
    for (_,label), group in sorted(by_style.items()):
        ticks = sorted(group)
        # Multiple detector boxes and stretched variants are not new frames.
        if len(ticks)<3 or ticks[-1]-ticks[0]<6:
            continue
        if len(ticks)>cap:
            ticks = [ticks[i] for i in np.linspace(0,len(ticks)-1,cap,dtype=np.int64)]
        for t in ticks:
            yield group[t][1],label


def confirmed_training(shards, database):
    """Require the exact fixture roster and leave both frozen fixtures unread."""
    from ..store import connect, context
    from .name_reader import aliases
    audit(shards)
    database = Path(database)
    db_sha = sha(database)
    wal = Path(str(database)+"-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("The private teacher database must be a stable, checkpointed copy")
    examples = []
    summary = {}
    seen = set()
    evidence = hashlib.sha256()
    with closing(connect(database,read_only=True)) as db:
        for shard in shards:
            if shard.mid in HELD or shard.meta["version"]!=1:
                continue
            ctx = context(db,int(shard.mid))
            if ctx["sha"]!=shard.meta["roster_sha"] or ctx["mid"]!=shard.meta["mid"]:
                raise ValueError("The measured teacher roster has changed")
            table,_ = aliases(db,ctx)
            blocked = {r[0] for r in db.execute("SELECT uid FROM video_suppressed WHERE fixture=?",(ctx["mid"],))}
            table = {tag:uid for tag,uid in table.items() if uid not in blocked}
            counts = Counter()
            spellings = set()
            for i,label in selected(shard,table):
                key = shard.ids[i]
                if key in seen:
                    continue
                seen.add(key)
                spellings.add(label)
                counts[int(shard.styles[i])] += 1
                evidence.update(json.dumps([shard.receipt,i,key,label],separators=(",",":")).encode())
                examples.append((shard.rgb(i),label))
            table_sha = hashlib.sha256(json.dumps(table,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            summary[shard.receipt] = dict(fixture=int(shard.mid),roster=ctx["sha"],table=table_sha,
                         counts={str(k):v for k,v in sorted(counts.items())},words=len(spellings))
    if (sha(database)!=db_sha or (wal.exists() and wal.stat().st_size) or not examples):
        raise ValueError("Changed teacher vocabulary or no valid measured words")
    proof = dict(version=1,selected=len(examples),database_sha=db_sha,
                 script_sha=sha(Path(__file__)),rows_sha=evidence.hexdigest(),sources=summary)
    return examples,proof
