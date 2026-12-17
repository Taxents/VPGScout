"""Resolve public Twitch VODs from VPG-linked team/player accounts, download segments, and extract frames/clips."""

import argparse
import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

FFMPEG_DEFAULT = r"C:\Users\taxen\AppData\Local\Programs\Flare\ffmpeg\ffmpeg.exe"

VPG_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36",
    "Accept": "application/json",
}
TWITCH_GQL_HEADERS = {
    "Client-ID": "kimne78kx3ncx6brgo4mv6wki5h1ko",
    "User-Agent": VPG_HEADERS["User-Agent"],
    "Content-Type": "application/json",
}


def vpg_get(path):
    url = f"https://api.virtualprogaming.com/public/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers=VPG_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def parse_twitch_login(val):
    if not val or not isinstance(val, str):
        return None
    s = val.strip().rstrip("/")
    if not s:
        return None
    m = re.search(r"twitch\.tv/([A-Za-z0-9_]+)", s, re.I)
    if m:
        login = m.group(1).lower()
        return login if login not in ("videos", "directory", "downloads", "settings") else None
    if re.fullmatch(r"[A-Za-z0-9_]{3,25}", s):
        return s.lower()
    return None


def twitch_user_vods(login, first=8):
    query = {
        "query": """
        query($login: String!, $first: Int!) {
          user(login: $login) {
            login
            videos(first: $first, type: ARCHIVE, sort: TIME) {
              edges {
                node {
                  id
                  title
                  createdAt
                  lengthSeconds
                  game { name }
                }
              }
            }
          }
        }
        """,
        "variables": {"login": login.lower(), "first": first},
    }
    req = urllib.request.Request(
        "https://gql.twitch.tv/gql",
        data=json.dumps(query).encode("utf-8"),
        headers=TWITCH_GQL_HEADERS,
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
        user = (data.get("data") or {}).get("user")
        if not user or not user.get("videos"):
            return []
        return [e["node"] for e in user["videos"]["edges"]]
    except Exception:
        return []


def resolve_hls(vod_id, prefer_height=720):
    payload = {
        "operationName": "PlaybackAccessToken",
        "extensions": {
            "persistedQuery": {
                "version": 1,
                "sha256Hash": "0828119ded1c13477966434e15800ff57ddacf13ba1911c129dc2200705b0712",
            }
        },
        "variables": {
            "isLive": False,
            "login": "",
            "isVod": True,
            "vodID": str(vod_id),
            "playerType": "embed",
        },
    }
    req = urllib.request.Request(
        "https://gql.twitch.tv/gql",
        data=json.dumps(payload).encode("utf-8"),
        headers=TWITCH_GQL_HEADERS,
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read().decode("utf-8"))
    tok = (data.get("data") or {}).get("videoPlaybackAccessToken")
    if not tok:
        raise RuntimeError(f"No playback token for VOD {vod_id}")
    val_obj = json.loads(tok["value"])
    if val_obj.get("authorization", {}).get("forbidden"):
        raise RuntimeError(f"VOD {vod_id} is forbidden: {val_obj['authorization']}")

    qs = urllib.parse.urlencode({
        "allow_source": "true",
        "allow_audio_only": "false",
        "allow_spectre": "true",
        "p": "424242",
        "player": "twitchweb",
        "playlist_include_framerate": "true",
        "sig": tok["signature"],
        "token": tok["value"],
    })
    m3u8_url = f"https://usher.ttvnw.net/vod/{vod_id}.m3u8?{qs}"
    req2 = urllib.request.Request(m3u8_url, headers={"User-Agent": VPG_HEADERS["User-Agent"]})
    with urllib.request.urlopen(req2, timeout=15) as r2:
        lines = r2.read().decode("utf-8").splitlines()

    variants = []
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF:") and i + 1 < len(lines):
            m = re.search(r"RESOLUTION=(\d+)x(\d+)", line)
            h = int(m.group(2)) if m else 0
            variants.append((h, line, lines[i + 1].strip()))
    if not variants:
        raise RuntimeError(f"No HLS variants for VOD {vod_id}")

    # Pick closest variant >= prefer_height, else highest available
    eligible = [v for v in variants if v[0] >= prefer_height]
    chosen = min(eligible, key=lambda v: v[0]) if eligible else max(variants, key=lambda v: v[0])
    return chosen[2], chosen[0]


def discover_team_channels(team_slug, check_players=6):
    channels = {}
    # 1. Team registered streams
    try:
        streams = vpg_get(f"teams/{team_slug}/streams/")
        if isinstance(streams, dict):
            streams = streams.get("results") or streams.get("streams") or []
        for s in streams:
            for k in ("url", "link", "twitch", "channel", "name"):
                login = parse_twitch_login(str(s.get(k) or ""))
                if login:
                    channels[login] = {"source": "team_stream", "position": s.get("position", "")}
                    break
    except Exception:
        pass

    # 2. Player contracts -> user public twitch field ONLY
    if check_players > 0:
        try:
            contracts = vpg_get(f"teams/{team_slug}/contracts/")
            if isinstance(contracts, dict):
                contracts = contracts.get("results") or []
            checked = 0
            for c in contracts:
                if checked >= check_players:
                    break
                user = c.get("user") or {}
                uname = user.get("username") or c.get("username")
                pos = c.get("position") or user.get("position") or ""
                if not uname:
                    continue
                checked += 1
                try:
                    time.sleep(0.12)
                    u = vpg_get(f"users/{urllib.parse.quote(str(uname))}/")
                    # ONLY read public twitch field; discard all personal data
                    tw = parse_twitch_login(u.get("twitch") or "")
                    if tw and tw not in channels:
                        channels[tw] = {"source": f"player:{uname}", "position": pos}
                except Exception:
                    continue
        except Exception:
            pass
    return channels


def download_segment(vod_id, start_s, duration_s, out_path, height=720, ffmpeg=FFMPEG_DEFAULT):
    hls_url, actual_h = resolve_hls(vod_id, prefer_height=height)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", str(start_s), "-i", hls_url,
        "-t", str(duration_s),
        "-c", "copy", "-bsf:a", "aac_adtstoasc",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0 or not out_path.exists():
        # Fallback without audio if audio copy fails
        cmd2 = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-ss", str(start_s), "-i", hls_url,
            "-t", str(duration_s), "-an", "-c:v", "copy",
            str(out_path),
        ]
        res2 = subprocess.run(cmd2, capture_output=True, text=True, timeout=300)
        if res2.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {res.stderr}\n{res2.stderr}")
    return actual_h


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("download")
    d.add_argument("--vod", required=True)
    d.add_argument("--start", type=float, required=True)
    d.add_argument("--duration", type=float, required=True)
    d.add_argument("--out", required=True)
    d.add_argument("--height", type=int, default=720)

    r = sub.add_parser("resolve")
    r.add_argument("--vod", required=True)
    r.add_argument("--height", type=int, default=720)

    args = p.parse_args()
    if args.cmd == "resolve":
        url, h = resolve_hls(args.vod, args.height)
        print(json.dumps({"vod": args.vod, "height": h, "url": url}))
    elif args.cmd == "download":
        h = download_segment(args.vod, args.start, args.duration, args.out, args.height)
        print(json.dumps({"vod": args.vod, "height": h, "out": args.out, "bytes": Path(args.out).stat().st_size}))
