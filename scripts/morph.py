#!/usr/bin/env python3
"""Spell out the grammar codes of the original-language tokens, in Hungarian and English.

Greek codes are the TAGNT form of Robinson's scheme (V-FAI-2S, N-ASM-T, P-2GS, PREP ...).
Hebrew/Aramaic codes are the TAHOT form of the OSHB scheme, parts joined by "/" for prefixes and
suffixes (HR/Ncfsa, Hc/Vqw3ms, HVqp1cs/Sp2ms ...). Anything this module does not recognise is left
out of the description rather than guessed; the raw code is always returned alongside.
"""
from __future__ import annotations

L = {  # label -> (hu, en)
    # parts of speech
    "N": ("főnév", "noun"), "V": ("ige", "verb"), "A": ("melléknév", "adjective"), "T": ("névelő", "article"),
    "P": ("személyes névmás", "personal pronoun"), "R": ("vonatkozó névmás", "relative pronoun"),
    "C": ("kölcsönös névmás", "reciprocal pronoun"), "D": ("mutató névmás", "demonstrative pronoun"),
    "K": ("korrelatív névmás", "correlative pronoun"), "I": ("kérdő névmás", "interrogative pronoun"),
    "X": ("határozatlan névmás", "indefinite pronoun"), "Q": ("korrelatív/kérdő névmás", "correlative/interrogative pronoun"),
    "F": ("visszaható névmás", "reflexive pronoun"), "S": ("birtokos névmás", "possessive pronoun"),
    "CONJ": ("kötőszó", "conjunction"), "COND": ("feltételes kötőszó", "conditional"), "PRT": ("partikula", "particle"),
    "PREP": ("elöljárószó", "preposition"), "INJ": ("indulatszó", "interjection"), "ADV": ("határozószó", "adverb"),
    "ARAM": ("arámi szó", "Aramaic word"), "HEB": ("héber szó", "Hebrew word"),
    # tense
    "t_P": ("jelen idő", "present"), "t_I": ("folyamatos múlt (imperfectum)", "imperfect"), "t_F": ("jövő idő", "future"),
    "t_A": ("aoristos", "aorist"), "t_R": ("befejezett jelen (perfectum)", "perfect"),
    "t_L": ("régmúlt (plusquamperfectum)", "pluperfect"),
    # voice
    "v_A": ("cselekvő", "active"), "v_M": ("mediális", "middle"), "v_P": ("szenvedő", "passive"),
    "v_E": ("mediális vagy szenvedő", "middle or passive"), "v_D": ("mediális (deponens)", "middle deponent"),
    "v_O": ("szenvedő (deponens)", "passive deponent"), "v_N": ("mediális vagy szenvedő (deponens)", "middle or passive deponent"),
    # mood
    "m_I": ("kijelentő mód", "indicative"), "m_S": ("kötőmód", "subjunctive"), "m_O": ("óhajtó mód", "optative"),
    "m_M": ("felszólító mód", "imperative"), "m_N": ("főnévi igenév", "infinitive"), "m_P": ("melléknévi igenév", "participle"),
    # case, number, gender, person
    "c_N": ("alanyeset", "nominative"), "c_G": ("birtokos eset", "genitive"), "c_D": ("részes eset", "dative"),
    "c_A": ("tárgyeset", "accusative"), "c_V": ("megszólító eset", "vocative"),
    "n_S": ("egyes szám", "singular"), "n_P": ("többes szám", "plural"), "n_D": ("kettős szám", "dual"),
    "g_M": ("hímnem", "masculine"), "g_F": ("nőnem", "feminine"), "g_N": ("semleges nem", "neuter"),
    "g_B": ("hím- és nőnem", "common gender"), "g_C": ("közös nem", "common gender"),
    "p_1": ("1. személy", "1st person"), "p_2": ("2. személy", "2nd person"), "p_3": ("3. személy", "3rd person"),
    # Greek suffixes
    "x_T": ("cím", "title"), "x_P": ("személynév", "person's name"), "x_L": ("helynév", "place name"),
    "x_C": ("középfok", "comparative"), "x_S": ("felsőfok", "superlative"), "x_N": ("tagadó", "negative"),
    "x_I": ("kérdő", "interrogative"), "x_K": ("összevonás (krasis)", "crasis"),
    # Hebrew
    "h_Nc": ("főnév", "noun"), "h_Np": ("tulajdonnév", "proper noun"), "h_Ng": ("népnév", "gentilic noun"),
    "h_Nt": ("cím", "title"),
    "h_Aa": ("melléknév", "adjective"), "h_Ac": ("tőszámnév", "cardinal number"), "h_Ag": ("népnév (melléknév)", "gentilic adjective"),
    "h_Ao": ("sorszámnév", "ordinal number"),
    "h_Pp": ("személyes névmás", "personal pronoun"), "h_Pd": ("mutató névmás", "demonstrative pronoun"),
    "h_Pf": ("határozatlan névmás", "indefinite pronoun"), "h_Pi": ("kérdő névmás", "interrogative pronoun"),
    "h_Pr": ("vonatkozó névmás", "relative pronoun"),
    "h_R": ("elöljárószó", "preposition"), "h_Rd": ("elöljárószó névelővel", "preposition with article"),
    "h_C": ("kötőszó", "conjunction"), "h_c": ("kötőszó (váv)", "conjunction (waw)"), "h_D": ("határozószó", "adverb"),
    "h_Ta": ("megerősítő partikula", "affirmation particle"), "h_Td": ("névelő", "definite article"),
    "h_Te": ("buzdító partikula", "exhortation particle"), "h_Ti": ("kérdő partikula", "interrogative particle"),
    "h_Tj": ("indulatszó", "interjection"), "h_Tm": ("rámutató partikula", "demonstrative particle"),
    "h_Tn": ("tagadószó", "negative particle"), "h_To": ("tárgyjelölő", "direct object marker"),
    "h_Tr": ("vonatkozó partikula", "relative particle"), "h_Tc": ("feltételes partikula", "conditional particle"),
    "h_Sp": ("névmási rag", "pronominal suffix"), "h_Sd": ("irányjelölő -á", "directional he"),
    "h_Sh": ("paragogikus hé", "paragogic he"), "h_Sn": ("paragogikus nún", "paragogic nun"),
    "s_a": ("abszolút állapot", "absolute state"), "s_c": ("szerkesztett állapot (status constructus)", "construct state"),
    "s_d": ("határozott állapot", "determined state"),
    # Hebrew verb stems
    "hs_q": ("qal", "qal"), "hs_N": ("nifal", "niphal"), "hs_p": ("piél", "piel"), "hs_P": ("puál", "pual"),
    "hs_h": ("hifíl", "hiphil"), "hs_H": ("hofál", "hophal"), "hs_t": ("hitpaél", "hithpael"),
    "hs_o": ("polél", "polel"), "hs_O": ("polál", "polal"), "hs_r": ("hitpolél", "hithpolel"),
    "hs_m": ("poél", "poel"), "hs_M": ("poál", "poal"), "hs_k": ("palél", "palel"), "hs_K": ("pulál", "pulal"),
    "hs_Q": ("qal passzív", "qal passive"), "hs_l": ("pilpél", "pilpel"), "hs_L": ("polpál", "polpal"),
    "hs_f": ("hitpalpél", "hithpalpel"), "hs_D": ("nitpaél", "nithpael"),
    # Aramaic verb stems
    "as_q": ("peál", "peal"), "as_Q": ("peíl", "peil"), "as_u": ("hitpeél", "hithpeel"), "as_p": ("paél", "pael"),
    "as_P": ("itpaál", "ithpaal"), "as_M": ("hitpaál", "hithpaal"), "as_a": ("afél", "aphel"), "as_h": ("hafél", "haphel"),
    "as_s": ("safél", "saphel"), "as_e": ("safél", "shaphel"), "as_H": ("hofál", "hophal"), "as_i": ("itpeél", "ithpeel"),
    "as_t": ("histafél", "hishtaphel"), "as_v": ("istafél", "ishtaphel"),
    # Hebrew verb forms
    "hf_p": ("perfectum", "perfect"), "hf_q": ("váv-perfectum (folytatólagos)", "sequential perfect"),
    "hf_i": ("imperfectum", "imperfect"), "hf_w": ("váv-imperfectum (elbeszélő)", "sequential imperfect"),
    "hf_h": ("kohortatívus", "cohortative"), "hf_j": ("jusszívusz", "jussive"), "hf_v": ("felszólító mód", "imperative"),
    "hf_r": ("cselekvő melléknévi igenév", "active participle"), "hf_s": ("szenvedő melléknévi igenév", "passive participle"),
    "hf_a": ("infinitivus absolutus", "infinitive absolute"), "hf_c": ("infinitivus constructus", "infinitive construct"),
}


def _add(out: list, key: str):
    if key in L:
        out.append(L[key])


def _pgn(out: list, s: str):
    """person / gender / number letters in any of the orders the schemes use."""
    for ch in s:
        if ch in "123":
            _add(out, "p_" + ch)
        elif ch in "mfbc" and ("g_" + ch.upper()) in L:
            _add(out, "g_" + ch.upper())
        elif ch in "spd":
            _add(out, "n_" + ch.upper())


def _greek(code: str) -> list:
    out: list = []
    code = code.split(" + ")[0].strip()                 # "CONJ + G1565=D": describe the first word
    parts = code.split("-")
    pos = parts[0]
    _add(out, pos)
    if pos == "V" and len(parts) > 1:
        tvm = parts[1].lstrip("2")                      # 2A = second aorist: same tense
        if len(tvm) >= 3:
            _add(out, "t_" + tvm[0]); _add(out, "v_" + tvm[1]); _add(out, "m_" + tvm[2])
        if len(parts) > 2:
            rest = parts[2]
            if tvm[2:3] == "P" and len(rest) >= 3:      # participle: case number gender
                _add(out, "c_" + rest[0]); _add(out, "n_" + rest[1]); _add(out, "g_" + rest[2])
            elif len(rest) >= 2:                        # finite: person number
                _add(out, "n_" + rest[1]); _add(out, "p_" + rest[0])
    elif len(parts) > 1 and pos in ("N", "A", "T", "R", "C", "D", "K", "I", "X", "Q"):
        cng = parts[1]
        if len(cng) >= 3 and cng[0] in "NGDAV":
            _add(out, "c_" + cng[0]); _add(out, "n_" + cng[1]); _add(out, "g_" + cng[2])
        for extra in parts[2:]:
            _add(out, "x_" + extra)
    elif len(parts) > 1 and pos in ("P", "F", "S"):
        body = parts[1]
        if body[:1] in "123":                           # 2GS / 1SGSN: person first
            _add(out, "p_" + body[0]); body = body[1:]
            if pos == "S" and body[:1] in "SP":         # possessor's number comes next
                body = body[1:]
        if len(body) >= 2 and body[0] in "NGDAV":
            _add(out, "c_" + body[0]); _add(out, "n_" + body[1])
            if len(body) >= 3:
                _add(out, "g_" + body[2])
    else:
        for extra in parts[1:]:
            _add(out, "x_" + extra)
    return out


def _hebrew_part(part: str, aramaic: bool) -> list:
    out: list = []
    if not part:
        return out
    head = part[0]
    if head == "V" and len(part) >= 3:
        out.append(L["V"])
        _add(out, ("as_" if aramaic else "hs_") + part[1])
        _add(out, "hf_" + part[2])
        rest = part[3:]
        if part[2] in "rs" and rest:                    # participle: gender number state
            _pgn(out, rest[:2]); _add(out, "s_" + rest[2:3])
        else:
            _pgn(out, rest)
    elif head == "N":
        _add(out, "h_N" + part[1:2])
        if part[1:2] == "p":
            if part[2:3] in "mf":
                _add(out, "g_" + part[2].upper())
            elif part[2:3] == "l":
                out.append(L["x_L"])
            elif part[2:3] == "t":
                out.append(L["x_T"])
        else:
            _pgn(out, part[2:4]); _add(out, "s_" + part[4:5])
    elif head == "A":
        _add(out, "h_A" + part[1:2]); _pgn(out, part[2:4]); _add(out, "s_" + part[4:5])
    elif head == "P":
        _add(out, "h_P" + part[1:2]); _pgn(out, part[2:])
    elif head == "S":
        _add(out, "h_S" + part[1:2]); _pgn(out, part[2:])
    elif head == "T":
        _add(out, "h_T" + part[1:2])
    elif head == "R":
        _add(out, "h_Rd" if part[1:2] == "d" else "h_R")
    elif head in ("C", "c", "D"):
        _add(out, "h_" + head)
    return out


def describe(code: str | None, lang: str) -> dict:
    """{"code": raw, "hu": "...", "en": "..."}; lang is 'grc' for Greek, anything else is Hebrew/Aramaic.
    Prefixes and suffixes of a Hebrew word are joined with ' + '."""
    code = (code or "").strip()
    if not code:
        return {"code": "", "hu": "", "en": ""}
    if lang == "grc":
        groups = [_greek(code)]
    else:
        aramaic = code[:1] == "A"
        groups = [g for g in (_hebrew_part(p, aramaic) for p in code[1:].split("/")) if g]
    hu = " + ".join(", ".join(x[0] for x in g) for g in groups)
    en = " + ".join(", ".join(x[1] for x in g) for g in groups)
    return {"code": code, "hu": hu, "en": en}


if __name__ == "__main__":
    for c, l in [("V-FAI-2S", "grc"), ("N-ASM-T", "grc"), ("V-AAP-GPM", "grc"), ("P-2GS", "grc"), ("P-GSM", "grc"),
                 ("V-2AAN", "grc"), ("S-1SGSN", "grc"), ("PRT-N", "grc"), ("CONJ + G1565=D", "grc"), ("A-NSM-C", "grc"),
                 ("HR/Ncfsa", "hbo"), ("HVqp3ms", "hbo"), ("Hc/Vqw3ms", "hbo"), ("HVqrmsc/Sp1bs", "hbo"),
                 ("HTd/Ncmpa", "hbo"), ("HNpm", "hbo"), ("HVqp1cs/Sp2ms", "hbo"), ("HAcbda", "hbo"), ("AVqp3ms", "hbo"),
                 ("HC/To", "hbo"), ("HRd/Sp3ms", "hbo")]:
        d = describe(c, l)
        print(f"{c:18} {d['hu']}\n{'':18} {d['en']}")
