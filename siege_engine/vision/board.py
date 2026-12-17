"""Clock, score and broadcast gate from bounded 2 Hz HUD patches.

The board geometry is checked on every sample. The recognizer works on small
batches concurrently with decode. Only numeric results survive extraction.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from threading import Lock
import numpy as np

from siege_ai_v2.coverage import assess, board_region, read_board, score_changes, score_digits
from siege_ai_v2.scouting_observation import MatchClock


_reader_lock=Lock()


@lru_cache(maxsize=1)
def _build_reader():
    """Keep the supplied model, character dictionary, batching and decoder.

    The bundled RapidOCR CPU wrapper disables ONNX Runtime's arena. Reuse
    workspace across small fixed-height crops in our one shared session.
    Other wrappers/providers keep their own configuration.
    """
    from rapidocr_onnxruntime import RapidOCR
    ocr=RapidOCR(use_text_det=False,use_angle_cls=False,intra_op_num_threads=2,inter_op_num_threads=1)
    inference=getattr(ocr.text_recognizer,"session",None)
    session=getattr(inference,"session",None)
    path=getattr(session,"_model_path",None)
    if path and session.get_providers()==["CPUExecutionProvider"]:
        options=session.get_session_options()
        if not options.enable_cpu_mem_arena:
            from onnxruntime import InferenceSession
            options.enable_cpu_mem_arena=True
            inference.session=InferenceSession(path,sess_options=options,providers=session.get_providers())
    return ocr


def reader():
    # lru_cache alone can build two models when both workers start together.
    with _reader_lock:
        return _build_reader()


class _Batch:
    def __init__(self,results):
        self.items=iter(results)

    def text_recognizer(self,crops):
        return [next(self.items) for _ in crops],0.


def _read(rows,engine):
    crops=[]
    for _,(region,x,y) in rows:
        clock=region[y:y+16,x+2:x+60]
        crops.extend((255-clock,clock,region[y-37:y-18,x:x+47],region[y-18:y,x:x+47],
                      region[y-37:y-18,x+66:x+94],region[y-18:y,x+66:x+94]))
    if not crops:
        return []
    answers=(engine or reader()).text_recognizer(crops)[0]
    if len(answers)!=len(crops):
        raise ValueError("Incomplete clock recognition batch")
    batch=_Batch(answers)
    out=[]
    for tick,board in rows:
        result=read_board(board,batch)
        score=score_digits(board,batch)
        if result is not None:
            out.append((tick,*result,score))
    return out


def confirm_clubs(state, expected, *, tags=(), forms=None):
    """Revalidate the *measured* display against independent fixture tags.

    A manually supplied pair restricts the result to that exact order.
    Otherwise the resolver removes generic and conflicting names before
    this function sees the forms. An alias cannot supply a missing score
    or clock sample, and a right score cannot establish the clubs.
    """
    pair=state.get("scoreboard") or ()
    votes=state.get("scoreboard_votes",0)
    if tags and any(tags):
        matching=len(tags)==2 and all(tags) and tuple(pair)==tuple(tags)
        basis="requested"
    elif forms is not None:
        matching=(len(forms)==2 and len(pair)==2 and pair[0] in forms[0] and pair[1] in forms[1]
                  and pair[0] not in forms[1] and pair[1] not in forms[0])
        basis="fixture"
    else:
        matching=state.get("teams_match",False)
        basis="names"
    teams=bool(matching and votes>=3 and len(pair)==2 and all(pair) and pair[0]!=pair[1])
    verified=bool(teams and state.get("clock_complete") and not state.get("clock_reset",False))
    expected=tuple(expected)
    score="-".join(map(str,expected))
    changes=state.get("changes",[])
    running=[0,0]
    stamp=-1
    sequence=len(changes)==sum(expected)
    for row in changes:
        if (row.get("team") not in ("HOME","AWAY") or
                not stamp<row.get("timestamp_s",-1)):
            sequence=False
            break
        stamp=row["timestamp_s"]
        running[int(row["team"]=="AWAY")]+=1
        if row.get("score")!=f"{running[0]}-{running[1]}":
            sequence=False
            break
    score_matches=state.get("observed_score")==score==state.get("expected_score")
    qualified=bool(verified and sequence and tuple(running)==expected and score_matches
                   and len(state.get("anchors",[]))>=12 and state.get("opening_score")=="0-0")
    result=dict(state,teams_match=teams,verified=verified,score_matches=score_matches,qualified=qualified)
    if forms is not None or not teams and state.get("teams_match"):
        result["team_evidence"]=basis
    return result


class Board:
    def __init__(self,teams,score,*,tags=("",""),engine=None,stride=24,forms=None):
        if stride<3 or stride%3:
            raise ValueError("Use a multiple of the HUD sampling period")
        self.stride=stride
        self.teams=tuple(teams)
        self.expected=tuple(score)
        self.tags=tuple(tags)
        self.forms=forms
        self.engine=engine
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="match-clock")
        self.waiting=[]
        self.done=[]
        self.visible=set()
        self.pending=[]
        self.next=0

    def close(self):
        self.pool.shutdown(wait=True,cancel_futures=True)

    def flush(self):
        if self.pending:
            self.waiting.append(self.pool.submit(_read,self.pending,self.engine))
            self.pending=[]
        if len(self.waiting)>3:
            self.done.extend(self.waiting.pop(0).result())

    def add(self,rgb,first,turf):
        """One small transfer, with the original sampling phase across batches."""
        from .ops import rgb_at
        idx=np.flatnonzero((((first+np.arange(len(rgb)))%3)==0)&(turf>=.27))
        if not len(idx):
            return
        h,w=rgb.shape[1:3]
        patches=rgb_at(rgb[idx,:round(h/6),:round(w/5)],120,256).flip(-1).cpu().numpy()
        # Sample bottom-corner active-player HUD strips (every ~2s), radar overlay stack (first 12 live samples),
        # and non-live HT/FT Match Facts / Player Ratings screens (when turf < 0.12)
        if not hasattr(self, "_corner_crops"):
            self._corner_crops = []
            self._radar_stack = []
            self._nonlive_screens = []
            self._last_nonlive_tk = -180
            self._pbar_samples = ([], [])  # (left, right) -> [(tick, fill_ratio)]
        if len(idx):
            py0, py1 = int(0.925 * h), int(0.955 * h)
            plx0, plx1 = int(0.04 * w), int(0.19 * w)
            prx0, prx1 = int(0.81 * w), int(0.96 * w)
            if py1 > py0 and plx1 > plx0 and prx1 > prx0:
                from .hud_bars import measure_power_bar_fill
                pl_rgb = rgb[idx, py0:py1, plx0:plx1].cpu().numpy()
                pr_rgb = rgb[idx, py0:py1, prx0:prx1].cpu().numpy()
                for ci, lp, rp in zip(idx.tolist(), pl_rgb, pr_rgb):
                    tk_p = first + int(ci)
                    self._pbar_samples[0].append((tk_p, measure_power_bar_fill(lp)))
                    self._pbar_samples[1].append((tk_p, measure_power_bar_fill(rp)))
        nonlive_idx = np.flatnonzero(turf < 0.12)
        if len(nonlive_idx) and len(self._nonlive_screens) < 10:
            tk_nl = first + int(nonlive_idx[0])
            if tk_nl - self._last_nonlive_tk >= 120:
                self._last_nonlive_tk = tk_nl
                nl_frame = rgb_at(rgb[int(nonlive_idx[0]) : int(nonlive_idx[0]) + 1], 360, 640)[0].flip(-1).cpu().numpy()
                self._nonlive_screens.append((tk_nl, nl_frame))
        corner_idx = idx[(first + idx) % 12 == 0]
        if len(corner_idx) and len(self._corner_crops) < 240:
            y0, y1 = int(0.875 * h), int(0.925 * h)
            lx0, lx1 = int(0.035 * w), int(0.205 * w)
            rx0, rx1 = int(0.795 * w), int(0.965 * w)
            if y1 > y0 and lx1 > lx0 and rx1 > rx0:
                l_b = rgb[corner_idx, y0:y1, lx0:lx1].flip(-1).cpu().numpy()
                r_b = rgb[corner_idx, y0:y1, rx0:rx1].flip(-1).cpu().numpy()
                for ci, lc, rc in zip(corner_idx.tolist(), l_b, r_b):
                    tk = first + int(ci)
                    if float(lc.std()) >= 12.0:
                        self._corner_crops.append((tk, "left", lc))
                    if float(rc.std()) >= 12.0:
                        self._corner_crops.append((tk, "right", rc))
        if len(self._radar_stack) < 12 and len(idx):
            ry0, ry1 = int(0.73 * h), int(0.97 * h)
            rx0, rx1 = int(0.37 * w), int(0.63 * w)
            if ry1 > ry0 and rx1 > rx0:
                rcrop = rgb[int(idx[0]), ry0:ry1, rx0:rx1].flip(-1).cpu().numpy()
                self._radar_stack.append((first + int(idx[0]), rcrop))
        for delta,patch in zip(idx,patches,strict=True):
            tick=first+int(delta)
            board=board_region(patch)
            if board is None or board[2]<37:
                continue
            self.visible.add(tick)
            if not hasattr(self, "_swatches"):
                self._swatches = ([], [])
            if len(self._swatches[0]) < 15:
                reg, bx, by = board
                if bx >= 4 and by >= 37 and reg.ndim == 3 and reg.shape[2] == 3:
                    x0, x1 = max(0, bx - 7), max(1, bx - 1)
                    h_patch = reg[by - 35:by - 20, x0:x1]
                    a_patch = reg[by - 16:by - 2, x0:x1]
                    if h_patch.size and a_patch.size:
                        self._swatches[0].append(np.median(h_patch.reshape(-1, 3), axis=0))
                        self._swatches[1].append(np.median(a_patch.reshape(-1, 3), axis=0))
            if tick>=self.next:
                self.pending.append((tick,board))
                self.next=tick+self.stride
                if len(self.pending)>=10:
                    self.flush()

    def finish(self,out,*,freeze=False):
        self.flush()
        for task in self.waiting:
            self.done.extend(task.result())
        n=len(out.live)
        board=np.zeros(n,bool)
        for t in self.visible:
            board[t:t+3]=True
        official=board&out.live
        recovered=0
        if not freeze:
            def runs(mask):
                change=np.diff(np.r_[False,mask,False].astype(np.int8))
                return zip(np.flatnonzero(change==1),np.flatnonzero(change==-1),strict=True)
            pair=(out.radar[:,:,2:4]>=165).sum(1)
            for a,b in runs(~board):
                if (a and b<n and b-a<=42 and official[a-1] and official[b]
                        and out.live[a:b].all() and not out.cut[a:b].any()
                        and np.mean(np.min(pair[a:b],axis=1)>=5)>=.8):
                    official[a:b]=True
                    recovered+=b-a
            for a,b in runs(official):
                if b-a<6:
                    official[a:b]=False
            out.live[:]=official
            out.cut[:]|=~official
            out.cut[1:]|=~official[:-1]
        rows=sorted(self.done,key=lambda r:r[0])
        samples=[(t/6,clock,h,a) for t,clock,h,a,_ in rows]
        state=assess(samples,*self.teams,float(official.sum())/6,self.tags)
        clock=MatchClock([(t/6,v) for t,v,*_ in rows],n)
        anchors=set((t,v) for t,v in clock.anchors)
        readings=[(t/6,score) for t,v,h,a,score in rows if score is not None and (t,v) in anchors
                  and [h,a]==state["scoreboard"]]
        changes,final=score_changes(readings)
        opening=None
        for i,(at,score) in enumerate(readings):
            if sum(s==score and t-at<=21 for t,s in readings[i:i+5])>=3:
                opening="-".join(map(str,score))
                break
        expected="-".join(str(v) for v in self.expected)
        state.update(anchors=clock.anchors,opening_score=opening,observed_score=final,
                     expected_score=expected,changes=changes,
                     score_readings=len(readings),restored_ticks=int(recovered),
                     scoreboard_ticks=int(board.sum()),read_interval=self.stride)
        sw = getattr(self, "_swatches", None)
        if sw and len(sw[0]) >= 3 and len(sw[1]) >= 3:
            out.meta["scoreboard_swatches_bgr"] = (
                np.median(np.stack(sw[0], axis=0), axis=0).astype(np.uint8).tolist(),
                np.median(np.stack(sw[1], axis=0), axis=0).astype(np.uint8).tolist(),
            )
        # Decode sampled bottom-corner active-player HUD nameplates (RapidOCR batch + HudNet-v4 fallback)
        ccrops = getattr(self, "_corner_crops", None)
        if ccrops:
            try:
                eng = self.engine or reader()
                answers = eng.text_recognizer([c for _, _, c in ccrops])[0]
                creads = []
                for (tk, side_c, _crop), (txt, conf) in zip(ccrops, answers):
                    txt_s = str(txt or "").strip()
                    if len(txt_s) >= 3 and float(conf or 0.0) >= 0.55:
                        creads.append((int(tk), side_c, txt_s, round(float(conf), 3)))
                if creads:
                    out.meta["corner_hud_reads"] = creads
            except Exception:
                pass
        # Classify & OCR sampled non-live HT/FT Match Facts & Player Ratings screens
        nl_screens = getattr(self, "_nonlive_screens", None)
        if nl_screens:
            try:
                from .screens import detect_nonlive_screen, parse_match_facts_text
                eng = self.engine or reader()
                facts_out = []
                for tk_nl, nl_img in nl_screens:
                    kind_nl = detect_nonlive_screen(nl_img)
                    if kind_nl not in ("match_facts", "ratings"):
                        continue
                    # Slice central stat card into horizontal text rows for fast RapidOCR
                    sh, sw = nl_img.shape[:2]
                    card = nl_img[int(0.18 * sh):int(0.84 * sh), int(0.18 * sw):int(0.82 * sw)]
                    strips = [card[y:y + 24, :] for y in range(0, max(1, card.shape[0] - 24), 22)]
                    if not strips:
                        continue
                    ans = eng.text_recognizer(strips)[0]
                    lines_txt = [str(t).strip() for t, cf in ans if t and float(cf or 0.0) >= 0.55]
                    if lines_txt:
                        parsed = parse_match_facts_text(lines_txt, float(tk_nl) / 6.0)
                        if parsed is not None:
                            facts_out.append({"tick": int(tk_nl), "type": kind_nl, "stats": parsed.stats})
                if facts_out:
                    out.meta["hud_screen_facts"] = facts_out
            except Exception:
                pass
        # Detect FC 27 power-bar fill & release peaks for deterministic pass/shot triggers
        pbars = getattr(self, "_pbar_samples", None)
        if pbars and (pbars[0] or pbars[1]):
            try:
                releases = []
                for side_idx, series in enumerate(pbars):
                    if len(series) < 4:
                        continue
                    series.sort(key=lambda r: r[0])
                    for k_i in range(1, len(series) - 1):
                        t_prev, f_prev = series[k_i - 1]
                        t_cur, f_cur = series[k_i]
                        t_nxt, f_nxt = series[k_i + 1]
                        if f_cur >= 0.28 and f_cur >= f_prev and f_nxt <= f_cur - 0.15 and (t_nxt - t_cur) <= 6:
                            releases.append({
                                "tick": int(t_cur),
                                "corner": "left" if side_idx == 0 else "right",
                                "peak_fill": round(float(f_cur), 3),
                            })
                if releases:
                    out.meta["power_bar_releases"] = releases
            except Exception:
                pass
        # Compute static radar overlay / webcam occlusion mask + Team 0/1 dot BGR colors for 5-way orientation
        rstack = getattr(self, "_radar_stack", None)
        if rstack and len(rstack) >= 4:
            try:
                from siege_engine.tracking.radar_mask import compute_static_overlay_mask
                rcrops = [rc for _, rc in rstack]
                rmask = compute_static_overlay_mask(np.stack(rcrops, axis=0))
                out.meta["radar_occluded_ratio"] = rmask.occluded_ratio
                out.meta["radar_pitch_bg_bgr"] = list(rmask.pitch_bg_bgr)
                # Sample median BGR of detected Team 0 & Team 1 radar dots for scoreboard swatch matching
                t_colors = ([], [])
                for tk, rc in rstack:
                    if not (0 <= tk < len(out.radar)):
                        continue
                    rh, rw = rc.shape[:2]
                    dots = out.radar[tk]
                    for team_i in (0, 1):
                        sel = dots[:, 2 + team_i] >= 180
                        if not sel.any():
                            continue
                        xs = np.clip((dots[sel, 0].astype(np.float32) / 255.0 * (rw - 1)).astype(np.int32), 0, rw - 1)
                        ys = np.clip((dots[sel, 1].astype(np.float32) / 255.0 * (rh - 1)).astype(np.int32), 0, rh - 1)
                        t_colors[team_i].append(rc[ys, xs])
                if t_colors[0] and t_colors[1]:
                    c0 = np.median(np.concatenate(t_colors[0], axis=0), axis=0).astype(np.uint8).tolist()
                    c1 = np.median(np.concatenate(t_colors[1], axis=0), axis=0).astype(np.uint8).tolist()
                    out.meta["radar_team_bgr"] = (c0, c1)
            except Exception:
                pass
        state=confirm_clubs(state,self.expected,tags=self.tags,forms=self.forms)
        out.meta["board"]=state
        return state


def match_clocks(meta,n):
    if "segments" in meta:
        result={}
        for part in meta["segments"]:
            first=part["tick"]
            values=match_clocks(part["meta"],part["count"])
            result.update((first+i,v) for i,v in values.items())
        return result
    model=MatchClock([(t/6,s) for t,s in meta.get("board",{}).get("anchors",[])],n)
    return {t:v for t in range(n) if (v:=model.at(t)) is not None}


def finishes(track,orientation):
    """Tie an observed score change to one attacking goal-line crossing.

    The first positive score read can lag the action. Ambiguous changes stay
    anonymous, with no arbitrary timestamp attached to an individual.
    """
    from siege_engine.scouting.attribution import directions
    if orientation not in (0,1):
        return []
    direct=track.direct[:,22]&~track.ball_disputed
    support=track.supported[:,22]&~track.ball_disputed
    movement=directions(track)
    boundary=track.boundaries|track.ball_disputed
    rows=[]
    for change in track.meta.get("board",{}).get("changes",[]):
        after=min(len(direct)-1,round(change["timestamp_s"]*6))
        club=int(change["team"]=="AWAY")
        side=club^orientation
        sign=movement*(1-2*side)
        ball=track.xy[:,22]
        x=np.where(sign>0,ball[:,0],105-ball[:,0])
        candidates=[]
        for t in range(max(4,after-96),after+1):
            if (not support[t] or not sign[t] or x[t]<103.2 or abs(ball[t,1]-34)>5.0
                    or np.count_nonzero(direct[t-4:t+1])<2
                    or boundary[t-3:t+1].any() or not support[t-4]):
                continue
            if x[t]-x[t-4]<3.2 or (candidates and t-candidates[-1]<12):
                continue
            candidates.append(t)
        if len(candidates)==1:
            t=candidates[0]
            rows.append(dict(at=t,club=club,side=int(sign[t]),basis="score_and_crossing",
                             display=change["score"],read=after))
    return rows
