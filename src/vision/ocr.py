from collections import OrderedDict
import contextlib
import io
import logging
import threading
from typing import List, Optional, Tuple
from PIL import Image

logger = logging.getLogger(__name__)


class VisionOCR:
    """
    Hardware-accelerated text recognition powered by Apple's native Vision framework.
    Downscales oversized screenshots to 720px max width, uses fast JPEG encoding,
    and caches per-image observations so multiple detectors share a single OCR pass.
    """

    MAX_OCR_WIDTH = 720
    CACHE_CAPACITY = 6
    _VISION_LOCK = threading.Lock()

    def __init__(self, recognition_level: str = "accurate"):
        self.recognition_level = recognition_level
        self._has_vision = False
        self._foundation = None
        self._objc = None
        self._cache_lock = threading.Lock()
        self._obs_cache: OrderedDict[
            Tuple[int, Tuple[int, int], str],
            Tuple[Image.Image, List[Tuple[str, float, float, float, float]]],
        ] = OrderedDict()
        try:
            import Vision
            import Quartz
            self._vision = Vision
            self._quartz = Quartz
            try:
                import Foundation
                self._foundation = Foundation
            except ImportError:
                self._foundation = None
            try:
                import objc
                self._objc = objc
            except ImportError:
                self._objc = None
            self._has_vision = True
        except ImportError:
            logger.warning("Apple Vision framework not available. OCR will run in fallback mode.")

    def _build_request(self):
        request = self._vision.VNRecognizeTextRequest.alloc().init()
        if hasattr(request, "setUsesCPUOnly_"):
            # Avoid macOS ANE/Metal XPC semaphore deadlocks when invoked from background threads
            request.setUsesCPUOnly_(True)
        if self.recognition_level == "fast":
            request.setRecognitionLevel_(self._vision.VNRequestTextRecognitionLevelFast)
            request.setUsesLanguageCorrection_(False)
        else:
            request.setRecognitionLevel_(self._vision.VNRequestTextRecognitionLevelAccurate)
            request.setUsesLanguageCorrection_(True)
            if hasattr(request, "setAutomaticallyDetectsLanguage_"):
                request.setAutomaticallyDetectsLanguage_(True)
            if hasattr(request, "setRecognitionLanguages_"):
                request.setRecognitionLanguages_(["en-US", "ru-RU", "uk-UA", "de-DE", "fr-FR", "es-ES"])
        return request

    def _make_data_provider(self, img_data: bytes):
        if self._foundation is not None and hasattr(self._quartz, "CGDataProviderCreateWithCFData"):
            ns_data = self._foundation.NSData.dataWithBytes_length_(img_data, len(img_data))
            return self._quartz.CGDataProviderCreateWithCFData(ns_data)
        return self._quartz.CGDataProviderCreateWithData(None, img_data, len(img_data), None)

    def _prepare_cgimage(self, image: Image.Image):
        """Downscales wide screenshots to <= 720px and encodes as JPEG for fast Vision ingestion."""
        target = image
        w, h = target.size
        if w > self.MAX_OCR_WIDTH:
            new_h = max(1, int(round(h * (self.MAX_OCR_WIDTH / float(w)))))
            target = target.resize((self.MAX_OCR_WIDTH, new_h), Image.Resampling.BILINEAR)

        if target.mode != "RGB":
            target = target.convert("RGB")

        if hasattr(self._quartz, "CGImageCreateWithJPEGDataProvider"):
            buf = io.BytesIO()
            target.save(buf, format="JPEG", quality=88)
            img_data = buf.getvalue()
            dp = self._make_data_provider(img_data)
            cg_image = self._quartz.CGImageCreateWithJPEGDataProvider(
                dp, None, False, self._quartz.kCGRenderingIntentDefault
            )
            if cg_image:
                return cg_image

        buf = io.BytesIO()
        target.save(buf, format="PNG")
        img_data = buf.getvalue()
        dp = self._make_data_provider(img_data)
        return self._quartz.CGImageCreateWithPNGDataProvider(
            dp, None, False, self._quartz.kCGRenderingIntentDefault
        )

    def _autorelease_ctx(self):
        if self._objc is not None and hasattr(self._objc, "autorelease_pool"):
            return self._objc.autorelease_pool()
        return contextlib.nullcontext()

    def _run_vision_observations(self, image: Image.Image) -> List[Tuple[str, float, float, float, float]]:
        """Serialized, autorelease-pooled Vision OCR call returning pure Python observation tuples."""
        with self._VISION_LOCK:
            with self._autorelease_ctx():
                cg_image = self._prepare_cgimage(image)
                if not cg_image:
                    return []

                request = self._build_request()
                handler = self._vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg_image, None)
                success, error = handler.performRequests_error_([request], None)
                if not success:
                    logger.debug(f"Vision OCR request failed: {error}")
                    return []

                observations: List[Tuple[str, float, float, float, float]] = []
                for obs in (request.results() or []):
                    top = obs.topCandidates_(1)
                    if top and len(top) > 0:
                        text = str(top[0].string()).strip()
                        bb = obs.boundingBox()
                        top_y = 1.0 - (bb.origin.y + bb.size.height)
                        cx = float(bb.origin.x + bb.size.width / 2.0)
                        cy = float(top_y + bb.size.height / 2.0)
                        observations.append((text, cx, cy, float(bb.size.width), float(bb.size.height)))
                return observations

    def _get_cached_observations(self, image: Image.Image) -> Optional[List[Tuple[str, float, float, float, float]]]:
        key = (id(image), image.size, self.recognition_level)
        with self._cache_lock:
            entry = self._obs_cache.get(key)
            if entry is not None and entry[0] is image:
                self._obs_cache.move_to_end(key)
                return list(entry[1])
        return None

    def _store_cached_observations(
        self, image: Image.Image, observations: List[Tuple[str, float, float, float, float]]
    ):
        key = (id(image), image.size, self.recognition_level)
        with self._cache_lock:
            self._obs_cache[key] = (image, list(observations))
            self._obs_cache.move_to_end(key)
            while len(self._obs_cache) > self.CACHE_CAPACITY:
                self._obs_cache.popitem(last=False)

    def extract_text(self, image: Image.Image, crop_box: Optional[Tuple[int, int, int, int]] = None) -> str:
        """
        Extracts all recognized text from image or specified crop_box (left, top, right, bottom).
        Full-image calls share the per-image observation cache.
        """
        if not self._has_vision or image is None:
            return ""

        if crop_box is None:
            obs = self.extract_observations(image)
            return " ".join(t for t, *_ in obs)

        target_img = image.crop(crop_box)
        try:
            obs = self._run_vision_observations(target_img)
            return " ".join(t for t, *_ in obs)
        except Exception as e:
            logger.debug(f"Error during Vision OCR extraction: {e}")
            return ""

    def extract_observations(self, image: Image.Image) -> List[Tuple[str, float, float, float, float]]:
        """
        Extracts recognized text elements with normalized bounding boxes:
        Returns list of (text, center_x, center_y, width, height) with origin (0, 0) at top-left.
        """
        if not self._has_vision or image is None:
            return []

        cached = self._get_cached_observations(image)
        if cached is not None:
            return cached

        try:
            observations = self._run_vision_observations(image)
            self._store_cached_observations(image, observations)
            return observations
        except Exception as e:
            logger.debug(f"Error during Vision OCR extract_observations: {e}")
            return []

    def extract_caption_and_tags(self, image: Image.Image) -> str:
        """
        Extracts the lower region of the TikTok screen where username,
        captions, photo titles, and hashtags are displayed.
        """
        w, h = image.size
        box = (0, int(h * 0.55), int(w * 0.90), int(h * 0.94))
        return self.extract_text(image, crop_box=box)

    def extract_full_content(self, image: Image.Image) -> Tuple[str, str]:
        """
        Extracts both caption area text and overall on-screen text (including video stickers,
        titles, subtitles, and search pills).
        Returns (caption_text, full_screen_text).
        """
        caption_text = self.extract_caption_and_tags(image)
        full_text = self.extract_text(image)
        return caption_text, full_text

    def extract_header_text(self, image: Image.Image) -> str:
        """
        Extracts the top header region of the TikTok screen (Tabs: Following, Friends, For You).
        Reuses cached full-image observations so header + full-screen checks share one OCR pass.
        """
        if not self._has_vision or image is None:
            return ""
        obs = self.extract_observations(image)
        if self._get_cached_observations(image) is not None:
            return " ".join(t for t, _cx, cy, _bw, _bh in obs if cy <= 0.165)
        w, h = image.size
        box = (0, 0, w, int(h * 0.16))
        return self.extract_text(image, crop_box=box)
