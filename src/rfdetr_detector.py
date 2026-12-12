from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from rfdetr import RFDETRXLarge


@dataclass(frozen=True, slots=True)
class Detection:
    label: str
    confidence: float
    # Pixel coordinates in the original image: left, top, right, bottom.
    box: tuple[float, float, float, float]


class RFDetrDetector:
    """Detect people and motorcycles using a locally cached XL checkpoint."""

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
            threshold=0.25,
            include_source_image=False,
        )

        detections = []
        for index, box in enumerate(result.xyxy):
            label = str(result.data["class_name"][index])
            if label in ("person", "motorcycle"):
                left, top, right, bottom = map(float, box)
                detections.append(
                    Detection(
                        label=label,
                        confidence=float(result.confidence[index]),
                        box=(left, top, right, bottom),
                    )
                )
        return detections
