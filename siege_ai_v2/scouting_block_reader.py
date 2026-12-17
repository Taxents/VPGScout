"""An ordered reader shared by resumable imports and continuous camera capture.

Only numerical detections leave a block. The two-frame overlap belongs to the
temporal radar model. Scoreboard, names and control panels see each image once.
"""
import cv2
from .scouting_name_scan import guard
from .scouting_controller_scan import frame_marks
from .pitch_cues import cues
from .recovery_ctc import read
from .recovery_screen import Capture as Screen
from .scouting_instruments import Capture as Instruments
from .scouting_hud import SLOPE,crop as corrected_hud,white_discs,assign_discs
from .scouting_caption import recognize,targets
from .scouting_caption_store import colours
from .source_alignment import head


def bounds(start, end, total, temporal):
    return (max(0,start-2), min(total,end+2)) if temporal else (start,end)


class Reader:
    def __init__(self, meta, table, weights):
        from rapidocr_onnxruntime import RapidOCR
        from .recovery_radar import model
        guard()
        self.meta = meta
        self.table = table
        self.slanted = (meta.get("source_screen") or {}).get("hud_adapter") == SLOPE
        self.net = model(weights) if weights else None
        self.ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1, use_angle_cls=False)
        self.viewer = Screen()
        self.panel = Instruments()

    def block(self, rows, start, end, frames):
        from .recovery_radar import infer
        guard()
        if len(rows) != (end-start)*5:
            raise ValueError("incomplete body window")
        total = len(self.meta["frames"])//6*6
        left,right = bounds(start,end,total,self.net is not None)
        repair = head(self.meta,start,rows)
        if repair:
            rows = repair + rows[len(repair):]
        pitch,marks,samples,palette,hud,discs = {},[],[],[],[],[]
        self.viewer.banners = {}
        self.viewer.menus = []

        def images():
            for t,frame in zip(range(left,right),frames,strict=True):
                if t%24 == 0:
                    guard()
                if self.net is not None:
                    hud.append(corrected_hud(frame) if self.slanted else frame[566:694,528:752].copy())
                if not start<=t<end:
                    continue
                if self.slanted and self.net is not None:
                    discs.append(white_discs(frame[550:710,512:768]))
                self.viewer.observe(t,frame)
                reduced = cv2.resize(frame,(960,540),interpolation=cv2.INTER_AREA)
                if signals := cues(reduced):
                    pitch[t] = signals
                found = list(frame_marks(rows,t-start,t,reduced))
                marks.extend(found)
                self.panel.observe(t,frame,found)
                samples.extend(targets(frame,found,self.panel.items[-1].get("stars",())))
                palette.extend(colours(frame,found))
                yield frame

        focus = read(images(),self.ocr,start,self.table,guard)
        captions = recognize(samples,self.ocr,self.table,guard)
        radar = []
        if self.net is not None:
            hud = [hud[0]]*(2-(start-left))+hud+[hud[-1]]*(2-(right-end))
            for offset in range(0,end-start,24):
                guard()
                for a in infer(self.net,hud[offset:offset+28]):
                    # The annular detector already voted in the primary pass.
                    if self.slanted:
                        a = assign_discs(a,discs[len(radar)],include=False)
                    radar.append(a.tolist())
            if len(radar) != end-start:
                raise ValueError("HUD sample count changed")
        block = dict(pitch=pitch,focus=focus,marks=marks,radar=radar,screen=self.viewer.export(),
                     repair=repair,panel=self.panel.finish(self.ocr))
        return block,captions,palette
