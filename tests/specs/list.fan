<start> ::= <list>
<list> ::= "[" (<value> ("," <value>)*)? "]"
<value> ::= <number> | <word> | <list>
<number> ::= "1" | "2"
<word> ::= "a" | "b"
