<start> ::= <num>
<num> ::= "1" | "2" | "3"

import os

def seen(x):
    # Leaves the id of the process that measures the tree, for the tests to find.
    open(os.path.join(os.environ["WORKERS_SEEN"], str(os.getpid())), "w").close()
    return True

where seen(<start>)
