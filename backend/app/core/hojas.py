"""Celdas seguras para archivos que se abren en una hoja de cálculo (CSV y Excel)."""

# Excel, LibreOffice y Google Sheets interpretan como fórmula un texto que empieza así.
_INICIO_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def texto_celda(valor: str | None) -> str:
    """Neutraliza la inyección de fórmulas: antepone un apóstrofo al texto que una hoja de
    cálculo ejecutaría. Solo para celdas de texto; los valores numéricos se escriben como
    números para que sigan sumándose."""
    if not valor:
        return ""
    return f"'{valor}" if valor.startswith(_INICIO_FORMULA) else valor
