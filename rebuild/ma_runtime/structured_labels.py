"""Bounded explicit structure evidence for serving, shared with lexical research.

Only deterministic complete values. No relative dates without the original
civil timezone, no inferred names or relation facts, no new index or model.
A complete match can resolve a *competing same-type value* in the existing
ranking; it cannot certify that the statement answers the user.
"""
import ipaddress
import re
from datetime import date

DOTTED = re.compile(r'(?<![A-Za-z0-9_.])v?\d+(?:\.\d+)+(?:[-+][A-Za-z0-9.]+)?(?![0-9.])',re.I)
ABS = re.compile(r'(?<!\d)\d{4}(?:年\d{1,2}月\d{1,2}[日号]|[-/]\d{1,2}[-/]\d{1,2})(?!\d)|(?<!\d)\d{1,2}:\d{2}(?!\d)')
TECH = re.compile(r'(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_]*(?:\+{1,2}|#)(?![A-Za-z0-9_+#])')

_VERSION_CONTEXT=re.compile(r'python\s*$|版本\s*$|version\s*$|release\s*$|v\s*$',re.I)
_UNIT=re.compile(r'(?:v|a|ma|kv|mm|cm|kg|hz)(?![A-Za-z0-9_])|%|伏|米|度',re.I)
_PLAIN_VERSION=re.compile(r'v?\d{1,9}(?:\.\d{1,9}){1,7}',re.I)

def explicit_values(text):
    """Typed values from the same literal spans used by the candidate providers.

    Use the validated deterministic subset; version suffixes and relative
    calendar expressions are deferred rather than guessed. No persistent cache.
    """
    if not isinstance(text,str) or len(text)>16384:
        return frozenset()
    out=set()
    for m in ABS.finditer(text):
        raw=m.group()
        if ':' in raw:continue
        try:
            y,mo,d=map(int,re.split('[-/]',raw.replace('年','-').replace('月','-').rstrip('日号')))
            out.add(('date',date(y,mo,d).isoformat()))
        except (ValueError,OverflowError):pass
    for m in DOTTED.finditer(text):
        raw=m.group();a,b=m.span()
        version=bool(_VERSION_CONTEXT.search(text[max(0,a-24):a]) or raw.lower().startswith('v'))
        unit=bool(_UNIT.match(text[b:b+8]))
        # Valid IPv4 with explicit version context is ambiguous, not a decision.
        try:ip=str(ipaddress.IPv4Address(raw))
        except ValueError:ip=None
        if ip is not None:
            if not version and not unit:out.add(('ip',ip))
            continue
        if version and not unit and _PLAIN_VERSION.fullmatch(raw):
            out.add(('version','.'.join(str(int(x)) for x in raw.lower().lstrip('v').split('.'))))
    for m in TECH.finditer(text):out.add(('identifier',m.group().casefold()))
    return frozenset(out)

_PROTECTED_INTENT={"direct_correction","prior_statement_check","accuse_omission","user_self_correction"}
_CORRECTION_TEXT=re.compile(r"纠正|说过|原话|你忘了|不对|记错|我说的是|改成|更正|不是|以前|之前|曾经|verify|correction|remember|forgot|correct me",re.I)

def review_allowed(query,intent,accepted,route,has_protected):
    # The R3 classifier can mistake a bare literal question for a correction.
    # In an already-rejected B review only, allow a competing literal to be
    # compared without altering intent or the gate. Real corrections remain
    # protected by both source evidence and explicit language.
    if _CORRECTION_TEXT.search(query):return False
    if intent not in _PROTECTED_INTENT:return True
    return (not accepted and route=="B" and not has_protected
            and query.rstrip().endswith(("？","?"))
            and len(explicit_values(query))==1)

def decision(query,ranked,*,protected=(),eligible=None):
    """Return a competing-literal decision, never an unconditional priority.

    Multiple requested values may express comparisons: leave those untouched.
    A candidate containing both the requested and another value is not treated
    as a mismatch. Unmatched literal evidence stays tentative for review.
    """
    values=explicit_values(query)
    if len(values)!=1 or not ranked:return None,'unchanged'
    wanted=next(iter(values));kind=wanted[0]
    top=ranked[0]
    if top['id'] in protected:return None,'protected'
    top_values=explicit_values(top['text'])
    if wanted in top_values:return None,'complete_match'
    if not any(k==kind for k,_ in top_values):return None,'unchanged'
    for c in ranked[1:]:
        if c['id'] in protected or (eligible is not None and not eligible(c)):continue
        if wanted in explicit_values(c['text']):
            return c,'competing_value'
    return None,'unmatched_competing_value'
