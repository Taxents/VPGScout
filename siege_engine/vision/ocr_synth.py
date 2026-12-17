"""Reproducible, local synthetic nameplate dataset. Never uses user handles."""
from pathlib import Path
import random
import string
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from siege_ai_v2.gpu_bench import guard
from .ocr_gpu import key
from .ocr_examples import standard


def fonts():
    candidates = ("arialbd", "arial", "segoeuib", "segoeui", "bahnschrift",
                  "calibrib", "calibri", "tahomabd", "tahoma")
    result = []
    for name in candidates:
        try:
            result.append(ImageFont.truetype(name+".ttf", 32))
        except OSError:
            pass
    if not result:
        result = [ImageFont.truetype("DejaVuSans-Bold.ttf", 32)]
    return result


def create(count, seed, file):
    rng = random.Random(seed)
    gen = np.random.default_rng(seed)
    bank = fonts()
    images, labels = [], []
    letters = string.ascii_letters + string.digits + "_"
    started = time.monotonic()
    for i in range(count):
        if i % 750 == 0:
            guard()
        n = rng.randint(4,14)
        raw = "".join(rng.choices(letters,k=n))
        if rng.random() < .32:
            raw = raw.upper()
        elif rng.random() < .28:
            raw = raw.lower().capitalize()
        if rng.random() < .2:
            raw = raw[:-2] + rng.choice(["_","-",""]) + str(rng.randint(10,99))
        font = rng.choice(bank)
        px = Image.new("L", (640,56), 255)
        draw = ImageDraw.Draw(px)
        draw.text((5,34+rng.randint(-2,3)), raw, font=font, anchor="ls", fill=0,
                  stroke_width=1 if rng.random()<.12 else 0)
        width = min(638, int(font.getlength(raw)) + 11)
        # Render through broadcast resolution before the recognizer normalization.
        w = min(118, max(17, int(width * rng.uniform(.85,1.65) * .265)))
        a = cv2.resize(np.asarray(px)[:, :width], (w,15), interpolation=cv2.INTER_AREA)
        if rng.random() < .45:
            a = cv2.GaussianBlur(a, (3,3), rng.uniform(.21,.62))
        alpha = rng.uniform(.61,1.18)
        noise = gen.normal(0,rng.uniform(0,8), a.shape)
        a = np.clip(255-(255-a.astype(np.float32))*alpha+noise,0,255).astype(np.uint8)
        border = cv2.copyMakeBorder(a,0,1,4,4,cv2.BORDER_CONSTANT,value=255)
        images.append(standard(border))
        labels.append(key(raw))
        if i and i % 12000 == 0:
            print("rendered",i,"seconds",round(time.monotonic()-started,1),flush=True)
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("xb") as f:
        np.savez(f, images=np.array(images), labels=np.array(labels,dtype="U16"))
    print(count, "rendered", round(time.monotonic()-started,1), flush=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--count",type=int,default=64000)
    parser.add_argument("--seed",type=int,default=1379)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    create(args.count, args.seed, args.out)
