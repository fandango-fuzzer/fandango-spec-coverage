<start> ::= <both> <none> <constant> <other> <two> <random>
<both> ::= r"[a-z]" := str(<both_up>).lower()
<both_up> ::= r"[A-Z]" := str(<both>).upper()
<none> ::= r"[a-z]" := str(<none_up>).lower()
<none_up> ::= r"[A-Z]"
<constant> ::= r"[a-z]" := str(<constant_up>).lower()
<constant_up> ::= r"[A-Z]" := "X"
<other> ::= r"[a-z]" := str(<other_up>).lower()
<other_up> ::= r"[A-Z]" := str(<both>).upper()
<two> ::= r"[a-z]{3}" := (str(<left>) + str(<right>) + str(<right>)).lower()
<left> ::= r"[A-Z]" := str(<two>)[0].upper()
<right> ::= r"[A-Z]"
<random> ::= r"[a-z]" := "r"
