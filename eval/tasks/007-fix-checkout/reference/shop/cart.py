from shop.catalog import Item


def _check_qty(qty):
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        raise ValueError(f"qty must be an int >= 1: {qty!r}")


class Cart:
    def __init__(self):
        self._lines: dict[str, list] = {}  # sku -> [item, qty], 넣은 순서 유지

    def add(self, item: Item, qty: int = 1) -> None:
        _check_qty(qty)
        if item.sku in self._lines:
            self._lines[item.sku][1] += qty
        else:
            self._lines[item.sku] = [item, qty]

    def remove(self, sku: str, qty: int | None = None) -> None:
        if sku not in self._lines:
            raise KeyError(sku)
        if qty is None:
            del self._lines[sku]
            return
        _check_qty(qty)
        line = self._lines[sku]
        if qty > line[1]:
            raise ValueError(f"cannot remove {qty}, only {line[1]} in cart")
        line[1] -= qty
        if line[1] == 0:
            del self._lines[sku]

    def quantity(self, sku: str) -> int:
        return self._lines[sku][1] if sku in self._lines else 0

    def lines(self) -> list[tuple[Item, int]]:
        return [(item, qty) for item, qty in self._lines.values()]
