"""Project Hail Mary: fyzika mise – interaktivní dashboard (Plotly + Dash).

Spuštění::

    pip install -r requirements.txt
    python app.py

Poté otevřete v prohlížeči adresu http://127.0.0.1:8050/.

Aplikace běží zcela lokálně a nepotřebuje připojení k internetu: Dash
servíruje vlastní JavaScript a katalog hvězd je uložen v ``data/``.
"""

from __future__ import annotations

import sys

from dash import Dash

from hailmary import theme
from hailmary.callbacks import register_callbacks
from hailmary.layout import build_layout
from hailmary.stars import CatalogError, load_catalog


def create_app() -> Dash:
    """Vytvoří a nakonfiguruje aplikaci Dash.

    Returns:
        Připravená instance ``Dash`` (bez spuštění serveru), vhodná i pro testy.

    Raises:
        CatalogError: Pokud chybí nebo je poškozený výchozí katalog hvězd.
    """
    theme.register_template()
    catalog, warnings = load_catalog()
    app = Dash(__name__, title="Project Hail Mary – fyzika mise", update_title=None)
    app.layout = build_layout(catalog, warnings)
    register_callbacks(app)
    return app


def main() -> None:
    """Spustí vývojový server na http://127.0.0.1:8050/."""
    # Windows konzole standardně neumí české znaky (cp1252).
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        app = create_app()
    except CatalogError as exc:
        print(f"Chyba: {exc}")
        sys.exit(1)
    print("Dashboard běží na http://127.0.0.1:8050/  (ukončení: Ctrl+C)")
    app.run(debug=False, host="127.0.0.1", port=8050)


if __name__ == "__main__":
    main()
