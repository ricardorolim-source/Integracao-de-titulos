# ruff: noqa: F401, F811 - as fixtures dos outros testes chegam por importação
"""Regras que eram fixas no código e viraram parâmetros do cliente. Dados fictícios."""

import csv
import json
import os
from datetime import datetime

import pytest
from pydantic import ValidationError

from integracao_titulos.batimento.cadastro import comparar, ler_conteudo, regras_publicadas
from integracao_titulos.batimento.campos import data_do_nome
from integracao_titulos.batimento.colunas import COLUNAS_MAX, COLUNAS_VIC
from integracao_titulos.batimento.parametros import RegrasBatimento, regras_da_vic
from integracao_titulos.batimento.parametros_saida import NOMES_GERADOS
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.modelos import IntegracaoRegrasBatimento
from test_batimento import (
    ANA,
    BRUNO,
    CARLA,
    DAVI,
    DIA,
    ELISA,
    FABIO,
    GABI,
    SUFIXO,
    _com_zeros,
    do_cliente,
    gravar_blacklist,
    gravar_csv,
    ler,
    maximo,
    pastas,
    recursos,
    rodar,
    trocar,
    vic,
)
from test_cadastros import abrir
from test_regras_batimento import BASE, mudar

NOVAS = ("problemas", "titulos", "blacklist", "gerados", "conteudo")


def na_base(pastas, *linhas, tirar=0):
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda atuais: [*atuais[tirar:], *linhas])


def no_max(pastas, *titulos):
    trocar(pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda atuais: [*atuais, *titulos])


def falha(recursos, codigo, regras, **opcoes):
    with pytest.raises(ErroOperacao) as erro:
        rodar(recursos, regras=regras, **opcoes)
    assert erro.value.codigo == codigo
    return erro.value.mensagem


def parcelas(recursos, pasta, nome, coluna="PARCELA"):
    return {r[coluna] for r in ler(recursos, pasta, nome) or []}


def devolvidas(recursos):
    return parcelas(recursos, "devolucao", "Devolucao_VIC_1_extra")


def incluidas(recursos):
    return parcelas(recursos, "inclusao", "Batimento_VIC_1_extra")


def baixadas(recursos):
    return parcelas(recursos, "baixa", "Baixa_VIC_1_extra", "NUMERO DOC")


# --- Valores aceitos ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("secao", "campos", "mensagem"),
    [
        ("arquivos", {"pastas": {"max": "max"}}, "uma linha para cada"),
        ("arquivos", {"pastas": dict.fromkeys(("max", "judicial", "acordos", "blacklist"), "x")}, "repetido"),
        ("arquivos", {"pastas": {"max": "../x", "judicial": "j", "acordos": "a", "blacklist": "b"}}, "patt"),
        (
            "arquivos",
            {"pastas": {"max": "VIC", "judicial": "j", "acordos": "a", "blacklist": "b"}},
            "a mesma",
        ),
        ("base", {"colunas_maiusculas": ["NADA"]}, "não tem a coluna"),
        ("problemas", {"colunas_exigidas": ["VENCIMENTO"]}, "CPFCNPJ_CLIENTE"),
        ("problemas", {"colunas_avisadas": ["EMAIL", "EMAIL"]}, "repetido"),
        ("titulos", {"situacoes_max_acordo": ["aberto"]}, "mesma situação"),
        ("titulos", {"situacoes_max_aberto": []}, "at least 1"),
        ("blacklist", {"dias_blacklist": -1}, "greater than"),
        ("gerados", {"nome_extra": "a/b"}, "pattern"),
        ("gerados", {"nomes_gerados": {"baixa": "a/b"}}, "falta a linha"),
        ("gerados", {"nomes_gerados": NOMES_GERADOS | {"outro": "a/b"}}, "não conhece outro"),
        ("gerados", {"nomes_gerados": NOMES_GERADOS | {"baixa": "../b"}}, "pasta/nome"),
        ("gerados", {"nomes_gerados": NOMES_GERADOS | {"baixa": "a/{x}"}}, "pasta/nome"),
        ("gerados", {"nomes_gerados": NOMES_GERADOS | {"baixa": "baixa/B_{data}"}}, "mesmo nome"),
        ("gerados", {"nome_extra": "igual", "nome_judicial": "IGUAL"}, "mesmo nome"),
        ("conteudo", {"colunas_inclusao": {"A": "NADA"}}, "não existe NADA"),
        ("conteudo", {"colunas_inclusao": {"A": "STATUS DAS REGRAS"}}, "não existe STATUS"),
        ("conteudo", {"colunas_baixa": {}}, "at least 1"),
        ("conteudo", {"colunas_baixa": {"": "CHAVE"}}, "sem título"),
        ("conteudo", {"textos_inconsistencias": {}}, "falta a linha"),
        ("conteudo", {"contatos_telefones": ["FAX"]}, "não tem a coluna"),
    ],
)
def test_valores_recusados(secao, campos, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        mudar(**{secao: campos})


def test_nao_se_exige_uma_coluna_que_a_base_nao_tem():
    colunas = {c: v for c, v in regras_da_vic().base.colunas_base.items() if c != "EMAIL"}
    exigidas = {"colunas_exigidas": ["CPFCNPJ_CLIENTE", "EMAIL"]}
    with pytest.raises(ValidationError, match="a base não tem EMAIL"):
        mudar(base={"colunas_base": colunas}, problemas=exigidas)


def test_so_se_exige_da_base_a_coluna_que_o_arquivo_usa():
    colunas = {c: v for c, v in regras_da_vic().base.colunas_base.items() if c != "RECEBIDO"}
    with pytest.raises(ValidationError, match="a baixa precisa de RECEBIDO"):
        mudar(base={"colunas_base": colunas})
    assert mudar(base={"colunas_base": colunas}, conteudo={"colunas_baixa": {"DOC": "chave"}})
    with pytest.raises(ValidationError, match="a inclusão precisa de RECEBIDO"):
        usa = {"colunas_baixa": {"DOC": "CHAVE"}, "colunas_inclusao": {"PAGO": "RECEBIDO"}}
        mudar(base={"colunas_base": colunas}, conteudo=usa)


@pytest.mark.parametrize(
    ("nome", "formato"),
    [
        ("Max_23_12_26.csv", "dd_mm_aa"),
        ("23_12_2026 max.csv", "dd_mm_aaaa"),
        ("max23122026.csv", "ddmmaaaa"),
        ("max 2026-12-23.csv", "aaaa-mm-dd"),
        ("max_2026_12_23.csv", "aaaa_mm_dd"),
        ("max_20261223.csv", "aaaammdd"),
    ],
)
def test_data_no_nome(nome, formato):
    assert data_do_nome(nome, formato) == DIA
    assert data_do_nome("sem data.csv", formato) is None
    assert data_do_nome("max_99_99_99_99999999_9999-99-99.csv", formato) is None


# --- Quem entra, baixa ou volta ----------------------------------------------------------------


def test_segurar_o_titulo_pode_ser_desligado_ou_limitado(recursos, pastas):
    na_base(pastas, vic("90011", "", FABIO))
    no_max(pastas, maximo("90011-1", BRUNO))
    casos = {
        "cliente_e_contrato": set(),
        "cliente": {"90011-1"},
        "contrato": {"90006-1"},
        "ninguem": {"90011-1", "90006-1"},
    }
    for como, voltam in casos.items():
        resumo = rodar(recursos, regras=mudar(problemas={"segurar_sem_chave": como}), refazer=True)
        assert devolvidas(recursos) == {"90002-1", *voltam}, como
        assert resumo.avisos
    resumo = rodar(recursos, regras=mudar(problemas={"segurar_titulo": False}), refazer=True)
    assert devolvidas(recursos) == {"90002-1", "90011-1", "90006-1"} and resumo.avisos == []


def test_colunas_exigidas_e_avisadas(recursos, pastas):
    na_base(pastas, vic("90011", "1", ANA, EMAIL="", STATUS=""))
    regras = mudar(
        problemas={"colunas_exigidas": ["CPFCNPJ_CLIENTE", "EMAIL"], "colunas_avisadas": ["PLANO"]}
    )
    resumo = rodar(recursos, regras=regras)
    problemas = ler(recursos, "inconsistencias", "vic_inconsistencias")
    assert problemas[-1]["motivo_inconsistencia"] == "EMAIL sem valor;"
    assert problemas[-1]["situacao_no_fluxo"] == "removida da base"
    assert problemas[0]["motivo_inconsistencia"] == "PLANO sem valor;"
    assert resumo.numeros["vic_tratadas"] == resumo.numeros["vic_lidas"] - 2  # a outra é SEM BAIXA


@pytest.mark.parametrize("vencimento", ["31/02/2026", ""])
def test_vencimento_invalido_pode_so_tirar_a_linha(recursos, pastas, vencimento):
    na_base(pastas, vic("90006", "1", FABIO, **{"*VENCIMENTO": vencimento}))
    regras = {"vencimento_invalido": "retirar", "colunas_exigidas": ["CPFCNPJ_CLIENTE"]}
    resumo = rodar(recursos, regras=mudar(problemas=regras))
    assert "1 linha(s) da base com vencimento inválido" in " ".join(resumo.avisos)
    (problema,) = ler(recursos, "inconsistencias", "vic_inconsistencias")
    assert problema["motivo_inconsistencia"] == "VENCIMENTO inválido;"
    assert "90006-1" not in devolvidas(recursos)  # a linha tem erro: o título fica


def test_parcela_repetida_pode_parar(recursos, pastas):
    na_base(pastas, vic("90001", "1001", ANA))
    assert ANA not in falha(recursos, "PARCELA_REPETIDA", mudar(problemas={"parcela_repetida": "parar"}))


def test_titulos_do_max_em_outra_situacao_ou_de_acordo(recursos, pastas):
    no_max(
        pastas,
        maximo("AC1-1", ELISA),
        maximo("X-1", ELISA, TIPO_PARCELA="acordo"),
        maximo("90001-1001", ANA, STATUS_TITULO="Devolvido"),
    )
    falha(recursos, "MAX_INVALIDO", mudar(titulos={"parcela_de_acordo": "ignorar"}))
    falha(recursos, "MAX_INVALIDO", mudar(titulos={"outra_situacao_max": "ignorar"}))
    ignorar = {"parcela_de_acordo": "ignorar", "outra_situacao_max": "ignorar"}
    resumo = rodar(recursos, regras=mudar(titulos=ignorar))
    assert "3 título(s) do MAX" in " ".join(resumo.avisos)
    assert resumo.numeros["max_lidos"] == resumo.numeros["max_tratados"] + 4  # um tem a chave errada
    assert incluidas(recursos) == {"90001-1001", "90001-1002"}

    # As mesmas linhas com as situações e os sinais de acordo de outro cliente.
    outras = {"situacoes_max_aberto": ["aberto", "devolvido"], "prefixos_acordo": [], "tipos_acordo": []}
    rodar(recursos, regras=mudar(titulos=outras), refazer=True)
    assert incluidas(recursos) == {"90001-1002"}


def test_chave_com_erro_no_max_pode_nao_voltar(recursos, pastas):
    resumo = rodar(recursos, regras=mudar(titulos={"devolver_com_erro": False}))
    assert ler(recursos, "devolucao", "Devolucao_VIC_1_extra_inconsistencia_em_aberto") is None
    assert resumo.numeros["devolucao_com_erro"] == 0
    # Sem a vírgula entre os proibidos, a chave dela passa a valer.
    rodar(recursos, regras=mudar(chave={"chave_proibidos": "/"}), refazer=True)
    assert "9,006-2" in devolvidas(recursos)


def test_atraso_de_cada_parcela(recursos, pastas):
    na_base(pastas, vic("90002", "2", BRUNO))
    no_max(pastas, maximo("90002-2", BRUNO))
    rodar(recursos)
    assert incluidas(recursos) == {"90001-1001", "90001-1002"}
    assert "90002-1" not in devolvidas(recursos)  # o cliente tem outra parcela antiga
    rodar(recursos, regras=mudar(cobranca={"conta_atraso": "por_parcela"}), refazer=True)
    assert incluidas(recursos) == {"90001-1001"}
    assert "90002-1" in devolvidas(recursos) and "90002-2" not in devolvidas(recursos)


def test_so_as_vencidas(recursos, pastas):
    ja_incluidas = maximo("90001-1001", ANA), maximo("90001-1003", ANA, VENCIMENTO="2027-03-10")
    no_max(pastas, *ja_incluidas)
    na_base(pastas, vic("90001", "1003", ANA, **{"*VENCIMENTO": "10/03/2027"}), vic("90001", "1004", ANA))
    rodar(recursos, regras=mudar(cobranca={"so_vencidas": True}))
    assert incluidas(recursos) == {"90001-1004"}
    assert "90001-1003" not in devolvidas(recursos)  # a que já está no MAX continua


def test_acordo_pode_contar_no_atraso(recursos, pastas):
    no_max(pastas, maximo("90001-1001", ANA, STATUS_TITULO="Liquidado com Acordo"))
    rodar(recursos, regras=mudar(cobranca={"acordo_conta_atraso": True}))
    assert incluidas(recursos) == {"90001-1002"}
    # No dia seguinte, já no MAX, ela não pode voltar.
    no_max(pastas, maximo("90001-1002", ANA, VENCIMENTO="2027-02-10"))
    rodar(recursos, regras=mudar(cobranca={"acordo_conta_atraso": True}), refazer=True)
    assert "90001-1002" not in devolvidas(recursos)


def test_paga_pode_voltar_so_se_nao_ha_baixa(recursos, pastas):
    rodar(recursos, regras=mudar(etapas={"paga_impede_devolucao": False}))
    assert "90003-1" not in devolvidas(recursos)
    regras = mudar(etapas={"paga_impede_devolucao": False, "baixa": False})
    rodar(recursos, regras=regras, refazer=True)
    assert "90003-1" in devolvidas(recursos)


def test_nao_completar_os_zeros_avisa(recursos, pastas):
    cnpj = _com_zeros(14, 1)
    gravar_blacklist(pastas, (cnpj, "SEM BAIXA"))
    na_base(pastas, vic("90011", "1", cnpj, **{"*CPF/CNPJ": cnpj.lstrip("0")}))
    resumo = rodar(recursos, regras=mudar(blacklist={"completar_zeros": False}))
    assert "1 linha(s) da base têm CPF/CNPJ que" in " ".join(resumo.avisos)


def test_cliente_nas_duas_regras_da_blacklist(recursos, pastas):
    gravar_blacklist(pastas, (CARLA, "PADRAO"), (CARLA, "SEM BAIXA"))
    rodar(recursos)
    assert baixadas(recursos) == {"90004-1"}
    rodar(recursos, regras=mudar(blacklist={"prioridade_blacklist": "padrao"}), refazer=True)
    assert baixadas(recursos) == {"90003-1", "90004-1"}


@pytest.mark.parametrize("zeros", [True, False])
def test_sem_baixa_na_base_continua_sem_cobranca_e_sem_baixa(recursos, pastas, zeros):
    na_base(pastas, vic("90004", "2", DAVI))
    uso = {"sem_baixa_sai_da_base": False, "completar_zeros": zeros}
    resumo = rodar(recursos, regras=mudar(blacklist=uso))
    assert resumo.numeros["vic_tratadas"] == resumo.numeros["vic_lidas"]
    assert baixadas(recursos) == {"90003-1"} and "90004-2" not in incluidas(recursos)


@pytest.mark.parametrize(("vale_como", "baixa"), [("padrao", True), ("sem_baixa", False)])
def test_regra_desconhecida_na_blacklist(recursos, pastas, vale_como, baixa):
    gravar_blacklist(pastas, (CARLA, "NOVA"), (ANA, "NOVA"))
    falha(recursos, "LISTA_INVALIDA", regras_da_vic())
    rodar(recursos, regras=mudar(blacklist={"regra_desconhecida": vale_como}))
    assert ("90003-1" in baixadas(recursos)) is baixa and not incluidas(recursos)


def test_blacklist_pode_nao_voltar(recursos, pastas):
    resumo = rodar(recursos, regras=mudar(etapas={"devolver_blacklist": False}))
    assert not parcelas(recursos, "blacklist", "Devolucao_Blacklist_Sem_Baixa_VIC_1_extra")
    assert "90004-1" not in devolvidas(recursos) and "devolução da blacklist" in resumo.desligadas


def test_blacklist_de_outro_dia_e_o_aviso(recursos, pastas):
    antiga = pastas.with_name("2026-12-21")
    antiga.mkdir()
    (pastas / "blacklist").rename(antiga / "blacklist")
    (pastas / "blacklist").mkdir()
    falha(recursos, "LISTA_AUSENTE", mudar(blacklist={"blacklist_anterior": False}))
    assert "há 2 dias" in " ".join(rodar(recursos, regras=mudar(blacklist={"dias_blacklist": 1})).avisos)


def test_listas_vazias_podem_ser_aceitas(recursos, pastas):
    gravar_csv(pastas / "judicial" / f"ClientesJudiciais_{SUFIXO}.csv", ["CPF_CNPJ"], [])
    gravar_csv(pastas / "acordos" / f"Acordos_{SUFIXO}.csv", ["CPF_CNPJ"], [])
    rodar(recursos, regras=mudar(listas={"judicial_vazia": "aceitar", "acordos_vazia": "aceitar"}))
    assert {"90005-1", "90007-1"} <= devolvidas(recursos)
    # Aceitar a lista vazia não é aceitar que ela falte.
    next((pastas / "acordos").iterdir()).unlink()
    aceita = mudar(listas={"judicial_vazia": "aceitar", "acordos_vazia": "aceitar"})
    rodar(recursos, regras=aceita, refazer=True)
    assert not devolvidas(recursos)


# --- Leitura dos arquivos ----------------------------------------------------------------------


def test_outras_pastas_datas_e_formato_das_listas(recursos, pastas):
    nomes = {"max": "titulos", "judicial": "juridico", "acordos": "combinados", "blacklist": "bloqueados"}
    for antes, depois in nomes.items():
        (pastas / antes).rename(pastas / depois)
    (pastas / "titulos" / f"MaxSmart_{SUFIXO}.csv").rename(pastas / "titulos" / "Max 2026-12-23.csv")
    for pasta, coluna, cpf in (("juridico", "CPF_CNPJ", GABI), ("combinados", "CPF", ELISA)):
        next((pastas / pasta).iterdir()).unlink()
        texto = f"SITUAÇÃO|{coluna}\nx|{cpf}\n"
        (pastas / pasta / "lista_2026-12-23.csv").write_text(texto, encoding="cp1252")
    planilha = next((pastas / "bloqueados").iterdir())
    planilha.rename(planilha.with_name("Blacklist_VIC_18_12_2026.xlsx"))
    regras = mudar(
        arquivos={"pastas": nomes, "data_nos_arquivos": "aaaa-mm-dd"},
        listas={"delimitador_listas": "|", "codificacao_listas": "cp1252"},
        blacklist={"data_na_blacklist": "dd_mm_aaaa"},
    )
    resumo = rodar(recursos, regras=regras)
    assert resumo.avisos == [] and devolvidas(recursos) == {"90002-1", "90006-1"}
    assert sorted(p.name for p in pastas.iterdir()) == sorted(["vic", *nomes.values()])


def test_base_de_outro_dia_pode_ser_aceita_sem_confirmar(recursos, pastas):
    ontem = datetime(2026, 12, 22, 12).timestamp()
    os.utime(pastas / "vic" / "candiotto.csv", (ontem, ontem))
    falha(recursos, "ENTRADA_DE_OUTRO_DIA", regras_da_vic())
    resumo = rodar(recursos, regras=mudar(arquivos={"exigir_dia_da_base": False}))
    assert resumo.numeros["inclusao"] == 2 and "gravada em 22/12/2026" in resumo.avisos[0]


def test_nome_que_nao_diz_o_dia(recursos, pastas):
    do_max = pastas / "max" / f"MaxSmart_{SUFIXO}.csv"
    do_max.rename(do_max.with_name("Max_01_01_20.csv"))
    falha(recursos, "ENTRADA_DE_OUTRO_DIA", regras_da_vic())
    assert rodar(recursos, regras=mudar(arquivos={"data_nos_arquivos": "nenhuma_data"})).numeros["inclusao"]


def test_repeticao_entre_partes(recursos, pastas):
    segunda = pastas / "max" / f"MaxOutro_{SUFIXO}.csv"
    gravar_csv(segunda, COLUNAS_MAX, [maximo("90005-1", ELISA), maximo("90008-1", ELISA)])
    falha(recursos, "ENTRADA_REPETIDA", regras_da_vic())
    assert rodar(recursos, regras=mudar(arquivos={"repeticao_entre_partes": 50})).numeros["inclusao"] == 2


# --- Arquivos gerados --------------------------------------------------------------------------


def _abrir(recursos, caminho, codificacao="utf-8", delimitador=","):
    arquivo = do_cliente(recursos).batimento_saida / DIA.isoformat() / caminho
    return list(csv.reader(arquivo.read_text(codificacao).splitlines(), delimiter=delimitador))


def test_nomes_formato_e_colunas_dos_arquivos(recursos, pastas):
    regras = mudar(
        gerados={
            "nomes_gerados": NOMES_GERADOS
            | {
                "inclusao": "entrada/{data}-{cliente}",
                "baixa": "pagos/P{campanha}",
                "contatos": "c/{cliente}",
            },
            "separar_judicial": False,
            "nome_extra": "todos",
            "data_nos_nomes": "aaaa-mm-dd",
            "delimitador_saida": ",",
            "codificacao_saida": "utf-8",
            "quebra_saida": "lf",
            "data_na_saida": "aaaa-mm-dd",
            "decimal_na_saida": "ponto",
            "documento_so_numeros": True,
        },
        base={"colunas_maiusculas": ["COLIGADA"]},
        conteudo={
            "colunas_inclusao": {
                "Origem": '"Lote, 1"',
                "Doc": "cpfcnpj_cliente",
                "Nome": "NOME_RAZAO_SOCIAL",
                "Valor": "VALOR",
                "Vence": "VENCIMENTO",
                "Hoje": "DIA DO BATIMENTO",
                "Original": "VALOR ORIGINAL",
                "Vazia": '""',
            },
            "colunas_baixa": {"Chave": "CHAVE", "Pago em": "DT_BAIXA", "Status": "STATUS DAS REGRAS"},
            "colunas_devolucao": {
                "Parcela": "PARCELA",
                "Doc": "CPFCNPJ_CLIENTE",
                "Valor": "VALOR",
                "Tipo": "TIPO_PARCELA",
                "Quando": "VENCIMENTO",
            },
            "colunas_contatos": {"Fone": "TELEFONE", "Principal": "TELEFONE PRINCIPAL", "Obs": "OBSERVACAO"},
            "contatos_emails": [],
            "marca_telefone": "S",
            "observacao_com_data": False,
            "tipo_vazio": "",
        },
        etapas={"judicial_impede_devolucao": False},
    )
    resumo = rodar(recursos, regras=regras)
    inclusao = _abrir(recursos, "entrada/2026-12-23-VIC.csv")
    assert inclusao[0] == ["Origem", "Doc", "Nome", "Valor", "Vence", "Hoje", "Original", "Vazia"]
    primeira = ["Lote, 1", ANA, "joão  da silva", "1234.50", "2026-08-10", "2026-12-23", "1500.00", ""]
    assert inclusao[1] == primeira
    assert _abrir(recursos, "pagos/Ptodos.csv")[1:] == [["90003-1", "2026-12-22", "2"]]
    devolucao = _abrir(recursos, "devolucao/Devolucao_VIC_todos_2026-12-23.csv")
    # O judicial sai junto dos outros.
    assert [d[0] for d in devolucao[1:]] == ["90002-1", "90006-1", "90007-1"]
    assert devolucao[2] == ["90006-1", FABIO, "1005.10", "", "2026-08-10"]
    assert _abrir(recursos, "c/VIC.csv")[1:] == [["31900001234", "S", "Base Vic"]]
    bruto = (do_cliente(recursos).batimento_saida / "2026-12-23" / "c" / "VIC.csv").read_bytes()
    assert b"\r" not in bruto and not bruto.startswith(b"\xef\xbb\xbf")
    assert "pagos/Ptodos.csv" in {a.caminho for a in resumo.arquivos}


def test_caractere_que_a_codificacao_nao_tem(recursos, pastas):
    na_base(pastas, vic("90011", "1", ANA, **{"*NOME / RAZÃO SOCIAL": "ana 漢"}))
    assert "漢" not in falha(recursos, "CARACTERE_INVALIDO", mudar(gerados={"codificacao_saida": "cp1252"}))


def test_baixa_sem_data_pode_sair(recursos, pastas):
    na_base(pastas, vic("90005", "1", ELISA, STATUS="BAIXADO", DT_BAIXA=""))
    resumo = rodar(recursos, regras=mudar(conteudo={"baixa_sem_data": "gerar"}))
    assert baixadas(recursos) == {"90003-1", "90005-1"} and resumo.avisos == []


def test_contatos_de_documento_invalido(recursos, pastas):
    invalido = "12345678900"
    na_base(pastas, vic("90011", "1", invalido, **{"TEL. COMERCIAL": "(31) 3333-1234"}))
    rodar(recursos)
    assert len(ler(recursos, "contatos", "Enriquecimento_VIC")) == 2
    conteudo = {"contatos_so_validos": False, "contatos_telefones": ["TEL. COMERCIAL"], "contatos_emails": []}
    rodar(recursos, regras=mudar(conteudo=conteudo), refazer=True)
    (contato,) = ler(recursos, "contatos", "Enriquecimento_VIC")
    assert (contato["CPFCNPJ CLIENTE"], contato["TELEFONE"]) == ("123.456.789-00", "3133331234")


def test_textos_das_inconsistencias(recursos, pastas):
    na_base(pastas, vic("90001", "1001", ANA), vic("90011", "1", ANA, STATUS=""))
    textos = regras_da_vic().conteudo.textos_inconsistencias
    outros = {"chave_repetida": "dupla", "linha_mantida": "ficou", "STATUS_TITULO_vazia": "sem status"}
    outros |= {"max_chave_errada": "chave ruim", "max_situacao": "ver", "max_legenda": "corrigir"}
    rodar(recursos, regras=mudar(conteudo={"textos_inconsistencias": textos | outros}))
    da_base = ler(recursos, "inconsistencias", "vic_inconsistencias")
    assert [(p["motivo_inconsistencia"], p["situacao_no_fluxo"]) for p in da_base] == [
        ("dupla", "ficou"),
        ("dupla", "ficou"),
        ("sem status", "ficou"),
    ]
    (do_max,) = ler(recursos, "inconsistencias", "max_inconsistencias")
    colunas = ("motivo_inconsistencia", "STATUS_INCONSISTENCIA", "LEGENDA_INCONSISTENCIA")
    assert [do_max[c] for c in colunas] == ["chave ruim", "ver", "corrigir"]


# --- Versões publicadas antes dos parâmetros e tela --------------------------------------------


def test_versao_antiga_segue_valendo_e_mostra_os_valores_iniciais(abrir, recursos):
    atual = regras_da_vic().model_dump(mode="json")
    antiga = {s: v for s, v in atual.items() if s not in NOVAS}
    antiga["cobranca"] = {k: v for k, v in atual["cobranca"].items() if k != "conta_atraso"}
    antiga["arquivos"] = {k: v for k, v in atual["arquivos"].items() if k != "pastas"}
    with recursos.sessoes.begin() as sessao:
        sessao.query(IntegracaoRegrasBatimento).update({"conteudo_json": json.dumps(antiga)})
    with recursos.sessoes() as sessao:
        assert regras_publicadas(sessao, 1).regras == regras_da_vic()
        assert comparar(ler_conteudo(sessao.query(IntegracaoRegrasBatimento).one()), atual) == []
    nav = abrir()
    nav.salvar(BASE, f"{BASE}/rascunho")
    for secao in RegrasBatimento.model_fields:
        nav.salvar(f"{BASE}/secoes/{secao}")
    assert "Nada, por enquanto" in nav.http.get(BASE).text
    revisao = nav.formulario(BASE, f"{BASE}/descartar")["revisao"]
    assert "igual à versão" in nav.http.post(f"{BASE}/publicar", data={"revisao": revisao}).text


def test_mudar_so_a_ordem_das_colunas_pela_tela(abrir, recursos):
    nav = abrir()
    nav.salvar(BASE, f"{BASE}/rascunho")
    linhas = nav.formulario(f"{BASE}/secoes/conteudo")["colunas_baixa"].split("\r\n")
    assert nav.enviar(f"{BASE}/secoes/conteudo", colunas_baixa="A => NADA").status_code == 422
    nav.salvar(f"{BASE}/secoes/conteudo", colunas_baixa="\n".join(reversed(linhas)))
    assert "Colunas da baixa: NOME CLIENTE" in nav.http.get(BASE).text
    nav.salvar(BASE, f"{BASE}/publicar")
    with recursos.sessoes() as sessao:
        colunas = regras_publicadas(sessao, 1).regras.conteudo.colunas_baixa
    assert next(iter(colunas)) == "VALOR RECEBIDO"
