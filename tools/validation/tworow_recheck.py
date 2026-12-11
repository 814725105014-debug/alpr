"""Re-measure plate conditions with the engine's crop and the new extended two-row read (cct-s)."""
import json, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from plates_eval import CONDITIONS, scene
from common import random_tn_plate
from vision_ai.config import Settings
from vision_ai.detectors import load_models
from vision_ai.engine import _extended_plate_crop
from vision_ai.evaluation import cer
from vision_ai.imaging import crop
s = Settings(); b = load_models(s.detection, s.ocr, Path(__file__).resolve().parents[2] / "models")
print("ocr model:", b.reader.name)
rng = random.Random(2026); plates = [random_tn_plate(rng) for _ in range(30)]
out = {}
for name in ("two_row_clean", "two_row_low_light", "two_row_45px", "clean_88px", "distance_60px", "angle_25deg"):
    cond = CONDITIONS[name]; ex = 0; cers = []; hiwrong = 0; modes = {}
    for i, truth in enumerate(plates):
        img = scene(truth, cond, i); d = b.plate.predict(img)
        if not d: cers.append(1.0); continue
        p = max(d, key=lambda x: x.confidence)
        r = b.reader.read(crop(img, p.box, 0.04, 0.08), det_conf=p.confidence, extended_img=_extended_plate_crop(img, p.box))
        txt = r.corrected if r else ""
        ex += txt == truth; cers.append(cer(truth, txt))
        if r: modes[r.mode] = modes.get(r.mode, 0) + 1
        hiwrong += bool(r and txt != truth and r.valid and r.confidence >= 0.8)
    out[name] = dict(exact=round(ex / 30, 3), cer=round(sum(cers) / 30, 3), hi_conf_wrong=hiwrong, modes=modes)
    print(f"{name:20} exact {ex/30:.2f} cer {sum(cers)/30:.2f} hi-conf-wrong {hiwrong} modes {modes}")
json.dump(out, open("tworow_recheck.json", "w"), indent=1)
