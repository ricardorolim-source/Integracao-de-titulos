"""Mascaramento de dados pessoais para banco, relatórios e logs."""

VISIVEIS = 2
TAMANHO_MINIMO_PARCIAL = 8
MAXIMO_ASTERISCOS = 12


def mascarar(valor: object) -> str:
    texto = "" if valor is None else str(valor)
    if len(texto) < TAMANHO_MINIMO_PARCIAL:
        return "*" * len(texto)
    ocultos = min(len(texto) - 2 * VISIVEIS, MAXIMO_ASTERISCOS)
    return texto[:VISIVEIS] + "*" * ocultos + texto[-VISIVEIS:]
