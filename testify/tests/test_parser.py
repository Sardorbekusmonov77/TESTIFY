from testify.parser import parse_text

SAMPLE = """1. O'zbekiston poytaxti qaysi shahar?
A) Samarqand
B) Toshkent *
C) Buxoro
D) Xiva

2) Eng katta okean?
A. Atlantika
B. Tinch *
C. Hind
Izoh: Tinch okeani eng katta.

3. Suv formulasi
a) CO2
b) H2O
c) O2
Javob: B

Yer shari nechta qit'adan iborat?
A) 5
B) 6 *
C) 7
"""


def test_parse_sample():
    qs = parse_text(SAMPLE)
    assert len(qs) == 4
    q1 = qs[0]
    assert q1["text"] == "O'zbekiston poytaxti qaysi shahar?"
    assert [o["text"] for o in q1["options"]] == ["Samarqand", "Toshkent", "Buxoro", "Xiva"]
    assert [o["correct"] for o in q1["options"]] == [False, True, False, False]
    assert q1["issues"] == []
    assert qs[1]["explanation"] == "Tinch okeani eng katta."
    assert [o["correct"] for o in qs[2]["options"]] == [False, True, False]   # "Javob: B"
    assert qs[3]["text"].startswith("Yer shari")                              # raqamsiz savol
    assert qs[3]["options"][1]["correct"]


def test_detects_missing_correct_and_few_options():
    qs = parse_text("1. Savol\nA) bir\nB) ikki\n\n2. Yolg'iz\nA) faqat\n")
    codes0 = {i["code"] for i in qs[0]["issues"]}
    codes1 = {i["code"] for i in qs[1]["issues"]}
    assert "no_correct" in codes0
    assert {"few_options", "no_correct"} <= codes1


def test_multi_correct_and_long_text():
    qs = parse_text("1. " + "x" * 301 + "\nA) a *\nB) b *\n")
    codes = {i["code"] for i in qs[0]["issues"]}
    assert {"multi_correct", "q_too_long"} <= codes


def test_multiline_and_leading_marker():
    qs = parse_text("1. Uzun savol\ndavomi shu yerda?\n*A) to'g'ri\nB) noto'g'ri\n")
    assert qs[0]["text"] == "Uzun savol davomi shu yerda?"
    assert qs[0]["options"][0] == {"text": "to'g'ri", "correct": True}


def test_empty_and_crlf():
    assert parse_text("") == []
    qs = parse_text("1. Q\r\nA) x\r\nB) y *\r\n")
    assert len(qs) == 1 and qs[0]["options"][1]["correct"]
