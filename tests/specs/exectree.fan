<start> ::= <num>
<num> ::= "1" | "2" | "3"

def small(x):
    exec("y = " + str(x))
    return True

where small(<start>)
