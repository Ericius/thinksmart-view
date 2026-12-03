"""Spoken forms for numbers in English interpretation audio."""
import re

from num2words import num2words

_AMOUNT = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_UNSIGNED_AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_NUMBER = re.compile(r"(?<![\w.,])(" + _AMOUNT + r")(?!\w|[.,]\d)")
_CURRENCY = re.compile(
    r"(?<![\w.])([+-])?\s*([$\u20ac\u00a3])\s*(" + _UNSIGNED_AMOUNT + r")(?:([KkMmBbTt])\b)?(?!\w|[.,]\d)"
)
_TEMP = re.compile(r"(?<![\w.])(" + _AMOUNT + r")\s*(?:°\s*([CcFf])\b|([℃℉]))")
_TIME = re.compile(
    r"\b(\d{1,2}):(\d{2})(?:\s*(?:([AaPp])\.[Mm]\.(\s+[A-Z]|$)|([AaPp])\.[Mm]\.(?!\w)|([AaPp])\.?[Mm]\b))?"
)
_RATIO_BEFORE_TIME = re.compile(r"\b(?:ratio|scale|proportion|odds)(?:\s+(?:of|is))?\s*$", re.I)
_HOUR_AMPM = re.compile(
    r"(?<![:\d])\b(1[0-2]|[1-9])(?:\s*(?:([AaPp])\.[Mm]\.(\s+[A-Z]|$)|([AaPp])\.[Mm]\.(?!\w)|([Pp][Mm]|AM)\b)|([Aa][Mm])\b)"
)
_PROTECTED = re.compile(r"https?://\S+|\b\d+(?:\.\d+){2,}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}:\d{2}\b")
_MAG_WORDS = {'k': 'thousand', 'm': 'million', 'b': 'billion', 't': 'trillion'}


def _words(value):
    try:
        number = value.replace(',', '')
        sign = 'minus ' if number.startswith('-') else ('plus ' if number.startswith('+') else '')
        if '.' in number:
            integer, fraction = number.split('.', 1)
            whole = num2words(int(integer.lstrip('+-')), lang='en')
            digits = ' '.join(num2words(int(digit), lang='en') for digit in fraction)
            return (sign + whole + ' point ' + digits).replace('-', ' ')
        return (sign + num2words(int(number.lstrip('+-')), lang='en')).replace('-', ' ')
    except (ValueError, OverflowError, NotImplementedError):
        return value


def _time_words(match):
    prefix = match.string[max(0, match.start() - 28):match.start()]
    ampm = match[3] or match[5] or match[6]
    if not ampm and _RATIO_BEFORE_TIME.search(prefix):
        return _words(match[1]) + ' to ' + _words(match[2])
    hour, minute = int(match[1]), int(match[2])
    keep_dot = bool(match[3])
    tail = match[4] or ''
    if hour > 23 or minute > 59:
        return match[0]
    if ampm and not (1 <= hour <= 12):
        ampm = None
    spoken_hour = 12 if hour == 0 else hour
    result = _words(str(spoken_hour))
    if minute == 0:
        result += ' hundred' if (not ampm and spoken_hour > 12) else " o'clock"
    elif minute < 10:
        result += ' oh ' + _words(str(minute))
    else:
        result += ' ' + _words(str(minute))
    if ampm:
        if ampm.lower() == 'a':
            result += ' in the morning'
        elif 6 <= hour <= 11:
            result += ' in the evening'
        else:
            result += ' in the afternoon'
    if keep_dot:
        result += '.' + tail
    return result


def _hour_ampm_words(match):
    hour = int(match[1])
    raw_ap = match[2] or match[4] or match[5] or match[6]
    keep_dot = bool(match[2])
    tail = match[3] or ''
    result = _words(str(hour))
    if raw_ap[0].lower() == 'a':
        result += ' in the morning'
    elif 6 <= hour <= 11:
        result += ' in the evening'
    else:
        result += ' in the afternoon'
    if keep_dot:
        result += '.' + tail
    return result


def _normalize_part(text):
    text = _TIME.sub(_time_words, text)
    text = _HOUR_AMPM.sub(_hour_ampm_words, text)
    def currency(match):
        sign_prefix = 'minus ' if match[1] == '-' else ('plus ' if match[1] == '+' else '')
        value = match[3]
        mag = _MAG_WORDS.get((match[4] or '').lower(), '')
        unit = {'$': 'dollar', '\u20ac': 'euro', '\u00a3': 'pound'}[match[2]]
        plural = '' if (not mag and value.replace(',', '') in {'1', '1.0', '1.00'}) else 's'
        mag_part = (' ' + mag) if mag else ''
        return sign_prefix + _words(value) + mag_part + ' ' + unit + plural
    def temperature(match):
        value = match[1]
        raw_u = match[2] or match[3] or 'C'
        scale = 'Fahrenheit' if raw_u in ('F', 'f', '℉') else 'Celsius'
        deg = 'degree' if value.lstrip('+-').replace(',', '') in {'1', '1.0'} else 'degrees'
        return _words(value) + ' ' + deg + ' ' + scale
    text = _CURRENCY.sub(currency, text)
    text = _TEMP.sub(temperature, text)
    text = _NUMBER.sub(lambda m: _words(m[1]), text)
    return re.sub(r'\s*%', ' percent', text)


def interpretation_speech_text(text, language):
    lang_base = str(language or "").strip().lower().replace("_", "-").split("-", 1)[0]
    if lang_base not in {'en', 'english'}:
        return text
    output = []
    start = 0
    for match in _PROTECTED.finditer(text):
        output.extend([_normalize_part(text[start:match.start()]), match[0]])
        start = match.end()
    output.append(_normalize_part(text[start:]))
    return ''.join(output)


def for_speech(text, language='en'):
    return interpretation_speech_text(text, language)
