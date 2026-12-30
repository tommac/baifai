!b text_patterns
# a pattern that the compiler doesn't know
half(p) = p + p[:0]
? re.fullmatch(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Assets") == ["Assets" "Assets" none]
? re.match(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Assets") == ["Assets" "Assets" none]
? re.search(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Assets") == ["Assets" "Assets" none]
? re.fullmatch(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Income:a:b2") == ["Income:a:b2" "Income" ":b2"]
? re.match(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Income:a:b2") == ["Income:a:b2" "Income" ":b2"]
? re.search(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Income:a:b2") == ["Income:a:b2" "Income" ":b2"]
? re.fullmatch(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Assets:") == none
? re.match(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Assets:") == ["Assets" "Assets" none]
? re.search(r"(Assets|Income)(:[A-Za-z0-9]+)*" "Assets:") == ["Assets" "Assets" none]
? re.fullmatch(r"(Assets|Income)(:[A-Za-z0-9]+)*" "assets") == none
? re.match(r"(Assets|Income)(:[A-Za-z0-9]+)*" "assets") == none
? re.search(r"(Assets|Income)(:[A-Za-z0-9]+)*" "assets") == none
? re.fullmatch(r"([0-9]{4})-([0-9]{2})" "2024-07") == ["2024-07" "2024" "07"]
? re.match(r"([0-9]{4})-([0-9]{2})" "2024-07") == ["2024-07" "2024" "07"]
? re.search(r"([0-9]{4})-([0-9]{2})" "2024-07") == ["2024-07" "2024" "07"]
? re.fullmatch(r"([0-9]{4})-([0-9]{2})" "2024-7") == none
? re.match(r"([0-9]{4})-([0-9]{2})" "2024-7") == none
? re.search(r"([0-9]{4})-([0-9]{2})" "2024-7") == none
? re.fullmatch(r"([0-9]{4})-([0-9]{2})" "x2024-07") == none
? re.match(r"([0-9]{4})-([0-9]{2})" "x2024-07") == none
? re.search(r"([0-9]{4})-([0-9]{2})" "x2024-07") == ["2024-07" "2024" "07"]
? re.fullmatch(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "-12.50") == ["-12.50" "12" ".50"]
? re.match(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "-12.50") == ["-12.50" "12" ".50"]
? re.search(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "-12.50") == ["-12.50" "12" ".50"]
? re.fullmatch(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "007") == none
? re.match(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "007") == ["0" "0" none]
? re.search(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "007") == ["0" "0" none]
? re.fullmatch(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "+0") == ["+0" "0" none]
? re.match(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "+0") == ["+0" "0" none]
? re.search(r"[+-]?(0|[1-9][0-9]*)(\.[0-9]+)?" "+0") == ["+0" "0" none]
? re.fullmatch(r"a.*?b|\s+$" "a1b2b") == ["a1b2b"]
? re.match(r"a.*?b|\s+$" "a1b2b") == ["a1b"]
? re.search(r"a.*?b|\s+$" "a1b2b") == ["a1b"]
? re.fullmatch(r"a.*?b|\s+$" " \n") == [" \n"]
? re.match(r"a.*?b|\s+$" " \n") == [" \n"]
? re.search(r"a.*?b|\s+$" " \n") == [" \n"]
? re.fullmatch(r"a.*?b|\s+$" "ab") == ["ab"]
? re.match(r"a.*?b|\s+$" "ab") == ["ab"]
? re.search(r"a.*?b|\s+$" "ab") == ["ab"]
? re.fullmatch(r"(a|ab)(c|bcd)(d*)" "abcd") == ["abcd" "a" "bcd" ""]
? re.match(r"(a|ab)(c|bcd)(d*)" "abcd") == ["abcd" "a" "bcd" ""]
? re.search(r"(a|ab)(c|bcd)(d*)" "abcd") == ["abcd" "a" "bcd" ""]
? re.fullmatch(r"(a|ab)(c|bcd)(d*)" "acd") == ["acd" "a" "c" "d"]
? re.match(r"(a|ab)(c|bcd)(d*)" "acd") == ["acd" "a" "c" "d"]
? re.search(r"(a|ab)(c|bcd)(d*)" "acd") == ["acd" "a" "c" "d"]
? re.fullmatch(r"\bfoo\b" "a foo.") == none
? re.match(r"\bfoo\b" "a foo.") == none
? re.search(r"\bfoo\b" "a foo.") == ["foo"]
? re.fullmatch(r"\bfoo\b" "food") == none
? re.match(r"\bfoo\b" "food") == none
? re.search(r"\bfoo\b" "food") == none
? re.fullmatch(r"[^\s,\]]+" "é€x, y") == none
? re.match(r"[^\s,\]]+" "é€x, y") == ["é€x"]
? re.search(r"[^\s,\]]+" "é€x, y") == ["é€x"]
? re.fullmatch(r"[^\s,\]]+" "]") == none
? re.match(r"[^\s,\]]+" "]") == none
? re.search(r"[^\s,\]]+" "]") == none
? re.fullmatch(r"x{2,3}?|y{,2}z|\{\}" "xxxx") == none
? re.match(r"x{2,3}?|y{,2}z|\{\}" "xxxx") == ["xx"]
? re.search(r"x{2,3}?|y{,2}z|\{\}" "xxxx") == ["xx"]
? re.fullmatch(r"x{2,3}?|y{,2}z|\{\}" "yyz") == ["yyz"]
? re.match(r"x{2,3}?|y{,2}z|\{\}" "yyz") == ["yyz"]
? re.search(r"x{2,3}?|y{,2}z|\{\}" "yyz") == ["yyz"]
? re.fullmatch(r"x{2,3}?|y{,2}z|\{\}" "{}") == ["{}"]
? re.match(r"x{2,3}?|y{,2}z|\{\}" "{}") == ["{}"]
? re.search(r"x{2,3}?|y{,2}z|\{\}" "{}") == ["{}"]
? re.fullmatch(r"(?P<k>\w+)=(?:'(.*)'|(\d+))" "a='b c'") == ["a='b c'" "a" "b c" none]
? re.match(r"(?P<k>\w+)=(?:'(.*)'|(\d+))" "a='b c'") == ["a='b c'" "a" "b c" none]
? re.search(r"(?P<k>\w+)=(?:'(.*)'|(\d+))" "a='b c'") == ["a='b c'" "a" "b c" none]
? re.fullmatch(r"(?P<k>\w+)=(?:'(.*)'|(\d+))" "n=12") == ["n=12" "n" none "12"]
? re.match(r"(?P<k>\w+)=(?:'(.*)'|(\d+))" "n=12") == ["n=12" "n" none "12"]
? re.search(r"(?P<k>\w+)=(?:'(.*)'|(\d+))" "n=12") == ["n=12" "n" none "12"]
? re.findall(r"[0-9]+" "a12b345") == ["12" "345"]
? re.findall(r"([1-9]?)([UDLR])" "3UD12L") == [("3" "U") ("" "D") ("2" "L")]
? re.findall(r"<(\w+)>" "<a><bc>") == ["a" "bc"]
? re.findall(r"a*" "baac") == ["" "aa" "" ""]
? re.findall(r"(\w)(\d)(-)?" "a1-b2") == [("a" "1" "-") ("b" "2" "")]
? re.sub(r"(\w)(\w)" r"\2\1" "abcde") == "badce"
? re.sub(r" +" r" " "a  b   c") == "a b c"
? re.sub(r"x*" r"-" "abxd") == "-a-b--d-"
? re.sub(r"(?P<a>é)" r"<\g<1>>" "eée") == "e<é>e"
? re.sub(r"\{(\w+)\}" r"[\1]" f"{{a}} {{b1}}") == "[a] [b1]"
? re.split(r"\s*,\s*" "a , b,c") == ["a" "b" "c"]
? re.split(r"([*/])" "a*b/c") == ["a" "*" "b" "/" "c"]
? re.split(r"[ \t]+" " a b ") == ["" "a" "b" ""]
? re.split(r"-" "") == [""]
P = r"([a-z]+)([0-9]*)"
parts(s)
  for (a n) in re.findall(P s): emit (a if n == "" else a + "#" n or "0")
year(s)
  m = re.fullmatch(r"([0-9]{4})(-[0-9]{2})?" s)
  need m "no date"
  int(m[1]) + int((m.group(2) or "0")[-2:])
ok(s) = re.fullmatch(P s) != none
? parts("ab12c") == [("ab#" "12") ("c" "0")]
? year("2024-07") == 2031
? year("2024") == 2024
? year("24") fails "no date"
? map(["a1" "1a"] ok) == [true false]
? keep(["a1" "1a"] re.fullmatch(P it)) == ["a1"]
? re.fullmatch(r"(a*)*b" "a" * 3000) == none
? re.fullmatch(half("(a") "a") fails "a bracket is open"
? re.search(half(r"a{3,2}") "a") fails "ends before it begins"
? re.search(half(r"*a") "a") fails "nothing to repeat"
? re.search(half(r"(?=(a)b)") "a") fails "a group in (?="
? re.search(half(r"(?>a)") "a") fails "are only (?:"
? r"\d{2}\"" == f"\\d{{2}}\\\""
? len(re.findall(r"\w+" "ab cd " * 500)) == 1000
? [(m[0] m[1] m[2]) for m in re.finditer(r"([1-9]?)([UDLR])" "3UD12L")] == [("3U" "3" "U") ("D" "" "D") ("2L" "2" "L")]
? [m[0] for m in re.finditer(r"a*" "baac")] == ["" "aa" "" ""]
? len(re.finditer(r"x" "abc")) == 0
? re.findall(r"a(?s:.)b" "a\nb acb ab") == ["a\nb" "acb"]
