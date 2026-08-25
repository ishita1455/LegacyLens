"""Language detection package."""

from analyzer.language_detection.detector import EXTENSION_MAP, detect_language

__all__ = ["detect_language", "EXTENSION_MAP"]
