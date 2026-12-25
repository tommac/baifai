!b branch_texts
rec Node v a b
say_it(n) = "{n if n else "none"}|{n or "-"}|{n:>3}"
mk(v a b) = Node(v a b)
full() = mk(1 Node(2 none none) Node(3 none none))
? [say_it(0) say_it(12)] == ["none|-|  0" "12|12| 12"]
? full().b.v == 3
? mk(1 none none).b is none
