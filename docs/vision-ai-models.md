# VISION AI: models and licences

All inference runs locally with ONNX Runtime. Models are downloaded once with
`python -m vision_ai models download` from the official release pages below, checked against the SHA-256
hashes pinned in `vision_ai/models.py`, and recorded in `models/manifest.json`. At run time they are only
loaded from disk.

| Model | Task | Licence | Source | Input |
|---|---|---|---|---|
| `yolox-nano` (default) | Vehicle detection | Apache-2.0 | [Megvii-BaseDetection/YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) release 0.1.1rc0, COCO-trained | 416×416 |
| `yolox-tiny` | Vehicle detection, more accurate, about 5× the compute | Apache-2.0 | same | 416×416 |
| `yolo-v9-t-384-plate` | Licence plate detection | MIT | [ankandrew/open-image-models](https://github.com/ankandrew/open-image-models) | 384×384 |
| `cct-xs-v2-global` | Plate OCR, smaller and faster, much less accurate on TN plates | MIT | [ankandrew/fast-plate-ocr](https://github.com/ankandrew/fast-plate-ocr) | plate crop |
| `cct-s-v2-global` (default) | Plate OCR, larger | MIT | same | plate crop |

`fast_alpr` (this repository's base, MIT) is kept unchanged.

Every event stores the exact model set used, for example
`yolox-nano@c789161e;yolo-v9-t-384-plate@888397b9;cct-s-v2-global@<hash>;rules=in-v2`, so results can be
compared after a model change.

## What the models can and cannot do

- **Vehicle classes.** YOLOX is trained on COCO, which has *car, motorcycle, bus, truck, bicycle*. It has no
  *scooter, van* or *auto-rickshaw* class: scooters are reported as motorcycle, vans as car or truck, and
  auto-rickshaws as whatever COCO class they resemble (often car or motorcycle). The dashboard and database
  already accept `scooter`, `van` and `auto_rickshaw` so reviewers can set them, and a custom model can add
  them later (Phase 2).
- **Indian plates.** The OCR models' published training regions do not list India. On the one non-Indian
  sample image in this repository the reading is correct; accuracy on Indian plates at the gate is **not
  measured yet**. VISION AI adds Indian rules on top (state codes, BH series, look-alike repair such as
  O↔0 in positions where only a digit is allowed) and never auto-accepts a plate that does not match an
  Indian format (configurable).
- **Two-row plates** (common on two-wheelers) are tried both as one image and split into two rows; the
  better-scoring reading is used. **Dark plates** are also tried with contrast enhancement. Neither path has
  been verified on real gate footage yet.
- No perspective correction is applied; steep camera angles reduce accuracy.

## Improving accuracy later (without training on unverified data)

Only readings a person confirmed or corrected are safe training labels. Export them with

```powershell
python -m vision_ai export-verified --out data\training-export
```

which writes the plate crops, `labels.csv` and a `manifest.json` with SHA-256 hashes. Auto-accepted
readings are excluded unless you pass `--include-auto`, because nobody checked them. Fine-tuning with
`fast-plate-ocr` is a Phase 2 task.

## Measuring accuracy

See [testing and evaluation](vision-ai-testing.md#measuring-accuracy-on-gate-footage).
