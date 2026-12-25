import csv
import io
from decimal import Decimal

import pytest
from pydantic import ValidationError

from conftest import CPF_A, CPF_B, criar_layout, dados_layout
from integracao_titulos.configuracao import ContratoCsv, Layout
from integracao_titulos.contrato import CAMPOS_DESTINO
from integracao_titulos.motor.transformacao import transformar
from integracao_titulos.parsers.base import Problema, Registro
from integracao_titulos.saida import criar_verificador, serializar, serializar_rejeicoes


def registro(linha=2, **valores):
    base = {"NOME": "Ana", "DOC": CPF_A, "TITULO": f"T{linha}", "VALOR": "10,00", "VENC": "10/01/2027"}
    return Registro(linha, base | valores)


def rodar(layout, *registros, contrato=None):
    return transformar(registros, layout, criar_verificador(contrato or ContratoCsv()))


def codigos(resultado):
    return [o.codigo for o in resultado.ocorrencias]


def composicao(separador="", nulos="rejeitar"):
    partes = [{"destino": "ENT_CNPJ_CPF"}, {"coluna": "TITULO"}]
    return {
        "CONCATENATION": {"fonte": {"composicao": {"partes": partes, "separador": separador, "nulos": nulos}}}
    }


def test_mapeia_e_trata_os_campos():
    saida = rodar(criar_layout(), registro()).aceitos[0]
    assert tuple(saida) == CAMPOS_DESTINO
    assert saida["ENT_CNPJ_CPF"] == "52998224725"
    assert (saida["TIT_VALOR"], saida["TIT_VENCIMENTO"]) == ("10.00", "2027-01-10")
    assert saida["PES_EST_CIVIL"] is None and saida["PES_EST_CIVIL1"] is None


def test_posicao_constante_e_padrao():
    layout = criar_layout(
        campos={
            "ENT_NOME": {"fonte": {"posicao": 1}},
            "PES_SEXO": {"fonte": {"constante": "N"}},
            "ENT_EMAIL": {"fonte": {"coluna": "DOC"}, "padrao": "sem"},
        }
    )
    saida = rodar(layout, registro(DOC=None)).aceitos[0]
    assert (saida["ENT_NOME"], saida["PES_SEXO"], saida["ENT_EMAIL"]) == ("Ana", "N", "sem")


def test_rejeita_so_o_registro_invalido_e_mascara_o_valor():
    resultado = rodar(criar_layout(), registro(2), registro(3, DOC="123.456.789-00"), registro(4, NOME=" "))
    assert (len(resultado.aceitos), resultado.linhas_rejeitadas) == (1, (3, 4))
    assert codigos(resultado) == ["DOCUMENTO_INVALIDO", "CAMPO_OBRIGATORIO"]
    assert resultado.ocorrencias[0].valor_mascarado == "12*******00"


def test_aviso_registra_e_mantem_o_registro():
    layout = criar_layout(
        campos={
            "ENT_EMAIL": {"fonte": {"coluna": "NOME"}, "regras": [{"tipo": "email", "severidade": "AVISO"}]}
        }
    )
    resultado = rodar(layout, registro())
    assert resultado.aceitos[0]["ENT_EMAIL"] == "Ana"
    assert codigos(resultado) == ["EMAIL_INVALIDO"]


def test_limite_de_300_caracteres():
    resultado = rodar(criar_layout(), registro(2, NOME="x" * 300), registro(3, NOME="x" * 301))
    assert resultado.linhas_rejeitadas == (3,)
    assert codigos(resultado) == ["TAMANHO_EXCEDIDO"]


def test_descarte_e_reconciliacao():
    layout = criar_layout(descartes=[{"coluna": "TITULO", "operador": "igual", "valores": ["TOTAL"]}])
    resultado = rodar(layout, registro(2), registro(3, TITULO="total", VALOR="x"))
    assert (resultado.lidos, len(resultado.aceitos), resultado.descartados) == (2, 1, 1)
    assert not resultado.ocorrencias


def test_concatenation_usa_campo_tratado_e_coluna():
    saida = rodar(criar_layout(campos=composicao("-")), registro(TITULO=" T9 ")).aceitos[0]
    assert saida["CONCATENATION"] == "52998224725-T9"


@pytest.mark.parametrize(("nulos", "aceitos"), [("rejeitar", 0), ("vazio", 1)])
def test_concatenation_com_componente_nulo(nulos, aceitos):
    resultado = rodar(criar_layout(campos=composicao("-", nulos)), registro(DOC=None))
    assert len(resultado.aceitos) == aceitos
    if aceitos:
        assert resultado.aceitos[0]["CONCATENATION"] == "-T2"
    else:
        assert codigos(resultado) == ["COMPOSICAO_COM_NULO"]


def test_concatenation_detecta_colisao_entre_componentes_diferentes():
    fonte = {
        "composicao": {
            "partes": [{"coluna": "NOME"}, {"coluna": "TITULO"}],
            "separador": "",
            "nulos": "rejeitar",
        }
    }
    layout = criar_layout(campos={"CONCATENATION": {"fonte": fonte}})
    resultado = rodar(layout, registro(2, NOME="1", TITULO="23"), registro(3, NOME="12", TITULO="3"))
    assert codigos(resultado) == ["COLISAO_CONCATENATION"]


def test_chave_de_negocio_repetida_no_arquivo():
    layout = criar_layout(chave_negocio=["ENT_CNPJ_CPF", "TIT_NUMERO"])
    resultado = rodar(
        layout, registro(2, TITULO="A"), registro(3, TITULO="A"), registro(4, TITULO="A", DOC=CPF_B)
    )
    assert resultado.linhas_rejeitadas == (3,)
    assert "linha 2" in resultado.ocorrencias[0].descricao


# --- Validação da configuração do layout ---


@pytest.mark.parametrize(
    ("mudanca", "trecho"),
    [
        ({"rejeicao": None}, "rejeicao"),
        ({"campos": {"ENT_NOME": {"fonte": {"coluna": "INEXISTENTE"}}}}, "não declaradas"),
        ({"campos": {"ENT_NOME": {"fonte": {"posicao": 9}}}}, "posição 9"),
        ({"campos": {"ENT_NOME": {"fonte": {"coluna": "NOME", "constante": "x"}}}}, "única fonte"),
        ({"campos": {"CAMPO_X": {"fonte": {"vazio": True}}}}, "inexistentes"),
        ({"campos": {"TIT_VALOR": {"fonte": {"coluna": "VALOR"}}}}, "exige a regra 'valor'"),
        ({"chave_negocio": ["PES_RENDA"]}, "chave_negocio"),
        ({"leitura": {"colunas": ["A", "a"]}}, "únicos"),
        ({"vigencia_fim": "2019-01-01"}, "vigencia_fim"),
    ],
)
def test_layout_invalido_e_recusado(mudanca, trecho):
    with pytest.raises(ValidationError, match=trecho):
        Layout.model_validate(dados_layout(**mudanca))


def test_todos_os_19_campos_precisam_ser_declarados():
    dados = dados_layout()
    del dados["campos"]["CONCATENATION"]
    with pytest.raises(ValidationError, match="CONCATENATION"):
        Layout.model_validate(dados)


# --- CSV ---


def linhas_csv(conteudo, codificacao="utf-8", **opcoes):
    return list(csv.reader(io.StringIO(conteudo.decode(codificacao), newline=""), delimiter=";", **opcoes))


def test_csv_padrao_tem_19_colunas_na_ordem_sem_id():
    aceitos = rodar(criar_layout(), registro(NOME='Ana; "A"')).aceitos
    conteudo = serializar(aceitos, ContratoCsv())
    linhas = linhas_csv(conteudo)
    assert linhas[0] == list(CAMPOS_DESTINO) and "ID" not in linhas[0]
    assert [len(x) for x in linhas] == [19, 19]
    assert linhas[1][0] == 'Ana; "A"'
    assert conteudo.endswith(b"\r\n") and not conteudo.startswith(b"\xef\xbb\xbf")


def test_csv_segue_o_contrato_configurado():
    contrato = ContratoCsv(
        delimitador="|",
        codificacao="cp1252",
        cabecalho=False,
        aspas="nenhuma",
        quebra_linha="lf",
        nulo="NULL",
    )
    conteudo = serializar(rodar(criar_layout(), registro(NOME='João "J"')).aceitos, contrato)
    assert conteudo.startswith('João "J"|52998224725|NULL|'.encode("cp1252"))
    assert conteudo.count(b"\n") == 1 and b"\r" not in conteudo
    assert serializar([], ContratoCsv(bom=True)).startswith(b"\xef\xbb\xbfENT_NOME")


@pytest.mark.parametrize(
    ("nome", "contrato"),
    [
        ("Ana\nMaria", {}),
        ("Ana;Maria", {"aspas": "nenhuma"}),
        ("Ana 漢", {"codificacao": "cp1252"}),
        ("NULL", {"nulo": "NULL"}),
        ("=HYPERLINK(1)", {}),
        ("-cmd|x", {}),
        ("Ana \x96 Maria", {}),
    ],
)
def test_registro_que_nao_cabe_no_contrato_e_rejeitado(nome, contrato):
    resultado = rodar(criar_layout(), registro(NOME=nome), contrato=ContratoCsv(**contrato))
    assert codigos(resultado) == ["INCOMPATIVEL_COM_CSV"]


def test_relatorio_de_rejeicoes_neutraliza_formula():
    resultado = rodar(criar_layout(), registro(DOC="=HYPERLINK(1)"))
    linhas = linhas_csv(serializar_rejeicoes(resultado.ocorrencias), "utf-8-sig")
    assert linhas[1][5].startswith("'=")


@pytest.mark.parametrize("texto", ["+55 (11) 90000-0001", "-10.00", "-", "- Centro"])
def test_texto_legitimo_com_sinal_nao_e_tratado_como_formula(texto):
    assert rodar(criar_layout(), registro(NOME=texto)).aceitos[0]["ENT_NOME"] == texto


QUEBRADA = Problema("QUANTIDADE_COLUNAS", "x")


@pytest.mark.parametrize(
    ("condicao", "linha", "descartada"),
    [
        # Coluna ausente parece vazia: não pode virar descarte silencioso.
        ({"operador": "vazio"}, Registro(3, {"NOME": "Beto"}, (QUEBRADA,), truncado=True), False),
        (
            {"operador": "diferente", "valores": ["X"]},
            Registro(3, {"NOME": "Beto"}, (QUEBRADA,), truncado=True),
            False,
        ),
        ({"operador": "igual", "valores": ["X"]}, Registro(3, {"VENC": "X"}, (QUEBRADA,)), False),
        ({"operador": "vazio"}, Registro(3, {"VENC": None}, (Problema("F", "x", "VENC"),)), False),
        (
            {"operador": "igual", "valores": ["X"]},
            Registro(3, {"VENC": "X"}, (QUEBRADA,), truncado=True),
            True,
        ),
    ],
)
def test_linha_defeituosa_nao_e_descartada_em_silencio(condicao, linha, descartada):
    resultado = rodar(criar_layout(descartes=[{"coluna": "VENC"} | condicao]), linha)
    assert (resultado.descartados, len(resultado.linhas_rejeitadas)) == ((1, 0) if descartada else (0, 1))


def test_defeito_em_coluna_nao_usada_e_so_aviso():
    layout = criar_layout(leitura={"colunas": ["NOME", "DOC", "TITULO", "VALOR", "VENC", "OBS"]})
    base = registro()
    resultado = rodar(layout, Registro(2, base.valores, (Problema("F", "x", "OBS"),)))
    assert len(resultado.aceitos) == 1 and resultado.ocorrencias[0].severidade == "AVISO"


def test_planilha_exige_valor_e_data_antes_de_regras_de_texto():
    def layout(*antes):
        moeda = {"tipo": "valor", "decimal": ",", "saida_decimal": "."}
        leitura = {
            "formato": "xlsx",
            "cabecalho": True,
            "colunas": ["NOME", "DOC", "TITULO", "VALOR", "VENC"],
        }
        campos = {"TIT_VALOR": {"fonte": {"coluna": "VALOR"}, "regras": [*antes, moeda]}}
        return criar_layout(leitura=leitura, campos=campos)

    with pytest.raises(ValidationError, match="antes das regras de texto"):
        layout({"tipo": "substituir", "de": "R$"})
    resultado = rodar(layout({"tipo": "trim"}), registro(VALOR=Decimal("1.234")))
    assert codigos(resultado) == ["CASAS_DECIMAIS"]
