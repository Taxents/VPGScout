"""Twitch HLS reader, scoreboard window locator, temporary fallback and gaming guard."""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from typing import Dict, List, Optional, Tuple
import cv2
import numpy as np

from .config import ROIS
from .coverage import FrameStore, board_position, read_board, aliases

TWITCH_GQL_HEADERS = {
    "Client-ID": "kimne78kx3ncx6brgo4mv6wki5h1ko",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36",
    "Content-Type": "application/json",
}

GAMING_GUARD_PROCS = ("fc27.exe", "fc26.exe", "fc25.exe")


class SubOnlyVodError(RuntimeError):
    """Raised immediately when Twitch PlaybackAccessToken reports authorization.forbidden=true."""


def find_ffmpeg_exe() -> str:
    """Locate local ffmpeg binary (imageio-ffmpeg -> PATH -> known local installs)."""
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and Path(p).exists():
            return p
    except Exception:
        pass
    which = shutil.which("ffmpeg")
    if which:
        return which
    for cand in (
        r"C:\Users\taxen\AppData\Local\Programs\Flare\ffmpeg\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
    ):
        if Path(cand).exists():
            return cand
    return "ffmpeg"


def is_fc27_running() -> bool:
    """Pause background analysis when FC is open or Windows hides the process list."""
    if os.name != 'nt':
        return False
    try:
        import psutil
    except ImportError:
        psutil=None
    if psutil is not None:
        try:
            system_visible=False
            for proc in psutil.process_iter(['name']):
                name=(proc.info.get('name') or '').lower()
                if name in GAMING_GUARD_PROCS:
                    return True
                if proc.pid==4 and name=='system':
                    system_visible=True
            if system_visible:
                return False
        except (OSError,RuntimeError,psutil.Error):
            pass
    try:
        listing=subprocess.check_output(
            ['tasklist','/FO','CSV','/NH'],stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
            timeout=4,text=True,errors='ignore').lower()
        return '"system","4"' not in listing or any(f'"{p}"' in listing for p in GAMING_GUARD_PROCS)
    except (OSError,subprocess.SubprocessError):
        return True


def resolve_twitch_hls_url(vod_id: str, prefer_height: int = 720) -> Tuple[str, int]:
    """Resolve direct 720p Twitch HLS .m3u8 URL via gql.twitch.tv/gql (~120ms) with instant sub-only detection."""
    vod_id_clean = re.sub(r"[^0-9]", "", str(vod_id))
    if not vod_id_clean:
        raise RuntimeError(f"Invalid Twitch VOD id: {vod_id}")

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
            "vodID": vod_id_clean,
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
        raise RuntimeError(f"No playback token for VOD {vod_id_clean}")

    val_obj = json.loads(tok["value"])
    auth = val_obj.get("authorization") or {}
    if auth.get("forbidden"):
        raise SubOnlyVodError(f"VOD {vod_id_clean} is subscriber-only / restricted ({auth.get('reason', 'forbidden')})")

    qs = urllib.parse.urlencode(
        {
            "allow_source": "true",
            "allow_audio_only": "false",
            "allow_spectre": "true",
            "p": "424242",
            "player": "twitchweb",
            "playlist_include_framerate": "true",
            "sig": tok["signature"],
            "token": tok["value"],
        }
    )
    master_url = f"https://usher.ttvnw.net/vod/{vod_id_clean}.m3u8?{qs}"
    req2 = urllib.request.Request(master_url, headers={"User-Agent": TWITCH_GQL_HEADERS["User-Agent"]})
    with urllib.request.urlopen(req2, timeout=15) as r2:
        lines = r2.read().decode("utf-8").splitlines()

    variants = []
    for i, line in enumerate(lines):
        if line.startswith("#EXT-X-STREAM-INF:") and i + 1 < len(lines):
            m = re.search(r"RESOLUTION=(\d+)x(\d+)", line)
            h = int(m.group(2)) if m else 0
            variants.append((h, lines[i + 1].strip()))
    if not variants:
        raise RuntimeError(f"No HLS variants found for VOD {vod_id_clean}")

    eligible = [v for v in variants if v[0] >= prefer_height]
    chosen = min(eligible, key=lambda v: v[0]) if eligible else max(variants, key=lambda v: v[0])
    return chosen[1], chosen[0]


def _is_live_pitch_frame(frame_bgr: np.ndarray) -> bool:
    """Fast heuristic (~0.5ms) detecting live FC 27 broadcast pitch (green turf > 28% + white minimap lines)."""
    h, w = frame_bgr.shape[:2]
    if h < 180 or w < 320:
        return False
    small = cv2.resize(frame_bgr, (320, 180), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    green = (hsv[:, :, 0] >= 28) & (hsv[:, :, 0] <= 75) & (hsv[:, :, 1] >= 40) & (hsv[:, :, 2] >= 40)
    turf_ratio = float(np.mean(green))
    if turf_ratio < 0.28:
        return False
    # Verify minimap box area isn't a pause menu or lobby screen
    rx1, ry1, rx2, ry2 = ROIS["radar_box"].to_px(320, 180)
    rad = hsv[ry1:ry2, rx1:rx2]
    rad_green = float(np.mean((rad[:, :, 0] >= 28) & (rad[:, :, 0] <= 78) & (rad[:, :, 1] >= 30)))
    return rad_green >= 0.18


def search_opening(read,lo,hi,estimated,teams,abbreviations,check_lobby=None):
    """Propose a decode range only. A complete clock, both clubs and score still need verification."""
    allowed=[aliases(name,abbr or '') for name,abbr in zip(teams or (),abbreviations)]
    hints=[]
    for name in teams or ():
        # Common short HUD tags drop vowels. These hints never establish identity.
        short=re.sub('[^B-DF-HJ-NP-TV-Z0-9]','',name.upper())
        hints.append({short[:n] for n in (2,3) if len(short)>=n})
    observations={}
    candidates=[]
    def get(t):
        if t not in observations:
            observations[t]=read(t)
        return observations[t]
    for t in sorted(range(lo,hi+1,90),key=lambda t:abs(t-estimated-120)):
        r=get(t)
        if not r or not 0<=r[0]<=13*60:
            continue
        clock,h,a=r
        if not h or not a or h==a:
            continue
        direct=sum(tag in opts for tag,opts in zip((h,a),allowed))
        if teams and direct==0 and check_lobby is None:
            continue
        compatible=sum(tag in opts|extra for tag,opts,extra in zip((h,a),allowed,hints))
        for delta in (10,-10,20):
            other=t+delta
            if not lo<=other<=hi:
                continue
            second=get(other)
            if not second or tuple(second[1:])!=(h,a) or not 1<=(second[0]-clock)/delta<=12:
                continue
            # Refine the coarse anchor by walking towards the opening without
            # crossing into the preceding match. Keep a short pre-kickoff lead.
            start=t
            start_clock=clock
            for earlier in range(t-20,max(lo-1,t-161),-20):
                prev=get(earlier)
                if not prev or tuple(prev[1:])!=(h,a) or prev[0]>start_clock:
                    break
                start,start_clock=earlier,prev[0]
                if start_clock<60:
                    break
            proposal=max(0,start-int(start_clock/5)-25)
            item=dict(offset=proposal,tags=[h,a],anchor=t,second=other,direct=direct,compatible=compatible)
            if teams and direct==0:
                if check_lobby(proposal):return item
                break
            if direct==2 or (direct==1 and compatible==2) or not teams:
                return item
            candidates.append(item)
            break
    if candidates:
        return min(candidates,key=lambda x:(-x['compatible'],abs(x['anchor']-estimated-120)))
    return None


def probe_live_kickoff_offset_hls(hls_url: str,est_offset_s: int,vod_length_s: int,
                                  window_before_s: int=360,window_after_s: int=1800,
                                  teams=None,abbreviations=("", ""),check_lobby=None) -> int:
    ffmpeg=find_ffmpeg_exe()
    lo=max(0,est_offset_s-window_before_s)
    hi=min(max(0,vod_length_s-300),est_offset_s+window_after_s)
    if hi<=lo:
        return max(0,est_offset_s)
    from rapidocr_onnxruntime import RapidOCR
    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
    w,h=1280,720
    def read(t):
        if is_fc27_running():
            raise InterruptedError('Game running')
        cmd=[ffmpeg,'-nostdin','-loglevel','error','-ss',str(t),'-i',hls_url,
             '-frames:v','1','-vf',f'scale={w}:{h}','-f','rawvideo','-pix_fmt','bgr24','pipe:1']
        try:
            proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=10)
        except subprocess.TimeoutExpired:
            return None
        if len(proc.stdout)==w*h*3:
            frame=np.frombuffer(proc.stdout,dtype=np.uint8).reshape((h,w,3))
            if _is_live_pitch_frame(frame):
                return read_board(board_position(frame),ocr)
        return None
    hit=search_opening(read,lo,hi,est_offset_s,teams,abbreviations,check_lobby)
    # No strong enough lead. Preserve the scheduled fallback for obscured HUDs.
    return hit['offset'] if hit else max(0,est_offset_s)


def stream_hls_slice_to_memory(
    hls_url: str,
    start_s: int,
    duration_s: int,
    target_fps: float = 10.0,
    width: int = 1280,
    height: int = 720,
    extract_audio: bool = True,
    progress_cb=None,
    track_symbols=False,
    radar_pairs=False,
    interleaved=False,
    native_height=None,
) -> Dict:
    """Decode video and audio in one request. Keep compressed frames in a bounded spool."""
    ffmpeg = find_ffmpeg_exe()
    if radar_pairs and (not track_symbols or (width,height)!=(1280,720) or target_fps!=6):
        raise ValueError('Paired radar requires 720p and 6 Hz camera')
    keep_native=(native_height==1080 and (width,height)==(1280,720) and target_fps==6)
    wire_w,wire_h=(1920,1080) if keep_native else (width,height)
    frame_bytes = wire_w * (wire_h+(128 if radar_pairs else 0)) * 3
    expected_frames = max(1,round(duration_s*target_fps))
    options = []
    if hls_url.startswith(("https://","http://")):
        options = ["-rw_timeout","20000000","-reconnect","1","-reconnect_streamed","1","-reconnect_delay_max","5"]
    cmd = [ffmpeg,"-nostdin","-loglevel","error",*options,
           "-ss",str(max(0,start_s)),"-t",str(duration_s),"-i",hls_url,
           "-map","0:v:0","-vf",f"fps={target_fps},scale={wire_w}:{wire_h}",
           "-f","rawvideo","-pix_fmt","bgr24","pipe:1"]
    if not (extract_audio or radar_pairs) and target_fps==6:
        from .source_alignment import seek
        begin,filters=seek(max(0,start_s),6)
        cmd[cmd.index("-ss")+1]=str(begin)
        cmd[cmd.index("-t")+1]=str(duration_s+max(0,start_s)-begin)
        cmd[cmd.index("-vf")+1]=filters+f",scale={wire_w}:{wire_h}"
    if radar_pairs:
        # Keep the regular camera frame exactly as before. Sample the other
        # edge of each interval in the same decoder, emitting only its HUD.
        graph=('[0:v:0]split=2[main][aux];[main]fps=6,scale=1280:720,format=bgr24[cam];'
               '[aux]fps=6:round=up,scale=1280:720,format=bgr24,crop=224:128:528:566,'
               'pad=1280:128:0:0[strip];[cam][strip]vstack=shortest=1[packed]')
        if interleaved:
            from .interleaved_radar import GRAPH
            graph=GRAPH
        if keep_native:
            graph=graph.replace('[main]fps=6,scale=1280:720','[main]fps=6,scale=1920:1080').replace(
                'pad=1280:128','pad=1920:128')
        cmd=cmd[:cmd.index('-map')]+['-filter_complex',graph,'-map','[packed]',
                                      '-f','rawvideo','-pix_fmt','bgr24','pipe:1']
    wav_file = None
    if extract_audio:
        wav_file = Path(tempfile.gettempdir()) / f"siege_audio_{os.getpid()}_{time.time_ns()}.wav"
        cmd.extend(["-map","0:a:0","-ac","1","-ar","16000","-c:a","pcm_s16le",str(wav_file)])
    frames = FrameStore()
    if keep_native:
        frames.native=FrameStore()
    scanner = None
    paired = None
    witness = None
    solo = None
    if track_symbols:
        from .classic_radar import Scanner
        from .red_layout import needs_probe
        scanner = Scanner(target_fps)
        if target_fps==6 and (width,height)==(1280,720) and scanner.device=='cuda':
            from .solo_radar import Capture as SoloCapture
            solo=SoloCapture(extensions=True,detect_layout=True)
        if radar_pairs:
            from .radar_observations import Capture
            paired=Capture(scanner.device)
    try:
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
            try:
                while True:
                    buf = proc.stdout.read(frame_bytes)
                    if len(buf)<frame_bytes:
                        break
                    if len(frames)>=expected_frames:
                        continue
                    packed=np.frombuffer(buf,np.uint8).reshape((-1,wire_w,3))
                    image=packed[:wire_h]
                    if keep_native:
                        frames.native.append(image)
                        image=cv2.resize(image,(width,height),interpolation=cv2.INTER_AREA)
                    strip=packed[wire_h:]
                    if paired is not None and scanner.enabled and not scanner.triangles:
                        paired.append(strip[:,:224],image[566:694,528:752])
                    if scanner is not None:
                        scanner.append(image)
                        if (paired is not None and scanner.opening and not scanner.triangles
                                and scanner.device=='cuda'):
                            if interleaved:
                                if witness is None:
                                    from .interleaved_radar import Interleaved
                                    witness=Interleaved()
                                    witness.rows.extend(np.empty((0,13),np.uint8) for _ in range(2*len(frames)))
                                witness.append(strip[:,224:448],strip[:,448:672])
                            else:
                                if witness is None:
                                    from .marker_witness import Witness
                                    witness=Witness()
                                    witness.rows.extend(np.empty((0,8),np.uint8) for _ in range(len(frames)))
                                witness.append(strip[:,:224],image[566:694,528:752])
                    if solo is not None and solo.enabled:
                        if not needs_probe(scanner,solo):solo.stop()
                        else:solo.append(image[566:694,528:752])
                    frames.append(image)
                    idx = len(frames)
                    if idx%max(1,round(target_fps*15))==0 and is_fc27_running():
                        raise InterruptedError("Game running")
                    if progress_cb and idx%100==0:
                        progress_cb("STREAM_HLS",10+int(4*idx/expected_frames),
                                    f"Streaming match ({idx}/{expected_frames} frames)")
                code = proc.wait(timeout=15)
            finally:
                if proc.poll() is None:
                    proc.kill()
        if code and not frames and radar_pairs and interleaved:
            frames.close()
            if wav_file:wav_file.unlink(missing_ok=True)
            return stream_hls_slice_to_memory(hls_url,start_s,duration_s,target_fps,width,height,
                                              extract_audio,progress_cb,track_symbols,radar_pairs,False,native_height)
        if code and not frames and extract_audio:
            frames.close()
            wav_file.unlink(missing_ok=True)
            return stream_hls_slice_to_memory(hls_url,start_s,duration_s,target_fps,width,height,False,progress_cb,track_symbols,radar_pairs,interleaved,native_height)
        if code and len(frames)<expected_frames*.9:
            raise OSError("Short FFmpeg stream")
    except BaseException:
        frames.close()
        if wav_file:
            wav_file.unlink(missing_ok=True)
        raise
    indices = range(len(frames))
    audio_path = str(wav_file) if wav_file else None
    symbols=scanner.finish() if scanner is not None else None
    if solo is not None and not symbols.get('rows'):
        single=solo.finish(len(frames))
        if single:
            symbols['anonymous_shapes']=single
            symbols['shape_layout']=solo.layout
            symbols['layout_votes']=solo.votes
            if solo.layout_error:symbols['layout_error']=solo.layout_error
            if len(solo.extra)==len(single):symbols['fade_shapes']=solo.extra
            if solo.aux_error:symbols['fade_error']=solo.aux_error
        elif solo.error:symbols['shape_error']=solo.error
    if solo is not None and symbols.get('rows') and not scanner.triangles:
        from .red_layout import attach
        attach(symbols,solo,len(frames))
    if paired is not None and symbols.get('rows') and not scanner.triangles:
        rows=paired.finish()
        if len(rows)==2*len(frames):
            symbols['paired']=rows
            batches=getattr(paired,'colour_batches',())
            if batches and sum(len(batch) for batch in batches)==len(frames):
                symbols['colour_peaks']=np.concatenate(batches)
            if witness is not None:
                checked=witness.finish(len(frames))
                if checked is not None:symbols['interleaved' if interleaved else 'witness']=checked
                elif witness.error:symbols['witness_error']=witness.error
        elif paired.error:symbols['paired_error']=paired.error
    if symbols and symbols.get('red_shapes'):
        from .red_layout import apply
        apply(symbols)
    return {
        "frames": frames,
        "indices": indices,
        "eff_fps": target_fps,
        "audio_16k_path": audio_path,
        "stream_mode": "hls_pipe",
        "symbols": symbols,
    }


def download_clipped_temp_fallback(
    vod_url: str,
    start_s: int,
    duration_s: int,
) -> Path:
    """Automatic fallback if direct HLS pipe drops: downloads ONLY the match slice into %TEMP% for guaranteed unlink()."""
    tmp_dir = Path(tempfile.gettempdir()) / "siege_vod_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = tmp_dir / f"tmp_slice_{int(time.time() * 1000)}.mp4"
    end_s = max(start_s + 60, start_s + duration_s)
    section = f"*{start_s}-{end_s}"

    cmd = [
        "yt-dlp",
        "--no-warnings",
        "--quiet",
        "-f", "best[height<=720]/best",
        "--download-sections", section,
        "--force-keyframes-at-cuts",
        "-o", str(out_mp4),
        vod_url,
    ]
    try:
        subprocess.run(cmd,creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                       timeout=300,check=True)
        if not out_mp4.exists() or out_mp4.stat().st_size < 50_000:
            raise RuntimeError("Temp fallback download failed")
    except BaseException:
        out_mp4.unlink(missing_ok=True)
        Path(str(out_mp4)+".part").unlink(missing_ok=True)
        raise
    return out_mp4
