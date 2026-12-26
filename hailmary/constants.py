"""Fyzikální konstanty a převody jednotek.

Simulace počítá v „přirozených“ jednotkách: vzdálenost ve světelných letech,
čas v juliánských letech, takže rychlost světla c = 1 ly/rok. Zrychlení
zadávané v m/s² se proto převádí na ly/rok² funkcí ``accel_to_natural``.
Hodnoty odpovídají souboru ``simulation_figures.md``.
"""

C_M_S = 299_792_458.0                # rychlost světla [m/s]
G_STANDARD = 9.80665                 # normální tíhové zrychlení [m/s²]
LIGHT_YEAR_M = 9_460_730_472_580_800.0  # světelný rok (IAU) [m]
JULIAN_YEAR_S = 31_557_600.0         # juliánský rok [s]
PARSEC_LY = 3.261563777              # parsek [ly]
DAYS_PER_YEAR = 365.25


def accel_to_natural(accel_ms2: float) -> float:
    """Převede zrychlení z m/s² na ly/rok² (jednotky, kde c = 1).

    Args:
        accel_ms2: Zrychlení v metrech za sekundu na druhou.

    Returns:
        Zrychlení ve světelných letech za rok na druhou.

    Example:
        >>> round(accel_to_natural(9.80665), 4)   # 1 g
        1.0323
    """
    return accel_ms2 * JULIAN_YEAR_S**2 / LIGHT_YEAR_M


def g_to_ms2(accel_g: float) -> float:
    """Převede zrychlení v násobcích g na m/s².

    Args:
        accel_g: Zrychlení v násobcích normálního tíhového zrychlení g.

    Returns:
        Zrychlení v metrech za sekundu na druhou [m/s²].

    Example:
        >>> g_to_ms2(1.5)
        14.709975
    """
    return accel_g * G_STANDARD
