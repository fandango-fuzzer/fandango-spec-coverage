<start> ::= <item>*
<item> ::= <num> | <word>
<num> ::= "1" | "2" | "3"
<word> ::= "a" | "b"

def small(x):
    if int(str(x)) < 3:
        return True
    return False

where forall <n> in <num>: small(<n>)
where str(<start>) != "3" or len(str(<start>)) > 5
where exists <w> in <word>: str(<w>) == "a"
where len(str(<start>)) < 9 and str(<start>) != "b"
