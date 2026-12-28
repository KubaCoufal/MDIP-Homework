# Project Hail Mary: fyzika mise

Interaktivní dashboard v Pythonu (Plotly + Dash) o fyzice knihy a filmu *Project Hail Mary*:
relativistická cesta lodi k Tau Ceti, palivo z astrofága a šíření nákazy mezi hvězdami.

## Spuštění

Potřebujete Python 3.10 nebo novější.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
python app.py
```

Poté otevřete v prohlížeči **http://127.0.0.1:8050/**. Aplikace běží lokálně a nepotřebuje
připojení k internetu. Ukončení: `Ctrl+C`.

Odkaz přímo na záložku: `http://127.0.0.1:8050/?tab=relativity`
(hodnoty `map`, `sky`, `relativity`, `propulsion`, `astrophage`, `data`).

## Testy

```bash
python -m unittest discover tests
```

## Struktura

| Cesta | Obsah |
|---|---|
| `app.py` | vstupní bod aplikace |
| `hailmary/` | fyzikální modely, grafy, rozvržení a callbacky |
| `assets/` | klientské skripty (20 FPS animace, kokpit, 3D Rocky) a styly (tmavý/světlý režim) |
| `data/stars_20ly.csv` | katalog 108 hvězd do 20 ly (z HYG v4.1) |
| `scripts/build_star_catalog.py` | znovusestavení katalogu z databáze HYG |
| `simulation_figures.md` | referenční hodnoty z knihy a filmu se zdroji |
| `tests/` | testy fyziky a callbacků |

## Data

Katalog hvězd: [HYG Database v4.1](https://github.com/astronexus/HYG-Database), David Nash,
licence CC BY-SA 4.0.
