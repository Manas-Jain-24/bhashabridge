"""Kannada chat spelling and native-script romanization."""
import re
import unicodedata

from app.core.config import settings
from app.services.transliteration.lexicon import lookup

VOWELS = {
    'a': ('ಅ', ''), 'aa': ('ಆ', 'ಾ'), 'i': ('ಇ', 'ಿ'), 'ii': ('ಈ', 'ೀ'),
    'u': ('ಉ', 'ು'), 'uu': ('ಊ', 'ೂ'), 'e': ('ಎ', 'ೆ'), 'ae': ('ಏ', 'ೇ'),
    'ai': ('ಐ', 'ೈ'), 'o': ('ಒ', 'ೊ'), 'oa': ('ಓ', 'ೋ'), 'au': ('ಔ', 'ೌ'),
    'rri': ('ಋ', 'ೃ'),
}
CONSONANTS = dict(zip(
    'k kh g gh ng ch chh j jh ny tt tth dd ddh nn t th d dh n p ph b bh m y r l v sh ssh s h ll'.split(),
    'ಕಖಗಘಙಚಛಜಝಞಟಠಡಢಣತಥದಧನಪಫಬಭಮಯರಲವಶಷಸಹಳ',
))
NATIVE_CONSONANTS = {native: roman for roman, native in CONSONANTS.items()}
INDEPENDENT_VOWELS = {native: roman for roman, (native, _) in VOWELS.items()}
VOWEL_SIGNS = {sign: roman for roman, (_, sign) in VOWELS.items() if sign}
ROMAN_VOWELS = {**VOWELS, 'ee': VOWELS['ii'], 'oo': VOWELS['uu']}
ROMAN_CONSONANTS = {**CONSONANTS, 'c': 'ಕ', 'f': 'ಫ', 'q': 'ಕ', 'w': 'ವ', 'z': 'ಜ', 'x': 'ಕ್ಸ'}
ROMAN_TOKENS = re.compile('|'.join(sorted(ROMAN_VOWELS.keys() | ROMAN_CONSONANTS.keys(), key=lambda x: (-len(x), x))))

# Common learner spellings can omit vowel length and retroflex distinctions.
COMMON = {
    'namaskara': 'ನಮಸ್ಕಾರ', 'kannada': 'ಕನ್ನಡ', 'nanu': 'ನಾನು', 'naanu': 'ನಾನು',
    'nanage': 'ನನಗೆ', 'nanna': 'ನನ್ನ', 'neeru': 'ನೀರು', 'niiru': 'ನೀರು',
    'beku': 'ಬೇಕು', 'beda': 'ಬೇಡ', 'illa': 'ಇಲ್ಲ', 'haudu': 'ಹೌದು',
    'hogi': 'ಹೋಗಿ', 'hege': 'ಹೇಗೆ', 'iddira': 'ಇದ್ದೀರಾ', 'neevu': 'ನೀವು',
    'elli': 'ಎಲ್ಲಿ', 'ide': 'ಇದೆ', 'eshtu': 'ಎಷ್ಟು', 'mane': 'ಮನೆ',
    'dhanyavadagalu': 'ಧನ್ಯವಾದಗಳು', 'dayavittu': 'ದಯವಿಟ್ಟು', 'kshamisi': 'ಕ್ಷಮಿಸಿ',
    'kaliyalu': 'ಕಲಿಯಲು', 'bayasuttene': 'ಬಯಸುತ್ತೇನೆ', 'chennagiddene': 'ಚೆನ್ನಾಗಿದ್ದೇನೆ',
}
COMMON_ROMAN = {native: roman for roman, native in reversed(list(COMMON.items()))}


def phonetic_word(word, to_native):
    if to_native:
        tokens = ROMAN_TOKENS.findall(word.lower())
        # Leave unsupported source tokens readable instead of dropping letters.
        if ''.join(tokens) != word.lower():
            return word
        result = []
        for index, token in enumerate(tokens):
            previous = tokens[index - 1] if index else None
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if token in ROMAN_VOWELS:
                independent, sign = ROMAN_VOWELS[token]
                result.append(sign if previous in ROMAN_CONSONANTS else independent)
            else:
                result.append(ROMAN_CONSONANTS[token])
                if following not in ROMAN_VOWELS:
                    result.append('್')
        return ''.join(result)

    result = []
    for index, char in enumerate(word):
        if char in NATIVE_CONSONANTS:
            result.append(NATIVE_CONSONANTS[char])
            following = word[index + 1:index + 2]
            if following not in VOWEL_SIGNS and following != '್':
                result.append('a')
        elif char != '್':
            result.append(INDEPENDENT_VOWELS.get(char) or VOWEL_SIGNS.get(char) or {'ಂ': 'm', 'ಃ': 'h'}.get(char, char))
    return ''.join(result)


def transliterate_kannada(text, direction):
    to_native = direction == 'latin_to_devanagari'
    use_model = settings.KANNADA_INDICXLIT and not (settings.TESTING or settings.USE_MOCK_MODELS)

    def convert(match):
        word = match.group()
        common = COMMON.get(word.lower()) if to_native else COMMON_ROMAN.get(word)
        attested = common or lookup(word, 'kannada', direction)
        if attested:
            return attested
        if use_model and 2 <= len(word) <= 35:
            from app.services.transliteration.indicxlit import predict_word

            predicted = predict_word(word, to_native)
            if predicted:
                return predicted
        return phonetic_word(word, to_native)

    pattern = r'[a-zA-Z]+' if to_native else r'[\u0C80-\u0CFF]+'
    return re.sub(pattern, convert, unicodedata.normalize('NFC', text))
