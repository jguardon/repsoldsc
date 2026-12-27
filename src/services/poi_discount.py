from __future__ import annotations

from typing import Optional


class DiscountLevel:
    """Nivel de descuento de una estación de servicio."""

    NONE = 0
    FIVE = 5
    TEN = 10
    FIFTEEN = 15

    @classmethod
    def from_cts_l(cls, discount_cts_l: Optional[float]) -> int:
        """Convierte un descuento en cts/L a un nivel entero."""
        if discount_cts_l is None or discount_cts_l <= 0:
            return cls.NONE
        if discount_cts_l >= 15:
            return cls.FIFTEEN
        if discount_cts_l >= 10:
            return cls.TEN
        if discount_cts_l >= 5:
            return cls.FIVE
        return cls.NONE

    @classmethod
    def max_level_from_poi(cls, fuels: tuple) -> int:
        """Devuelve el nivel máximo de descuento entre los combustibles de una estación."""
        max_level = cls.NONE
        for fuel in fuels:
            level = cls.from_cts_l(fuel.discount_cts_l)
            if level > max_level:
                max_level = level
        return max_level

    @classmethod
    def color_for_level(cls, level: int) -> Optional[str]:
        """Devuelve el color de fondo según el nivel de descuento."""
        if level >= cls.FIFTEEN:
            return "GREEN_700"
        if level >= cls.TEN:
            return "AMBER_300"
        if level >= cls.FIVE:
            return "ORANGE_700"
        return None


# Alias convenientes
discount_level = DiscountLevel
max_level_from_poi = DiscountLevel.max_level_from_poi
color_for_level = DiscountLevel.color_for_level
