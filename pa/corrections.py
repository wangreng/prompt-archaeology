"""Deterministic follow-up friction proxies; initial requests are excluded by callers."""
import re

# Preserve the historical English behavior exactly.
CORRECTION = re.compile(r"^(no[, .!]|not quite|actually|wrong|try again|please fix|fix |that.s not|you missed|instead[, ]|incorrect)", re.I)
BOUNDARY = r'(?=$|[\s,\uff0c\u3002.!\uff01?\uff1f;\uff1b:\uff1a\u2026])'
FAILURE = r'(?:\u4e0d\u884c|\u4e0d\u5bf9(?!\u79f0)|\u4e0d\u6b63\u786e|\u4e0d\u80fd|\u65e0\u6cd5|\u6ca1\u7528|\u6ca1\u6709\u7528|\u5931\u8d25|\u62a5\u9519|\u9519\u8bef|\u9519\u4e86|\u9519\u7684|\u6709\u95ee\u9898)'
ZH_START = re.compile(
    r'^(?:\u4e0d\u5bf9'+BOUNDARY+r'|\u4e0d\u662f(?!(?:\.{2,}|\u2026+)\s*\u800c\u662f(?:\.{2,}|\u2026+))(?![^\u3002\uff01\uff1f!?]*\u5417[\uff1f?])'+BOUNDARY+r''
    r'|\u9519\u4e86'+BOUNDARY+r'|\u8fd8\u662f(?:\u4e0d\u884c|\u9519\u4e86|\u9519\u7684|\u4e0d\u5bf9(?!\u79f0)|\u9519'+BOUNDARY+r')|\u6ca1\u7528'+BOUNDARY+
    r'|\u91cd\u65b0(?:\u6765|\u5199|\u505a|\u56de\u7b54|\u751f\u6210|\u68c0\u67e5)(?:(?:\u4e00\u6b21|\u4e00\u904d|\u4e00\u4e0b)(?!\s*(?:\u4f1a|\u662f\u5426|\u80fd\u5426|\u53ef\u4ee5|\u9700\u8981|\u540e|\u65f6))|(?:\u5427)?'+BOUNDARY+r')'
    r'|\u518d\u6765'+BOUNDARY+r'|\u522b\u8fd9\u6837(?:\u5199|\u505a|\u56de\u7b54)?'+BOUNDARY+
    r'|\u4e0d\u8981\u8fd9\u6837'+BOUNDARY+r'|\u53c8'+FAILURE+r'|(?:\u4f9d\u7136|\u4ecd\u7136)'+FAILURE+
    r'|\u7b97\u4e86(?:\u5427)?'+BOUNDARY+r')')
ZH_STRONG = re.compile(r'\u4f60\u7406\u89e3\u9519\u4e86|\u600e\u4e48\u8fd8\u662f'+FAILURE)

# "I meant": allow a short opening clause, not arbitrary reported speech.
ZH_MEANT = re.compile(r'^(?:[^\n\u3002\uff01\uff1f!?<>]{0,24}[\uff0c,\uff1b;\s])?\u6211\u8bf4\u7684\u662f')


def is_chinese_correction(text):
    text = text.strip()
    # Exclude rhetorical questions before looking for strong embedded markers.
    text = re.sub(r'\u4e0d\u662f[^\u3002\uff01\uff1f!?]*\u5417\s*[\uff1f?]', '', text).lstrip()
    starter = ZH_START.search(text)
    if starter and text.startswith('\u91cd\u65b0'):
        clause = re.split(r'[,\uff0c\u3002.!\uff01?\uff1f;\uff1b\n]',text,maxsplit=1)[0]
        if re.search(r'(?:\u5417|\u4e48)$|\u662f\u5426|\u80fd\u5426|\u5982\u4f55|\u600e\u4e48|\u4ec0\u4e48\u610f\u601d',clause):
            starter = None
    return bool(starter or ZH_STRONG.search(text) or ZH_MEANT.search(text))


def is_correction(text):
    text = text.strip()
    return bool(CORRECTION.search(text) or is_chinese_correction(text))
