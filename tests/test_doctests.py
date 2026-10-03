"""Spustí příklady z docstringů všech modulů jako testy.

Příklady v docstringech slouží zároveň jako dokumentace (referenční manuál)
i jako testy – tím je zaručeno, že příklady v dokumentaci opravdu platí.
"""

import doctest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hailmary import (astrophage, constants, formatting, mission, presets, theme,  # noqa: E402
                      propulsion, relativity, stars)

MODULES = (astrophage, constants, formatting, mission, presets, propulsion, relativity, stars, theme)


def load_tests(loader, tests, ignore):
    """Přidá doctesty modulů k testům objeveným přes ``unittest discover``."""
    for module in MODULES:
        tests.addTests(doctest.DocTestSuite(module))
    return tests
