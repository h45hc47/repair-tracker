from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

NBSP = "\u202f"
MAX_RUB = Decimal(10) ** 9


def parse_money(text: str) -> int:
    """'1 500,50' -> 150050 (копейки). ValueError при неверном вводе."""
    try:
        d = Decimal(text.replace(" ", "").replace(NBSP, "").replace(",", "."))
    except InvalidOperation as e:
        raise ValueError(text) from e
    if not d.is_finite() or d < 0 or d > MAX_RUB:  # потолок 1 млрд: дальше арифметика и БД ненадёжны
        raise ValueError(text)
    return int((d * 100).quantize(Decimal(1), ROUND_HALF_UP))


def format_money(kopecks: int | None) -> str:
    if kopecks is None:
        return ""
    rub, kop = divmod(abs(kopecks), 100)
    sign = "-" if kopecks < 0 else ""
    return f"{sign}{rub:,}".replace(",", NBSP) + f",{kop:02d}"


def money_input(kopecks: int | None) -> str:
    return "" if kopecks is None else f"{Decimal(kopecks) / 100:.2f}"
