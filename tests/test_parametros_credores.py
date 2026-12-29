# ruff: noqa: F401, F811 - as fixtures dos outros testes chegam por importação
"""Parâmetros criados para os outros credores: Excel, segunda planilha, chave e listas. Dados fictícios."""

import os
import zipfile
from datetime import datetime

import pytest
from openpyxl import Workbook
from pydantic import ValidationError

from integracao_titulos.batimento.cadastro import conferir_com_arquivos
from integracao_titulos.batimento.colunas import COLUNAS_MAX, COLUNAS_VIC
from integracao_titulos.batimento.parametros import regras_da_vic
from integracao_titulos.batimento.parametros_chave import letra_da_repetida
from integracao_titulos.batimento.preparo import Completar
from integracao_titulos.batimento.valores import pontuar
from test_batimento import (
    ANA,
    BRUNO,
    CARLA,
    DAVI,
    DIA,
    ELISA,
    FABIO,
    GABI,
    HUGO,
    SUFIXO,
    gravar_blacklist,
    gravar_csv,
    ler,
    maximo,
    pastas,
    recursos,
    rodar,
    vic,
)
from test_cadastros import abrir
from test_parametros_batimento import devolvidas, falha, incluidas, na_base, no_max
from test_regras_batimento import BASE, mudar

COLUNAS = regras_da_vic().base.colunas_base
SERIAL = "46244"  # 10/08/2026 no Excel
VENCIMENTO = datetime(2026, 8, 10)


def sem(*colunas):
    return {c: v for c, v in COLUNAS.items() if c not in colunas}


def excel(caminho, abas, linhas_antes=0):
    """`abas`: nome => linhas, com o cabeçalho na primeira."""
    livro = Workbook()
    livro.remove(livro.active)
    for nome, linhas in abas.items():
        aba = livro.create_sheet(nome)
        for _ in range(linhas_antes):
            aba.append(["Relatório"])
        for linha in linhas:
            aba.append(linha)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    livro.save(caminho)
    instante = datetime(DIA.year, DIA.month, DIA.day, 12).timestamp()
    os.utime(caminho, (instante, instante))
    return caminho


def na_planilha(contrato, parcela, cpf, **mudancas):
    """A linha da VIC com data e valor como o Excel guarda."""
    return vic(contrato, parcela, cpf, **{"*VENCIMENTO": VENCIMENTO, "*VALOR": 1234.5} | mudancas)


CHEIO = [na_planilha("1", str(n), HUGO) for n in range(200)]


def trocar_por_excel(pastas, linhas, abas=None, **opcoes):
    (pastas / "vic" / "candiotto.csv").unlink()
    aba = {"Dados": [list(COLUNAS_VIC), *linhas, *CHEIO]}
    return excel(pastas / "vic" / "base.xlsx", (abas or {}) | aba, **opcoes)


def em_excel(**base):
    return {"formato_base": "excel"} | base


ARQUIVOS = {"arquivos_base": ["*.xlsx", "*.zip"]}


# --- Base em Excel -----------------------------------------------------------------------------


def test_base_em_excel_com_data_e_valor_de_celula(recursos, pastas):
    trocar_por_excel(pastas, [na_planilha("90001", "1001", ANA)], {"Resumo": [["Total"], [1]]})
    rodar(recursos, regras=mudar(base=em_excel(), arquivos=ARQUIVOS))
    (linha,) = ler(recursos, "inclusao", "Batimento_VIC_1_extra")
    assert (linha["PARCELA"], linha["VENCIMENTO"], linha["VALOR"]) == ("90001-1001", "10/08/2026", "1234,50")


def test_excel_dentro_do_zip_escolhido_pelo_nome(recursos, pastas):
    planilha = trocar_por_excel(pastas, [na_planilha("90001", "1001", ANA)])
    outra = excel(pastas / "outra.xlsx", {"A": [["X"]]})
    with zipfile.ZipFile(pastas / "vic" / f"base_{SUFIXO}.zip", "w") as pacote:
        pacote.write(planilha, "Candiotto (5).xlsx")
        pacote.write(outra, "nao_usada.xlsx")
    planilha.unlink()
    regras = mudar(base=em_excel(), arquivos={"arquivos_base": ["base*.zip", "Candiotto*.xlsx"]})
    rodar(recursos, regras=regras)
    assert incluidas(recursos) == {"90001-1001"}
    todas = mudar(base=em_excel(), arquivos=ARQUIVOS)
    assert "um único Excel" in falha(recursos, "ENTRADA_INVALIDA", todas, refazer=True)


def test_cabecalho_abaixo_da_primeira_linha(recursos, pastas):
    trocar_por_excel(pastas, [na_planilha("90001", "1001", ANA)], linhas_antes=2)
    assert "cabeçalho" in falha(recursos, "ENTRADA_INVALIDA", mudar(base=em_excel(), arquivos=ARQUIVOS))
    rodar(recursos, regras=mudar(base=em_excel(linha_cabecalho=3), arquivos=ARQUIVOS))
    assert incluidas(recursos) == {"90001-1001"}


def test_escolha_da_aba(recursos, pastas):
    outra = [list(COLUNAS_VIC), na_planilha("90008", "1", BRUNO)]
    trocar_por_excel(pastas, [na_planilha("90001", "1001", ANA)], {"Dados 2": outra, "Capa": [["Oi"]]})
    vazia, exata, todas, nenhuma = (
        mudar(base=em_excel(aba_base=aba), arquivos=ARQUIVOS) for aba in ("", "dados", "*", "Outra")
    )
    assert "mais de uma aba" in falha(recursos, "ENTRADA_INVALIDA", vazia)
    assert "não tem a aba 'Outra'" in falha(recursos, "ENTRADA_INVALIDA", nenhuma)
    rodar(recursos, regras=exata)
    assert incluidas(recursos) == {"90001-1001"}
    rodar(recursos, regras=todas, refazer=True)
    assert incluidas(recursos) == {"90001-1001", "90008-1"}


def test_numero_que_o_excel_estragou_para_o_batimento(recursos, pastas):
    trocar_por_excel(pastas, [na_planilha(12345678901234567890, "1", ANA)])
    regras = mudar(base=em_excel(), arquivos=ARQUIVOS)
    assert "15 algarismos" in falha(recursos, "ENTRADA_INVALIDA", regras)


def test_planilha_que_nao_abre(recursos, pastas):
    trocar_por_excel(pastas, []).write_bytes(b"isto nao e uma planilha")
    regras = mudar(base=em_excel(), arquivos=ARQUIVOS)
    falha(recursos, "ENTRADA_INVALIDA", regras, confirmar_data=True)


def test_titulo_repetido_que_muda_ou_que_e_um_ou_outro(recursos, pastas):
    titulos = [*COLUNAS_VIC, "*PARCELA"]
    titulos[titulos.index("*VALOR")] = "Saldo em 23/12"
    linhas = [[*vic("90001", "x", ANA), "1001"], *([*vic("1", "x", HUGO), str(n)] for n in range(200))]
    gravar_csv(pastas / "vic" / "candiotto.csv", titulos, linhas)
    colunas = COLUNAS | {"PARCELA": "*PARCELA (2)", "VALOR": "Valor | Saldo*"}
    parar = mudar(base={"colunas_base": colunas, "aceitar_outras_colunas": True})
    assert "*PARCELA (2)" in falha(recursos, "ENTRADA_INVALIDA", parar)
    rodar(recursos, regras=mudar(parar, base={"cabecalho_repetido": "numerar"}))
    assert incluidas(recursos) == {"90001-1001"}


# --- O que cada linha da base precisa ------------------------------------------------------------


def test_hora_na_data(recursos, pastas):
    na_base(pastas, vic("90020", "1", ANA, **{"*VENCIMENTO": "10/08/2026 00:00:00"}))
    falha(recursos, "VENCIMENTO_INVALIDO", regras_da_vic())
    rodar(recursos, regras=mudar(base={"ignorar_hora": True}))
    assert "90020-1" in incluidas(recursos)


def test_documento_sem_os_zeros_da_frente(recursos, pastas):
    curto = "00000000191"  # CPF fictício válido
    na_base(pastas, vic("90021", "1", ANA, **{"*CPF/CNPJ": curto.lstrip("0")}))
    rodar(recursos)
    assert "90021-1" not in incluidas(recursos)
    resumo = rodar(recursos, regras=mudar(base={"completar_documento": True}), refazer=True)
    if "90021-1" in incluidas(recursos):
        assert any("sem os zeros" in a for a in resumo.avisos)
    else:  # se 191 serve para CPF e CNPJ, não dá para saber qual é
        assert not any("sem os zeros" in a for a in resumo.avisos)


def test_so_as_linhas_do_filtro(recursos, pastas):
    na_base(
        pastas,
        vic("90022", "1", ANA, ORIGEM="1-Cancelada"),
        vic("90023", "1", ANA, ORIGEM="0-normal", PLANO="Fraude"),
        vic("90024", "1", ANA, ORIGEM="0-Normal"),
    )
    recusa = {"linhas_recusadas": {"ORIGEM": "1-cancelada", "PLANO": "Fraude|Suspeita"}}
    resumo = rodar(recursos, regras=mudar(base=recusa))
    assert incluidas(recursos) & {"90022-1", "90023-1", "90024-1"} == {"90024-1"}
    assert any("2 linha(s) da base ficaram de fora" in a for a in resumo.avisos)
    so_normal = mudar(base={"linhas_aceitas": {"ORIGEM": "0-Normal"}})
    rodar(recursos, regras=so_normal, refazer=True, autorizar_devolucao=True)
    assert incluidas(recursos) == {"90023-1", "90024-1"}


def test_base_sem_situacao_e_sem_parcela_paga(recursos, pastas):
    na_base(pastas, vic("90025", "1", ANA, STATUS=""))
    rodar(recursos)
    assert "90025-1" not in incluidas(recursos)
    vazia = {"situacao_vazia": "em aberto", "situacoes_pago": []}
    regras = mudar(cobranca=vazia, etapas={"baixa": False})
    rodar(recursos, regras=regras, refazer=True)
    assert "90025-1" in incluidas(recursos)
    outros = {"colunas_base": sem("STATUS_TITULO"), "aceitar_outras_colunas": True}
    rodar(recursos, regras=mudar(regras, base=outros), refazer=True)
    assert "90003-1" not in devolvidas(recursos)  # estava paga; sem a coluna, vale como em aberto


def test_situacao_e_tipo_que_nao_estao_nas_listas(recursos, pastas):
    na_base(
        pastas,
        vic("90026", "1", ANA, STATUS="NOVA"),
        vic("90027", "1", ANA, TIPO="Outro"),
        vic("9", "1", ANA),
    )
    rodar(recursos)
    assert not incluidas(recursos) & {"90026-1", "90027-1"}
    aberta = {"outra_situacao": "em_aberto", "quais_tipos": "todos_menos_os_da_lista"}
    rodar(recursos, regras=mudar(cobranca=aberta | {"tipos_cobrados": ["Acordo"]}), refazer=True)
    assert {"90026-1", "90027-1"} <= incluidas(recursos)


def test_documento_ou_valor_invalido_sai_da_base(recursos, pastas):
    errado = ANA[:-1] + str((int(ANA[-1]) + 1) % 10)
    na_base(
        pastas,
        vic("90028", "1", ANA, **{"*CPF/CNPJ": errado}),
        vic("90029", "1", ANA, **{"*VALOR": "0,00"}),
        vic("90030", "1", ANA, **{"*VALOR": "-5"}),
    )
    rodar(recursos)
    assert {"90028-1", "90029-1", "90030-1"} <= incluidas(recursos)
    retirar = {"documento_invalido": "retirar", "valor_invalido": "retirar"}
    resumo = rodar(recursos, regras=mudar(problemas=retirar), refazer=True)
    assert not incluidas(recursos) & {"90028-1", "90029-1", "90030-1"}
    assert any("documento ou valor inválido" in a for a in resumo.avisos)


# --- Planilha que completa a base ----------------------------------------------------------------

COMPLETA = {
    "usar_complemento": True,
    "ligacao_complemento": {"NUMERO_CONTRATO": "Contrato"},
    "colunas_complemento": {"CPFCNPJ_CLIENTE": "CPF", "EMAIL": "E-mail"},
}
CLIENTES = [["Contrato", "CPF", "E-mail"], ["90001", ANA, "novo@example.com"], ["1", HUGO, ""]]


def test_completa_o_documento_por_outra_planilha(recursos, pastas):
    linhas = [vic("90001", "1", ""), vic("90031", "1", ""), *(vic("1", str(n), "") for n in range(200))]
    gravar_csv(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, linhas)
    excel(pastas / "complemento" / "clientes.xlsx", {"Clientes": CLIENTES})
    resumo = rodar(recursos, regras=mudar(complemento=COMPLETA))
    (linha,) = ler(recursos, "inclusao", "Batimento_VIC_1_extra")
    assert (linha["PARCELA"], linha["CPFCNPJ CLIENTE"]) == ("90001-1", pontuar(ANA))
    assert "complemento" in resumo.entradas
    assert any("1 linha(s) da base não foram achadas" in a for a in resumo.avisos)
    emails = {r["EMAIL"] for r in ler(recursos, "contatos", "Enriquecimento_VIC")}
    assert emails == {"", "cliente@example.com"}  # o que a base já tem não muda


def test_completa_por_outra_aba_do_mesmo_arquivo(recursos, pastas):
    linhas = [na_planilha("90001", "1", "", EMAIL="")]
    trocar_por_excel(pastas, linhas, {"Clientes": CLIENTES})
    partes = COMPLETA | {"onde_complemento": "no_arquivo_da_base", "aba_complemento": "Clientes"}
    regras = mudar(base=em_excel(aba_base="Dados"), arquivos=ARQUIVOS, complemento=partes)
    rodar(recursos, regras=regras)
    assert incluidas(recursos) == {"90001-1"}
    assert "novo@example.com" in {r["EMAIL"] for r in ler(recursos, "contatos", "Enriquecimento_VIC")}


def test_planilha_que_completa_vazia_ausente_ou_com_dois_dados(recursos, pastas):
    regras = mudar(complemento=COMPLETA)
    falha(recursos, "ENTRADA_AUSENTE", regras)
    caminho = pastas / "complemento" / "clientes.xlsx"
    excel(caminho, {"A": CLIENTES[:1]})
    falha(recursos, "COMPLEMENTO_VAZIO", regras)
    excel(caminho, {"A": [*CLIENTES, ["90001", BRUNO, ""]]})
    falha(recursos, "COMPLEMENTO_REPETIDO", regras)
    rodar(recursos, regras=mudar(regras, complemento={"complemento_repetido": "primeira"}))
    assert "90001-1001" in incluidas(recursos)


# --- Chave -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("campo", "formato", "fim"),
    [
        ("VENCIMENTO", "serial_excel", SERIAL),
        ("VALOR", "valor_sem_zeros", "1234,5"),
        ("VALOR", "valor_duas_casas", "1234,50"),
        ("VALOR", "valor_inteiro", "1234"),
        ("PARCELA", "sem_zeros", "7"),
        ("PARCELA", "so_digitos", "007"),
    ],
)
def test_parte_da_chave_em_outro_formato(recursos, pastas, campo, formato, fim):
    na_base(pastas, vic("90040", "007", ANA), vic("90041", "007", BRUNO))
    no_max(pastas, maximo(f"90041-{fim}", BRUNO))
    chave = {
        "chave_campos": ["NUMERO_CONTRATO", campo],
        "chave_formatos": {campo: formato},
        "chave_proibidos": "",
    }
    rodar(recursos, regras=mudar(chave=chave), autorizar_devolucao=True)
    assert f"90040-{fim}" in incluidas(recursos)
    assert f"90041-{fim}" not in incluidas(recursos) | devolvidas(recursos)


def test_valor_na_chave_com_ponto_nos_centavos(recursos, pastas):
    na_base(pastas, vic("90042", "1", ANA, **{"*VALOR": "1,234.50"}))
    chave = {"chave_campos": ["NUMERO_CONTRATO", "VALOR"], "chave_formatos": {"VALOR": "valor_sem_zeros"}}
    regras = mudar(base={"formato_valor": "ponto"}, chave=chave | {"chave_proibidos": ""})
    rodar(recursos, regras=regras, autorizar_devolucao=True)
    assert "90042-1234,5" in incluidas(recursos)


def test_coluna_a_mais_pelo_tipo_e_espaco_na_chave(recursos, pastas):
    na_base(pastas, vic("90043", "3", ANA, TIPO="Fiador - Cef"), vic("90044", "P - 1", BRUNO))
    no_max(pastas, maximo("90044-P - 1", BRUNO))
    chave = {"chave_extra": {"fiador": "VENCIMENTO"}, "chave_formatos": {"VENCIMENTO": "serial_excel"}}
    tipos = {"tipos_cobrados": [], "quais_tipos": "todos_menos_os_da_lista"}
    regras = mudar(chave=chave, cobranca=tipos)
    rodar(recursos, regras=regras)
    assert f"90043-3-{SERIAL}" in incluidas(recursos) and "90044-P - 1" in incluidas(recursos)
    rodar(recursos, regras=mudar(regras, chave={"chave_com_espaco": True}), refazer=True)
    assert "90044-P - 1" not in incluidas(recursos)


def test_letra_na_parcela_repetida(recursos, pastas):
    na_base(pastas, *(vic("90045", "1", ANA, **{"*VALOR": str(v)}) for v in (10, 20, 30)))
    no_max(pastas, maximo("90045-1B", ANA))
    rodar(recursos, regras=mudar(problemas={"parcela_repetida": "letras"}))
    assert {"90045-1", "90045-1C"} <= incluidas(recursos)
    assert "90045-1B" not in incluidas(recursos) | devolvidas(recursos)
    assert [letra_da_repetida(n) for n in (2, 26, 27, 28, 53)] == ["B", "Z", "AA", "AB", "BA"]


def test_nenhuma_das_repetidas(recursos, pastas):
    na_base(
        pastas,
        vic("90046", "1", ANA),
        vic("90046", "1", ANA),
        vic("90047", "1", BRUNO),
        vic("90047", "1", BRUNO),
    )
    no_max(pastas, maximo("90047-1", BRUNO))
    regras = mudar(problemas={"parcela_repetida": "nenhuma_delas"})
    rodar(recursos, regras=regras)
    assert not {"90046-1", "90047-1"} & (incluidas(recursos) | devolvidas(recursos))
    rodar(recursos, regras=mudar(regras, problemas={"segurar_titulo": False}), refazer=True)
    assert "90047-1" in devolvidas(recursos)


# --- Listas, MAX e acordos ------------------------------------------------------------------------


def test_blacklist_sem_regra_e_sem_cliente(recursos, pastas):
    gravar_blacklist(pastas, (ANA, None))
    falha(recursos, "LISTA_INVALIDA", regras_da_vic())
    rodar(recursos, regras=mudar(blacklist={"regra_vazia": "padrao"}))
    assert "90001-1001" not in incluidas(recursos)
    gravar_blacklist(pastas)
    falha(recursos, "LISTA_SEM_CLIENTES", regras_da_vic(), refazer=True)
    resumo = rodar(recursos, regras=mudar(blacklist={"blacklist_vazia": "aceitar"}), refazer=True)
    assert "90001-1001" in incluidas(recursos)
    assert any("não tem nenhum cliente" in a for a in resumo.avisos)


def test_judicial_pela_base_e_pela_campanha(recursos, pastas):
    (pastas / "judicial" / f"ClientesJudiciais_{SUFIXO}.csv").unlink()
    na_base(pastas, vic("90050", "1", BRUNO, PLANO="sim", **{"*VENCIMENTO": "10/01/2026"}))
    no_max(pastas, maximo("90051-1", ANA, CAMPANHA="107 - Judicial"))
    fontes = {
        "judicial_em_arquivo": False,
        "judicial_na_base": {"PLANO": "Sim"},
        "campanhas_judiciais": ["107 - judicial"],
    }
    rodar(recursos, regras=mudar(listas=fontes))
    judiciais = {r["PARCELA"] for r in ler(recursos, "inclusao", "Batimento_VIC_2_jud")}
    assert {"90001-1001", "90050-1"} <= judiciais and not incluidas(recursos)
    assert "90051-1" not in devolvidas(recursos)


def test_acordo_impede_a_inclusao(recursos, pastas):
    na_base(pastas, vic("90052", "1", ELISA))
    rodar(recursos)
    assert "90052-1" in incluidas(recursos)
    regras = mudar(etapas={"acordo_impede_inclusao": True})
    rodar(recursos, regras=regras, refazer=True)
    assert incluidas(recursos) == {"90001-1001", "90001-1002"}
    next((pastas / "acordos").iterdir()).unlink()
    resumo = rodar(recursos, regras=regras, refazer=True)
    assert not incluidas(recursos) and any("A inclusão não foi gerada" in a for a in resumo.avisos)


def test_outra_situacao_do_max_impede_a_inclusao(recursos, pastas):
    no_max(pastas, maximo("90001-1001", ANA, STATUS_TITULO="Quitado"))
    falha(recursos, "MAX_INVALIDO", regras_da_vic())
    rodar(recursos, regras=mudar(titulos={"outra_situacao_max": "impedir_inclusao"}))
    assert "90001-1001" not in incluidas(recursos) | devolvidas(recursos)


# --- Regras que não combinam -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("secoes", "mensagem"),
    [
        ({"base": {"linha_cabecalho": 2}}, "só para Excel"),
        ({"base": {"formato_base": "excel"}, "arquivos": {"arquivos_base": ["b.csv"]}}, "formato escolhido"),
        ({"base": {"linhas_aceitas": {"NADA": "x"}}}, "não tem a coluna"),
        ({"base": {"colunas_base": sem("VALOR")}}, "qual coluna do arquivo é VALOR"),
        ({"base": {"colunas_base": sem("STATUS_TITULO")}}, "não tem a coluna STATUS_TITULO"),
        ({"base": {"colunas_base": sem("ORIGEM"), "linhas_aceitas": {"ORIGEM": "x"}}}, "olham ORIGEM"),
        ({"complemento": {"usar_complemento": True}}, "por quais colunas"),
        ({"complemento": COMPLETA | {"colunas_complemento": {"NUMERO_CONTRATO": "C"}}}, "ao mesmo tempo"),
        ({"complemento": COMPLETA | {"arquivos_complemento": ["a.csv"]}}, "formato escolhido"),
        (
            {"complemento": COMPLETA | {"formato_complemento": "csv", "cabecalho_complemento": 2}},
            "só para Excel",
        ),
        ({"complemento": COMPLETA | {"pasta_complemento": "max"}}, "a mesma"),
        ({"complemento": COMPLETA, "base": {"colunas_base": sem("NUMERO_CONTRATO")}}, "se liga por"),
        ({"cobranca": {"situacao_vazia": "outra"}}, "precisa ser uma das"),
        ({"cobranca": {"dias_incluir": None}}, "falta o aging para incluir"),
        ({"cobranca": {"situacoes_pago": []}}, "quais situações valem como paga"),
        ({"saida": {"status_baixa": ""}}, "falta o status da baixa"),
        ({"saida": {"observacao_contatos": " "}}, "falta a observação"),
        ({"gerados": {"nome_judicial": ""}}, "para separar os judiciais"),
        ({"chave": {"chave_formatos": {"VALOR": "valor_inteiro"}}}, "não está na chave"),
        (
            {"chave": {"chave_campos": ["VALOR"], "chave_formatos": {"VALOR": "valor_sem_zeros"}}},
            "tire a vírgula",
        ),
        ({"chave": {"chave_extra": {"": "PARCELA"}}}, "tipo de parcela vazio"),
        ({"listas": {"judicial_em_arquivo": False}}, "de onde vêm os clientes judiciais"),
    ],
)
def test_regras_que_nao_combinam(secoes, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        mudar(**secoes)


# --- O que a revisão achou ---------------------------------------------------------------------------


def test_paga_com_valor_zero_ainda_gera_baixa(recursos, pastas):
    rodar(recursos, regras=mudar(problemas={"valor_invalido": "retirar", "documento_invalido": "retirar"}))
    assert "90003-1" in {r["NUMERO DOC"] for r in ler(recursos, "baixa", "Baixa_VIC_1_extra")}


def test_letra_conta_as_linhas_que_o_filtro_tira(recursos, pastas):
    paga = vic("90060", "1", ANA, STATUS="BAIXADO", DT_BAIXA="22/12/2026", RECEBIDO="1")
    na_base(pastas, paga, vic("90060", "1", ANA))
    no_max(pastas, maximo("90060-1B", ANA))
    fora = {"linhas_recusadas": {"STATUS_TITULO": "BAIXADO"}}
    rodar(recursos, regras=mudar(problemas={"parcela_repetida": "letras"}, base=fora))
    assert not {"90060-1", "90060-1B"} & (incluidas(recursos) | devolvidas(recursos))


def test_judicial_da_base_sem_os_zeros_da_frente(recursos, pastas):
    (pastas / "judicial" / f"ClientesJudiciais_{SUFIXO}.csv").unlink()
    cpf = "01234567890"  # fictício, com dígitos verificadores certos
    na_base(pastas, vic("90061", "1", ANA, PLANO="Sim", **{"*CPF/CNPJ": cpf.lstrip("0")}))
    no_max(pastas, maximo("90062-1", cpf))
    por_base = {"judicial_em_arquivo": False, "judicial_na_base": {"PLANO": "S*"}}
    rodar(recursos, regras=mudar(listas=por_base))
    assert "90062-1" not in devolvidas(recursos)
    ninguem = mudar(listas=por_base | {"judicial_na_base": {"PLANO": "Nunca"}})
    resumo = rodar(recursos, regras=ninguem, refazer=True)
    assert any("Nenhum cliente judicial" in a for a in resumo.avisos)


@pytest.mark.parametrize("aba", ["Dados*", "*"])
def test_aba_de_dados_com_titulo_trocado_para(recursos, pastas, aba):
    trocada = ["Saldo" if c == "*VALOR" else c for c in COLUNAS_VIC]
    outra = [trocada, na_planilha("90008", "1", BRUNO)]
    trocar_por_excel(pastas, [na_planilha("90001", "1001", ANA)], {"Dados 2": outra, "Resumo": [["*VALOR"]]})
    regras = mudar(base=em_excel(aba_base=aba), arquivos=ARQUIVOS)
    assert "*VALOR" in falha(recursos, "ENTRADA_INVALIDA", regras)


def test_repetida_que_sai_ainda_conta_no_atraso_do_cliente(recursos, pastas):
    nova = vic("90063", "2", BRUNO, **{"*VENCIMENTO": "01/12/2026"})
    na_base(pastas, vic("90063", "1", BRUNO), vic("90063", "1", BRUNO), nova)
    no_max(pastas, maximo("90063-1", BRUNO), maximo("90063-2", BRUNO, VENCIMENTO="2026-12-01"))
    rodar(recursos, regras=mudar(problemas={"parcela_repetida": "nenhuma_delas"}))
    assert "90063-2" not in devolvidas(recursos) and "90063-1" not in incluidas(recursos)


def test_repetida_em_aberto_conta_no_atraso_mesmo_depois_da_paga(recursos, pastas):
    paga = vic("90063", "1", BRUNO, STATUS="BAIXADO", DT_BAIXA="22/12/2026", RECEBIDO="1")
    nova = vic("90063", "2", BRUNO, **{"*VENCIMENTO": "01/12/2026"})
    na_base(pastas, paga, vic("90063", "1", BRUNO), nova)
    no_max(pastas, maximo("90063-1", BRUNO), maximo("90063-2", BRUNO, VENCIMENTO="2026-12-01"))
    rodar(recursos, regras=mudar(problemas={"parcela_repetida": "nenhuma_delas"}))
    assert "90063-2" not in devolvidas(recursos)
    assert "90063-1" not in {r["NUMERO DOC"] for r in ler(recursos, "baixa", "Baixa_VIC_1_extra")}


def test_linha_que_o_filtro_tira_nao_e_repeticao_entre_arquivos(recursos, pastas):
    outra = [vic("90070", "1", ANA, STATUS="CANCELADO"), vic("90071", "1", ANA)]
    na_base(pastas, vic("90070", "1", ANA))
    gravar_csv(pastas / "vic" / "candiotto_2.csv", COLUNAS_VIC, outra)
    nomes = {"arquivos_base": ["candiotto*.csv"]}
    fora = {"linhas_recusadas": {"STATUS_TITULO": "CANCELADO"}}
    rodar(recursos, regras=mudar(base=fora, arquivos=nomes))
    assert {"90070-1", "90071-1"} <= incluidas(recursos)


def test_aba_que_completa_na_mesma_planilha_da_base(recursos, pastas):
    trocar_por_excel(
        pastas,
        [na_planilha("90072", "1", ELISA, EMAIL="")],
        {"Contatos": [["*NÚMERO CONTRATO", "Mail"], ["90072", "aba@example.com"]]},
    )
    partes = COMPLETA | {
        "onde_complemento": "no_arquivo_da_base",
        "ligacao_complemento": {"NUMERO_CONTRATO": "*NÚMERO CONTRATO"},
        "colunas_complemento": {"EMAIL": "Mail"},
    }
    rodar(recursos, regras=mudar(base=em_excel(), arquivos=ARQUIVOS, complemento=partes))
    assert "aba@example.com" in {r["EMAIL"] for r in ler(recursos, "contatos", "Enriquecimento_VIC")}


def test_primeira_nao_junta_o_nome_de_um_com_o_documento_de_outro():
    partes = COMPLETA | {
        "colunas_complemento": {"NOME_RAZAO_SOCIAL": "N", "CPFCNPJ_CLIENTE": "D", "EMAIL": "E"},
        "complemento_repetido": "primeira",
    }
    linhas = [["1", "A", "", ""], ["1", "B", BRUNO, "b@example.com"], ["2", "A", "", ""], ["2", "A", ANA, ""]]
    lido = Completar.ler(linhas, mudar(complemento=partes))
    assert lido.linhas == {("1",): ["A", "", "b@example.com"], ("2",): ["A", ANA, ""]}


def test_planilha_com_linhas_demais(recursos, pastas, monkeypatch):
    trocar_por_excel(pastas, [])
    monkeypatch.setattr("integracao_titulos.batimento.planilha.MAXIMO_LINHAS_EXCEL", 50)
    assert "demais" in falha(recursos, "ENTRADA_INVALIDA", mudar(base=em_excel(), arquivos=ARQUIVOS))


def test_dia_de_um_algarismo(recursos, pastas):
    na_base(pastas, vic("90064", "1", ANA, **{"*VENCIMENTO": "5/8/2026"}))
    rodar(recursos, regras=mudar(base={"ignorar_hora": True}))
    (linha,) = [r for r in ler(recursos, "inclusao", "Batimento_VIC_1_extra") if r["PARCELA"] == "90064-1"]
    assert linha["VENCIMENTO"] == "05/08/2026"


def test_liga_pelo_documento_com_ou_sem_pontos(recursos, pastas):
    na_base(pastas, vic("90065", "1", ELISA, EMAIL=""))
    excel(
        pastas / "complemento" / "contatos.xlsx",
        {"A": [["Doc", "Mail"], [ELISA, ""], [int(ELISA), "primeiro@example.com"], [ELISA, "x@example.com"]]},
    )
    partes = COMPLETA | {
        "ligacao_complemento": {"CPFCNPJ_CLIENTE": "Doc"},
        "colunas_complemento": {"EMAIL": "Mail"},
        "complemento_repetido": "primeira",
    }
    rodar(recursos, regras=mudar(complemento=partes))
    assert "primeiro@example.com" in {r["EMAIL"] for r in ler(recursos, "contatos", "Enriquecimento_VIC")}


def test_conferencia_da_tela_usa_a_planilha_que_completa(recursos, pastas):
    linhas = [vic("90001", str(n), "", **{"*VALOR": ""}) for n in range(20)]
    gravar_csv(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, linhas)
    partes = COMPLETA | {"colunas_complemento": {"VALOR": "Total"}}
    regras = mudar(complemento=partes)
    ambiente = recursos.ambiente.do_cliente("Vick")
    base = conferir_com_arquivos(ambiente, regras)[0]
    assert not base[1] and "Falta a planilha" in base[2]
    excel(pastas / "complemento" / "valores.xlsx", {"A": [["Contrato", "Total"], ["90001", 10.5]]})
    assert conferir_com_arquivos(ambiente, regras)[0][1]


def test_parametros_novos_pela_tela(abrir):
    nav = abrir()
    nav.salvar(BASE, f"{BASE}/rascunho", secao="complemento")
    secao = f"{BASE}/secoes/complemento"
    assert "Usar outra planilha para completar a base" in nav.http.get(secao).text
    assert nav.enviar(secao, usar_complemento="true").status_code == 422
    nav.salvar(
        secao,
        usar_complemento="true",
        ligacao_complemento="NUMERO_CONTRATO => Contrato",
        colunas_complemento="EMAIL => E-mail",
    )
    nav.salvar(f"{BASE}/secoes/chave", chave_formatos="PARCELA => sem_zeros")
    assert "PARCELA =&gt; sem_zeros" in nav.http.get(BASE).text
    nav.salvar(f"{BASE}/secoes/cobranca", dias_devolver="", aging_devolucao="")
