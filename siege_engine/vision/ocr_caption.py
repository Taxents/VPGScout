"""Synthetic uppercase shirt text, rendered at the small broadcast pixel scale.

Generate artificial strings from local fonts. No player names, fixtures or
model predictions enter the generator. Match the collected caption margins,
glyph height, spacing and video blur before converting to the model canvas.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import string

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .ocr_corpus import sha, strip
from .ocr_gpu import ALPHABET, key
from .ocr_synth import fonts


def _alphabet(font, weight):
    bank = {}
    for symbol in ALPHABET + " -":
        width = round(font.getlength(symbol)) + 6
        canvas = Image.new("L", (width, 52))
        ImageDraw.Draw(canvas).text((3, 37), symbol, font=font, anchor="ls", fill=255,
                                    stroke_width=weight)
        source = np.asarray(canvas).copy()
        present = np.flatnonzero(source.any(0))
        if not len(present):
            bank[symbol] = source[:, :8]
        else:
            bank[symbol] = source[:, present[0]-1:present[-1]+2]
    return bank


def _word(rng):
    n = rng.randint(4, 12)
    digits = rng.choice([0, 0, 0, 1, 2, 2, 2, 3, 4])
    text = "".join(rng.choices(string.ascii_uppercase, k=max(3, n-digits)))
    if rng.random() < .24 and len(text) >= 5:
        k = rng.randint(2, len(text)-2)
        text = text[:k] + rng.choice([" ", " ", "_", "-"]) + text[k:]
    if digits:
        if rng.random() < .18:
            text += rng.choice([" ", "_", "-"])
        text += "".join(rng.choices(string.digits, k=digits))
    return text


def _plate(text, glyphs, rng, gen):
    spacing = np.zeros((52, rng.randint(0, 3)), np.uint8)
    parts = [piece for c in text for piece in (glyphs[c], spacing)]
    plane = np.concatenate(parts[:-1], axis=1)
    rows = np.flatnonzero(plane.any(1))
    top = max(int(rows[0])-rng.randint(0,2), 0)
    ink = plane[top:int(rows[-1])+rng.randint(1,4)]
    height = rng.choice((6,7,7,8,8,8,9,10))
    width = min(162, max(19, round(ink.shape[1] / ink.shape[0] * height * rng.uniform(.85,1.65))))
    sensor = cv2.resize(ink, (width, height), interpolation=cv2.INTER_AREA)
    border = cv2.copyMakeBorder(sensor,2,2,3,3,cv2.BORDER_CONSTANT,value=0)
    if rng.random() < .75:
        border = cv2.GaussianBlur(border,(3,3),rng.uniform(.24,.62))
    gain = rng.uniform(.75,1.35)
    background = rng.uniform(-12.,5.)
    noise = gen.normal(0., rng.uniform(1.,11.), border.shape)
    levels = np.clip(gain*border.astype(np.float32) + noise + background,0.,255.).astype(np.uint8)
    text = cv2.copyMakeBorder(255-levels,2,2,3,3,cv2.BORDER_CONSTANT,value=255)
    raw = cv2.resize(text,None,fx=4,fy=4,interpolation=cv2.INTER_CUBIC)
    return strip(raw)[:,:,0]


def create(out, *, count=32768, seed=52871):
    out = Path(out)
    if out.exists() or out.with_suffix(".json").exists():
        raise FileExistsError(out)
    if not 1 <= count <= 100_000:
        raise ValueError("Invalid caption count")
    cv2.setNumThreads(1)
    rng = random.Random(seed)
    gen = np.random.default_rng(seed)
    faces = fonts()
    alphabets = [_alphabet(font,weight) for font in faces for weight in (0,1)]
    images = np.empty((count,32,192), np.uint8)
    labels = []
    for i in range(count):
        raw = _word(rng)
        glyphs = alphabets[2*rng.randrange(len(faces)) + int(rng.random() < .18)]
        images[i] = _plate(raw,glyphs,rng,gen)
        labels.append(key(raw))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as file:
        np.savez(file, images=images, labels=np.asarray(labels, dtype="U16"))
    report = dict(schema=1, source="synthetic_uppercase", count=count, seed=seed, sha=sha(out),
                  stretch=[.85,1.65], fonts=[list(face.getname()) for face in faces],
                  generator=sha(Path(__file__)))
    with out.with_suffix(".json").open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2)
    print("Synthetic native captions",count,"fonts",len(faces),flush=True)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",type=Path,required=True)
    cli.add_argument("--count",type=int,default=32768)
    cli.add_argument("--seed",type=int,default=52871)
    create(**vars(cli.parse_args()))
