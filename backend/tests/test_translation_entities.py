import pytest


@pytest.fixture
def processor():
    pytest.importorskip('indicnlp')
    from app.services.translation.indic_processor import IndicScriptProcessor
    return IndicScriptProcessor()


def roundtrip(processor, texts):
    prepared=processor.preprocess_batch(texts,'hin_Deva','mar_Deva')
    return processor.postprocess_batch([text.split(' ',2)[2] for text in prepared],'hin_Deva')


def test_entities_restore_exactly_without_cross_sentence_contamination(processor):
    inputs=['यह https://example.org/a?q=12 और a+b@example.org है।',
            'राशि 1,250.50 है और दिनांक 12/08/2026 है।']
    outputs=roundtrip(processor,inputs)
    for expected in ('https://example.org/a?q=12','a+b@example.org'): assert expected in outputs[0]
    for expected in ('1,250.50','12/08/2026'): assert expected in outputs[1]
    assert 'example.org' not in outputs[1]


def test_bare_domain_and_quoted_link_are_preserved(processor):
    result=roundtrip(processor,['यह example.org/help और "https://example.org/news" है।'])[0]
    assert 'example.org/help' in result and '"https://example.org/news"' in result


def test_failed_generation_maps_are_replaced_by_next_request(processor):
    processor.preprocess_batch(['https://old.example.org'],'hin_Deva','mar_Deva')
    assert 'https://new.example.org' in roundtrip(processor,['https://new.example.org'])[0]
    assert not processor._entity_maps


def test_training_targets_have_no_language_tags_or_entity_masks():
    pytest.importorskip('indicnlp')
    from app.services.translation.indic_processor import IndicScriptProcessor
    processor=IndicScriptProcessor(inference=False)
    target=processor.preprocess_batch(['रक्कम १२,५०० आहे।'],'mar_Deva','ben_Beng',is_target=True)[0]
    assert not target.startswith('mar_Deva') and '<ID' not in target
    assert '12' in target


def test_literal_marker_does_not_collide_with_generated_markers(processor):
    result=roundtrip(processor,['यह <ID1> और https://example.org है।'])[0]
    assert '<ID1>' in result and 'https://example.org' in result


def test_dropped_entity_is_an_error_instead_of_silent_data_loss(processor):
    from app.services.translation.indic_processor import EntityPreservationError
    processor.preprocess_batch(['पता help@example.org है।'],'hin_Deva','mar_Deva')
    with pytest.raises(EntityPreservationError): processor.postprocess_batch(['पत्ता आहे।'],'mar_Deva')


def test_vernacular_marker_is_restored_before_bengali_script_conversion(processor):
    processor.preprocess_batch(['पता help@example.org है।'],'hin_Deva','ben_Beng')
    assert 'help@example.org' in processor.postprocess_batch(['पत्ता <आईडी1> आहे।'],'ben_Beng')[0]


@pytest.mark.parametrize('marker',['< आइडि1 >','< आई डि 1 >','< आयडी1 >','< ID1 >'])
def test_model_marker_spellings_restore_identifiers_across_scripts(processor,marker):
    processor.preprocess_batch(['पता https://example.org/Guide है।'],'hin_Deva','ben_Beng')
    assert 'https://example.org/Guide' in processor.postprocess_batch(['ठिकाना '+marker+' ।'],'ben_Beng')[0]


@pytest.mark.parametrize('value',['.5','-.25','-3','+8','07:35','12.5','30%','1234'])
def test_numeric_signs_precision_and_format_survive_all_target_scripts(processor,value):
    for target in ('hin_Deva','mar_Deva','ben_Beng'):
        prepared=processor.preprocess_batch(['मूल्य '+value+' है।'],'hin_Deva',target)
        assert processor._entity_maps==[{1:value}]
        assert value in processor.postprocess_batch([prepared[0].split(' ',2)[2]],target)[0]


def test_duplicate_entity_marker_is_rejected(processor):
    from app.services.translation.indic_processor import EntityPreservationError
    processor.preprocess_batch(['राशि +8 है।'],'hin_Deva','mar_Deva')
    with pytest.raises(EntityPreservationError):
        processor.postprocess_batch(['रक्कम <ID1> <ID1> आहे।'],'mar_Deva')


def test_ranked_neural_candidates_retry_dropped_and_duplicated_entities(processor):
    from app.services.translation.indictrans2 import IndicTrans2Adapter
    adapter = IndicTrans2Adapter()
    adapter.processor = processor
    sentence = 'ऑर्डर ABC-123 आज येईल।'
    processor.preprocess_batch([sentence], 'mar_Deva', 'ben_Beng')
    rejected = ['अर्डारटि आजइ आसबे ।', 'अर्डारटि <ID1> <ID1> आज आसबे ।']
    native, roman = adapter._select_translation([*rejected, 'अर्डारटि <ID1> आज आसबे ।'], sentence, {},
                                                'mar_Deva', 'ben_Beng', 'bengali', sentence)
    assert native.count('ABC-123') == roman.count('ABC-123') == 1
    assert 'আজ' in native
    processor.preprocess_batch([sentence], 'mar_Deva', 'ben_Beng')
    with pytest.raises(ValueError, match='No neural candidate'):
        adapter._select_translation(rejected, sentence, {}, 'mar_Deva', 'ben_Beng', 'bengali', sentence)


def test_entity_validation_allows_equivalent_digits_and_range_punctuation():
    from app.services.text_entities import protected_entities
    from app.services.translation.contextual import protected_values
    assert protected_entities('पहिले २०२६–२०२७ “https://example.org”') == protected_entities('2026-2027 "https://example.org"')
    assert protected_values('पहिले २०२६–२०२७') == protected_values('2026-2027')


def test_bengali_precomposed_and_decomposed_nukta_prepare_identically(processor):
    import unicodedata
    raw = 'জুড়ে দায়িত্বপূর্ণ বিষয়টি পড়ুন।'
    prepared = processor.preprocess_batch([raw, unicodedata.normalize('NFC', raw)], 'ben_Beng', 'mar_Deva')
    assert prepared[0] == prepared[1] and '\\u09BC' not in prepared[0] and '\u09BC' not in prepared[0]


def test_mixed_script_citation_and_version_suffixes_are_kept_whole(processor):
    from app.services.text_entities import protected_values
    source = 'পাতা p১০৯ এবং 802.11a, 802.11b দেখুন।'
    processor.preprocess_batch([source], 'ben_Beng', 'hin_Deva')
    assert processor._entity_maps == [{1: 'p১০৯', 2: '802.11a', 3: '802.11b'}]
    target = processor.postprocess_batch(['पन्ना <ID1> और <ID2>, <ID3> देखें ।'], 'hin_Deva')[0]
    assert protected_values(target) == protected_values(source)


def test_numeric_retry_keeps_opaque_masks_and_rejects_changed_unmasked_values(processor, monkeypatch):
    from app.services.translation.indictrans2 import IndicTrans2Adapter, NoValidTranslation

    adapter = IndicTrans2Adapter()
    adapter.processor = processor
    sentence = '783,562 लोक 7 गावांत ABC-123 वापरतात।'

    def decode(prepared, width):
        assert '783,562' in prepared[0] and 'ABC-123' not in prepared[0]
        assert processor._entity_maps == [{1: 'ABC-123'}] and width > 1
        return ['783,562 लोक 8 ग्रामे <ID1> ब्यबहार करे ।',
                '783,562 लोक 7 ग्रामे <ID1> ब्यबहार करे ।']

    monkeypatch.setattr(adapter, '_decode_single', decode)
    native, roman = adapter._retry_without_number_masks(sentence, {}, 'marathi', 'bengali', sentence)
    assert all('783,562' in result and '7' in result and 'ABC-123' in result for result in (native, roman))
    monkeypatch.setattr(adapter, '_decode_single', lambda *args: ['783,563 लोक 7 ग्रामे <ID1> ब्यबहार करे ।'])
    with pytest.raises(NoValidTranslation):
        adapter._retry_without_number_masks(sentence, {}, 'marathi', 'bengali', sentence)


@pytest.mark.parametrize('sentence', ['यह मेरी किताब है।', 'हे माझे पुस्तक आहे।', 'हा माझा मित्र उद्या येईल।'])
def test_demonstratives_and_possessives_do_not_mask_common_words(sentence):
    from app.services.translation.indictrans2 import IndicTrans2Adapter
    assert IndicTrans2Adapter()._shield_proper_names(sentence) == (sentence, {})


@pytest.mark.parametrize('sentence, name', [('यह मेरा दोस्त आरव है।', 'आरव'), ('ही माझी मैत्रीण मृणाल आहे।', 'मृणाल')])
def test_explicit_friend_introductions_keep_unlisted_names(sentence, name):
    from app.services.translation.indictrans2 import IndicTrans2Adapter
    adapter = IndicTrans2Adapter()
    shielded, mapping = adapter._shield_proper_names(sentence)
    assert name not in shielded and list(mapping.values()) == [name]
    assert adapter._unshield_proper_names(shielded, mapping) == sentence


@pytest.mark.parametrize('masked_translation_valid', [True, False])
def test_local_adapter_retries_numbers_only_after_rejecting_the_masked_output(processor, monkeypatch, masked_translation_valid):
    from app.services.translation.indictrans2 import IndicTrans2Adapter

    adapter = IndicTrans2Adapter()
    adapter.processor = processor
    adapter.model = adapter.tokenizer = object()
    monkeypatch.setattr(adapter, '_lazy_load_model', lambda: True)
    passes = []

    def decode(prepared, width):
        masked = '< ID1 >' in prepared[0] or '<ID1>' in prepared[0]
        passes.append(masked)
        if not masked:
            return ['2010 साले एइ घटनाटि घटे ।']
        return ['<ID1> साले एइ घटनाटि घटे ।' if masked_translation_valid else 'एइ घटनाटि घटे ।']

    monkeypatch.setattr(adapter, '_decode_single', decode)
    result = adapter.translate('ही घटना 2010 मध्ये घडली।', 'marathi', 'bengali')
    assert '2010' in result['translation_native'] and '2010' in result['translation_roman']
    assert passes == ([True] if masked_translation_valid else [True, False])


@pytest.mark.parametrize('alias', ['kitab', 'kitaab'])
def test_hindi_roman_alias_uses_the_attested_spelling_before_neural_guess(monkeypatch, alias):
    from app.services.transliteration.service import NeuralTransliterationService

    service = NeuralTransliterationService()
    monkeypatch.setattr(service, '_ensure_neural_model_loaded', lambda: pytest.fail('The alias is already attested'))
    assert service.transliterate(alias, 'hindi', 'latin_to_native') == 'किताब'


def test_compound_identifiers_are_restored_whole_and_counted(processor):
    from app.services.translation.contextual import protected_values
    from app.services.translation.indic_processor import EntityPreservationError

    source = 'ABC-123 ಮತ್ತು ABC-123 REF_903 -5.5% https://example.org/ID-12'
    processor.preprocess_batch([source], 'kan_Knda', 'hin_Deva')
    assert processor._entity_maps[0] == {1: 'ABC-123', 2: 'ABC-123', 3: 'REF_903', 4: '-5.5%', 5: 'https://example.org/ID-12'}
    target = processor.postprocess_batch(['< ऐडि1 > और < ऐ. डि. 2 > <ID3> <ID4> <ID5>'], 'hin_Deva')[0]
    assert protected_values(target) == protected_values(source)
    assert protected_values(target.replace('ABC-', '-', 1)) != protected_values(source)
    processor.preprocess_batch([source], 'kan_Knda', 'hin_Deva')
    with pytest.raises(EntityPreservationError):
        processor.postprocess_batch(['<ID1> और <ID3> <ID4> <ID5>'], 'hin_Deva')


def test_unknown_placeholders_and_corrupted_marker_runs_are_rejected():
    from app.services.translation.generation import validate_native_output,OutputArtifactError
    for text in ('मूल्य < ID3 > है।','टोंगामध्ये ω09 ω0 ω2 ω1।'):
        with pytest.raises(OutputArtifactError): validate_native_output(text)
    assert validate_native_output('The equation uses ω1 and ω2.')
    assert validate_native_output('यह <ID1> है।','यह <ID1> है।')


@pytest.mark.parametrize('language,text',[('hindi','कल https://example.org/team पर पढ़िए।'),
                                         ('bengali','আজ help@example.org দেখুন।')])
def test_transliteration_does_not_corrupt_entities_before_translation(language,text):
    from app.services.transliteration.service import transliteration_service
    for direction in ('latin_to_native','native_to_latin'):
        result=transliteration_service.transliterate(text,language,direction)
        entity='https://example.org/team' if language=='hindi' else 'help@example.org'
        assert entity in result
