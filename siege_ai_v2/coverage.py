"""Lightweight broadcast checks shared by local imports and the queue."""
from collections import Counter, OrderedDict
import hashlib
import re
import tempfile

import cv2
import numpy as np

from .stage0_ingest import IngestResult, ShotSegment, _compute_turf_ratio, _color_hist


class FrameStore:
    """Indexed, compressed spill file. At most 64 MiB + eight decoded frames cached."""
    def __init__(self):
        self.native = None
        self.data = tempfile.SpooledTemporaryFile(max_size=64 << 20)
        self.index = []
        self.hashes = []
        self.cache = OrderedDict()

    def append(self, frame):
        ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 93])
        if not ok:
            raise OSError("Could not encode analysis frame")
        self.data.seek(0, 2)
        self.index.append((self.data.tell(), data.nbytes))
        self.data.write(data)
        self.hashes.append(hashlib.sha256(data).digest())

    def __len__(self):
        return len(self.index)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        if i not in self.cache:
            start, size = self.index[i]
            self.data.seek(start)
            self.cache[i] = cv2.imdecode(np.frombuffer(self.data.read(size), np.uint8), cv2.IMREAD_COLOR)
            if len(self.cache) > 8:
                self.cache.popitem(last=False)
        self.cache.move_to_end(i)
        return self.cache[i]

    def close(self):
        if self.native is not None:
            self.native.close()
            self.native = None
        self.cache.clear()
        self.hashes.clear()
        self.data.close()


def board_position(frame):
    """Locate the two white scoreboard rows above the black clock, allowing HUD offsets."""
    h, w = frame.shape[:2]
    region = cv2.resize(frame[:round(h / 6), :round(w / 5)], (256, 120))
    return board_region(region)


def board_region(region):
    """Match the scoreboard on its native 256 by 120 corner patch."""
    if region.shape!=(120,256,3):
        raise ValueError("Invalid scoreboard patch")
    white = cv2.inRange(region, (175, 175, 175), (255, 255, 255))
    for x, y, width, height, area in cv2.connectedComponentsWithStats(white)[2][1:]:
        if 80 <= width <= 118 and 31 <= height <= 50 and area >= 1550:
            x, y = int(x + width) - 95, int(y + height)
            if x > 0 and y < 102 and np.mean(region[y+2:y+14, x:x+90] < 90) > .52:
                return region, x, y
    # Bright advertising boards can join the white score panel. Anchor on the
    # adjacent green badge, but still require both name rows and clock geometry.
    badge=cv2.inRange(cv2.cvtColor(region,cv2.COLOR_BGR2HSV),(45,153,158),(85,255,255))
    for left,top,bw,bh,area in cv2.connectedComponentsWithStats(badge)[2][1:].tolist():
        if not (31<=bw<=38 and 51<=bh<=58 and area>=1350):continue
        x,y=left+38,top+37
        if x+95>256 or y+16>120:continue
        if any(cv2.countNonZero(white[v:v+17,x:x+94])<850 for v in (top,top+19)):continue
        clock=region[y+2:y+14,x:x+90]
        if np.mean(clock<90)>.61 and cv2.countNonZero(white[y+2:y+14,x:x+58])>=25:
            return region,x,y
    return None


def read_board(board, ocr):
    if board is None or ocr is None:
        return None
    region, x, y = board
    clock = region[y:y+16, x+2:x+60]
    crops = [255-clock, clock, region[y-37:y-18, x:x+47], region[y-18:y, x:x+47]]
    results, _ = ocr.text_recognizer(crops)
    for value, conf in results[:2]:
        match = re.fullmatch(r"(\d{1,2})[:.](\d{2})", value.strip())
        if match and conf >= .55 and int(match[2]) < 60:
            return (int(match[1])*60 + int(match[2]),
                    *(re.sub("[^A-Z0-9]", "", s.upper()) if score >= .35 else ""
                      for s, score in results[2:4]))
    return None


def score_digits(board,ocr):
    region,x,y = board
    crops = [region[y-37:y-18,x+66:x+94], region[y-18:y,x+66:x+94]]
    readings,_ = ocr.text_recognizer(crops)
    digits = []
    for crop,(value,confidence) in zip(crops,readings):
        # OCR often reads a round zero as punctuation. Require the closed dark ring.
        mask = (crop[:,:,1]<125).astype(np.uint8)
        contours, hierarchy = cv2.findContours(mask,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
        ring = any(9<=cv2.boundingRect(c)[2]<=14 and 8<=cv2.boundingRect(c)[3]<=13
                   and hierarchy[0,i,2]>=0 for i,c in enumerate(contours))
        components = [cv2.boundingRect(c) for i,c in enumerate(contours) if hierarchy[0,i,3]<0 and cv2.contourArea(c)>15]
        slender = [w for x,y,w,h in components if 8<=h<=13 and 3<=w<=7 and 9<=x+w/2<=17]
        if len(slender)==1:
            digits.append(1)
        # The same glyph may be returned as ASCII 4 or fullwidth ４.
        # Decimal only. Reject superscripts, fractions and multi-digit noise.
        elif len(value)==1 and value.isdecimal() and confidence>=.2:
            digits.append(int(value))
        elif ring and value in ("","。","o","O","a","0"):
            digits.append(0)
        else:
            return None
    return tuple(digits)


def score_changes(observations):
    confirmed = None
    changes = []
    for i,(t,score) in enumerate(observations):
        if sum(1 for u,v in observations[i:i+5] if v==score and u-t<=21)<3:
            continue
        if confirmed is not None and confirmed!=score:
            diff = (score[0]-confirmed[0],score[1]-confirmed[1])
            if diff not in ((1,0),(0,1)):
                continue
            changes.append(dict(timestamp_s=round(t,2),team="HOME" if diff[0] else "AWAY",
                                score=f"{score[0]}-{score[1]}"))
        confirmed = score
    return changes, f"{confirmed[0]}-{confirmed[1]}" if confirmed else None


def aliases(team, abbr=""):
    parts = re.findall("[A-Z0-9]+", team.upper())
    full = "".join(parts)
    return {s for s in (full[:3], full[:2], "".join(p[0] for p in parts),
                        abbr.upper(), *parts) if 2 <= len(s) <= 4}


def assess(samples, home, away, live_s, abbreviations=("", "")):
    """Require a coherent, advancing game clock and independent club evidence."""
    # Reject isolated bad OCR readings by requiring a plausible neighbouring reading.
    valid = []
    for i, (t, clock, h, a) in enumerate(samples):
        if any(0 < abs(t-u) <= 24 and 1 <= (clock-c)/(t-u) <= 12
               for u,c,_,_ in samples[max(i-3, 0):i+4] if u != t):
            valid.append((t, clock, h, a))
    tags = Counter((h,a) for _,_,h,a in valid if h and a)
    pair, votes = tags.most_common(1)[0] if tags else (("", ""), 0)
    bins = {min(8, clock//600) for _, clock, _, _ in valid if clock <= 99*60}
    # Require sustained evidence on both sides of a clock reset (multi-game VOD).
    medians = [np.median([s[1] for s in valid[i:i+5]]) for i in range(0,len(valid)-4,5)]
    reset = any(a-b > 15*60 for a,b in zip(medians,medians[1:]))
    clock_ok = (len(bins) == 9 and not reset and live_s >= 480 and
                min(s[1] for s in valid) <= 4*60 and max(s[1] for s in valid) >= 86*60)
    hs, aws = aliases(home, abbreviations[0]), aliases(away, abbreviations[1])
    teams_ok = votes >= 3 and pair[0] != pair[1] and pair[0] in hs and pair[1] in aws
    return dict(live_seconds=round(live_s,1), clock_bins=len(bins), clock_samples=len(valid),
                clock_complete=clock_ok, clock_reset=reset, scoreboard=list(pair),
                scoreboard_votes=votes, teams_match=teams_ok, verified=clock_ok and teams_ok)


def inspect_broadcast(frames, fps, source, home, away, abbreviations=("", ""), progress=None, *, board_log=None, radar_pairs=None):
    from .kit_evidence import stripes,consensus
    try:
        from rapidocr_onnxruntime import RapidOCR
        ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1, use_angle_cls=False)
    except ImportError:
        ocr = None
    n = len(frames)
    height, width = frames[0].shape[:2]
    result = IngestResult(video_path=source, width=width, height=height, src_fps=fps, total_frames=n, duration_s=n/fps)
    samples = []
    palette = []
    scores = []
    prev = None
    live = []
    cuts = [0]
    hard = set()
    step = max(1, round(fps/2))
    for i in range(0,n,step):
        if progress and i % (step*40) == 0:
            progress("COVERAGE", 15 + int(3*i/n), "Checking live play and scoreboard coverage")
        frame = frames[i]
        turf = _compute_turf_ratio(frame)
        board = board_position(frame) if turf > .28 else None
        hist = _color_hist(frame)
        changed = i and cv2.compareHist(prev, hist, cv2.HISTCMP_BHATTACHARYYA) > .48
        if changed or turf<=.28:hard.add(i)
        if i and ((board is not None) != live[-1] or changed):
            cuts.append(i)
        prev = hist
        live.extend([board is not None] * min(step, n-i))
        if i % (step*6) == 0:
            reading = read_board(board, ocr)
            if reading:
                samples.append((i/fps, *reading))
                palette.append((i/fps,reading[1],reading[2],stripes(board)))
                score = score_digits(board,ocr)
                if board_log is not None:board_log.append([i/fps,*reading,score])
                if score is not None:
                    scores.append((i/fps,score))
    cuts.append(n)
    for start,end in zip(cuts, cuts[1:]):
        if end-start < fps:
            live[start:end] = [False]*(end-start)
    # Only visible scoreboard samples may qualify a fixture or its clock.
    coverage = assess(samples,home,away,sum(live)/fps,abbreviations)
    if radar_pairs is not None:
        from .hud_continuity import fades
        recovered=fades(live,hard,radar_pairs,fps)
        if recovered:
            for a,b in recovered:live[a:b]=[True]*(b-a)
            cuts=[i for i in cuts if not any(a<=i<=b for a,b in recovered)]
            coverage['scoreboard_fades']=recovered
            coverage['tracking_live_seconds']=round(sum(live)/fps,1)
    for start,end in zip(cuts,cuts[1:]):
        kind = "LIVE_PLAY" if live[start] else "UNVERIFIED"
        result.segments.append(ShotSegment(start,end,start/fps,end/fps,kind,0.,float(live[start])))
    result.live_frame_mask = live
    result.cut_frames = cuts
    coverage["kit_swatches"]=consensus(palette,coverage["scoreboard"])
    coverage["score_changes"],coverage["last_score"] = score_changes(scores)
    coverage["clock_timeline"] = [[round(t,2), clock] for t,clock,_,_ in samples]
    return result, coverage


def reconstruction_coverage(frames):
    """Count simultaneous observations. A second qualifies with at least one such sample."""
    seconds = set()
    complete_seconds = set()
    complete = live = ball = both = eight = duplicate = 0
    by_side = [Counter(), Counter()]
    for frame in frames:
        if not frame.is_live:
            continue
        live += 1
        second = int(frame.timestamp_s)
        seconds.add(second)
        observed = frame.ball is not None and frame.ball.source != "rts_imputed"
        ball += int(observed)
        sides = [[p.track_id for p in team if p.source != "rts_imputed"]
                 for team in (frame.home_players, frame.away_players)]
        if len(set(sides[0] + sides[1])) != len(sides[0]) + len(sides[1]):
            duplicate += 1
            continue
        counts = [len(team) for team in sides]
        for hist, n in zip(by_side, counts):
            hist[n] += 1
        both += int(min(counts) >= 5)
        eight += int(min(counts) >= 8)
        if observed and counts == [11, 11]:
            complete += 1
            complete_seconds.add(second)
    return dict(live_samples=live, ball_samples=ball, both_five_samples=both,
                both_eight_samples=eight, shape_coverage_pass=bool(live and eight * 4 >= live * 3),
                all_22_and_ball_samples=complete, live_seconds_sampled=len(seconds),
                seconds_with_all_22_and_ball=len(complete_seconds),
                duplicate_track_samples=duplicate, home_counts=dict(by_side[0]),
                away_counts=dict(by_side[1]))

