import re
def said(f):
    try:
        return repr(f())
    except Exception as x:
        return type(x).__name__ + ": " + str(x)
? said(lambda: re.findall(r"\w+", "héllo wörld, naïve ñandú 日本 a_b x²")) == "['héllo', 'wörld', 'naïve', 'ñandú', '日本', 'a_b', 'x²']"
? said(lambda: re.findall(r"\W", "é-ß 日。")) == "['-', ' ', '。']"
? said(lambda: re.findall(r"\d+", "12 ٣٤ ५ ² ½")) == "['12', '٣٤', '५']"
? said(lambda: re.findall(r"\D+", "1é2٣x")) == "['é', 'x']"
? said(lambda: re.split(r"\s+", "a\xa0b\u2003c\u3000d")) == "['a', 'b', 'c', 'd']"
? said(lambda: re.findall(r"\S+", "a\xa0bé\u2003c")) == "['a', 'bé', 'c']"
? said(lambda: re.sub(r"[^\w\s]", "", "crème-brûlée, ça!")) == "'crèmebrûlée ça'"
? said(lambda: re.sub(r"[^\W\d_]", "x", "é1_ßa")) == "'x1_xx'"
? said(lambda: [m.span() for m in re.finditer(r"\b\w", "élan vital été")]) == '[(0, 1), (5, 6), (11, 12)]'
? said(lambda: re.findall(r"(?a)\w+", "héllo 日本 ab")) == "['h', 'llo', 'ab']"
? said(lambda: re.findall(r"\w+", "héllo", re.ASCII)) == "['h', 'llo']"
? said(lambda: re.findall(r"(?a)[^\W]+|\b", "éa b")) == "['a', '', 'b', '']"
? said(lambda: re.findall(r"(?i)é", "É é e")) == "['É', 'é']"
? said(lambda: re.findall(r"(?i)caf[éè]", "CAFÉ cafè CaFe")) == "['CAFÉ', 'cafè']"
? said(lambda: re.findall(r"(?i)[à-ö]+", "ÀÉÖ àéö aeo")) == "['ÀÉÖ', 'àéö']"
? said(lambda: re.sub("ö", "oe", "schön ÖL", flags=re.I)) == "'schoen oeL'"
? said(lambda: re.findall(r"[а-я]+", "Привет мир")) == "['ривет', 'мир']"
? said(lambda: re.findall(r"[a-z]+", "aéb")) == "['a', 'b']"
? said(lambda: re.findall(r"[^a-z]+", "aéb日c")) == "['é', '日']"
? said(lambda: re.match(r"(\w)(\w*)", "élan").groups()) == "('é', 'lan')"
? said(lambda: bool(re.fullmatch(r"[A-Za-zÀ-ÿ' -]+", "D'Artagnan Müller"))) == 'True'
? said(lambda: re.findall(r"(.)\1", "ééa日日")) == "['é', '日']"
? said(lambda: re.findall(r"\u00e9+", "aééb")) == "['éé']"
? said(lambda: re.escape("é日")) == "'é日'"
? said(lambda: ("é日ßⅣ".isalpha(), "²½".isalpha(), "ʰª".isalpha())) == '(False, False, True)'
? said(lambda: ("²".isdigit(), "½".isdigit(), "٣".isdigit(), "12".isdigit(), "".isdigit())) == '(True, False, True, True, False)'
? said(lambda: ("²".isdecimal(), "٣४".isdecimal(), "1½".isdecimal())) == '(False, True, False)'
? said(lambda: ("½".isnumeric(), "Ⅳ".isnumeric(), "一二".isnumeric(), "a".isnumeric())) == '(True, True, True, False)'
? said(lambda: ("é1²".isalnum(), "é ".isalnum())) == '(True, False)'
? said(lambda: ("\xa0\u2003\u3000".isspace(), "\x1c".isspace(), "".isspace())) == '(True, True, False)'
? said(lambda: " a\xa0b\u2003c ".split()) == "['a', 'b', 'c']"
? said(lambda: ("\u3000 a b\xa0".strip(), "\xa0a\xa0".lstrip(), "\u2003a\u2003".rstrip())) == "('a b', 'a\\xa0', '\\u2003a')"
? said(lambda: ("é_1".isidentifier(), "1é".isidentifier(), "a²".isidentifier(), "日本".isidentifier())) == '(True, False, False, True)'
? said(lambda: ("é".isprintable(), "\xa0".isprintable(), "\u200b".isprintable(), " ".isprintable())) == '(True, False, False, True)'
? said(lambda: "a\xa0b\u200bc\x85\ue000") == "'a\\xa0b\\u200bc\\x85\\ue000'"
? said(lambda: ["\U000e0001", "é", "\xad"]) == "['\\U000e0001', 'é', '\\xad']"
