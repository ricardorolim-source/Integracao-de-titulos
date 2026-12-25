from datetime import date
from decimal import Decimal

import pytest
from pydantic import TypeAdapter, ValidationError

from integracao_titulos.motor.regras import Condicao, FalhaRegra, RegraConfigurada

ADAPTADOR = TypeAdapter(RegraConfigurada)


def aplicar(regra: dict, valor, linha=None):
    return ADAPTADOR.validate_python(regra).aplicar(valor, linha or {})


@pytest.mark.parametrize(
    ("regra", "entrada", "esperado"),
    [
        ({"tipo": "trim"}, "  a b ", "a b"),
        ({"tipo": "normalizar_espacos"}, " a \t  b ", "a b"),
        ({"tipo": "maiusculas"}, "ação", "AÇÃO"),
        ({"tipo": "somente_digitos"}, "(11) 9000-1", "1190001"),
        ({"tipo": "somente_digitos"}, "sem telefone", None),
        ({"tipo": "documento"}, "12.abc.345/01de-35", "12ABC34501DE35"),
        ({"tipo": "completar_zeros", "tamanho": 8}, "1001000", "01001000"),
        ({"tipo": "completar_zeros", "tamanho": 11}, Decimal(1234567890), "01234567890"),
        ({"tipo": "substituir", "de": "-", "para": ""}, "a-b", "ab"),
        ({"tipo": "mapa", "valores": {"1": "M"}}, " 1 ", "M"),
        ({"tipo": "mapa", "valores": {"1": "M"}, "ausente": "manter"}, "9", "9"),
        ({"tipo": "trim"}, None, None),
    ],
)
def test_normalizacoes(regra, entrada, esperado):
    assert aplicar(regra, entrada) == esperado


@pytest.mark.parametrize(
    ("decimal", "entrada", "esperado"),
    [
        (",", "1.234,56", "1234.56"),
        (",", "R$ 1.234.567,8", "1234567.80"),
        (",", "-R$ 10", "-10.00"),
        (",", "1234,5", "1234.50"),
        (".", "1,234.56", "1234.56"),
        (",", Decimal("10.5"), "10.50"),
    ],
)
def test_valor_valido(decimal, entrada, esperado):
    assert aplicar({"tipo": "valor", "decimal": decimal, "saida_decimal": "."}, entrada) == esperado


@pytest.mark.parametrize(
    ("entrada", "codigo"),
    [
        ("1,234.56", "VALOR_INVALIDO"),  # formato americano em layout brasileiro
        ("1234.56", "VALOR_INVALIDO"),
        ("12.34", "VALOR_INVALIDO"),
        ("abc", "VALOR_INVALIDO"),
        ("1e5", "VALOR_INVALIDO"),
        ("١٢", "VALOR_INVALIDO"),  # dígitos não ASCII
        ("1,005", "CASAS_DECIMAIS"),
        ("0,00", "VALOR_ABAIXO_MINIMO"),
    ],
)
def test_valor_invalido(entrada, codigo):
    with pytest.raises(FalhaRegra) as falha:
        aplicar({"tipo": "valor", "decimal": ",", "saida_decimal": ".", "minimo": "0.01"}, entrada)
    assert falha.value.codigo == codigo
    assert entrada not in falha.value.mensagem


def test_data_converte_texto_e_data_nativa():
    regra = {"tipo": "data", "formatos": ["%d/%m/%Y", "%Y%m%d"], "saida": "%Y-%m-%d"}
    assert aplicar(regra, "31/12/2026") == "2026-12-31"
    assert aplicar(regra, "20261231") == "2026-12-31"
    assert aplicar(regra, date(2026, 12, 31)) == "2026-12-31"


@pytest.mark.parametrize(
    ("formatos", "entrada", "codigo"),
    [
        (["%d/%m/%Y"], "31/02/2027", "DATA_INVALIDA"),
        (["%d/%m/%Y"], "10/01/27", "DATA_INVALIDA"),
        (["%d%m%Y"], "1122026", "DATA_INVALIDA"),
        (["%d/%m/%Y", "%m/%d/%Y"], "02/03/2027", "DATA_AMBIGUA"),
    ],
)
def test_data_invalida(formatos, entrada, codigo):
    with pytest.raises(FalhaRegra) as falha:
        aplicar({"tipo": "data", "formatos": formatos, "saida": "%Y-%m-%d"}, entrada)
    assert falha.value.codigo == codigo


@pytest.mark.parametrize("documento", ["52998224725", "01234567890", "11222333000181", "12ABC34501DE35"])
def test_documento_valido(documento):
    assert aplicar({"tipo": "cpf_cnpj"}, documento) == documento


@pytest.mark.parametrize(
    ("documento", "aceitar"),
    [
        ("52998224724", "ambos"),
        ("11111111111", "ambos"),
        ("1234567890", "ambos"),  # perdeu o zero à esquerda
        ("11222333000180", "ambos"),
        ("12ABC34501DE36", "ambos"),
        ("52998224725", "cnpj"),
        ("11222333000181", "cpf"),
    ],
)
def test_documento_invalido(documento, aceitar):
    with pytest.raises(FalhaRegra):
        aplicar({"tipo": "cpf_cnpj", "aceitar": aceitar}, documento)


@pytest.mark.parametrize("email", ["sem-arroba", "a@b", "a b@c.com", "a@b..com", "a@b.com;c@d.com"])
def test_email_invalido(email):
    with pytest.raises(FalhaRegra):
        aplicar({"tipo": "email"}, email)


def test_condicional_escolhe_o_ramo_pela_coluna_de_origem():
    regra = {
        "tipo": "condicional",
        "se": {"coluna": "TIPO", "operador": "igual", "valores": ["F"]},
        "entao": [{"tipo": "completar_zeros", "tamanho": 11}],
        "senao": [{"tipo": "completar_zeros", "tamanho": 14}],
    }
    assert len(aplicar(regra, "1", {"TIPO": " f "})) == 11
    assert len(aplicar(regra, "1", {"TIPO": "J"})) == 14


@pytest.mark.parametrize(
    ("operador", "valores", "atual", "esperado"),
    [
        ("igual", ["x"], "X ", True),
        ("diferente", ["x"], None, True),
        ("em", ["a", "b"], "B", True),
        ("vazio", [], "  ", True),
        ("preenchido", [], None, False),
    ],
)
def test_condicoes(operador, valores, atual, esperado):
    assert Condicao(coluna="C", operador=operador, valores=valores).atende({"C": atual}) is esperado


@pytest.mark.parametrize(
    "regra",
    [
        {"tipo": "sql", "comando": "DROP TABLE x"},
        {"tipo": "trim", "extra": 1},
        {"tipo": "completar_zeros", "tamanho": 301},
    ],
)
def test_operador_fora_da_lista_e_recusado(regra):
    with pytest.raises(ValidationError):
        ADAPTADOR.validate_python(regra)


@pytest.mark.parametrize("tipo", ["trim", "normalizar_espacos", "maiusculas", "minusculas"])
@pytest.mark.parametrize("valor", [Decimal("1.234"), date(2027, 1, 2)])
def test_regra_de_formatacao_nao_altera_tipos_da_planilha(tipo, valor):
    assert aplicar({"tipo": tipo}, valor) == valor


@pytest.mark.parametrize(
    "formato", ["dd/mm/yyyy", "%-d/%m/%Y", "%d/%Y", "%d%d", "%9999999Y", "%d%%m%Y", "%m/%Y", "%x"]
)
def test_formato_de_data_incompleto_e_recusado(formato):
    for regra in (
        {"formatos": ["%d/%m/%Y"], "saida": formato},
        {"formatos": [formato], "saida": "%Y-%m-%d"},
    ):
        with pytest.raises(ValidationError, match="formato de data"):
            aplicar({"tipo": "data"} | regra, "10/01/2027")


def test_substituicao_nao_multiplica_o_texto_sem_limite():
    regra = {"tipo": "substituir", "de": "x", "para": "x" * 300}
    with pytest.raises(FalhaRegra) as erro:
        aplicar(regra, "x" * 100)
    assert erro.value.codigo == "TAMANHO_EXCEDIDO"


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("ana@x.com.br, ana@y.com", "ana@x.com.br"),
        ("ana@x, bia@y.com;caio@z.com", "bia@y.com"),
        ("ana@x.com/bia@y.com", "ana@x.com"),
        ("ana@x.com , ", "ana@x.com"),
        ("\x7fana@x.com", "ana@x.com"),
        ("Ana Lima <ana@x.com>", "ana@x.com"),
        ("a/b@x.com", "a/b@x.com"),
    ],
)
def test_email_usa_o_primeiro_valido(texto, esperado):
    regra = TypeAdapter(RegraConfigurada).validate_python({"tipo": "email", "varios": "primeiro"})
    assert regra.aplicar(texto, {}) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "ana,lima@x.com",
        "ana lima@x.com",
        "ana@x.com .br",
        "ana@x",
        "ana@x, bia@y",
        "Ana <ana@x.com",
        "=a@x.com",
        "@",
    ],
)
def test_email_com_pedaco_que_nao_e_endereco_nao_e_adivinhado(texto):
    """Aproveitar "lima@x.com" de "ana,lima@x.com" mandaria a mensagem a outra pessoa."""
    regra = TypeAdapter(RegraConfigurada).validate_python({"tipo": "email", "varios": "primeiro"})
    with pytest.raises(FalhaRegra):
        regra.aplicar(texto, {})


def test_email_sem_a_opcao_continua_igual():
    regra = TypeAdapter(RegraConfigurada).validate_python({"tipo": "email"})
    assert "varios" not in regra.model_dump(mode="json")
    with pytest.raises(FalhaRegra):
        regra.aplicar("ana@x.com, ana@y.com", {})
