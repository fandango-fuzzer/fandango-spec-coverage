<start> ::= <num>
<num> ::= "1" | "2" | "3"

exec('''
def small(x):
    if (
        int(str(x))
        < 3
    ):
        return True
    return False
''')

where small(<start>)
