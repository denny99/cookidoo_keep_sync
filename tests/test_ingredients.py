"""Tabellentests: frei getippte Zeilen → Zutat + Menge, Grundform, Zusammenfassen."""
from __future__ import annotations

import pytest

from quantities import aggregate, ingredient_key, merge_items, parse_item

# ---------------------------------------------------------------------------
# Eine Zeile → (Zutat, normalisierte Menge)
# ---------------------------------------------------------------------------
LINES: list[tuple[str, str, str]] = [
    # Zahl vor der Zutat, Einheit in allen Schreibweisen
    ("150g Mehl", "Mehl", "150 g"),
    ("150 g Mehl", "Mehl", "150 g"),
    ("150 G Mehl", "Mehl", "150 g"),
    ("150gr Mehl", "Mehl", "150 g"),
    ("150 gr. Mehl", "Mehl", "150 g"),
    ("150 Gramm Mehl", "Mehl", "150 g"),
    ("0,5 kg Mehl", "Mehl", "500 g"),
    ("0.5 kg Mehl", "Mehl", "500 g"),
    ("1,5 kg Kartoffeln", "Kartoffeln", "1,5 kg"),
    ("1.000 g Mehl", "Mehl", "1 kg"),
    ("1 Pfund Hackfleisch", "Hackfleisch", "500 g"),
    ("1/2 l Milch", "Milch", "500 ml"),
    ("1 L Milch", "Milch", "1 l"),
    ("1 Ltr. Milch", "Milch", "1 l"),
    ("250 ml Sahne", "Sahne", "250 ml"),
    ("2 dl Sahne", "Sahne", "200 ml"),
    ("4 cl Rum", "Rum", "40 ml"),
    ("½ TL Salz", "Salz", "0,5 TL"),
    ("1½ TL Salz", "Salz", "1,5 TL"),
    ("1 1/2 TL Salz", "Salz", "1,5 TL"),
    ("¼ l Brühe", "Brühe", "250 ml"),
    ("2 EL Olivenöl", "Olivenöl", "2 EL"),
    ("2 Essl. Olivenöl", "Olivenöl", "2 EL"),
    ("2 Eßl. Olivenöl", "Olivenöl", "2 EL"),
    ("1 TL Zucker", "Zucker", "1 TL"),
    ("1 Teel. Zucker", "Zucker", "1 TL"),
    ("1 Tl Zucker", "Zucker", "1 TL"),
    # Zahl hinter der Zutat
    ("Eier 4", "Eier", "4"),
    ("Eier 4 Stk", "Eier", "4 Stk"),
    ("Zwiebeln 5Stk", "Zwiebeln", "5 Stk"),
    ("Zwiebeln 5 Stk.", "Zwiebeln", "5 Stk"),
    ("Zwiebeln 5 Stück", "Zwiebeln", "5 Stk"),
    ("Zwiebeln 5 Stck", "Zwiebeln", "5 Stk"),
    ("Zwiebeln 2x", "Zwiebeln", "2"),
    ("Zwiebeln x2", "Zwiebeln", "2"),
    ("Mehl: 200g", "Mehl", "200 g"),
    ("Mehl 200 g", "Mehl", "200 g"),
    ("Milch - 1L", "Milch", "1 l"),
    ("Milch – 1 l", "Milch", "1 l"),
    ("Tomaten, 200g", "Tomaten", "200 g"),
    ("Petersilie 1 Bund", "Petersilie", "1 Bund"),
    ("Tomaten 2 Dosen", "Tomaten", "2 Dosen"),
    ("Knoblauch 2 Zehen", "Knoblauch", "2 Zehen"),
    # Spannen, Stückzahlen, Zähleinheiten
    ("2-3 Knoblauchzehen", "Knoblauchzehen", "3"),
    ("2 - 3 Knoblauchzehen", "Knoblauchzehen", "3"),
    ("2–3 Knoblauchzehen", "Knoblauchzehen", "3"),
    ("2 bis 3 Knoblauchzehen", "Knoblauchzehen", "3"),
    ("Zwiebeln 2-3", "Zwiebeln", "3"),
    ("2 Eier", "Eier", "2"),
    ("2x Eier", "Eier", "2"),
    ("2 x Eier", "Eier", "2"),
    ("2Eier", "Eier", "2"),
    ("1 Stück Ingwer", "Ingwer", "1 Stk"),
    ("1 St. Ingwer", "Ingwer", "1 Stk"),
    ("1 Prise Salz", "Salz", "1 Prise"),
    ("2 Prisen Salz", "Salz", "2 Prisen"),
    ("1 Msp. Muskat", "Muskat", "1 Msp."),
    ("1 Bund Petersilie", "Petersilie", "1 Bund"),
    ("1 Bd. Schnittlauch", "Schnittlauch", "1 Bund"),
    ("1 Dose Tomaten", "Tomaten", "1 Dose"),
    ("2 Dosen Tomaten", "Tomaten", "2 Dosen"),
    ("1 Pck. Backpulver", "Backpulver", "1 Pck"),
    ("1 Päckchen Vanillezucker", "Vanillezucker", "1 Pck"),
    ("1 Packung Nudeln", "Nudeln", "1 Pck"),
    ("1 Pkg. Hefe", "Hefe", "1 Pck"),
    ("1 Würfel Hefe", "Hefe", "1 Würfel"),
    ("1 Becher Schmand", "Schmand", "1 Becher"),
    ("1 Glas Gurken", "Gurken", "1 Glas"),
    ("2 Scheiben Käse", "Käse", "2 Scheiben"),
    ("1 Stange Lauch", "Lauch", "1 Stange"),
    ("2 Zweige Rosmarin", "Rosmarin", "2 Zweige"),
    ("1 Kopf Salat", "Salat", "1 Kopf"),
    ("1 Handvoll Rucola", "Rucola", "1 Handvoll"),
    ("1 Schuss Weißwein", "Weißwein", "1 Schuss"),
    ("3 Blatt Gelatine", "Gelatine", "3 Blätter"),
    # Zahlwörter
    ("eine Zwiebel", "Zwiebel", "1"),
    ("Ein Ei", "Ei", "1"),
    ("zwei Eier", "Eier", "2"),
    ("eine Prise Salz", "Salz", "1 Prise"),
    ("eine halbe Zitrone", "Zitrone", "0,5"),
    ("anderthalb Liter Milch", "Milch", "1,5 l"),
    # Ohne Zahl
    ("etwas Pfeffer", "Pfeffer", "etwas"),
    ("Etwas Pfeffer", "Pfeffer", "etwas"),
    ("ein wenig Zimt", "Zimt", "etwas"),
    ("Pfeffer n. B.", "Pfeffer", "n. B."),
    ("Pfeffer n.B.", "Pfeffer", "n. B."),
    ("Pfeffer, nach Belieben", "Pfeffer", "n. B."),
    ("Salz nach Geschmack", "Salz", "n. B."),
    ("ein paar Cherrytomaten", "Cherrytomaten", "ein paar"),
    # Unsere eigene Ausgabe kommt wieder heraus
    ("Zwiebeln (70 g)", "Zwiebeln", "70 g"),
    ("Zwiebeln (100 g + 2 Stk)", "Zwiebeln", "100 g + 2 Stk"),
    ("Eier (6)", "Eier", "6"),
    ("Pfeffer (n. B.)", "Pfeffer", "n. B."),
    # Kein Mengenteil: bleibt wie es ist
    ("Mehl Type 405", "Mehl Type 405", ""),
    ("Weizenmehl 550", "Weizenmehl 550", ""),
    ("Mehl (Type 405)", "Mehl (Type 405)", ""),
    ("Tomaten (Bio)", "Tomaten (Bio)", ""),
    ("Milch 3,5", "Milch 3,5", ""),
    ("Milch 3,5%", "Milch 3,5%", ""),
    ("7-Kräuter-Mischung", "7-Kräuter-Mischung", ""),
    ("Pizza 4 Jahreszeiten", "Pizza 4 Jahreszeiten", ""),
    ("Salz und Pfeffer", "Salz und Pfeffer", ""),
    ("Paprika, edelsüß", "Paprika, edelsüß", ""),
    ("Eis", "Eis", ""),
    ("Einkaufstüten", "Einkaufstüten", ""),
    ("Achterbahn-Lolli", "Achterbahn-Lolli", ""),
    ("Sahne 2 Becher à 200g", "Sahne 2 Becher à 200g", ""),
    ("Wasser 6 x 1,5 l", "Wasser 6 x 1,5 l", ""),
    ("1 kleine Dose Mais", "Mais", "1 Dose"),
    ("3 Zehen Knoblauch", "Knoblauch", "3 Zehen"),
    ("Eier, 10 Stück", "Eier", "10 Stk"),
    ("Kokosmilch 400 ml", "Kokosmilch", "400 ml"),
    # Mehr als eine Mengenangabe: Klammer und vorne
    ("Mehl Type 405 1 kg", "Mehl Type 405", "1 kg"),
    ("2 Zwiebeln (100 g)", "Zwiebeln", "100 g + 2 Stk"),
]


@pytest.mark.parametrize("line,name,qty", LINES, ids=[x[0] for x in LINES])
def test_parse_line(line: str, name: str, qty: str):
    got_name, qtys = parse_item(line)
    assert (got_name, aggregate(qtys)) == (name, qty)


# ---------------------------------------------------------------------------
# Grundform: Singular/Plural zusammen, Verschiedenes getrennt
# ---------------------------------------------------------------------------
SAME: list[tuple[str, str]] = [
    ("Zwiebel", "Zwiebeln"),
    ("Ei", "Eier"),
    ("Tomate", "Tomaten"),
    ("Karotte", "Karotten"),
    ("Kartoffel", "Kartoffeln"),
    ("Knoblauchzehe", "Knoblauchzehen"),
    ("Knoblauchzehe", "Knoblauch-Zehen"),
    ("Apfel", "Äpfel"),
    ("Nuss", "Nüsse"),
    ("Haselnuss", "Haselnüsse"),
    ("Gans", "Gänse"),
    ("Möhre", "Möhren"),
    ("Bohne", "Bohnen"),
    ("Nudel", "Nudeln"),
    ("Zitrone", "Zitronen"),
    ("Banane", "Bananen"),
    ("Erdbeere", "Erdbeeren"),
    ("Pilz", "Pilze"),
    ("Keks", "Kekse"),
    ("Wein", "Weine"),
    ("Avocado", "Avocados"),
    ("Chili", "Chilis"),
    ("Champignon", "Champignons"),
    ("Paprikaschote", "Paprikaschoten"),
    ("Frühlingszwiebel", "Frühlingszwiebeln"),
    ("Öl", "Öle"),
    ("Blatt", "Blätter"),
    ("zwiebeln", "ZWIEBEL"),
    ("Zwiebel", "große Zwiebeln"),
    ("Kartoffeln", "kleine Kartoffeln"),
    ("rote Zwiebel", "rote Zwiebeln"),
]

DIFFERENT: list[tuple[str, str]] = [
    ("Paprika", "Paprikapulver"),
    ("Paprika", "Paprikaschote"),
    ("Paprika", "Paprika, edelsüß"),
    ("Sahne", "Saure Sahne"),
    ("Sahne", "Schlagsahne"),
    ("Tomate", "Tomatenmark"),
    ("Tomaten", "Cherrytomaten"),
    ("Zwiebel", "rote Zwiebel"),
    ("Zwiebel", "Frühlingszwiebel"),
    ("Ei", "Eis"),
    ("Ei", "Eigelb"),
    ("Reis", "Reisnudeln"),
    ("Mais", "Maismehl"),
    ("Kraut", "Kräuter"),
    ("Öl", "Olivenöl"),
    ("Mehl Type 405", "Mehl Type 550"),
    ("Mehl", "Mehl (Type 405)"),
    ("Hefe", "Trockenhefe"),
    ("Butter", "Butterschmalz"),
    ("Knoblauch", "Knoblauchzehen"),
    ("Salz", "Meersalz"),
    ("Kokos", "Kokosmilch"),
]


@pytest.mark.parametrize("a,b", SAME, ids=[f"{a}={b}" for a, b in SAME])
def test_same_ingredient(a: str, b: str):
    assert ingredient_key(a) == ingredient_key(b)


@pytest.mark.parametrize("a,b", DIFFERENT, ids=[f"{a}≠{b}" for a, b in DIFFERENT])
def test_different_ingredient(a: str, b: str):
    assert ingredient_key(a) != ingredient_key(b)


# ---------------------------------------------------------------------------
# Zusammenfassen ganzer Listen
# ---------------------------------------------------------------------------
MERGES: list[tuple[list[tuple[str, str]], list[str]]] = [
    # Singular/Plural mit Stückzahlen
    ([("Zwiebeln", "2"), ("Zwiebel", "1")], ["Zwiebeln (3)"]),
    ([("Zwiebeln 5Stk", ""), ("2 Zwiebeln", "")], ["Zwiebeln (7 Stk)"]),
    ([("Ei", "1"), ("Eier 4", "")], ["Ei (5)"]),
    # Umrechnen
    ([("Mehl", "500 g"), ("Mehl", "1 kg")], ["Mehl (1,5 kg)"]),
    ([("150 G Mehl", ""), ("Mehl: 200g", "")], ["Mehl (350 g)"]),
    ([("Milch - 1L", ""), ("1/2 l Milch", ""), ("2 dl Milch", "")], ["Milch (1,7 l)"]),
    ([("1 EL Öl", ""), ("Öl 1 TL", "")], ["Öl (1,33 EL)"]),
    # Nicht Vergleichbares nebeneinander, nicht falsch addiert
    ([("2 Zwiebeln", ""), ("100 g Zwiebeln", "")], ["Zwiebeln (100 g + 2 Stk)"]),
    ([("Butter", "50 g"), ("Butter", "1 EL")], ["Butter (50 g + 1 EL)"]),
    ([("Tomaten", "1 Dose"), ("Tomaten", "200 g"), ("Tomate", "2")],
     ["Tomaten (200 g + 1 Dose + 2 Stk)"]),
    # Ohne Zahl
    ([("etwas Pfeffer", ""), ("Pfeffer n. B.", "")], ["Pfeffer (etwas + n. B.)"]),
    ([("Salz", "1 Prise"), ("etwas Salz", "")], ["Salz (1 Prise)"]),
    ([("Salz", ""), ("Salz", "")], ["Salz"]),
    # Cookidoo + handgeschriebenes Keep-Item
    ([("Zwiebeln", "70 g"), ("Zwiebeln (100 g)", "")], ["Zwiebeln (170 g)"]),
    ([("Knoblauchzehen", "2"), ("2-3 Knoblauchzehen", "")], ["Knoblauchzehen (5)"]),
    # Verschiedenes bleibt getrennt, Reihenfolge = erstes Auftreten
    ([("Sahne", "200 g"), ("Saure Sahne", "1 Becher"), ("Paprika", "1"),
      ("Paprikapulver", "1 TL")],
     ["Sahne (200 g)", "Saure Sahne (1 Becher)", "Paprika (1)", "Paprikapulver (1 TL)"]),
    ([("Mehl (Type 405)", ""), ("Mehl", "200 g")], ["Mehl (Type 405)", "Mehl (200 g)"]),
    # Unbekannte Einheit bleibt erhalten
    ([("Vanillezucker", "1 Tütchen"), ("Vanillezucker", "1 Tütchen")],
     ["Vanillezucker (2 Tütchen)"]),
]


@pytest.mark.parametrize("entries,expected", MERGES, ids=[str(e[0]) for e in MERGES])
def test_merge(entries, expected):
    assert merge_items(entries) == expected


@pytest.mark.parametrize("entries,expected", MERGES, ids=[str(e[0]) for e in MERGES])
def test_merge_is_idempotent(entries, expected):
    """Die eigene Ausgabe muss unverändert durchlaufen, sonst schreibt der Sync
    die Keep-Liste bei jedem Lauf neu."""
    once = merge_items(entries)
    again = merge_items([(s, "") for s in once])
    assert again == once


@pytest.mark.parametrize("line,name,qty", LINES, ids=[x[0] for x in LINES])
def test_single_line_output_is_stable(line: str, name: str, qty: str):
    once = merge_items([(line, "")])
    assert merge_items([(s, "") for s in once]) == once


# ---------------------------------------------------------------------------
# Zwei Syncs hintereinander: Abhaken in Cookidoo ist fehlgeschlagen
# ---------------------------------------------------------------------------
from quantities import build_entries  # noqa: E402


def _sync(cookidoo, keep, already_merged=frozenset()):
    entries, refs = build_entries(cookidoo, keep, already_merged)
    return merge_items(entries), refs


def test_failed_complete_does_not_double_count():
    cookidoo = [{"uid": "c1", "summary": "Zwiebeln", "description": "70 g"}]
    keep = [{"summary": "2 Zwiebeln"}]
    first, refs = _sync(cookidoo, keep)
    assert first == ["Zwiebeln (70 g + 2 Stk)"]
    assert refs == ["c1"]
    # Cookidoo-Item ist noch offen (Abhaken fehlgeschlagen), Keep zeigt die Ausgabe.
    keep2 = [{"summary": s} for s in first]
    second, refs2 = _sync(cookidoo, keep2, already_merged=set(refs))
    assert second == first
    assert refs2 == ["c1"]  # wird erneut abgehakt


def test_new_recipe_still_adds():
    keep = [{"summary": "Zwiebeln (70 g)"}]
    cookidoo = [
        {"uid": "c1", "summary": "Zwiebeln", "description": "70 g"},  # alt, offen
        {"uid": "c2", "summary": "Zwiebel", "description": "30 g"},   # neues Rezept
    ]
    result, refs = _sync(cookidoo, keep, already_merged={"c1"})
    assert result == ["Zwiebeln (100 g)"]  # Keep-Name bleibt stehen
    assert refs == ["c1", "c2"]


def test_without_guard_it_would_double_count():
    """Gegenprobe: ohne `already_merged` addiert der zweite Lauf erneut."""
    cookidoo = [{"uid": "c1", "summary": "Zwiebeln", "description": "70 g"}]
    result, _ = _sync(cookidoo, [{"summary": "Zwiebeln (70 g)"}])
    assert result == ["Zwiebeln (140 g)"]
