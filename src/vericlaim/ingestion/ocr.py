"""OCR adapter (Phase 3).

Thin wrapper over tesseract (``vericlaim[ingestion]``). Returns raw text
plus a mean token confidence so downstream stages can route
low-confidence receipts to the reasoning model / human review instead
of guessing. Without tesseract installed it fails loudly with a clear
message — it never returns a fabricated confidence.
"""

from __future__ import annotations

from dataclasses import dataclass

from vericlaim.errors import ExtractionError


@dataclass
class OcrResult:
    text: str
    confidence: float  # 0.0 - 1.0, mean token confidence


class OcrEngine:
    def extract(self, image_path: str) -> OcrResult:
        try:
            import pytesseract
            from PIL import Image
        except ImportError as exc:
            raise ExtractionError(
                "OCR requires vericlaim[ingestion] (pytesseract + Pillow) and a tesseract binary."
            ) from exc
        data = pytesseract.image_to_data(
            Image.open(image_path), output_type=pytesseract.Output.DATAFRAME
        )
        confidences = [c for c in data["conf"].dropna() if c >= 0]
        text = pytesseract.image_to_string(Image.open(image_path))
        confidence = (sum(confidences) / len(confidences) / 100.0) if confidences else 0.0
        return OcrResult(text=text, confidence=confidence)
