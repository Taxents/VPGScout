"""Leased video jobs. No writer is held across decoding, HTTP or model inference."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import secrets
from urllib.parse import urlparse

from .store import canonical, context, digest, table, write

EXTENSIONS={".mp4",".m4v",".mkv",".mov",".ts",".m2ts",".webm"}


class Cancelled(InterruptedError):
    pass


def allowed(c,mid):
    if table(c,"scouting_exclusions") and c.execute(
            "SELECT 1 FROM scouting_exclusions WHERE match_id=?",(mid,)).fetchone():
        raise Cancelled("Fixture excluded")


def _number(value,name):
    if type(value) is not int or value<0:
        raise ValueError(f"Invalid {name}")
    return value


def _local(path):
    raw=Path(path)
    if not raw.is_absolute() or str(raw).startswith(("\\\\","//")):
        raise ValueError("Choose a local file")
    file=raw.resolve(strict=True)
    if (str(file).startswith(("\\\\","//")) or not file.is_file()
            or file.suffix.lower() not in EXTENSIONS):
        raise ValueError("Unsupported recording format")
    meta=file.stat()
    if not meta.st_size:
        raise ValueError("Empty recording")
    return dict(path=str(file),mtime=meta.st_mtime_ns,size=meta.st_size)


def submit(c,mid,*,path=None,vod=None,start=0,duration=None,tags=None,again=False,second_path=None):
    """Match ID is mandatory. Never infer a fixture from a local filename."""
    if bool(path)==bool(vod):
        raise ValueError("Choose one recording")
    if second_path is not None and (not path or start!=0 or duration is not None):
        raise ValueError("Choose both complete local halves without a trim range")
    _number(mid,"fixture")
    _number(start,"start")
    if duration is not None and not 15<=_number(duration,"duration")<=1800:
        raise ValueError("Choose a clip or match of up to 30 minutes")
    tags=tuple(v.strip().upper() for v in (tags or ("","")))
    if len(tags)!=2 or (any(tags) and (len(set(tags))!=2 or
            not all(re.fullmatch(r"[A-Z0-9]{2,4}",tag) for tag in tags))):
        raise ValueError("Both scoreboard abbreviations are required together")
    if path:
        # Only a local user-selected file can be read. Never fetch a URL or
        # resolve an embedded external playlist through this path.
        kind="local_file"
        descriptor=_local(path)
        if second_path is not None:
            other=_local(second_path)
            if Path(descriptor["path"]).samefile(other["path"]):
                raise ValueError("Choose two different recordings")
            descriptor["second"]=other
    else:
        vod=str(vod)
        if not re.fullmatch(r"[1-9]\d{3,15}",vod,flags=re.ASCII):
            raise ValueError("Invalid public recording ID")
        descriptor=dict(vod=vod)
        kind="twitch_vod"
    with write(c):
        allowed(c,mid)
        ctx=context(c,mid)
        spec=dict(**descriptor,mid=mid,start=start,duration=duration,tags=tags,
                  roster_sha=ctx["sha"],source_type=kind)
        key=digest(spec)
        prior=c.execute("""SELECT id,state FROM studio_video_jobs WHERE match_id=? AND source_key=?
                           ORDER BY id DESC LIMIT 1""",(mid,key)).fetchone()
        if prior and (prior[1] in ("QUEUED","PROCESSING","PAUSED") or
                      (not again and prior[1] in ("PUBLISHED","REVIEW","REJECTED_CAMERA"))):
            return dict(id=prior[0],state=prior[1],existing=True)
        job=c.execute("""INSERT INTO studio_video_jobs(match_id,source_key,source_type,spec_json,state)
                            VALUES(?,?,?,?,'QUEUED')""",(mid,key,kind,canonical(spec))).lastrowid
    return dict(id=job,state="QUEUED",existing=False)


def recover(c,owner):
    """The OS releases the sidecar mutex even if the previous engine crashed."""
    if not owner:
        raise ValueError("Worker permit required")
    with write(c):
        return c.execute("""UPDATE studio_video_jobs SET token=NULL,expires_utc=NULL,state='QUEUED',
                        progress=0,detail='Recovered interrupted job',updated_utc=CURRENT_TIMESTAMP
                        WHERE state='PROCESSING' AND (substr(token,1,length(?)+1)=?||':' OR
                         julianday(expires_utc)<=julianday('now'))""",(owner,owner)).rowcount


@dataclass
class Job:
    id: int
    mid: int
    token: str
    key: str
    spec: dict

    def verify(self,c):
        if not c.in_transaction:
            raise RuntimeError("Job check requires a publication transaction")
        if not c.execute("""SELECT 1 FROM studio_video_jobs WHERE id=? AND match_id=?
                          AND source_key=? AND state='PROCESSING' AND token=?
                          AND julianday(expires_utc)>julianday('now')""",
                         (self.id,self.mid,self.key,self.token)).fetchone():
            raise Cancelled("Lost job lease")
        allowed(c,self.mid)

    def inputs(self,c):
        self.verify(c)
        if self.spec["roster_sha"]!=context(c,self.mid)["sha"]:
            raise Cancelled("Fixture changed")
        if self.spec["source_type"]=="local_file":
            files=[self.spec]
            if "second" in self.spec:
                files.append(self.spec["second"])
            for item in files:
                stat=Path(item["path"]).stat()
                if stat.st_mtime_ns!=item["mtime"] or stat.st_size!=item["size"]:
                    raise Cancelled("Local recording changed")

    def progress(self,c,percent,message):
        with write(c):
            self.verify(c)
            c.execute("""UPDATE studio_video_jobs SET progress=?,detail=?,updated_utc=CURRENT_TIMESTAMP,
                      expires_utc=datetime('now','+180 seconds') WHERE id=?""",
                      (max(0,min(99,int(percent))),message[:200],self.id))

    def finish(self,c,status,detail):
        if not c.in_transaction:
            raise RuntimeError("Job completion requires a transaction")
        if status not in {"REVIEW","PUBLISHED","REJECTED_CAMERA","REJECTED_GATE",
                          "FAILED","PAUSED","QUEUED","CANCELLED"}:
            raise ValueError("Invalid job state")
        changed=c.execute("""UPDATE studio_video_jobs SET state=?,token=NULL,expires_utc=NULL,
                  progress=?,detail=?,updated_utc=CURRENT_TIMESTAMP WHERE id=? AND state='PROCESSING'
                  AND token=? AND source_key=?""",
                  (status,100 if status in ("PUBLISHED","REVIEW") else 0,
                   str(detail)[:200],self.id,self.token,self.key))
        if changed.rowcount!=1:
            raise Cancelled("Job was superseded")


def claim(c,owner,*,selected=None):
    if not owner:
        raise RuntimeError("Exclusive worker required")
    with write(c):
        while True:
            row=c.execute("""SELECT id,match_id,source_key,spec_json FROM studio_video_jobs
                             WHERE state='QUEUED' AND (? IS NULL OR id=?) ORDER BY id LIMIT 1""",
                          (selected,selected)).fetchone()
            if not row:
                return
            i,mid,key,raw=row
            try:
                allowed(c,mid)
                spec=json.loads(raw)
                if (spec.get("mid")!=mid or digest(spec)!=key or
                        context(c,mid)["sha"]!=spec["roster_sha"]):
                    raise Cancelled("Fixture or recording changed")
            except (Cancelled,ValueError,KeyError):
                c.execute("""UPDATE studio_video_jobs SET state='CANCELLED',detail='Fixture changed or excluded',
                           updated_utc=CURRENT_TIMESTAMP WHERE id=?""",(i,))
                continue
            token=owner+":"+secrets.token_hex(18)
            c.execute("""UPDATE studio_video_jobs SET state='PROCESSING',token=?,progress=0,
                      expires_utc=datetime('now','+180 seconds'),updated_utc=CURRENT_TIMESTAMP,
                      detail='Opening recording' WHERE id=?""",(token,i))
            return Job(i,mid,token,key,spec)


def pause(c,job_id,*,resume=False):
    with write(c):
        sql="""UPDATE studio_video_jobs SET state='QUEUED',detail='Ready to resume',updated_utc=CURRENT_TIMESTAMP
               WHERE id=? AND state='PAUSED'""" if resume else """
               UPDATE studio_video_jobs SET state='PAUSED',token=NULL,expires_utc=NULL,detail='Paused',
               updated_utc=CURRENT_TIMESTAMP WHERE id=? AND state IN ('QUEUED','PROCESSING')"""
        return bool(c.execute(sql,(job_id,)).rowcount)
