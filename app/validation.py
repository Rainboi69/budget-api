import re

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def is_amount(value):
    # numbers only (bool is a subclass of int, so exclude it), from 0 up to 1,000,000,000
    # (the upper bound also rejects Infinity and huge integers; NaN fails every comparison)
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1_000_000_000
