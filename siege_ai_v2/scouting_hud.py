"""Registration for alternate FC 27 radar presentations.

The two-sided screen is the same size in game coordinates. On a tilted
display the nearest glyphs are larger. Measure the outlines on the source
grid, rectify their centres and keep the model's other peaks only once.
All output is numerical. No field position here identifies a player.
"""
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .perspective_radar import INVERSE, probe


BLUE = "blue_discs"
SLOPE = "tilted_white_discs"
MODES = (BLUE, SLOPE)


def crop(frame):
    """Project a 720p source back to the canonical 194 by 106 field."""
    return cv2.warpPerspective(frame[550:710,512:768], INVERSE, (224,128),
                               borderMode=cv2.BORDER_REPLICATE)


@lru_cache(maxsize=3)
def kernels(radius):
    y,x = np.mgrid[-5:6,-5:6]
    d = np.hypot(x,y)
    crown = np.clip(radius+1.6-d,0,1)*np.clip(d-radius+.5,0,1)
    core = np.clip(radius-.1-d,0,1)
    face = np.clip(radius+.5-d,0,1)
    sector = ((np.arctan2(y,x)+np.pi)*4/np.pi+.5).astype(int)%8

    def norm(a):
        return (a/a.sum()).astype(np.float32)

    centre = norm(core)
    ring = norm(crown)
    directional = np.stack([centre-norm(crown*(sector==k)) for k in range(8)])
    return centre-ring, np.float32(face-.48*crown), directional


BANDS = ((2.25,22,66),(2.65,66,103),(3.,103,138))
NMS = np.ones((5,5),np.uint8)
OFFSETS = np.mgrid[-5:6,-5:6]


def white_discs(image):
    """Match the light core, dark rim and isotropic contrast of a player disc.

    Faded spots must have contrast around the rim, not just along one axis
    as with a pitch line. The four corners of the HUD's goal areas produce
    stationary weak copies. They cannot qualify without a bright core.
    """
    if image.shape != (160,256,3) or image.dtype != np.uint8:
        raise ValueError("unexpected tilted HUD dimensions")
    raw = image.astype(np.float32)
    b,g,r = np.moveaxis(raw,-1,0)
    gray = (b+r+2*g)*.25
    contrast = np.zeros_like(gray)
    correlation = np.zeros_like(gray)
    for radius,lo,hi in BANDS:
        ring,model,_ = kernels(radius)
        portion = gray[lo-5:hi+5]
        contrast[lo:hi,5:-5] = cv2.filter2D(portion,-1,ring)[5:-5,5:-5]
        correlation[lo:hi,5:-5] = cv2.matchTemplate(portion,model,cv2.TM_CCOEFF_NORMED)
    score = correlation*np.clip(contrast/13,0,1)
    y,x = np.where((score==cv2.dilate(score,NMS)) & (score>.52) & (contrast>10))
    if not len(y):
        return np.empty((0,13),np.uint8)
    patches = raw[y[:,None,None]+OFFSETS[0],x[:,None,None]+OFFSETS[1]]
    cells = patches.mean(-1)
    rgb = np.zeros((len(y),3))
    surround = np.zeros((len(y),8))
    for radius,lo,hi in BANDS:
        mask = (y>=lo) & (y<hi)
        if not mask.any():
            continue
        ring,_,directional = kernels(radius)
        rgb[mask] = np.einsum("byxc,yx->bc",patches[mask],ring)
        surround[mask] = np.einsum("byx,syx->bs",cells[mask],directional)
    lum = patches[:,4:7,4:7].mean((1,2)).min(1)
    radial = np.sort(surround,axis=1)
    xy = cv2.perspectiveTransform(np.stack([x,y],-1)[None].astype(np.float32),INVERSE)[0]
    rho = correlation[y,x]
    d = contrast[y,x]
    x,y = xy.T
    low,high = rgb.min(1),rgb.max(1)
    strong = (rho>=.53) & (low>=85) & (low>.75*high) & (lum>188) & (radial[:,1]>=26)
    corner = (abs(abs(x-111)-84.5)<2.8) & (abs(abs(y-64)-20.5)<2.8)
    weak = ((rho>=.63) & (low>=16) & (low>=high*.73) & (radial[:,1]>=.47*d)
            & (radial[:,1]>=9) & (radial[:,0]>=-.15*d) & ~corner)
    keep = (strong|weak) & (x>=12) & (x<=210) & (y>=9) & (y<=119)
    # This byte is a ranking score for the temporal matcher, not a probability.
    rank = np.clip(145+260*(rho-.55)+.65*(d-25)+25*(low/np.maximum(high,1)-.75),115,254)
    rank[strong] = np.maximum(228,rank[strong])
    out = np.zeros((int(keep.sum()),13),np.uint8)
    out[:,:2] = np.rint(xy[keep]).astype(np.uint8)
    out[:,3] = rank[keep].round().astype(np.uint8)
    out[:,10:] = np.clip(128+rgb[keep],0,255).astype(np.uint8)
    return out[np.argsort(-out[:,3].astype(int),kind="stable")[:56]]


def assign_discs(row, discs, *, include=True):
    """Remove competing triangle/ball claims near a measured opponent."""
    own = row[row[:,3]<np.maximum(row[:,2],row[:,4])]
    if len(own) and len(discs):
        dist = ((own[:,None,:2].astype(float)-discs[None,:,:2])**2).sum(-1)
        own = own[dist.min(1)>3.4**2]
    own = own.copy()
    own[:,3] = 0
    out = np.concatenate((discs,own)) if include else own
    rank = np.argsort(-out[:,2:5].max(1).astype(int),kind="stable")
    return out[rank[:56]]


def blue_vote(row):
    """Select the blue opponent palette only on coherent simultaneous lineups."""
    other = row[row[:,3]>=215]
    if not 7<=len(other)<=11 or not 5<=np.sum(row[:,2]>=190)<=12:
        return False
    b,g,r = other[:,10:].astype(int).T
    return bool(((b-g>6)&(b-r>8)).mean()>=.8 and np.ptp(other[:,0])>=24)


def confirmed(rows, live, mode):
    if mode not in MODES or len(rows)!=len(live):
        return False
    good = set()
    signatures = set()
    for i,(r,on) in enumerate(zip(rows,live)):
        if not on:
            continue
        dots = r[r[:,3]>=215]
        if mode == BLUE:
            if not blue_vote(r):
                continue
        elif (not 7<=len(dots)<=11 or not 5<=np.sum(r[:,2]>=190)<=14
              or np.sum(dots[:,10:].min(1)>=208)<6 or np.ptp(dots[:,0])<24):
            continue
        good.add(i)
        signatures.add(tuple(sorted(map(tuple,dots[:,:2].tolist()))))
    return len(good)>=60 and len(signatures)>=30 and len({i//120 for i in good})>=3


def read(frames, live, guard):
    """Fallback only. Reject clear-looking but temporally static menus."""
    import torch
    from .temporal_radar import TemporalRadar
    from .pair_shapes import infer
    mode = SLOPE if probe(frames,live) else BLUE
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<512*1024**2:
        raise ValueError("GPU unavailable for radar")
    net = TemporalRadar().to("cuda",memory_format=torch.channels_last).eval()
    weights = Path(__file__).with_name("models")/"pair-triangles-v1.pt"
    net.load_state_dict(torch.load(weights,weights_only=True,map_location="cpu"))
    rows = []
    n = len(frames)
    if n!=len(live):
        raise ValueError("different layout clock")
    for a in range(0,n,96):
        guard()
        b = min(a+96,n)
        images = [frames[min(n-1,max(0,t))] for t in range(a-1,b+1)]
        tiles = [crop(f) if mode==SLOPE else f[566:694,528:752].copy() for f in images]
        block = infer(net,tiles,guard)[1:-1]
        if mode==SLOPE:
            block = [assign_discs(r, white_discs(f[550:710,512:768]))
                     for r,f in zip(block, images[1:-1])]
        rows.extend(block)
    if confirmed(rows,live,mode):
        return mode, rows
    return None, None
