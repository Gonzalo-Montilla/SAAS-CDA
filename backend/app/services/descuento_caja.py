"""
Descuento de mostrador sobre la RTM.

La tarifa de lista no se modifica. La rebaja sale solo de la parte del CDA
(valor_rtm de la tarifa). RUNT, SICOV, bancarización y ANSV se cobran enteros.
El servidor decide: la pantalla no puede autorizar un monto mayor.
"""
from decimal import Decimal

_TOPE_ABSURDO = Decimal("100000000")
_UN_PESO = Decimal("1")


class DescuentoCajaError(Exception):
    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


def pesos(valor: Decimal) -> str:
    entero = int(Decimal(valor).quantize(Decimal("1")))
    return f"{entero:,}".replace(",", ".")


def normalizar_descuento_autorizado(valor: Decimal | None) -> Decimal:
    if valor is None:
        return Decimal("0")
    dec = Decimal(str(valor))
    if dec < 0:
        raise DescuentoCajaError("El descuento no puede ser negativo.")
    if dec != dec.to_integral_value():
        raise DescuentoCajaError("El descuento se escribe en pesos, sin centavos.")
    dec = dec.to_integral_value()
    if dec > _TOPE_ABSURDO:
        raise DescuentoCajaError("El descuento es demasiado alto.")
    return dec


def validar_descuento_caja(
    *,
    habilitado: bool,
    descuento: Decimal,
    aplica_rtm: bool,
    factura_electronica: bool,
    valor_pleno: Decimal,
    valor_servicio: Decimal,
    valor_terceros: Decimal,
) -> Decimal:
    """Devuelve el descuento a restar de la tarifa plena. Cero si no hay rebaja."""
    if descuento == 0:
        return Decimal("0")
    if not habilitado:
        raise DescuentoCajaError("Este CDA no tiene descuento en caja.")
    if not aplica_rtm:
        raise DescuentoCajaError(
            "El descuento solo aplica a la revisión con tarifa. No aplica a preventiva, peritaje ni cobros en cero."
        )
    if factura_electronica:
        raise DescuentoCajaError(
            "El descuento en caja solo aplica cuando el cobro es manual, sin factura electrónica."
        )
    plena = Decimal(str(valor_pleno))
    servicio = Decimal(str(valor_servicio))
    terceros = Decimal(str(valor_terceros))
    if servicio < 0:
        servicio = Decimal("0")
    if terceros < 0:
        terceros = Decimal("0")
    if abs((servicio + terceros) - plena) > _UN_PESO:
        raise DescuentoCajaError(
            "La tarifa de esta placa no coincide con la lista vigente. Cobra el valor pleno."
        )
    if descuento > servicio or descuento > plena:
        raise DescuentoCajaError(
            f"El descuento máximo es ${pesos(servicio)}. RUNT, SICOV, bancarización y ANSV se cobran enteros."
        )
    return descuento


def split_gravado_excluido(
    *,
    monto_cobrado: Decimal,
    descuento: Decimal,
    valor_servicio: Decimal,
    valor_terceros: Decimal,
) -> tuple[Decimal, Decimal] | None:
    """
    Parte gravada (servicio del CDA, ya con el descuento) y parte excluida (terceros).
    None si la tarifa no explica el valor cobrado.
    """
    cobrado = Decimal(str(monto_cobrado or 0))
    rebaja = Decimal(str(descuento or 0))
    servicio = Decimal(str(valor_servicio or 0))
    terceros = Decimal(str(valor_terceros or 0))
    if abs((servicio + terceros) - (cobrado + rebaja)) > _UN_PESO:
        return None
    gravado = servicio - rebaja
    if gravado < 0:
        gravado = Decimal("0")
    return gravado, terceros
