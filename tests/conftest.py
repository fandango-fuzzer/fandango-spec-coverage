"""Check the package's type hints at run time while the tests run."""

from beartype.claw import beartype_package

beartype_package("fandango_coverage")
