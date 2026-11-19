"""Lazy, optional local IndicXlit word inference for Kannada."""
import logging
import re
import unicodedata
from functools import lru_cache
from threading import Lock

logger = logging.getLogger(__name__)
_lock = Lock()


@lru_cache(maxsize=2)
def _engine(to_native):
    try:
        from ai4bharat.transliteration import XlitEngine

        return XlitEngine(beam_width=4, rescore=False, src_script_type='roman' if to_native else 'indic')
    except Exception as error:
        logger.warning('IndicXlit initialization failed (%s).', type(error).__name__)
        return None


@lru_cache(maxsize=4096)
def predict_word(word, to_native):
    with _lock:
        engine = _engine(to_native)
        if engine is None:
            return None
        try:
            candidates = engine.translit_word(word, lang_code='kn', topk=1)
            if not candidates:
                return None
            result = unicodedata.normalize('NFC', candidates[0])
        except Exception as error:
            logger.warning('IndicXlit inference failed (%s).', type(error).__name__)
            return None
    pattern = r'[\u0C80-\u0CFF]+' if to_native else r'[a-zA-Z]+'
    return result if re.fullmatch(pattern, result) else None
