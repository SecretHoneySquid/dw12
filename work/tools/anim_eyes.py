# The face as the game shows it, for anim_gif.py (2026-11-19, agent O): an added species' eyes are not in its
# animations but copied over its face by game code (G15, g15_sleep_eyes_patch_sources.py, anim.c): the open eyes on
# every slot's start (startAnimation), half closed / closed on the sleep's (0x09) and the faint's (0x2B) frames
# (tickAnimation). A render of the plain texture (the TIM) showed SaberLeomon's sleep with open eyes although the game
# closes them (his frames live in the model file). paint() puts the face of a clip's tick into anim_sheet.Model.tex,
# from the build JSON's "sleep_eyes" record (texture or model-file frames) and the same tick rules the game code uses
# (species_eyes.sleep_ticks / faint_ticks). A species without a record keeps its texture as it is. Only slots of the
# model's own MMD are recognised (a frames-file clip shows the open eyes, as its slot's start would).
#   import anim_eyes; anim_eyes.paint(model, species_dir, blob, tick)   before rendering that tick
# Before / after GIFs of the eye code itself: env ANIM_EYES_RULES="DIR=RULES;..." gives a species folder (the parent
# of <STEM>, as anim_gif's --compare DIR) other rules: "none" (the plain texture, as anim_gif drew before 2026-11-19),
# "sleep" (G15 as of 2026-11-18: the faint kept the eyes open). Default "sleep,faint": the game now.
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dw1_anim as A  # noqa: E402
import species_eyes as E  # noqa: E402
import tim as T  # noqa: E402

STATES = ("open", "half", "closed")
_faces = {}


class Face:
    def __init__(self, model, d, info, meta):
        stem = model.stem
        tim, _ = T.Tim.parse((d / f"{stem}.TIM").read_bytes(), 0)
        self.idx = np.frombuffer(tim.indices(), np.uint8).reshape(tim.height, tim.width_px)
        self.pal = {row: np.array([c[:3] for c in tim.palette(row)], np.uint8) for row in model.tex}
        self.info, self.meta, self.model = info, meta, model
        self.half = all("half" in p for p in info["pieces"])
        data = (d / f"{stem}.MMD").read_bytes()
        block = E.frames_block(data)[1] if info["store"] == "mmd" else None
        self.frames = []   # per piece: (x, y, {state: (h, w) indices})
        for p in info["pieces"]:
            x, y, w, h = p["dst"]
            fr = {}
            for n in STATES:
                if n not in p:
                    continue
                if block is not None:   # 4-bit rows, low nibble first (species_eyes.pack_rows)
                    raw = np.frombuffer(block, np.uint8, w * h // 2, 16 + p[n]).reshape(h, w // 2)
                    b = np.empty((h, w), np.uint8)
                    b[:, 0::2], b[:, 1::2] = raw & 15, raw >> 4
                else:
                    b = self.idx[p[n][1]:p[n][1] + h, p[n][0]:p[n][0] + w]
                fr[n] = b
            self.frames.append((x, y, fr))
        self.tex, self.plans = {}, {}

    def texture(self, state):
        """The model's textures (per CLUT row) with every face piece set to `state`'s frame."""
        if state not in self.tex:
            idx = self.idx.copy()
            for x, y, fr in self.frames:
                if state in fr:
                    idx[y:y + fr[state].shape[0], x:x + fr[state].shape[1]] = fr[state]
            self.tex[state] = {row: pal[idx] for row, pal in self.pal.items()}
        return self.tex[state]

    def plan(self, blob):
        """Per tick of the slot (0 = its first frame) the face state: open from startAnimation on, then the copies
        tickAnimation makes on the sleep's or the faint's frames (by its frame counter, so loops count right)."""
        key = id(blob)
        if key not in self.plans:
            mmd = self.model.mmd
            slots = [s for s, i in enumerate(mmd.anim.table) if i is not None and 0 <= i < len(mmd.anim.anims)
                     and mmd.anim.anims[i] is blob]
            fc = int.from_bytes(blob[:2], "little") & 0x7FFF
            copies = []
            if "sleep" in self.rules and E.SLEEP in slots:
                copies = E.sleep_ticks(fc, self.info.get("close"), self.info.get("flutter", True), self.half)
            elif "faint" in self.rules and E.FAINT in slots:
                copies = E.faint_ticks(mmd, self.meta, self.info["pieces"], self.half)
            states, state = ["open"], "open"
            if copies:
                _, tl = A.play(blob, self.model.n, ticks=fc + 1, return_timeline=True)
                states = []
                for f in tl:
                    state = next((s for g, s in copies if g == f), state)
                    states.append(state)
            self.plans[key] = states
        return self.plans[key]


def paint(model, d, blob, t):
    """Sets model.tex to the face the game shows on tick t (0 = the slot's first frame; past the end: its last) of
    `blob`, played on `model` (anim_sheet.Model) of species dir `d`. No record: nothing changes."""
    d = Path(d)
    if str(d) not in _faces:
        meta = json.loads((d / f"{model.stem}.json").read_text(encoding="utf-8"))
        info = meta.get("sleep_eyes")
        rules = "sleep,faint"
        for item in filter(None, os.environ.get("ANIM_EYES_RULES", "").split(";")):
            where, _, what = item.rpartition("=")
            if Path(where).resolve() == d.resolve().parent:
                rules = what
        _faces[str(d)] = Face(model, d, info, meta) if info and rules != "none" else None
        if _faces[str(d)]:
            _faces[str(d)].rules = set(rules.split(","))
    face = _faces[str(d)]
    if face is None:
        return
    states = face.plan(blob)
    model.tex = face.texture(states[min(t, len(states) - 1)])
