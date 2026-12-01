from fastapi import HTTPException
from app.core.languages import LANGUAGES, has_native, rule_pair, validate_language
"""
BhashaBridge — IndicTrans2 Translation Adapter
Adheres to Principle 3 (models must be replaceable).
Supports AI4Bharat IndicTrans2 distilled 320M model architecture with lazy-loading,
thread-safe circuit breaker, bounded LRU cache, and collision-free entity shielding.
"""

import os
import re
import logging
import threading
from contextlib import nullcontext
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple, Set
from app.services.base import BaseTranslationService
from app.services.transliteration.service import transliteration_service
from app.services.translation.translator import modular_translator
from app.core.config import settings
from app.services.translation.punctuation import finish_native_sentence
from app.services.translation.generation import generate_next_token_scores,GENERATION_SETTINGS,validate_native_output
from app.services.translation.model_snapshot import model_snapshot
from app.services.runtime import check_deadline
from app.services.text_entities import ENTITY_PATTERN, protected_entities, protected_values

logger = logging.getLogger(__name__)


class NoValidTranslation(ValueError):
    """Every generated candidate failed output validation."""


class IndicTrans2Adapter(BaseTranslationService):
    """
    Adapter for AI4Bharat IndicTrans2 multilingual translation model.
    Language tags:
      - Hindi: 'hin_Deva'
      - Marathi: 'mar_Deva'
    """

    LANG_TAG_MAP = {
        **{name: spec["flores"] for name, spec in LANGUAGES.items()}
    }

    # Common proper noun ambiguities where dictionary translation causes errors
    KNOWN_NAME_NOUN_AMBIGUITIES = {
        "आनंद", "अनंत", "कमल", "विकास", "विजय", "आकाश", "सूरज", "प्रिया", "पूजा", "आरती",
        "अमित", "रोहन", "स्नेहा", "राहुल", "दीपक", "नेहा", "संजय", "सचिन",
        "अंजली", "सुरेश", "रमेश", "कविता", "मनीष", "किरण", "अजय", "सुनीता", "प्रमोद", "सारिका"
    }

    # Stop words that should NOT be shielded even if following "माझे नाव" etc.
    NER_STOP_WORDS = {
        "नाव", "नांव", "नाम", "माझे", "माझं", "माझा", "माझी", "माझ",
        "मेरा", "मेरी", "मेरे", "मित्र", "दोस्त", "भाऊ", "बहीण", "भाई", "बहन"
    }

    # Extended anchor names pool
    ANCHOR_NAMES = [
        "रोहित", "सुरेश", "अमित", "पूजा", "प्रिया", "अनिल", "राहुल", "दीपक", "नेहा", "संजय",
        "विकास", "अंजली", "मनीष", "किरण", "अजय", "सुनीता", "प्रमोद", "सारिका", "नितिन", "शीतल",
        "मनोज", "विद्या", "राजेश", "सीमा", "सचिन", "अमृता", "प्रशांत", "स्वाती", "विक्रम", "कविता"
    ]

    def __init__(self, model_checkpoint: Optional[str] = None, cpu_dtype: str = 'float32', stream_weights: bool = False, allow_adapters: bool = True):
        if cpu_dtype not in ('float32','float16','bfloat16'):
            raise ValueError('Unsupported CPU inference dtype')
        self.cpu_dtype = cpu_dtype
        self.stream_weights = stream_weights
        self.allow_adapters = allow_adapters
        self.adapter_sha256 = None
        self.model_checkpoint = model_checkpoint or settings.INDICTRANS2_MODEL_CHECKPOINT
        self.tokenizer = None
        self.model = None
        self.processor = None
        self.is_loaded = False
        self._load_lock = threading.Lock()
        self._inference_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._load_failed = False
        self._load_attempted = False
        self.max_cache_size = 0 if settings.APP_ENV == "production" else settings.TRANSLATION_CACHE_MAX_SIZE
        self._translation_cache: OrderedDict[Tuple[str,str,str,str], Dict[str, Any]] = OrderedDict()

    def _lazy_load_model(self, force_retry: bool = False) -> bool:
        """
        Attempts to load IndicTrans2 weights with thread safety and a circuit breaker.
        Once an attempt fails, subsequent requests route directly to the modular fallback
        without repeating expensive model imports or network/disk checks unless explicit
        retry is requested.
        """
        if self.is_loaded and self.model is not None and self.tokenizer is not None and self.processor is not None:
            return True

        explicit_retry = force_retry or os.getenv("INDICTRANS2_RETRY_ON_FAILURE", "false").lower() == "true"
        if self._load_failed and not explicit_retry:
            return False

        use_mock = settings.USE_MOCK_MODELS or settings.TESTING
        if use_mock:
            self._load_failed = True
            return False

        with self._load_lock:
            check_deadline()
            if self.is_loaded and self.model is not None and self.tokenizer is not None and self.processor is not None:
                return True
            if self._load_failed and not explicit_retry:
                return False

            self._load_attempted = True
            try:
                snapshot, revision, local_options = model_snapshot(self.model_checkpoint)
                import torch
                from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
                try:
                    from IndicTransToolkit.processor import IndicProcessor
                except ImportError:
                    from app.services.translation.indic_processor import HindiMarathiProcessor as IndicProcessor
                logger.info("Attempting to load IndicTrans2 model")

                self.tokenizer = AutoTokenizer.from_pretrained(
                    snapshot,
                    trust_remote_code=True, **local_options,
                )
                device = "cuda" if torch.cuda.is_available() else "cpu"
                if device=='cpu' and self.stream_weights and not local_options:
                    from app.services.translation.low_memory import load_streamed
                    self.model=load_streamed(self.model_checkpoint,getattr(torch,self.cpu_dtype))
                else:
                    self.model = AutoModelForSeq2SeqLM.from_pretrained(
                        snapshot, trust_remote_code=True, **local_options,
                        **({"use_safetensors": True} if local_options else {}),
                        dtype=torch.float16 if device == "cuda" else getattr(torch,self.cpu_dtype), low_cpu_mem_usage=True)
                self.model.to(device)
                self.model.eval()
                decision=settings.INDICTRANS2_ADAPTER_DECISION if self.allow_adapters else None
                if decision:
                    adapter_load_started=False
                    try:
                        from app.services.translation.adapter_artifact import validated_artifact
                        from peft import PeftModel
                        path,digest=validated_artifact(decision,self.model_checkpoint,
                                                       revision or getattr(self.model.config,'_commit_hash',None))
                        adapter_load_started=True
                        self.model=PeftModel.from_pretrained(self.model,path,is_trainable=False)
                        self.model.eval(); self.adapter_sha256=digest
                        logger.info('Validated Bengali-Marathi adapter loaded (%s)',digest[:12])
                    except Exception as exc:
                        # PEFT can modify modules before an exception. Do not
                        # advertise a partially modified model as clean base weights.
                        if adapter_load_started: raise
                        logger.warning('Optional adapter unavailable (%s); using base weights',type(exc).__name__)
                self.processor = IndicProcessor(inference=True)
                self.is_loaded = True
                self._load_failed = False
                logger.info("IndicTrans2 model loaded successfully.")
                return True
            except Exception as e:
                logger.warning(
                    "IndicTrans2 load failed (%s). Circuit breaker active.",
                    e.__class__.__name__
                )
                self.is_loaded = False
                self._load_failed = True
                self.model = self.tokenizer = self.processor = None
                return False

    def _adapter_context(self, source_language, target_language):
        if self.adapter_sha256 and (source_language,target_language)!=('bengali','marathi'):
            return self.model.disable_adapter()
        return nullcontext()

    def translate_native_batch(self, texts, source_language, target_language):
        """Native-script neural inference for offline benchmarks (no memory overrides)."""
        import torch
        validate_language(source_language); validate_language(target_language)
        if source_language == target_language:
            raise ValueError("Choose distinct languages")
        if not texts:
            return []
        if not self._lazy_load_model():
            raise RuntimeError("IndicTrans2 is unavailable; benchmark fallback is forbidden")
        shielded = [self._shield_proper_names(t) if rule_pair(source_language, target_language) else (t, {}) for t in texts]
        with self._inference_lock, self._adapter_context(source_language,target_language):
            prepared = self.processor.preprocess_batch([t for t, _ in shielded], src_lang=self.LANG_TAG_MAP[source_language], tgt_lang=self.LANG_TAG_MAP[target_language])
            device = next(self.model.parameters()).device
            inputs = self.tokenizer(prepared, padding="longest", truncation=True, return_tensors="pt", return_attention_mask=True).to(device)
            with torch.inference_mode():
                generated = generate_next_token_scores(self.model,**inputs,**GENERATION_SETTINGS)
            decoded = self.tokenizer.batch_decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=True)
            outputs = self.processor.postprocess_batch(decoded, lang=self.LANG_TAG_MAP[target_language])
        results = []
        for output, (_, mapping), original in zip(outputs, shielded, texts):
            native = self._unshield_proper_names(output.strip(), mapping)
            if not native:
                raise ValueError("IndicTrans2 returned an empty translation")
            native=finish_native_sentence(validate_native_output(native, original))
            results.append(native)
        if len(results) != len(texts):
            raise ValueError("IndicTrans2 returned an incomplete batch")
        return results

    def _get_unique_anchor(self, idx: int, text: str, used_anchors: Set[str]) -> str:
        """Selects or generates a collision-free anchor name that does not exist in text."""
        if idx < len(self.ANCHOR_NAMES):
            cand = self.ANCHOR_NAMES[idx]
            if cand not in text and cand not in used_anchors:
                return cand
        # Generate collision-free unique placeholder
        counter = idx + 1
        while True:
            cand = f"नामधारक{counter}"
            if cand not in text and cand not in used_anchors:
                return cand
            counter += 1

    def _shield_proper_names(self, devanagari_text: str, original_raw_text: str = "") -> Tuple[str, Dict[str, str]]:
        """
        Shields proper nouns/names from being translated into literal dictionary nouns.
        Uses collision-free generated placeholders/anchors supporting unlimited names.
        """
        detected_names = set()

        # A demonstrative and possessive alone introduce ordinary nouns, too.
        # Only consider the next word a name in an explicit introduction.
        patterns = [
            r'(?:माझं|माझे|माझा|माझी)\s+(?:नाव|नांव)\s+([ऀ-ॿ]+)',
            r'(?:मेरा|मेरी|मेरे)\s+(?:नाम)\s+([ऀ-ॿ]+)',
            r'(?:नाव|नांव)\s+([ऀ-ॿ]+)',
            r'(?:नाम)\s+([ऀ-ॿ]+)',
            r'(?:हा|ही|हे)\s+(?:(?:माझा|माझी|माझे)\s+)?(?:मित्र|मैत्रीण|भाऊ|बहीण)\s+([ऀ-ॿ]+)\s+(?=आहे(?:त)?(?:[\s.!?।]|$))',
            r'(?:यह|ये)\s+(?:(?:मेरा|मेरी|मेरे)\s+)?(?:दोस्त|मित्र|भाई|बहन)\s+([ऀ-ॿ]+)\s+(?=है(?:ं)?(?:[\s.!?।]|$))'
        ]
        for p in patterns:
            for m in re.finditer(p, devanagari_text):
                w = m.group(1).strip()
                if w not in self.NER_STOP_WORDS:
                    detected_names.add(w)

        # 2. Check for known noun-name ambiguities
        for word in devanagari_text.split():
            clean_w = re.sub(r'[^ऀ-ॿ]', '', word)
            if clean_w in self.KNOWN_NAME_NOUN_AMBIGUITIES:
                detected_names.add(clean_w)

        # 3. Capitalized Roman tokens if input was Latin
        if original_raw_text:
            cap_tokens = [w for w in re.findall(r'\b[A-Z][a-z]+\b', original_raw_text)]
            for cap in cap_tokens:
                dev_word = transliteration_service.transliterate(cap.lower(), direction="latin_to_devanagari")
                if dev_word in devanagari_text:
                    detected_names.add(dev_word)

        shield_map: Dict[str, str] = {}
        shielded = devanagari_text
        used_anchors: Set[str] = set()

        # Sort names by length descending to shield compound names first
        for idx, name in enumerate(sorted(detected_names, key=len, reverse=True)):
            anchor = self._get_unique_anchor(idx, devanagari_text, used_anchors)
            used_anchors.add(anchor)
            shield_map[anchor] = name
            # Use Devanagari character lookahead/lookbehind for exact word boundary
            pattern = rf'(?<![ऀ-ॿ]){re.escape(name)}(?![ऀ-ॿ])'
            shielded = re.sub(pattern, anchor, shielded)

        return shielded, shield_map

    def _unshield_proper_names(self, text: str, shield_map: Dict[str, str]) -> str:
        """Restores original proper entities into translated text including inflected case suffixes."""
        unshielded = text
        for anchor, original in sorted(shield_map.items(), key=lambda item: len(item[0]), reverse=True):
            for suffix in ["च्या", "ला", "चा", "ची", "चे", "ने", "शी", "हून", "वरून", "को", "का", "की", "के", "से", "में", "पर"]:
                unshielded = unshielded.replace(f"{anchor}{suffix}", f"{original}{suffix}")
            pattern = rf'(?<![ऀ-ॿ]){re.escape(anchor)}(?![ऀ-ॿ])'
            unshielded = re.sub(pattern, original, unshielded)
        return unshielded

    def _select_translation(self, decoded, shielded_input, shield_map, src_tag, tgt_tag, target_language, source,
                            *, prepare=None, expected_values=None, require_native=False):
        expected = protected_entities(source)
        prepare = prepare or self.processor.preprocess_batch
        for index, candidate in enumerate(decoded):
            try:
                # Both processors consume their pending maps during restoration.
                # Recreate the same map for each remaining beam after a rejection.
                if index:
                    prepare([shielded_input], src_lang=src_tag, tgt_lang=tgt_tag)
                processed = self.processor.postprocess_batch([candidate], lang=tgt_tag)
                native = self._unshield_proper_names(processed[0].strip() if processed else '', shield_map)
                native = finish_native_sentence(validate_native_output(native, source))
                if require_native and not has_native(native, target_language):
                    continue
                roman = transliteration_service.transliterate(native, language=target_language, direction='native_to_latin')
                if expected and (protected_entities(native) != expected or protected_entities(roman) != expected):
                    continue
                if expected_values is not None and (protected_values(native) != expected_values
                                                    or protected_values(roman) != expected_values):
                    continue
                return native, roman
            except ValueError:
                continue
        raise NoValidTranslation('No neural candidate passed output validation')

    def _decode_single(self, prepared, width):
        import torch

        device = next(self.model.parameters()).device
        inputs = self.tokenizer(prepared, padding='longest', truncation=True,
                                return_tensors='pt', return_attention_mask=True).to(device)
        with torch.no_grad():
            generated = generate_next_token_scores(self.model, **inputs, **GENERATION_SETTINGS, num_return_sequences=width)
        return self.tokenizer.batch_decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=True)

    def _retry_without_number_masks(self, shielded_input, shield_map, source_language, target_language, source):
        prepare = getattr(self.processor, 'preprocess_without_numeric_masks', None)
        if prepare is None or not any(match.lastgroup == 'number' for match in ENTITY_PATTERN.finditer(source)):
            raise NoValidTranslation('Numeric retry is unavailable')
        src_tag, tgt_tag = self.LANG_TAG_MAP[source_language], self.LANG_TAG_MAP[target_language]
        prepared = prepare([shielded_input], src_lang=src_tag, tgt_lang=tgt_tag)
        decoded = self._decode_single(prepared, GENERATION_SETTINGS['num_beams'])
        return self._select_translation(decoded, shielded_input, shield_map, src_tag, tgt_tag, target_language, source,
                                        prepare=prepare, expected_values=protected_values(source),
                                        require_native=has_native(source, source_language))

    def translate(
        self,
        text: str,
        source_language: str = "hindi",
        target_language: str = "marathi",
        script: str = "both"
    ) -> Dict[str, Any]:
        validate_language(source_language)
        validate_language(target_language)
        clean_text = text.strip()
        cache_key = (source_language,target_language,script,clean_text)
        with self._cache_lock:
            if cache_key in self._translation_cache:
                res = dict(self._translation_cache[cache_key])
                res["source_text"] = text
                self._translation_cache.move_to_end(cache_key)
                return res

        # 1. Normalize input script (ensure Devanagari input for neural model)
        is_devanagari = has_native(clean_text, source_language)
        devanagari_input = transliteration_service.transliterate(
            clean_text, language=source_language, direction="latin_to_devanagari"
        )

        # 2. Attempt IndicTrans2 neural translation with NER shielding
        if self._lazy_load_model() and self.model and self.tokenizer and self.processor:
            try:
                src_tag = self.LANG_TAG_MAP[source_language]
                tgt_tag = self.LANG_TAG_MAP[target_language]

                # Shield proper names from literal dictionary translation
                shielded_input, shield_map = (self._shield_proper_names(devanagari_input, original_raw_text=clean_text)
                                               if rule_pair(source_language, target_language) else (devanagari_input, {}))

                with self._inference_lock, self._adapter_context(source_language,target_language):
                    check_deadline()
                    prepared = self.processor.preprocess_batch(
                        [shielded_input], src_lang=src_tag, tgt_lang=tgt_tag
                    )
                    width = GENERATION_SETTINGS['num_beams'] if protected_entities(clean_text) else 1
                    decoded = self._decode_single(prepared, width)
                    try:
                        native_translation, roman_translation = self._select_translation(
                            decoded, shielded_input, shield_map, src_tag, tgt_tag, target_language, clean_text)
                    except NoValidTranslation:
                        native_translation, roman_translation = self._retry_without_number_masks(
                            shielded_input, shield_map, source_language, target_language, clean_text)

                result = {
                    "source_text": text,
                    "source_language": source_language,
                    "target_language": target_language,
                    "translation": native_translation if script in ("native", "devanagari") else roman_translation,
                    "translation_native": native_translation,
                    "translation_roman": roman_translation,
                    "english_meaning": "",
                    "model_source": "indictrans2-320m-neural+lora" if self.adapter_sha256 and (source_language,target_language)==('bengali','marathi') else "indictrans2-320m-neural",
                    "engine": "indictrans2-320m-neural+lora" if self.adapter_sha256 and (source_language,target_language)==('bengali','marathi') else "indictrans2-320m-neural",
                    "fallback_used": False
                }
                with self._cache_lock:
                    self._translation_cache[cache_key] = dict(result)
                    if len(self._translation_cache) > self.max_cache_size:
                        self._translation_cache.popitem(last=False)
                return result
            except HTTPException:
                raise
            except Exception as exc:
                logger.warning("IndicTrans2 inference failed (%s).", exc.__class__.__name__)

        if not ((settings.TESTING or settings.USE_MOCK_MODELS) and rule_pair(source_language, target_language)):
            if self.is_loaded:
                raise HTTPException(status_code=503,detail='The model could not produce a reliable translation for this sentence. Try a shorter or simpler sentence.')
            raise HTTPException(status_code=503, detail="The local translation model is unavailable. Check model setup or retry in Hybrid mode.")

        # The mocked app keeps an offline fixture path for Hindi and Marathi.
        fallback_res = modular_translator.translate(
            text=clean_text,
            source_language=source_language,
            target_language=target_language,
            script=script
        )
        fallback_res["fallback_used"] = True
        fallback_res["engine"] = fallback_res.get("engine", fallback_res.get("model_source", "curated_corpus"))
        fallback_res["model_source"] = fallback_res.get("model_source", "curated_corpus")

        with self._cache_lock:
            self._translation_cache[cache_key] = dict(fallback_res)
            if len(self._translation_cache) > self.max_cache_size:
                self._translation_cache.popitem(last=False)
        return fallback_res

indictrans2_adapter = IndicTrans2Adapter()
