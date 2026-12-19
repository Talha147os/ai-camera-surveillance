from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from PIL import Image
from rfdetr import RFDETRXLarge


SUPPORTED_LABELS = frozenset({
    "person", "motorcycle", "car", "bicycle", "truck",
    "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe",
})


# Initial tuning values for the low-resolution preview.
MIN_CONFIDENCE = {label: 0.40 for label in SUPPORTED_LABELS}
MIN_CONFIDENCE.update(person=0.25, car=0.45, truck=0.45)
MIN_SIDE_PIXELS = 2
DUPLICATE_IOU = 0.70


@dataclass(frozen=True, slots=True)
class Detection:
    label: str
    confidence: float
    # Pixel coordinates in the original image: left, top, right, bottom.
    box: tuple[float, float, float, float]


def _iou(first, second):
    """Intersection area divided by union area for two valid boxes."""
    left, top, right, bottom = first
    x1, y1, x2, y2 = second
    width = max(0, min(right, x2) - max(left, x1))
    height = max(0, min(bottom, y2) - max(top, y1))
    overlap = width * height
    total = (right - left) * (bottom - top) + (x2 - x1) * (y2 - y1)
    return overlap / (total - overlap)


def _filter_detections(result, size) -> list[Detection]:
    width, height = size
    candidates = []
    for index, box in enumerate(result.xyxy):
        label = str(result.data["class_name"][index])
        if label not in MIN_CONFIDENCE:
            continue
        score = float(result.confidence[index])
        if not MIN_CONFIDENCE[label] <= score <= 1.0:
            continue
        if len(box) != 4 or not all(map(isfinite, box)):
            continue
        left, top, right, bottom = map(float, box)
        left, top = max(0.0, left), max(0.0, top)
        right, bottom = min(width, right), min(height, bottom)
        if right - left < MIN_SIDE_PIXELS or bottom - top < MIN_SIDE_PIXELS:
            continue
        candidates.append(Detection(label, score, (left, top, right, bottom)))

    # Suppress duplicate boxes before the tracker assigns temporary IDs.
    kept = []
    for hit in sorted(candidates, key=lambda item: item.confidence, reverse=True):
        if any(other.label == hit.label and _iou(hit.box, other.box) >= DUPLICATE_IOU
               for other in kept):
            continue
        kept.append(hit)
    return kept


class RFDetrDetector:
    """Detect selected people, vehicles and animals with the cached XL checkpoint."""

    def __init__(self, weights: Path, *, device: str = "mps") -> None:
        weights = weights.expanduser()
        if not weights.is_file():
            raise FileNotFoundError(f"RF-DETR XL checkpoint missing: {weights}")

        self._model = RFDETRXLarge(
            device=device,
            pretrain_weights=str(weights.resolve()),
            accept_platform_model_license=True,
        )

    def detect(self, image: Image.Image) -> list[Detection]:
        """Return detections for one frame in its original pixel coordinates."""
        if image.mode != "RGB":
            image = image.convert("RGB")

        result = self._model.predict(
            image,
            threshold=min(MIN_CONFIDENCE.values()),
            include_source_image=False,
        )

        return _filter_detections(result, image.size)
