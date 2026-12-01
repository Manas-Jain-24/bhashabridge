"""Protect opaque identifiers before language-specific text transformations."""
import re
import unicodedata
from collections import Counter

ENTITY_PATTERN = re.compile(
    r'(?P<literal><\s*ID\s*\d+\s*>)|'
    r'(?P<email>[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})|'
    r"(?P<url>\b(?:(?:https?://|ftp://|www\.)[^\s<>\"'“”‘’]+|(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?:/[^\s<>\"'“”‘’]*)?))|"
    r'(?P<handle>[@#][\w]+)|'
    r'(?P<identifier>(?<![A-Za-z\d_-])(?:[A-Za-z][A-Za-z0-9_-]*\d[A-Za-z\d]*|\d+(?:\.\d+)+[A-Za-z][A-Za-z\d]*)(?![A-Za-z\d_]|-(?=[A-Za-z\d_-])))|'
    r'(?P<number>[+\-\u2212]?(?:\d+(?:[-–—/.,:\\+]\d+)+|[.,]\d+|\d{4,})%?|[+\-\u2212]\d+%?|\d+%)', re.IGNORECASE)


def protected_identifiers(text):
    return Counter(match.group() for match in ENTITY_PATTERN.finditer(text) if match.lastgroup == 'identifier')


def protected_entities(text):
    """Count protected values, ignoring sentence punctuation and digit script."""
    values = Counter()
    for match in ENTITY_PATTERN.finditer(text):
        value = match.group()
        if match.lastgroup == 'url':
            value = value.rstrip('.,;!?।)”’')
        elif match.lastgroup == 'number':
            value = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
            value = value.translate(str.maketrans('−–—', '---'))
        values[value] += 1
    return values


def protected_values(text):
    """Exact opaque values and digit expressions, allowing Indic digit equivalents."""
    opaque = []

    def remove_opaque(match):
        if match.lastgroup == 'number':
            return match.group()
        value = match.group().rstrip('.,;!?।)”’') if match.lastgroup == 'url' else match.group()
        opaque.append(value)
        return ' '

    remainder = ENTITY_PATTERN.sub(remove_opaque, text)
    remainder = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in remainder)
    remainder = remainder.translate(str.maketrans('−–—', '---'))
    numbers = re.findall(r'[+\-]?(?:\d+(?:[.,:/+\\\-]\d+)*|[.,]\d+)%?', remainder)
    return Counter(opaque + numbers)


def map_unprotected(text, transform):
    """Apply a script conversion only outside URLs, emails and identifiers."""
    result=[]; offset=0
    for match in ENTITY_PATTERN.finditer(text):
        if match.start()>offset: result.append(transform(text[offset:match.start()]))
        result.append(match.group(0)); offset=match.end()
    if offset<len(text): result.append(transform(text[offset:]))
    return ''.join(result)
