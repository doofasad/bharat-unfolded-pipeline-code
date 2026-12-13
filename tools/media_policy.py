"""Licence policy for Bharat Unfolded media. Owner policy, 12 December 2026.

The input is the licence string read from the Wikimedia Commons page metadata at verification
time. Never a file name, never a seed-sheet value, never a page title.

  CC0, public domain          APPROVED       (after verification)
  CC BY, every version        APPROVED       (after verification)
  CC BY-SA, every version     MANUAL_REVIEW  (never auto-approved)
  NC or ND anywhere           REJECTED       (any combination, any version)
  unrecognised or missing     MANUAL_REVIEW
  sheet and page disagree     MANUAL_REVIEW

Matching is exact on the whole normalised string. There is no prefix matching anywhere in this
file: "CC BY-NC-SA 4.0" starts with "CC BY" and must still be rejected.

The gate records the licence and the decision. It does not decide whether a use is lawful, and
nothing it writes is legal advice.
"""

APPROVED = "APPROVED"
MANUAL_REVIEW = "MANUAL_REVIEW"
REJECTED = "REJECTED"

POLICY_ID = "owner-policy-2026-12-12"

# The permission text is quoted from the licence deed itself, keyed by family. It is stored with
# every record so the boolean and the words that support it travel together.
TERMS = {
    "CC0": {
        "commercial_allowed": True,
        "derivatives_allowed": True,
        "attribution_required": False,
        "commercial_term": "CC0 1.0: 'no rights reserved' - the work may be used, adapted and "
                           "distributed for any purpose, including commercial, without conditions.",
        "derivatives_term": "CC0 1.0: 'no rights reserved' - adaptation and reuse are permitted "
                            "without conditions.",
        "attribution_term": "CC0 1.0: attribution is not required by the licence.",
    },
    "PUBLIC_DOMAIN": {
        "commercial_allowed": True,
        "derivatives_allowed": True,
        "attribution_required": False,
        "commercial_term": "Public domain: copyright has expired or does not apply, so no licence "
                           "term restricts commercial use.",
        "derivatives_term": "Public domain: no licence term restricts adaptation.",
        "attribution_term": "Public domain: attribution is not required by the licence.",
    },
    "CC_BY": {
        "commercial_allowed": True,
        "derivatives_allowed": True,
        "attribution_required": True,
        "commercial_term": "CC BY: 'Adapt - remix, transform, and build upon the material for any "
                           "purpose, even commercially.'",
        "derivatives_term": "CC BY: 'Adapt - remix, transform, and build upon the material for any "
                            "purpose, even commercially.'",
        "attribution_term": "CC BY: 'You must give appropriate credit, provide a link to the "
                            "license, and indicate if changes were made.'",
    },
    "CC_BY_SA": {
        "commercial_allowed": True,
        "derivatives_allowed": True,
        "attribution_required": True,
        "commercial_term": "CC BY-SA: 'Adapt - remix, transform, and build upon the material for "
                           "any purpose, even commercially.'",
        "derivatives_term": "CC BY-SA: 'Adapt - remix, transform, and build upon the material ... "
                            "If you remix, transform, or build upon the material, you must "
                            "distribute your contributions under the same license as the original.'",
        "attribution_term": "CC BY-SA: 'You must give appropriate credit, provide a link to the "
                            "license, and indicate if changes were made.'",
    },
}

_BY_VERSIONS = ("1.0", "2.0", "2.5", "3.0", "3.0 de", "4.0")
_BY_SA_VERSIONS = ("1.0", "2.0", "2.5", "3.0", "3.0 de", "4.0")

# exact normalised string -> family. Nothing is matched by prefix.
EXACT = {
    "cc0": "CC0",
    "cc0 1.0": "CC0",
    "cc zero": "CC0",
    "public domain": "PUBLIC_DOMAIN",
    "pd": "PUBLIC_DOMAIN",
}
for _v in _BY_VERSIONS:
    EXACT["cc by " + _v] = "CC_BY"
for _v in _BY_SA_VERSIONS:
    EXACT["cc by-sa " + _v] = "CC_BY_SA"

# tokens that mean the licence cannot be used at all
_BLOCKING = {"NC", "ND", "NONCOMMERCIAL", "NONDERIVATIVE", "NONDERIVATIVES", "NODERIV", "NODERIVS"}


def normalise(value):
    """Fold a licence string to the form the table is keyed on. No truncation, no prefix."""
    if value is None:
        return ""
    s = str(value)
    for dash in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2212"):
        s = s.replace(dash, "-")
    s = " ".join(s.replace("_", " ").split()).strip().strip(".").casefold()
    return s


def tokens(value):
    out, cur = [], ""
    for ch in str(value or "").upper():
        if ch.isalnum():
            cur += ch
        else:
            if cur:
                out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def version_of(value):
    """The version token of a licence string, or '' when it carries none."""
    toks = tokens(value)
    for i, t in enumerate(toks):
        if t[:1].isdigit() and "." in t:
            return t
    for i, t in enumerate(toks):
        if t[:1].isdigit():
            tail = toks[i + 1] if i + 1 < len(toks) else ""
            return (t + " " + tail).strip() if tail in ("DE", "US", "UK", "AU", "FR") else t
    return ""


def canon(value):
    """(family, version) for a licence string, with family None when it is not recognised."""
    fam = EXACT.get(normalise(value))
    return fam, version_of(value)


def is_blocked(value):
    toks = set(tokens(value))
    if toks & _BLOCKING:
        return True
    n = normalise(value)
    return "noncommercial" in n or "no derivatives" in n or "noderiv" in n


def decide(licence_short, sheet_licence=None):
    """Return the decision dict for one asset.

    licence_short is what the Commons page metadata says, right now. sheet_licence is what the
    seed sheet claimed; a disagreement is a conflict and goes to a human.
    """
    if not normalise(licence_short):
        return _result(MANUAL_REVIEW, None, "no licence in the page metadata")
    if is_blocked(licence_short):
        return _result(REJECTED, None, "licence '%s' carries an NC or ND restriction" % licence_short)
    if normalise(sheet_licence) and is_blocked(sheet_licence):
        return _result(REJECTED, None, "the sheet says '%s', which carries an NC or ND restriction"
                       % sheet_licence)
    fam = EXACT.get(normalise(licence_short))
    if fam is None:
        return _result(MANUAL_REVIEW, None,
                       "licence '%s' is not in the auto-approve list (CC0, public domain, CC BY)"
                       % licence_short)
    if normalise(sheet_licence):
        page_fam, page_ver = canon(licence_short)
        sheet_fam, sheet_ver = canon(sheet_licence)
        if page_fam != sheet_fam or (page_ver and sheet_ver and page_ver != sheet_ver):
            return _result(MANUAL_REVIEW, fam,
                           "conflict: the sheet says '%s', the Commons page says '%s'"
                           % (sheet_licence, licence_short))
    if fam == "CC_BY_SA":
        return _result(MANUAL_REVIEW, fam,
                       "CC BY-SA is never auto-approved; a named human decides it")
    return _result(APPROVED, fam, "licence '%s' is on the auto-approve list" % licence_short)


def _result(decision, family, reason):
    terms = TERMS.get(family, {})
    return {
        "decision": decision,
        "family": family,
        "reason": reason,
        "commercial_allowed": terms.get("commercial_allowed"),
        "commercial_term": terms.get("commercial_term"),
        "derivatives_allowed": terms.get("derivatives_allowed"),
        "derivatives_term": terms.get("derivatives_term"),
        "attribution_required": terms.get("attribution_required"),
        "attribution_term": terms.get("attribution_term"),
    }


def credit_onscreen(creator, licence):
    """The credit the renderer draws. Same shape the channel already uses."""
    return "फ़ोटो: %s (%s)" % (creator, licence)


def credit_description(title, creator, licence, licence_url=None, source_page=None, family=None):
    """Generated TASL line: title, author, source, licence, and whether changes were made."""
    parts = [title if title else "Untitled", "by " + creator, licence]
    if licence_url:
        parts.append("(" + licence_url + ")")
    if source_page:
        parts.append("- " + source_page)
    if family in ("CC_BY", "CC_BY_SA"):
        parts.append("- cropped, colour-graded and re-framed")
    return " ".join(p.strip() for p in parts)
