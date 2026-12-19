"""Parser + Aggregator für Zutaten und Mengenangaben auf der Einkaufsliste.

Drei Bausteine:

* `parse_item("150 G Mehl")` → `("Mehl", ["150 G"])` — zerlegt eine frei
  getippte Zeile in Zutat und Mengen (Menge vorne, hinten, in Klammern,
  ohne Zahl wie „etwas“ / „n. B.“).
* `ingredient_key("Zwiebeln")` → `"zwiebel"` — Grundform für den Vergleich,
  damit Singular/Plural („Zwiebel“/„Zwiebeln“, „Ei“/„Eier“, „Apfel“/„Äpfel“)
  zusammenfallen, Verschiedenes („Paprika“/„Paprikapulver“, „Sahne“/
  „Saure Sahne“) aber nicht.
* `aggregate(["500 g", "1 kg"])` → `"1,5 kg"` — summiert vergleichbare
  Einheiten und zeigt nicht vergleichbare nebeneinander („100 g + 2 Stk“).

`merge_items` setzt alles zusammen und liefert die fertigen Listeneinträge.
Die Ausgabe ist idempotent: `merge_items(Ausgabe) == Ausgabe`, damit der
Sync eine unveränderte Liste nicht bei jedem Lauf neu schreibt.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

# ---------------------------------------------------------------------------
# Einheiten
# ---------------------------------------------------------------------------

# Umrechenbare Einheiten: Alias (klein, ohne Punkt) -> (Gruppe, Faktor zur
# kleinsten Einheit der Gruppe).
_MEASURES: dict[str, tuple[str, float]] = {
    # Masse (Basis g)
    "mg": ("mass", 0.001),
    "g": ("mass", 1.0), "gr": ("mass", 1.0), "grm": ("mass", 1.0),
    "gramm": ("mass", 1.0),
    "kg": ("mass", 1000.0), "kilo": ("mass", 1000.0),
    "kilogramm": ("mass", 1000.0),
    "pfund": ("mass", 500.0), "pfd": ("mass", 500.0),
    # Volumen (Basis ml)
    "ml": ("volume", 1.0), "milliliter": ("volume", 1.0),
    "cl": ("volume", 10.0), "zentiliter": ("volume", 10.0),
    "dl": ("volume", 100.0), "deziliter": ("volume", 100.0),
    "l": ("volume", 1000.0), "ltr": ("volume", 1000.0),
    "liter": ("volume", 1000.0),
    # Löffel (Basis TL; 1 EL = 3 TL)
    "tl": ("spoon", 1.0), "teel": ("spoon", 1.0), "teelöffel": ("spoon", 1.0),
    "el": ("spoon", 3.0), "essl": ("spoon", 3.0), "eßl": ("spoon", 3.0),
    "esslöffel": ("spoon", 3.0), "eßlöffel": ("spoon", 3.0),
}

# Anzeige je Gruppe (größte Einheit zuerst) und feste Reihenfolge der Gruppen.
_GROUP_DISPLAY: dict[str, list[tuple[str, float]]] = {
    "mass": [("kg", 1000.0), ("g", 1.0)],
    "volume": [("l", 1000.0), ("ml", 1.0)],
    "spoon": [("EL", 3.0), ("TL", 1.0)],
}
_GROUP_ORDER = ("mass", "volume", "spoon")

# Zähleinheiten: kanonischer Name, Plural für die Anzeige, Aliase.
_COUNT_UNITS: list[tuple[str, str, tuple[str, ...]]] = [
    ("Stk", "Stk", ("stk", "stck", "st", "stück", "stueck", "stücke")),
    ("Pck", "Pck", ("pck", "pk", "pkg", "pkt", "pack", "päckchen",
                    "packung", "packungen")),
    ("Dose", "Dosen", ("dose", "dosen")),
    ("Glas", "Gläser", ("glas", "gläser")),
    ("Flasche", "Flaschen", ("flasche", "flaschen", "fl")),
    ("Becher", "Becher", ("becher",)),
    ("Bund", "Bund", ("bund", "bd", "bunde")),
    ("Prise", "Prisen", ("prise", "prisen")),
    ("Msp.", "Msp.", ("msp", "messerspitze", "messerspitzen")),
    ("Zehe", "Zehen", ("zehe", "zehen")),
    ("Scheibe", "Scheiben", ("scheibe", "scheiben")),
    ("Stange", "Stangen", ("stange", "stangen")),
    ("Blatt", "Blätter", ("blatt", "blätter")),
    ("Zweig", "Zweige", ("zweig", "zweige")),
    ("Stiel", "Stiele", ("stiel", "stiele")),
    ("Kopf", "Köpfe", ("kopf", "köpfe")),
    ("Knolle", "Knollen", ("knolle", "knollen")),
    ("Tasse", "Tassen", ("tasse", "tassen")),
    ("Würfel", "Würfel", ("würfel",)),
    ("Beutel", "Beutel", ("beutel",)),
    ("Tüte", "Tüten", ("tüte", "tüten")),
    ("Handvoll", "Handvoll", ("handvoll",)),
    ("Schuss", "Schuss", ("schuss",)),
    ("Spritzer", "Spritzer", ("spritzer",)),
    ("Tropfen", "Tropfen", ("tropfen",)),
    ("Kugel", "Kugeln", ("kugel", "kugeln")),
    ("Rolle", "Rollen", ("rolle", "rollen")),
    ("Schale", "Schalen", ("schale", "schalen")),
    ("Tafel", "Tafeln", ("tafel", "tafeln")),
    ("Netz", "Netze", ("netz", "netze")),
]
_COUNT_ALIAS: dict[str, str] = {
    alias: canon for canon, _, aliases in _COUNT_UNITS for alias in aliases
}
_COUNT_PLURAL: dict[str, str] = {canon: plural for canon, plural, _ in _COUNT_UNITS}
# „2 x Eier“, „Eier 2x“: das x ist nur ein Stück-Zeichen.
_BARE_ALIASES = {"x", "×"}

# Mengen ohne Zahl. Kanonische Anzeige -> Schreibweisen (Regex, ganzer Text).
_VAGUE: list[tuple[str, str]] = [
    ("n. B.", r"n\.?\s*b\.?|nach\s+belieben|nach\s+geschmack|nach\s+bedarf"),
    ("etwas", r"etwas|ein\s+wenig|wenig|ein\s+bisschen|ein\s+bissl"),
    ("ein paar", r"ein\s+paar|einige"),
    ("optional", r"optional|evtl\.?|eventuell"),
]
_VAGUE_ALT = "|".join(f"(?:{pat})" for _, pat in _VAGUE)
_VAGUE_COMPILED = [(canon, re.compile(rf"^(?:{pat})$", re.I)) for canon, pat in _VAGUE]

# ---------------------------------------------------------------------------
# Zahlen
# ---------------------------------------------------------------------------

_FRACTIONS = {
    "½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3",
    "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8", "⅕": "1/5",
}
_FRACTION_RE = re.compile(r"(\d)?\s*([" + "".join(_FRACTIONS) + r"])")

# „1 1/2“ | „1/2“ | „0,5“ | „150“
_NUM = r"(?:\d+\s+\d+\s*/\s*\d+|\d+(?:[.,]\d+)?\s*/\s*\d+|\d+(?:[.,]\d+)?)"
_RANGE_SEP = r"\s*(?:-|–|—|bis)\s*"
_QTY_CORE = rf"(?P<n1>{_NUM})(?:{_RANGE_SEP}(?P<n2>{_NUM}))?"
_UNIT_TOKEN = r"[A-Za-zÄÖÜäöüß×]+\.?"

_NUMBER_WORDS: dict[str, str] = {
    "eineinhalb": "1,5", "anderthalb": "1,5",
    "ein halber": "0,5", "eine halbe": "0,5", "ein halbes": "0,5",
    "halber": "0,5", "halbe": "0,5", "halbes": "0,5", "halb": "0,5",
    "ein": "1", "eine": "1", "einen": "1", "einem": "1", "einer": "1",
    "eines": "1",
    "zwei": "2", "drei": "3", "vier": "4", "fünf": "5", "sechs": "6",
    "sieben": "7", "acht": "8", "neun": "9", "zehn": "10", "elf": "11",
    "zwölf": "12",
}
_NUMBER_WORD_RE = re.compile(
    r"^\s*(" + "|".join(
        re.escape(w).replace(r"\ ", r"\s+")
        for w in sorted(_NUMBER_WORDS, key=len, reverse=True)
    ) + r")\s+(?=\S)",
    re.I,
)


@dataclass
class _Quantity:
    """Geparste Mengenangabe. Privat — externe Module nutzen `aggregate`."""
    amount: float
    unit: str       # kanonisch: Messeinheit klein ("g", "tl"), Zähleinheit
                    # wie angezeigt ("Stk", "Dose"), "" ohne Einheit,
                    # sonst die unbekannte Einheit klein
    unit_raw: str   # Original-Casing wie eingegeben (für unbekannte Einheiten)
    raw: str        # ungeparster Originaltext


def _prepare(text: str) -> str:
    """Unicode-Brüche ausschreiben, Bruchstrich vereinheitlichen."""
    text = text.replace("⁄", "/").replace("\u00a0", " ")

    def _frac(m: re.Match[str]) -> str:
        whole, frac = m.group(1), _FRACTIONS[m.group(2)]
        return f"{whole} {frac}" if whole else frac

    return _FRACTION_RE.sub(_frac, text).strip()


def _unit_kind(token: str) -> tuple[str, str] | None:
    """Ordnet ein Einheiten-Token ein: (Art, kanonisch) oder None, wenn unbekannt.
    Art ist "measure", "count" oder "bare"."""
    t = token.strip().rstrip(".").lower()
    if t in _MEASURES:
        return "measure", t
    if t in _COUNT_ALIAS:
        return "count", _COUNT_ALIAS[t]
    if t in _BARE_ALIASES:
        return "bare", ""
    return None


def _parse_num(s: str) -> float | None:
    s = s.strip()
    mixed = re.fullmatch(r"(\d+)\s+(\d+)\s*/\s*(\d+)", s)
    if mixed:
        whole, num, den = (int(x) for x in mixed.groups())
        return whole + num / den if den else None
    s = s.replace(" ", "")
    # Tausenderpunkt: „1.000“, „2.500“
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    s = s.replace(",", ".")
    if "/" in s:
        try:
            num, den = s.split("/")
            d = float(den)
            return float(num) / d if d else None
        except ValueError:
            return None
    try:
        return float(s)
    except ValueError:
        return None


def _amount(m: re.Match[str]) -> float | None:
    a1 = _parse_num(m.group("n1"))
    if a1 is None:
        return None
    if m.group("n2"):
        a2 = _parse_num(m.group("n2"))
        if a2 is not None:
            # Spanne: obere Grenze, damit genug gekauft wird
            return max(a1, a2)
    return a1


_QTY_RE = re.compile(rf"^\s*(?:[x×]\s*)?{_QTY_CORE}\s*(?P<unit>{_UNIT_TOKEN})?\s*$", re.I)


def parse_qty(text: str | None) -> _Quantity | None:
    """Parst eine reine Mengenangabe („70 g“, „1-2 EL“, „½ TL“, „2 Stück“).
    Unbekannte Einheiten („1 Tütchen“) werden mit Original-Schreibweise
    durchgereicht. Mengen ohne Zahl („etwas“) → None, siehe `_vague`."""
    if not text or not text.strip() or _vague(text) is not None:
        return None
    prepared = _prepare(text)
    word = _NUMBER_WORD_RE.match(prepared + " ")
    if word and prepared[word.end():].strip():
        prepared = _NUMBER_WORDS[_norm_ws(word.group(1)).lower()] + " " + prepared[word.end():]
    m = _QTY_RE.match(prepared)
    if not m:
        return None
    amount = _amount(m)
    if amount is None:
        return None
    unit_raw = (m.group("unit") or "").strip().rstrip(".")
    kind = _unit_kind(unit_raw) if unit_raw else ("bare", "")
    unit = kind[1] if kind else unit_raw.lower()
    return _Quantity(amount=amount, unit=unit, unit_raw=unit_raw, raw=text.strip())


def _vague(text: str) -> str | None:
    t = _norm_ws(text.strip().strip(",;:-–").strip())
    for canon, rx in _VAGUE_COMPILED:
        if rx.match(t):
            return canon
    return None


def _is_qty_text(text: str) -> bool:
    """True, wenn der Text komplett eine Mengenangabe ist (auch „70 g + 1 Stk“)."""
    parts = [p for p in text.split("+") if p.strip()]
    if not parts:
        return False
    for p in parts:
        q = parse_qty(p)
        if q is not None:
            continue
        if _vague(p) is None:
            return False
    return True


# ---------------------------------------------------------------------------
# Zeile zerlegen
# ---------------------------------------------------------------------------

_PARENS_TAIL_RE = re.compile(r"\s*\(([^()]*)\)\s*$")
_LEAD_RE = re.compile(rf"^(?:[x×]\s*)?{_QTY_CORE}\s*(?P<rest>.*)$", re.I | re.S)
_LEAD_UNIT_RE = re.compile(
    rf"^(?:(?:sehr\s+)?(?:groß|klein|mittelgroß)\w*\s+)?"
    rf"(?P<unit>{_UNIT_TOKEN})(?=[\s,:;]|$)\s*(?P<name>.*)$",
    re.S | re.I,
)
# „2 Becher à 200 g“, „6 x 1,5 l“: die Zahl hinten ist eine Packungsgröße.
_MULTIPLIER_BEFORE_RE = re.compile(r"(?:\d\s*[x×]|(?:^|\s)(?:à|a|je|zu))\s*$", re.I)
_TRAIL_RE = re.compile(
    rf"^(?P<name>.+?)(?:\s*[:;,]\s*|\s+[-–—]\s+|\s+)(?:[x×]\s*)?{_QTY_CORE}"
    rf"\s*(?P<unit>{_UNIT_TOKEN})?\s*$",
    re.I,
)
_LEAD_VAGUE_RE = re.compile(rf"^(?P<v>{_VAGUE_ALT})\s+(?P<name>\S.*)$", re.I)
_TRAIL_VAGUE_RE = re.compile(
    rf"^(?P<name>.+?)(?:\s*[:;,]\s*|\s+[-–—]\s+|\s+)(?P<v>{_VAGUE_ALT})\s*$", re.I
)
# Hinter diesen Wörtern ist eine Zahl Teil des Namens („Mehl Type 405“).
_NAME_NUMBER_PREFIX_RE = re.compile(r"(?:^|\s)(?:type|typ|nr\.?|no\.?|größe|gr\.)$", re.I)
_MAX_BARE_TRAILING = 99


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _clean_name(name: str) -> str:
    return _norm_ws(name.strip().strip(",;:-–—").strip())


def _leading_qty(text: str) -> tuple[str, str] | None:
    """„150g Mehl“ → („Mehl“, „150g“); „1 Dose Tomaten“ → („Tomaten“, „1 Dose“)."""
    word = _NUMBER_WORD_RE.match(text)
    if word:
        text = _NUMBER_WORDS[_norm_ws(word.group(1)).lower()] + " " + text[word.end():]
    m = _LEAD_RE.match(text)
    if not m or _amount(m) is None:
        return None
    rest = m.group("rest")
    qty_text = text[: m.start("rest")].strip()
    um = _LEAD_UNIT_RE.match(rest)
    if um and _unit_kind(um.group("unit")) is not None:
        qty_text = f"{qty_text} {um.group('unit')}".strip()
        rest = um.group("name")
    # Name muss mit einem Buchstaben anfangen („7-Kräuter-Mischung“ bleibt ganz).
    if not re.match(r"[A-Za-zÄÖÜäöüß]", rest):
        return None
    return _clean_name(rest), qty_text


def _trailing_qty(text: str) -> tuple[str, str] | None:
    """„Zwiebeln 5Stk“ → („Zwiebeln“, „5Stk“); „Mehl: 200g“, „Milch - 1L“, „Eier 4“."""
    m = _TRAIL_RE.match(text)
    if not m or _amount(m) is None:
        return None
    if _MULTIPLIER_BEFORE_RE.search(text[: m.start("n1")]):
        return None
    unit = m.group("unit")
    name = m.group("name")
    if unit:
        if _unit_kind(unit) is None:
            return None
    else:
        # Nackte Zahl hinten nur als kleine ganze Stückzahl, nicht nach „Type“.
        if _NAME_NUMBER_PREFIX_RE.search(name):
            return None
        for n in (m.group("n1"), m.group("n2")):
            if n and not re.fullmatch(r"\d+(?:\s+\d+/\d+|/\d+)?", n.strip()):
                return None
        if (_amount(m) or 0) > _MAX_BARE_TRAILING:
            return None
    if not re.search(r"[A-Za-zÄÖÜäöüß]", name):
        return None
    qty_text = text[m.end("name"):].strip().lstrip(":;,-–—").strip()
    return _clean_name(name), qty_text


def parse_item(summary: str) -> tuple[str, list[str]]:
    """Zerlegt eine Listenzeile in (Zutat, [Mengen]).

    Erkennt Menge vorne („150 G Mehl“, „½ TL Salz“, „2-3 Knoblauchzehen“,
    „eine Zwiebel“), hinten („Eier 4“, „Zwiebeln 5Stk“, „Mehl: 200g“,
    „Milch - 1L“), in Klammern („Zwiebeln (70 g + 1 Stk)“) und ohne Zahl
    („etwas Pfeffer“, „Salz n. B.“). Ohne erkannte Menge bleibt die Zeile
    unverändert der Name."""
    text = _norm_ws(_prepare(summary or ""))
    if not text:
        return "", []
    qtys: list[str] = []

    m = _PARENS_TAIL_RE.search(text)
    if m and _is_qty_text(m.group(1)):
        qtys.extend(p.strip() for p in m.group(1).split("+") if p.strip())
        text = text[: m.start()].strip()

    vm = _LEAD_VAGUE_RE.match(text) or _TRAIL_VAGUE_RE.match(text)
    if vm:
        return _clean_name(vm.group("name")), [vm.group("v")] + qtys

    found = _leading_qty(text) or _trailing_qty(text)
    if found:
        name, q = found
        return name, [q] + qtys
    return text, qtys


def split_name_qty(summary: str) -> tuple[str, str]:
    """Kompatibilität: (Name, erste Menge oder "")."""
    name, qtys = parse_item(summary)
    if not name:
        return (summary or "").strip(), ""
    return name, " + ".join(qtys)


# ---------------------------------------------------------------------------
# Grundform
# ---------------------------------------------------------------------------

_UMLAUTS = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})

# Unregelmäßige oder zu kurze Wörter (Schlüssel bereits umlaut-gefaltet).
_STEM_EXCEPTIONS: dict[str, str] = {
    "eier": "ei",
    "ole": "ol",          # Öle
    "blatter": "blatt",   # Blätter
    "tees": "tee",
}
# Bewusst nicht zusammengelegt: „Kraut“ (Kohl) und „Kräuter“ (Kräutermischung).

_SIZE_WORDS = re.compile(r"^(?:sehr\s+)?(?:gross|klein|mittelgross|mittel)(?:e|er|es|en|em)?$")


def _stem(word: str) -> str:
    """Kappt genau eine Plural-Endung des letzten Wortes, nur wenn ein
    ausreichend langer Stamm übrig bleibt."""
    if word in _STEM_EXCEPTIONS:
        return _STEM_EXCEPTIONS[word]
    if not word.isalpha():
        return word
    if word.endswith("en") and len(word) - 2 >= 3:
        return word[:-2]                      # Tomaten, Zehen, Bohnen
    if word.endswith(("ln", "rn")) and len(word) - 1 >= 3:
        return word[:-1]                      # Zwiebeln, Kartoffeln
    if word.endswith("e") and len(word) - 1 >= 3:
        return word[:-1]                      # Tomate, Nüsse, Gänse
    if (
        word.endswith("s")
        and len(word) - 1 >= 4
        and word[-2] in "aoiuynt"
    ):
        return word[:-1]                      # Avocados, Chilis, Champignons
    return word


def ingredient_key(name: str) -> str:
    """Vergleichsschlüssel einer Zutat: klein, Umlaute gefaltet, Größenangaben
    weg, letztes Wort (der Kopf des Kompositums) auf die Grundform gebracht.
    Vorangestellte Wörter bleiben, darum bleibt „Saure Sahne“ ≠ „Sahne“."""
    s = (name or "").lower().translate(_UMLAUTS)
    s = re.sub(r"(?<=\w)-(?=\w)", "", s)          # Knoblauch-Zehen
    s = re.sub(r"[^\w\s%]", " ", s)               # Satzzeichen, Klammern
    tokens = s.split()
    trimmed = [t for t in tokens if not _SIZE_WORDS.match(t.translate(_UMLAUTS))]
    tokens = trimmed or tokens
    if not tokens:
        return ""
    tokens[-1] = _stem(tokens[-1])
    return " ".join(tokens)


# ---------------------------------------------------------------------------
# Aggregieren
# ---------------------------------------------------------------------------

def aggregate(quantities: Iterable[str | None]) -> str:
    """Aggregiert rohe Mengenangaben zu einem kompakten Anzeige-Text.

    * Gleiche Gruppe wird umgerechnet und summiert (g/kg, ml/cl/dl/l, TL/EL).
    * Stückzahlen ohne Einheit und „Stk“ landen im selben Topf.
    * Nicht Vergleichbares steht nebeneinander: „100 g + 2 Stk“.
    * Mengen ohne Zahl („etwas“, „n. B.“) nur, wenn es keine Zahl gibt.
    """
    parts: list[str] = []
    for q in quantities:
        if q and q.strip():
            parts.extend(p.strip() for p in q.split("+") if p.strip())
    if not parts:
        return ""

    by_group: dict[str, float] = {}
    counts: dict[str, float] = {}     # kanonische Zähleinheit -> Summe
    count_order: list[str] = []       # "" steht für Stückzahl ohne Einheit
    unknown: dict[str, tuple[str, float]] = {}  # lower -> (Anzeige, Summe)
    unparseable: list[str] = []
    vague: list[str] = []

    for raw in parts:
        p = parse_qty(raw)
        if p is None:
            v = _vague(raw)
            if v is not None:
                if v not in vague:
                    vague.append(v)
            elif raw not in unparseable:
                unparseable.append(raw)
            continue
        kind = _unit_kind(p.unit) if p.unit else ("bare", "")
        if kind and kind[0] == "measure":
            group, factor = _MEASURES[p.unit]
            by_group[group] = by_group.get(group, 0.0) + p.amount * factor
        elif kind:
            # Stückzahl ohne Einheit und „Stk“ teilen sich einen Topf.
            unit = kind[1] or "Stk"
            counts[unit] = counts.get(unit, 0.0) + p.amount
            if unit not in count_order:
                count_order.append(unit)
        else:
            disp, total = unknown.get(p.unit, (p.unit_raw, 0.0))
            unknown[p.unit] = (disp, total + p.amount)

    has_stk_unit = any(
        (q := parse_qty(r)) is not None and q.unit == "Stk" for r in parts
    )
    out: list[str] = []
    for group in _GROUP_ORDER:
        if group in by_group:
            unit, amount = _pick_display_unit(group, by_group[group])
            out.append(f"{_fmt_num(amount)} {unit}")
    n_numeric_kinds = len(out) + len(counts) + len(unknown)
    for unit in count_order:
        total = counts[unit]
        if unit == "Stk" and not has_stk_unit and n_numeric_kinds == 1:
            out.append(_fmt_num(total))  # „Eier 4“ bleibt „4“
        else:
            label = _COUNT_PLURAL.get(unit, unit) if total > 1 else unit
            out.append(f"{_fmt_num(total)} {label}")
    for disp, total in unknown.values():
        out.append(f"{_fmt_num(total)} {disp}")
    out.extend(unparseable)
    if not out:
        out.extend(vague)
    return " + ".join(out)


def merge_items(entries: Iterable[tuple[str, str | None]]) -> list[str]:
    """Fasst Listeneinträge mit gleicher Zutat zusammen.

    `entries`: (Zeile, zusätzliche Menge) — die zusätzliche Menge ist z. B. das
    description-Feld eines Cookidoo-Items. Ergebnis: fertige Einträge
    („Zwiebeln (100 g + 2 Stk)“) in Reihenfolge des ersten Auftretens; der
    Anzeigename ist der zuerst gesehene."""
    groups: dict[str, tuple[str, list[str]]] = {}
    for summary, extra in entries:
        raw = _norm_ws(summary or "")
        if not raw:
            continue
        name, qtys = parse_item(raw)
        if not name:
            name, qtys = raw, []
        if extra and extra.strip():
            qtys.append(extra.strip())
        key = ingredient_key(name) or name.lower()
        if key not in groups:
            groups[key] = (name, [])
        groups[key][1].extend(qtys)

    result: list[str] = []
    for name, qtys in groups.values():
        agg = aggregate(qtys)
        result.append(f"{name} ({agg})" if agg else name)
    return result


def build_entries(
    cookidoo_open: Iterable[dict],
    keep_open: Iterable[dict],
    already_merged: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[tuple[str, str]], list[str]]:
    """Baut die Eingabe für `merge_items` aus offenen Todo-Items.

    Rückgabe: (entries, cookidoo_refs_zum_Abhaken). Cookidoo-Items, deren
    Referenz in `already_merged` steht, sind schon in einer früheren Keep-
    Zeile enthalten (ihr Abhaken war fehlgeschlagen): Sie werden erneut
    abgehakt, ihre Menge aber nicht noch einmal addiert — sonst wüchse sie
    bei jedem Sync."""
    # Keep zuerst: der Name, der schon auf der Liste steht, bleibt stehen
    # (stabiler Cache-Key für die Kategorie, kein Hin und Her Zwiebel/Zwiebeln).
    entries: list[tuple[str, str]] = [
        ((it.get("summary") or "").strip(), "") for it in keep_open
    ]
    to_complete: list[str] = []
    for it in cookidoo_open:
        summary = (it.get("summary") or "").strip()
        if not summary:
            continue
        ref = it.get("uid") or summary
        to_complete.append(ref)
        if ref in already_merged:
            continue
        entries.append((summary, (it.get("description") or "").strip()))
    return entries, to_complete


def _pick_display_unit(group: str, canonical_total: float) -> tuple[str, float]:
    for unit, factor in _GROUP_DISPLAY[group]:
        if canonical_total >= factor:
            return unit, canonical_total / factor
    smallest_unit, smallest_factor = _GROUP_DISPLAY[group][-1]
    return smallest_unit, canonical_total / smallest_factor


def _fmt_num(x: float) -> str:
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")


# ---------------------------------------------------------------------------
# Hilfen für Klassifizierung / Vergleich
# ---------------------------------------------------------------------------

_ANY_PARENS_TAIL_RE = re.compile(r"\s*\([^)]*\)\s*$")


def normalize_for_dedup(summary: str) -> str:
    s = strip_qty_parens(summary).lower()
    return re.sub(r"\s+", " ", s)


def strip_qty_parens(summary: str) -> str:
    """Entfernt den Klammer-Teil am Ende (für stabile Cache-Keys). Case bleibt."""
    return _ANY_PARENS_TAIL_RE.sub("", summary).strip()
