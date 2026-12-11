"""A. Plate recognition on rendered Tamil Nadu plates under controlled degradations (real models)."""

import json
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from common import (  # noqa: E402
    background, car_with_plate, gaussian_blur, glare, jpeg, low_light, motion_blur, paste,
    random_tn_plate, yaw,
)

from vision_ai.config import Settings  # noqa: E402
from vision_ai.detectors import PlateReader, load_models  # noqa: E402
from vision_ai.evaluation import cer  # noqa: E402
from vision_ai import models as reg  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 30
MODELS = Path(__file__).resolve().parents[2] / "models"

# plate width on the car sprite is 88 px at scale 1.0
CONDITIONS = {
    "clean_120px": dict(scale=1.36),
    "clean_88px": dict(scale=1.0),
    "distance_60px": dict(scale=0.68),
    "distance_45px": dict(scale=0.51),
    "distance_35px": dict(scale=0.40),
    "blur_s1.5": dict(scale=1.0, fx=lambda im, i: gaussian_blur(im, 1.5)),
    "blur_s3": dict(scale=1.0, fx=lambda im, i: gaussian_blur(im, 3.0)),
    "motion_blur_9px": dict(scale=1.0, fx=lambda im, i: motion_blur(im, 9)),
    "angle_25deg": dict(scale=1.0, fx=lambda im, i: yaw(im, 25)),
    "angle_45deg": dict(scale=1.0, fx=lambda im, i: yaw(im, 45)),
    "low_light_0.35": dict(scale=1.0, fx=lambda im, i: low_light(im, 0.35, 5, i)),
    "night_0.15_noisy": dict(scale=1.0, fx=lambda im, i: low_light(im, 0.15, 8, i)),
    "glare_+80": dict(scale=1.0, fx=lambda im, i: glare(im, 80)),
    "jpeg_q30": dict(scale=1.0, fx=lambda im, i: jpeg(im, 30)),
    "two_row_clean": dict(scale=1.0, two_row=True),
    "two_row_low_light": dict(scale=1.0, two_row=True, fx=lambda im, i: low_light(im, 0.35, 5, i)),
    "two_row_45px": dict(scale=0.51, two_row=True),
}


def scene(plate, cond, i):
    car = car_with_plate(plate, cond.get("two_row", False))
    canvas = background(seed=i)
    paste(canvas, car, 480, 300, cond["scale"])
    fx = cond.get("fx")
    return fx(canvas, i) if fx else canvas


def main():
    s = Settings()
    bundle = load_models(s.detection, s.ocr, MODELS)
    readers = {"cct-xs-v2-global": bundle.reader}
    s2 = Settings()
    s2.ocr.ocr_model = "cct-s-v2-global"
    paths = reg.resolve("cct-s-v2-global", MODELS)
    readers["cct-s-v2-global"] = PlateReader(paths["onnx"], paths["config"], name="cct-s-v2-global", providers=["CPUExecutionProvider"])
    rng = random.Random(2026)
    plates = [random_tn_plate(rng) for _ in range(N)]
    out = {}
    for name, cond in CONDITIONS.items():
        stats = {m: dict(n=0, detected=0, exact=0, exact_raw=0, cer=[], wrong_highconf=0, wrong=0,
                         conf_right=[], conf_wrong=[], ocr_ms=[]) for m in readers}
        det_ms = []
        examples = []
        for i, truth in enumerate(plates):
            img = scene(truth, cond, i)
            t0 = time.perf_counter()
            dets = bundle.plate.predict(img)
            det_ms.append((time.perf_counter() - t0) * 1000)
            best = max(dets, key=lambda d: d.confidence) if dets else None
            for m, reader in readers.items():
                st = stats[m]
                st["n"] += 1
                read = None
                if best is not None:
                    st["detected"] += 1
                    x1, y1, x2, y2 = best.box
                    t1 = time.perf_counter()
                    read = reader.read(img[y1:y2, x1:x2], det_conf=best.confidence)
                    st["ocr_ms"].append((time.perf_counter() - t1) * 1000)
                text = read.corrected if read else ""
                raw = read.normalized if read else ""
                ok = text == truth
                st["exact"] += ok
                st["exact_raw"] += raw == truth
                st["cer"].append(cer(text, truth))
                if read:
                    (st["conf_right"] if ok else st["conf_wrong"]).append(read.confidence)
                if not ok:
                    st["wrong"] += 1
                    if read and read.confidence >= s.recognition.accept_conf and read.valid:
                        st["wrong_highconf"] += 1
                    if m == "cct-xs-v2-global" and len(examples) < 4:
                        examples.append({"truth": truth, "read": text, "raw": read.raw if read else None,
                                         "mode": read.mode if read else None,
                                         "conf": round(read.confidence, 3) if read else None})
        res = {}
        for m, st in stats.items():
            n = st["n"]
            res[m] = {
                "n": n,
                "plate_detection_rate": round(st["detected"] / n, 3),
                "exact_accuracy": round(st["exact"] / n, 3),
                "exact_accuracy_without_repair": round(st["exact_raw"] / n, 3),
                "mean_cer": round(float(np.mean(st["cer"])), 3),
                "wrong_but_valid_and_conf>=0.8": st["wrong_highconf"],
                "mean_conf_right": round(float(np.mean(st["conf_right"])), 3) if st["conf_right"] else None,
                "mean_conf_wrong": round(float(np.mean(st["conf_wrong"])), 3) if st["conf_wrong"] else None,
                "ocr_ms_p50": round(float(np.median(st["ocr_ms"])), 1) if st["ocr_ms"] else None,
            }
        res["plate_detection_ms_p50"] = round(float(np.median(det_ms)), 1)
        res["examples_wrong_xs"] = examples
        out[name] = res
        xs, sm = res["cct-xs-v2-global"], res["cct-s-v2-global"]
        print(f"{name:20} det {xs['plate_detection_rate']:.2f}  xs exact {xs['exact_accuracy']:.2f} cer {xs['mean_cer']:.2f}"
              f" | s exact {sm['exact_accuracy']:.2f} cer {sm['mean_cer']:.2f}  hi-conf-wrong xs={xs['wrong_but_valid_and_conf>=0.8']} s={sm['wrong_but_valid_and_conf>=0.8']}",
              flush=True)
    Path("plates_result.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
