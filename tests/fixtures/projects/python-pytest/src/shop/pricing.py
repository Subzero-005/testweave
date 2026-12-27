def apply_discount(amount: float, percent: float) -> float:
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return amount * (1 - percent / 100)


def add_tax(amount: float, rate: float) -> float:
    return amount * (1 + rate)
