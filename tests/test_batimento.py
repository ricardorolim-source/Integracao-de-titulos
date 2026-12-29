"""Batimento da VIC. Todos os clientes, contratos e CPFs são fictícios."""

import csv
import json
import os
import shutil
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from conftest import publicar_regras
from integracao_titulos.batimento import fila, rotina
from integracao_titulos.batimento.colunas import COLUNAS_MAX, COLUNAS_VIC
from integracao_titulos.batimento.entradas import localizar
from integracao_titulos.batimento.parametros import Empreendimentos, regras_da_vic
from integracao_titulos.batimento.rotina import Opcoes, executar_batimento
from integracao_titulos.batimento.segurados import ligar
from integracao_titulos.batimento.tratamento import LinhasComErro, Titulo
from integracao_titulos.batimento.valores import ler_data, pontuar, sem_acento, telefone, valor_max, valor_vic
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.modelos import (
    IntegracaoBatimento,
    IntegracaoCliente,
    IntegracaoHistorico,
    Perfil,
    StatusExecucao,
    agora,
)
from integracao_titulos.motor.regras import cnpj_valido, cpf_valido
from integracao_titulos.servico import ciclo
from integracao_titulos.usuarios import salvar_usuario
from integracao_titulos.web.app import criar_app

DIA = date(2026, 12, 23)
SUFIXO = "23_12_26"
SENHA = "senha-de-teste-longa"


def _cpf(semente: int) -> str:
    base = f"{semente:09d}"
    return next(c for n in range(100) if cpf_valido(c := f"{base}{n:02d}"))


ANA, BRUNO, CARLA, DAVI, ELISA, FABIO, GABI, HUGO = (_cpf(700_000_000 + n) for n in range(8))


def vic(contrato, parcela, cpf, **mudancas) -> list[str]:
    valores = dict.fromkeys(COLUNAS_VIC, "") | {
        "*CPF/CNPJ": pontuar(cpf),
        "*NOME / RAZÃO SOCIAL": "joão  da silva",
        "*NÚMERO CONTRATO": contrato,
        "*PARCELA": parcela,
        "*VENCIMENTO": "10/08/2026",
        "*VALOR": "1234,5",
        "VALOR ORIGINAL": "1500",
        "RECEBIDO": "0",
        "STATUS": "EM ABERTO",
        "TIPO": "PROSOLUTO",
        "TEL. CELULAR": "(31) 90000-1234",
        "EMAIL": "cliente@example.com",
        "COLIGADA": "RESIDENCIAL MADRI",
    }
    return list((valores | mudancas).values())


def maximo(chave, cpf, **mudancas) -> list[str]:
    valores = dict.fromkeys(COLUNAS_MAX, "") | {
        "CPFCNPJ_CLIENTE": pontuar(cpf),
        "NOME_RAZAO_SOCIAL": "Nome no MAX",
        "PARCELA": chave,
        "VENCIMENTO": "2026-08-10",
        "VALOR": "1005.1",
        "STATUS_TITULO": "Aberto",
        "TIPO_PARCELA": "PROSOLUTO",
    }
    return list((valores | mudancas).values())


def gravar_csv(caminho, colunas, linhas, dia=DIA):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.writer(arquivo, delimiter=";", lineterminator="\r\n")
        escritor.writerows([colunas, *linhas])
    instante = datetime(dia.year, dia.month, dia.day, 12).timestamp()
    os.utime(caminho, (instante, instante))
    return caminho


CLIENTE = "Vick"


def do_cliente(recursos, codigo=CLIENTE):
    return recursos.ambiente.do_cliente(codigo)


def cadastrar(recursos, codigo, ativo=True, com_regras=True):
    with recursos.sessoes.begin() as sessao:
        cliente = IntegracaoCliente(codigo=codigo, nome=f"Cliente {codigo}", pessoas_id=1, ativo=ativo)
        sessao.add(cliente)
        sessao.flush()
        if com_regras:
            publicar_regras(sessao, cliente.id)
        return cliente.id


@pytest.fixture
def recursos(recursos):
    cadastrar(recursos, CLIENTE)
    return recursos


@pytest.fixture
def pastas(recursos):
    """Os casos do guia: um cliente para cada situação, mais títulos em volume para não passar de 5%."""
    raiz = do_cliente(recursos).batimento_entrada / DIA.isoformat()
    cheio = [maximo(f"1-{n}", HUGO) for n in range(200)]
    gravar_csv(
        raiz / "vic" / "candiotto.csv",
        COLUNAS_VIC,
        [
            vic("90001", "1001", ANA),
            vic("90001", "1002", ANA, **{"*VENCIMENTO": "10/02/2027"}),
            vic("90002", "1", BRUNO, **{"*VENCIMENTO": "01/11/2026"}),
            vic(
                "90003",
                "1",
                CARLA,
                STATUS="BAIXADO",
                DT_BAIXA="22/12/2026",
                RECEBIDO="1500",
                **{"*VALOR": "0"},
            ),
            vic("90004", "1", DAVI, STATUS="BAIXADO", DT_BAIXA="22/12/2026"),
            *(vic("1", str(n), HUGO) for n in range(200)),
        ],
    )
    gravar_csv(
        raiz / "max" / f"MaxSmart_{SUFIXO}.csv",
        COLUNAS_MAX,
        [
            maximo("90002-1", BRUNO, VENCIMENTO="2026-11-01"),
            maximo("90003-1", CARLA),
            maximo("90004-1", DAVI),
            maximo("90005-1", ELISA),
            maximo("90006-1", FABIO, TIPO_PARCELA=""),
            maximo("90007-1", GABI),
            maximo("9,006-2", FABIO),
            *cheio,
        ],
    )
    gravar_csv(raiz / "judicial" / f"ClientesJudiciais_{SUFIXO}.csv", ["CPF_CNPJ", "ORIGEM"], [[GABI, "X"]])
    gravar_csv(raiz / "acordos" / f"Acordos_{SUFIXO}.csv", ["CPF_CNPJ"], [[ELISA]])
    gravar_blacklist(raiz, (DAVI, "SEM BAIXA"))
    return raiz


def gravar_blacklist(raiz, *clientes):
    livro = Workbook()
    livro.active.title = "BLACKLIST"
    livro.active.append(["CPF/CNPJ", "NOME", "REGRA"])
    for cpf, regra in clientes:
        livro.active.append([pontuar(cpf), "Fictício", regra])
    (raiz / "blacklist").mkdir(exist_ok=True)
    livro.save(raiz / "blacklist" / "Blacklist_VIC_2026-12-18.xlsx")


def trocar(caminho, colunas, mudar):
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        linhas = list(csv.reader(arquivo, delimiter=";"))[1:]
    gravar_csv(caminho, colunas, mudar(linhas))


def rodar(recursos, dia=DIA, regras=None, **opcoes):
    return executar_batimento(do_cliente(recursos), dia, regras or regras_da_vic(), Opcoes(**opcoes))


def ler(recursos, subpasta, nome):
    caminho = do_cliente(recursos).batimento_saida / DIA.isoformat() / subpasta / f"{nome}_{SUFIXO}.csv"
    if not caminho.exists():
        return None
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        return list(csv.DictReader(arquivo, delimiter=";"))


def test_casos_do_guia(recursos, pastas):
    resumo = rodar(recursos)

    inclusao = ler(recursos, "inclusao", "Batimento_VIC_1_extra")
    assert [r["PARCELA"] for r in inclusao] == ["90001-1001", "90001-1002"]
    assert inclusao[0] == {
        "CPFCNPJ CLIENTE": pontuar(ANA),
        "NOME / RAZAO SOCIAL": "JOAO DA SILVA",
        "NUMERO CONTRATO": "90001",
        "PARCELA": "90001-1001",
        "OBSERVACAO PARCELA": "1001",
        "VENCIMENTO": "10/08/2026",
        "VALOR": "1234,50",
        "EMPREENDIMENTO": "MADRI",
        "EMPREENDIMENTO2": "MADRI",
        "EMPREENDIMENTO PESSOAS": "MADRI",
        "TIPO PARCELA": "PROSOLUTO",
        "CNPJ CREDOR": "12.086.678/0001-18",
    }
    (baixa,) = ler(recursos, "baixa", "Baixa_VIC_1_extra")
    assert (baixa["NUMERO DOC"], baixa["NOME CLIENTE"]) == ("90003-1", "JOÃO DA SILVA")
    assert (baixa["VALOR DA PARCELA"], baixa["VALOR RECEBIDO"]) == ("1500,00", "1500,00")
    assert (baixa["DT. PAGAMENTO"], baixa["STATUS ACORDO"]) == ("22/12/2026", "2")

    devolucao = ler(recursos, "devolucao", "Devolucao_VIC_1_extra")
    # Elisa tem acordo e Gabi é judicial: ficam como estão.
    assert [r["PARCELA"] for r in devolucao] == ["90002-1", "90006-1"]
    assert (devolucao[1]["TIPO PARCELA"], devolucao[1]["VALOR"]) == ("NAN", "1005,10")
    assert (devolucao[1]["STATUS"], devolucao[1]["DATA DEVOLUCAO"]) == ("98", "23/12/2026")
    com_erro = ler(recursos, "devolucao", "Devolucao_VIC_1_extra_inconsistencia_em_aberto")
    assert [r["PARCELA"] for r in com_erro] == ["9,006-2"]
    blacklist = ler(recursos, "blacklist", "Devolucao_Blacklist_Sem_Baixa_VIC_1_extra")
    assert [r["PARCELA"] for r in blacklist] == ["90004-1"]
    assert resumo.avisos == []
    assert ler(recursos, "inclusao", "Batimento_VIC_2_jud") is None


def test_contatos_so_de_quem_entrou_sem_repetir(recursos, pastas):
    rodar(recursos)
    contatos = ler(recursos, "contatos", "Enriquecimento_VIC")
    assert [(r["TELEFONE"], r["EMAIL"], r["TELEFONE PRINCIPAL"]) for r in contatos] == [
        ("31900001234", "", "1"),
        ("", "cliente@example.com", ""),
    ]
    assert {r["CPFCNPJ CLIENTE"] for r in contatos} == {pontuar(ANA)}
    assert contatos[0]["OBSERVACAO"] == "Base Vic - 23/12/2026"


def test_sem_a_lista_de_acordos_nao_ha_devolucao_e_o_resto_sai(recursos, pastas):
    next((pastas / "acordos").iterdir()).unlink()
    resumo = rodar(recursos)
    assert not (do_cliente(recursos).batimento_saida / DIA.isoformat() / "devolucao").exists()
    assert ler(recursos, "baixa", "Baixa_VIC_1_extra")
    assert ler(recursos, "blacklist", "Devolucao_Blacklist_Sem_Baixa_VIC_1_extra")
    assert "acordo aberto" in resumo.avisos[0]


def test_blacklist_padrao_impede_cobranca_mas_nao_baixa(recursos, pastas):
    gravar_blacklist(pastas, (ANA, "PADRAO"), (CARLA, "PADRAO"), (GABI, "PADRAO"))
    rodar(recursos)
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra") is None
    assert {r["NUMERO DOC"] for r in ler(recursos, "baixa", "Baixa_VIC_1_extra")} == {"90003-1", "90004-1"}
    # Carla tem baixa hoje, então fica; Gabi volta mesmo sendo judicial, no arquivo da campanha dela.
    assert ler(recursos, "blacklist", "Devolucao_Blacklist_VIC_1_extra") is None
    judicial = ler(recursos, "blacklist", "Devolucao_Blacklist_VIC_2_jud")
    assert [r["PARCELA"] for r in judicial] == ["90007-1"]


def test_parcela_que_virou_acordo_nao_conta_atraso_nem_entra(recursos, pastas):
    trocar(
        pastas / "max" / f"MaxSmart_{SUFIXO}.csv",
        COLUNAS_MAX,
        lambda linhas: [*linhas, maximo("90001-1001", ANA, STATUS_TITULO="Liquidado com Acordo")],
    )
    rodar(recursos)
    # Sem a parcela antiga, só resta a que ainda vai vencer: a Ana não tem 91 dias.
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra") is None


@pytest.mark.parametrize(("dias", "inclui", "devolve"), [(91, True, False), (90, False, True)])
def test_limite_de_91_dias(recursos, pastas, dias, inclui, devolve):
    vencimento = DIA - timedelta(days=dias)
    trocar(
        pastas / "vic" / "candiotto.csv",
        COLUNAS_VIC,
        lambda linhas: [
            *linhas[3:],
            vic("90001", "1", ANA, **{"*VENCIMENTO": f"{vencimento:%d/%m/%Y}"}),
            vic("90002", "1", BRUNO, **{"*VENCIMENTO": f"{vencimento:%d/%m/%Y}"}),
        ],
    )
    trocar(
        pastas / "max" / f"MaxSmart_{SUFIXO}.csv",
        COLUNAS_MAX,
        lambda linhas: [maximo("90002-1", BRUNO, VENCIMENTO=vencimento.isoformat()), *linhas[1:]],
    )
    rodar(recursos)
    assert bool(ler(recursos, "inclusao", "Batimento_VIC_1_extra")) is inclui
    devolvidas = {r["PARCELA"] for r in ler(recursos, "devolucao", "Devolucao_VIC_1_extra")}
    assert ("90002-1" in devolvidas) is devolve


@pytest.mark.parametrize("mudanca", [{"STATUS": "PARCIALMENTE BAIXADO"}, {"TIPO": "PARCELA ENTREGA"}])
def test_o_que_nao_entra_na_inclusao(recursos, pastas, mudanca):
    trocar(
        pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda ls: [*ls[2:], vic("90001", "9", ANA, **mudanca)]
    )
    rodar(recursos)
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra") is None


def test_base_tratada_e_inconsistencias(recursos, pastas):
    def mudar(linhas):
        sem_cpf = vic("90009", "1", ANA, **{"*CPF/CNPJ": ""})
        return [
            *linhas,
            sem_cpf,
            vic("90001", "1001", ANA, **{"*VALOR": "7"}),
            vic("90010", "1", HUGO, STATUS=""),
        ]

    caminho = pastas / "vic" / "candiotto.csv"
    trocar(caminho, COLUNAS_VIC, mudar)
    # Uma linha partida no meio do nome é juntada com um espaço.
    dados = caminho.read_bytes().replace("joão  da silva".encode(), "joão\nda silva".encode(), 1)
    caminho.write_bytes(dados)
    resumo = rodar(recursos, confirmar_data=True)

    tratada = ler(recursos, "vic_tratada", "vic_tratada")
    assert len(tratada) == resumo.numeros["vic_tratadas"] == resumo.numeros["vic_lidas"] - 3
    primeira = tratada[0]
    assert (primeira["NOME_RAZAO_SOCIAL"], primeira["VENCIMENTO"]) == ("JOÃO DA SILVA", "2026-08-10")
    assert (primeira["CHAVE"], primeira["DATA_BASE"]) == ("90001-1001", "23/12/2026")
    assert primeira["VALOR"] == "1234,50"  # vale a primeira da chave repetida

    problemas = ler(recursos, "inconsistencias", "vic_inconsistencias")
    assert [p["situacao_no_fluxo"] for p in problemas] == ["removida da base"] + ["mantida na base"] * 3
    assert [p["VALOR"] for p in problemas[1:3]] == ["1234,50", "7,00"]
    assert problemas[3]["motivo_inconsistencia"] == "STATUS vazio;"
    do_max = ler(recursos, "inconsistencias", "max_inconsistencias")
    assert (do_max[0]["motivo_inconsistencia"], do_max[0]["DIAS_PENDENTE"]) == (
        "CHAVE_FORMATO_INVALIDO;",
        "135",
    )


def test_excesso_e_retido_ate_ser_autorizado(recursos, pastas):
    trocar(
        pastas / "vic" / "candiotto.csv",
        COLUNAS_VIC,
        lambda linhas: [*linhas, *(vic("90001", f"5{n}", ANA) for n in range(20))],
    )
    resumo = rodar(recursos)
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra") is None
    assert ler(recursos, "contatos", "Enriquecimento_VIC") is None
    assert "não foi gerado" in resumo.avisos[0]
    # Autorizar a devolução não libera a inclusão.
    rodar(recursos, refazer=True, autorizar_devolucao=True)
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra") is None
    assert "autorizada" in rodar(recursos, refazer=True, autorizar_inclusao=True).avisos[0]
    assert len(ler(recursos, "inclusao", "Batimento_VIC_1_extra")) == 22


def _falha(recursos, codigo, **opcoes):
    with pytest.raises(ErroOperacao) as erro:
        rodar(recursos, **opcoes)
    assert erro.value.codigo == codigo
    # Nada pela metade fica na pasta de saída.
    saida = do_cliente(recursos).batimento_saida
    assert not saida.exists() or not list(saida.glob(".parcial_*"))
    return erro.value.mensagem


def test_base_de_outro_dia_so_com_confirmacao(recursos, pastas):
    caminho = pastas / "vic" / "candiotto.csv"
    trocar(caminho, COLUNAS_VIC, lambda linhas: linhas)
    ontem = datetime(2026, 12, 22, 12).timestamp()
    os.utime(caminho, (ontem, ontem))
    _falha(recursos, "ENTRADA_DE_OUTRO_DIA")
    resumo = rodar(recursos, confirmar_data=True)
    assert resumo.numeros["inclusao"] == 2 and "22/12/2026" in resumo.avisos[0]


def test_lista_do_max_de_outro_dia_e_recusada_mesmo_com_confirmacao(recursos, pastas):
    (pastas / "max" / f"MaxSmart_{SUFIXO}.csv").rename(pastas / "max" / "MaxSmart_22_12_26.csv")
    _falha(recursos, "ENTRADA_DE_OUTRO_DIA", confirmar_data=True)


@pytest.mark.parametrize("pasta", ["vic", "max", "judicial"])
def test_entrada_obrigatoria_ausente(recursos, pastas, pasta):
    for arquivo in (pastas / pasta).iterdir():
        arquivo.unlink()
    assert pasta in _falha(recursos, "ENTRADA_AUSENTE")


def test_judicial_vazia_para(recursos, pastas):
    gravar_csv(pastas / "judicial" / f"ClientesJudiciais_{SUFIXO}.csv", ["CPF_CNPJ"], [])
    _falha(recursos, "JUDICIAL_VAZIA")


@pytest.mark.parametrize(
    "titulo",
    [
        maximo("AC123-1", ANA),
        maximo("1-999", ANA, TIPO_PARCELA="Acordo"),
        maximo("1-999", ANA, STATUS_TITULO="Devolvido"),
        maximo("1-999", ANA[1:]),
        maximo("1-999", ANA, VENCIMENTO=""),
        maximo("1-999", ANA, VALOR="1.005,18"),
    ],
)
def test_titulo_do_max_fora_do_esperado_para(recursos, pastas, titulo):
    trocar(pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda linhas: [*linhas, titulo])
    _falha(recursos, "MAX_INVALIDO")


def test_vencimento_invalido_para_sem_mostrar_o_cliente(recursos, pastas):
    ruim = vic("90001", "3", ANA, **{"*VENCIMENTO": "31/02/2026"})
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, ruim])
    assert pontuar(ANA) not in _falha(recursos, "VENCIMENTO_INVALIDO")


def test_colunas_mudaram_ou_linha_cortada(recursos, pastas):
    caminho = pastas / "vic" / "candiotto.csv"
    original = caminho.read_bytes()
    caminho.write_bytes(original.replace(b";STATUS;", b";SITUACAO;", 1))
    _falha(recursos, "ENTRADA_INVALIDA", confirmar_data=True)
    caminho.write_bytes(original[:-60])
    _falha(recursos, "ENTRADA_INVALIDA", confirmar_data=True)


def test_blacklist_com_regra_desconhecida_ou_cpf_duvidoso(recursos, pastas):
    gravar_blacklist(pastas, (DAVI, "SEM BAIXA"), (ANA, "TALVEZ"))
    _falha(recursos, "LISTA_INVALIDA")
    errado = ANA[:-1] + str((int(ANA[-1]) + 1) % 10)
    gravar_blacklist(pastas, (DAVI, "SEM BAIXA"), (errado, "PADRAO"))
    assert "linhas 3" in rodar(recursos).avisos[0]


def test_refazer_guarda_a_pasta_anterior(recursos, pastas):
    rodar(recursos)
    _falha(recursos, "BATIMENTO_JA_FEITO")
    rodar(recursos, refazer=True)
    nomes = sorted(p.name for p in do_cliente(recursos).batimento_saida.iterdir())
    assert nomes[0] == "2026-12-23" and nomes[1].startswith("2026-12-23_substituida_")


def test_falha_na_troca_devolve_a_pasta_anterior(recursos, pastas, monkeypatch):
    rodar(recursos)
    renomear = os.rename

    def falhar(origem, destino):
        if ".parcial_" in str(origem):
            raise PermissionError
        renomear(origem, destino)

    monkeypatch.setattr(rotina.os, "rename", falhar)
    _falha(recursos, "PASTA_INACESSIVEL", refazer=True)
    assert [p.name for p in do_cliente(recursos).batimento_saida.iterdir()] == ["2026-12-23"]


def test_refazer_com_a_pasta_do_dia_em_uso(recursos, pastas, monkeypatch):
    rodar(recursos)
    saida = do_cliente(recursos).batimento_saida.resolve()
    destino = saida / DIA.isoformat()
    antes = sorted(p.relative_to(destino) for p in destino.rglob("*"))
    (destino / "marca.txt").write_text("resultado anterior")
    monkeypatch.chdir(destino)  # no Windows, a pasta atual de um programa não pode ser renomeada
    rodar(recursos, refazer=True)
    monkeypatch.undo()
    assert sorted(p.relative_to(destino) for p in destino.rglob("*")) == antes
    guardada = next(saida.glob("*_substituida_*"))
    assert (guardada / "marca.txt").is_file() and (guardada / "resumo.json").is_file()
    assert len(list(saida.iterdir())) == 2


def test_arquivo_aberto_desfaz_a_troca_e_diz_o_que_fechar(recursos, pastas, monkeypatch):
    rodar(recursos)
    saida = do_cliente(recursos).batimento_saida
    destino = saida / DIA.isoformat()
    antes = sorted(destino.rglob("*"))
    renomear = os.rename

    def falhar(origem, para):
        if origem == destino or origem == destino / "vic_tratada":
            raise PermissionError
        renomear(origem, para)

    monkeypatch.setattr(rotina.os, "rename", falhar)
    with pytest.raises(ErroOperacao, match="Feche os que estiverem abertos"):
        rodar(recursos, refazer=True)
    assert sorted(destino.rglob("*")) == antes and list(saida.iterdir()) == [destino]


def test_troca_que_nao_da_para_desfazer_nao_mistura_os_resultados(recursos, pastas, monkeypatch):
    rodar(recursos)
    saida = do_cliente(recursos).batimento_saida
    destino = saida / DIA.isoformat()
    (destino / "marca.txt").write_text("resultado anterior")
    renomear = os.rename

    def falhar(origem, para):
        novo = ".parcial_" in str(origem)
        entrando = novo and origem.name in ("vic_tratada", origem.parent.name) or novo and para == destino
        voltando = ".parcial_" in str(para)
        if origem == destino or entrando or voltando:
            raise PermissionError
        renomear(origem, para)

    monkeypatch.setattr(rotina.os, "rename", falhar)
    with pytest.raises(ErroOperacao, match="_substituida_") as erro:
        rodar(recursos, refazer=True)
    assert erro.value.codigo == "TROCA_INCOMPLETA"
    assert not (destino / "marca.txt").exists() and not (destino / "resumo.json").exists()
    guardada = next(saida.glob("*_substituida_*"))
    assert (guardada / "marca.txt").is_file() and (guardada / "resumo.json").is_file()

    monkeypatch.undo()
    rodar(recursos, refazer=True)
    assert (destino / "resumo.json").is_file()


def test_arquivo_que_chega_durante_a_troca_nao_fica_com_o_resultado_novo(tmp_path, monkeypatch):
    origem, destino = tmp_path / "dia", tmp_path / "guardada"
    (origem / "baixa").mkdir(parents=True)
    renomear = os.rename

    def chegar(de, para):
        if de == origem:
            raise PermissionError
        renomear(de, para)
        (origem / "novo.txt").write_text("x")

    monkeypatch.setattr(rotina.os, "rename", chegar)
    with pytest.raises(PermissionError):
        rotina._mover(origem, destino)
    assert sorted(p.name for p in origem.iterdir()) == ["baixa", "novo.txt"] and not destino.exists()


def test_base_que_mudou_muito_de_tamanho_gera_aviso(recursos, pastas):
    anterior = do_cliente(recursos).batimento_saida / "2026-12-22"
    anterior.mkdir(parents=True)
    (anterior / "resumo.json").write_text(json.dumps({"numeros": {"vic_lidas": 900}}))
    resumo = rodar(recursos)
    assert "menos de 1%" in resumo.avisos[0]
    # A base pela metade devolveria e incluiria por engano; a baixa só usa o que está na base.
    assert ler(recursos, "devolucao", "Devolucao_VIC_1_extra") is None
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra") is None
    assert ler(recursos, "baixa", "Baixa_VIC_1_extra")
    rodar(recursos, refazer=True, autorizar_devolucao=True)
    assert ler(recursos, "devolucao", "Devolucao_VIC_1_extra")
    (anterior / "resumo.json").write_text("{")
    assert "Não foi possível comparar" in rodar(recursos, refazer=True).avisos[0]


def test_dia_futuro(recursos):
    _falha(recursos, "DIA_FUTURO", dia=date.today() + timedelta(days=1))


def test_zip_vale_como_csv(recursos, pastas):
    solto = pastas / "max" / f"MaxSmart_{SUFIXO}.csv"
    with zipfile.ZipFile(pastas / "max" / "MaxSmart.zip", "w") as pacote:
        pacote.write(solto, solto.name)
    (achada,) = localizar(pastas / "max", DIA, 10**9)
    assert achada.interno is None  # com os dois, vale o CSV solto
    solto.unlink()
    assert rodar(recursos).numeros["inclusao"] == 2


def test_zip_estragado_ou_com_varios_csv(recursos, pastas):
    pacote = pastas / "max" / "MaxSmart.zip"
    pacote.write_bytes(b"nada")
    _falha(recursos, "ENTRADA_INVALIDA")
    with zipfile.ZipFile(pacote, "w") as aberto:
        aberto.writestr("a.csv", "x")
        aberto.writestr("b.csv", "x")
    _falha(recursos, "ENTRADA_INVALIDA")


def test_parcela_em_dois_arquivos_do_mesmo_dia(recursos, pastas):
    gravar_csv(pastas / "max" / f"Outro_{SUFIXO}.csv", COLUNAS_MAX, [maximo("90002-1", BRUNO)])
    assert "Outro_" in _falha(recursos, "ENTRADA_REPETIDA")


def test_lista_de_clientes_com_documento_quebrado(recursos, pastas):
    gravar_csv(pastas / "acordos" / f"Acordos_{SUFIXO}.csv", ["CPF_CNPJ"], [["123"]])
    _falha(recursos, "ENTRADA_INVALIDA")
    gravar_csv(pastas / "acordos" / f"Acordos_{SUFIXO}.csv", ["NOME"], [["x"]])
    _falha(recursos, "ENTRADA_INVALIDA")


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("R$ 1.234,50", "1234,50"),
        ("1234,5", "1234,50"),
        ("0", "0,00"),
        ("-0", "-0,00"),
        ("1.23", None),
        ("", None),
    ],
)
def test_valor_da_vic(texto, esperado):
    assert valor_vic(texto) == esperado


def test_conversoes():
    assert (valor_max("1005.18"), valor_max("5"), valor_max("1,5")) == ("1005,18", "5,00", None)
    assert (ler_data("31/12/2026"), ler_data("31/02/2026"), ler_data("x")) == (date(2026, 12, 31), None, None)
    assert (telefone("+55 (31) 90000-1234"), telefone("031 3000-1234")) == ("31900001234", "3130001234")
    assert (telefone("(20) 90000-1234"), telefone(""), telefone("0000000000")) == (None, None, None)
    assert (pontuar("11222333000181"), pontuar(" 12 ")) == ("11.222.333/0001-81", "12")


@pytest.fixture
def navegador(recursos, pastas):
    with recursos.sessoes.begin() as sessao:
        salvar_usuario(sessao, "operadora", SENHA, Perfil.OPERADOR)
        salvar_usuario(sessao, "leitor", SENHA, Perfil.CONSULTA)
    with TestClient(
        criar_app(recursos), headers={"origin": "http://testserver"}, follow_redirects=False
    ) as cliente:
        yield cliente


def entrar(navegador, login="operadora"):
    assert navegador.post("/login", data={"login": login, "senha": SENHA}).status_code == 303


def test_tela_pede_acompanha_e_baixa(recursos, navegador):
    entrar(navegador)
    assert "Nenhum batimento" in navegador.get("/batimento").text
    resposta = navegador.post("/batimento", data={"cliente": CLIENTE, "dia": DIA.isoformat()})
    assert resposta.headers["location"] == "/batimento/1"
    assert "Na fila" in navegador.get("/batimento/1").text
    assert navegador.post("/batimento", data={"cliente": CLIENTE, "dia": DIA.isoformat()}).status_code == 409

    assert ciclo(recursos) == 1
    texto = navegador.get("/batimento/1").text
    assert "Baixa_VIC_1_extra_23_12_26.csv" in texto and pontuar(ANA) not in texto
    assert navegador.get("/batimento").status_code == 200
    baixado = navegador.get("/batimento/1/arquivos/0")
    assert baixado.status_code == 200 and b"CAMPANHA" in baixado.content
    assert navegador.get("/batimento/1/arquivos/99").status_code == 404
    assert navegador.get("/batimento/9").status_code == 404

    navegador.post("/batimento", data={"cliente": CLIENTE, "dia": DIA.isoformat(), "refazer": "true"})
    ciclo(recursos)
    assert "refeito" in navegador.get("/batimento/1").text
    assert navegador.get("/batimento/1/arquivos/0").status_code == 409
    assert navegador.get("/batimento/2/arquivos/0").status_code == 200


def test_consulta_ve_mas_nao_pede_nem_baixa(recursos, navegador):
    entrar(navegador)
    navegador.post("/batimento", data={"cliente": CLIENTE, "dia": DIA.isoformat()})
    ciclo(recursos)
    entrar(navegador, "leitor")
    assert "Baixar CSV" not in navegador.get("/batimento/1").text
    assert navegador.get("/batimento/1/arquivos/0").status_code == 403
    assert navegador.post("/batimento", data={"cliente": CLIENTE, "dia": DIA.isoformat()}).status_code == 403


def _pedir(recursos, **valores):
    with recursos.sessoes.begin() as sessao:
        pedido = fila.enfileirar_batimento(sessao, CLIENTE, DIA, Opcoes(), "teste")
        for nome, valor in valores.items():
            setattr(pedido, nome, valor)
        return pedido.id


def _obter(recursos, batimento_id):
    with recursos.sessoes() as sessao:
        return sessao.get(IntegracaoBatimento, batimento_id)


def test_falha_prevista_e_imprevista_ficam_registradas(recursos, monkeypatch):
    primeiro = _pedir(recursos)
    ciclo(recursos)
    assert "[ENTRADA_AUSENTE]" in _obter(recursos, primeiro).mensagem

    def quebrar(*_):
        raise RuntimeError("dado pessoal")

    monkeypatch.setattr(fila, "executar_batimento", quebrar)
    segundo = _pedir(recursos)
    ciclo(recursos)
    assert _obter(recursos, segundo).mensagem == "[ERRO_INTERNO] Falha inesperada (RuntimeError)."


def test_batimento_interrompido_libera_a_fila(recursos, pastas):
    parado = _pedir(recursos, status=StatusExecucao.EXECUTANDO, sinal_em=agora() - timedelta(hours=1))
    ciclo(recursos)
    assert "INTERROMPIDO" in _obter(recursos, parado).mensagem
    novo = _pedir(recursos)
    ciclo(recursos)
    assert _obter(recursos, novo).status == StatusExecucao.SUCESSO


def test_um_batimento_por_vez(recursos):
    _pedir(recursos, status=StatusExecucao.EXECUTANDO, sinal_em=agora())
    with recursos.sessoes.begin() as sessao:
        sessao.add(IntegracaoBatimento(integracao_id=1, dia=DIA, solicitado_por="teste"))
    assert ciclo(recursos) == 0


def test_lista_de_acordos_vazia_nao_libera_a_devolucao(recursos, pastas):
    gravar_csv(pastas / "acordos" / f"Acordos_{SUFIXO}.csv", ["CPF_CNPJ"], [])
    assert "veio vazia" in rodar(recursos).avisos[0]
    assert ler(recursos, "devolucao", "Devolucao_VIC_1_extra") is None


def test_confirmar_a_base_nao_aceita_lista_velha_de_acordos(recursos, pastas):
    (pastas / "acordos" / f"Acordos_{SUFIXO}.csv").unlink()
    gravar_csv(pastas / "acordos" / "Acordos.csv", ["CPF_CNPJ"], [[ELISA]], dia=date(2026, 11, 1))
    assert "acordos" in _falha(recursos, "ENTRADA_DE_OUTRO_DIA", confirmar_data=True)


def test_zip_reenviado_diferente_do_csv_para(recursos, pastas):
    with zipfile.ZipFile(pastas / "max" / "MaxSmart.zip", "w") as pacote:
        pacote.writestr(f"MaxSmart_{SUFIXO}.csv", "outro conteúdo")
    _falha(recursos, "ENTRADA_AMBIGUA")


def test_cpf_incompleto_na_vic_nao_entra_nem_devolve(recursos, pastas):
    curto = {"*CPF/CNPJ": ANA[1:]}
    novas = [vic("90001", "7", ANA, **curto), vic("90007", "7", ANA, **curto)]
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas[2:], *novas])
    trocar(pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda ls: [*ls, maximo("90007-7", ANA)])
    rodar(recursos)
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra") is None
    devolvidas = {r["PARCELA"] for r in ler(recursos, "devolucao", "Devolucao_VIC_1_extra")}
    assert "90007-7" not in devolvidas


@pytest.mark.parametrize("campo", ["*NÚMERO CONTRATO", "*PARCELA"])
def test_chave_incompleta_vai_para_revisao_e_nao_entra(recursos, pastas, campo):
    # Repetida de propósito: sem a chave inteira não dá para dizer que são a mesma parcela.
    novas = [vic("90001", "7", ANA, **{campo: " "})] * 2
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, *novas])
    resumo = rodar(recursos)
    inclusao = ler(recursos, "inclusao", "Batimento_VIC_1_extra")
    assert [r["PARCELA"] for r in inclusao] == ["90001-1001", "90001-1002"]
    problemas = ler(recursos, "inconsistencias", "vic_inconsistencias")
    assert [(p["motivo_inconsistencia"], p["situacao_no_fluxo"]) for p in problemas] == [
        ("CHAVE incompleta;", "mantida na base")
    ] * 2
    assert resumo.numeros["inclusao"] == 2


def test_chave_incompleta_paga_nao_gera_baixa(recursos, pastas):
    paga = vic("", "7", ANA, STATUS="BAIXADO", DT_BAIXA="22/12/2026")
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, paga])
    trocar(pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda ls: [*ls, maximo("-7", ANA)])
    rodar(recursos)
    assert [r["NUMERO DOC"] for r in ler(recursos, "baixa", "Baixa_VIC_1_extra")] == ["90003-1"]


def test_linha_identica_no_max_e_descartada_com_aviso(recursos, pastas):
    novas = [maximo("90001-1002", ANA), maximo("8,1-1", HUGO)]
    trocar(pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda ls: [*ls, *novas, *novas])
    resumo = rodar(recursos)
    com_erro = ler(recursos, "devolucao", "Devolucao_VIC_1_extra_inconsistencia_em_aberto")
    assert [r["PARCELA"] for r in com_erro] == ["9,006-2", "8,1-1"]
    assert "2 linha(s) idênticas" in resumo.avisos[0]


def test_titulo_repetido_com_diferenca_no_max_continua_inconsistente(recursos, pastas):
    novas = [maximo("90001-1002", ANA), maximo("90001-1002", ANA, VALOR="7")]
    trocar(pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda ls: [*ls, *novas])
    rodar(recursos)
    com_erro = ler(recursos, "devolucao", "Devolucao_VIC_1_extra_inconsistencia_em_aberto")
    assert [r["PARCELA"] for r in com_erro] == ["9,006-2", "90001-1002"]


def _devolvidas(recursos) -> set[str]:
    linhas = []
    for nome in ("Devolucao_VIC_1_extra", "Devolucao_VIC_1_extra_inconsistencia_em_aberto"):
        linhas += ler(recursos, "devolucao", nome) or []
    return {r["PARCELA"] for r in linhas}


# O que volta se a linha com erro não segurar nada.
TODAS = {"90002-1", "90006-1", "9,006-2", "90011-1", "90011-2", "90012-1"}


@pytest.mark.parametrize(
    ("mudanca", "seguradas"),
    [
        ({"*CPF/CNPJ": ""}, {"90011-1"}),  # a chave inteira diz qual é o título
        ({"*VENCIMENTO": " "}, {"90011-1"}),
        ({"*PARCELA": ""}, {"90011-1", "90011-2", "90006-1", "9,006-2"}),  # do contrato e do cliente
        ({"*PARCELA": "", "STATUS": "BAIXADO"}, {"90011-1", "90011-2", "90006-1", "9,006-2"}),
        ({"*PARCELA": "", "*CPF/CNPJ": ""}, {"90011-1", "90011-2"}),  # só do contrato
        ({"*NÚMERO CONTRATO": ""}, {"90006-1", "9,006-2"}),  # só do cliente
        ({"*NÚMERO CONTRATO": "", "*CPF/CNPJ": ""}, set()),  # não dá para saber de quem é
    ],
)
def test_linha_com_erro_na_base_segura_o_titulo(recursos, pastas, mudanca, seguradas):
    linha = vic("90011", "1", FABIO, **mudanca)
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, linha])
    novos = [maximo("90011-1", BRUNO), maximo("90011-2", BRUNO), maximo("90012-1", BRUNO)]
    trocar(pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda ls: [*ls, *novos])
    resumo = rodar(recursos)
    assert _devolvidas(recursos) == TODAS - seguradas
    if seguradas:
        assert f"{len(seguradas)} título(s) deixaram de ser devolvidos" in resumo.avisos[0]
    else:
        assert "1 linha(s) da base com a chave incompleta não foram ligadas" in resumo.avisos[0]


def test_linha_com_erro_segura_o_cliente_mesmo_sem_os_zeros_do_cpf(recursos, pastas):
    documento = _com_zeros(11, 1)
    linha = vic("", "1", documento, **{"*CPF/CNPJ": documento.lstrip("0")})
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, linha])
    trocar(
        pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda ls: [*ls, maximo("90012-1", documento)]
    )
    rodar(recursos)
    assert "90012-1" not in _devolvidas(recursos)


def test_linha_com_erro_nao_segura_quem_esta_na_blacklist(recursos, pastas):
    linha = vic("90006", "1", FABIO, **{"*VENCIMENTO": ""})
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, linha])
    gravar_blacklist(pastas, (FABIO, "PADRAO"))
    rodar(recursos)
    blacklist = ler(recursos, "blacklist", "Devolucao_Blacklist_VIC_1_extra")
    assert "90006-1" in {r["PARCELA"] for r in blacklist}


def _contrato_segurado(contrato, chave, campos=("NUMERO_CONTRATO", "PARCELA"), separador="-", no_max=""):
    regras = regras_da_vic()
    mudadas = regras.chave.model_copy(update={"chave_campos": campos, "chave_separador": separador})
    regras = regras.model_copy(update={"chave": mudadas})
    linhas = LinhasComErro(incompletas=Counter({("", contrato): 1}))
    titulo = Titulo(maximo(chave, ANA, NUMERO_CONTRATO=no_max), chave, ANA, DIA, True)
    segurados = ligar(linhas, [titulo], regras)
    assert segurados.linhas_sem_titulo == (0 if segurados.segura(titulo) else 1)
    return segurados.segura(titulo)


def test_contrato_e_achado_na_chave_ou_na_coluna_do_max():
    tres = ("COLIGADA", "NUMERO_CONTRATO", "PARCELA")
    assert _contrato_segurado("10-A", "10-A-1")  # o separador aparece dentro do contrato
    assert _contrato_segurado("10", "10-A-1")  # ou da parcela
    assert _contrato_segurado("100", "1001", separador="")
    assert _contrato_segurado("10", "1-10", campos=("PARCELA", "NUMERO_CONTRATO"))
    assert _contrato_segurado("10-A", "X-10-A-1", campos=tres)
    assert _contrato_segurado("10", "1", campos=("PARCELA",), no_max="10")
    assert not _contrato_segurado("1", "10-1")
    assert not _contrato_segurado("X", "X-10-1", campos=tres)
    assert not _contrato_segurado("10", "1", campos=("PARCELA",))
    assert not _contrato_segurado("", "10-1")


def _com_zeros(tamanho: int, zeros: int) -> str:
    valido = cpf_valido if tamanho == 11 else cnpj_valido
    base = "0" * zeros + "7" * (tamanho - zeros - 2)
    return next(d for n in range(100) if valido(d := f"{base}{n:02d}"))


@pytest.mark.parametrize(("tamanho", "zeros"), [(11, 1), (11, 2), (14, 1), (14, 2)])
def test_sem_baixa_vale_para_documento_sem_os_zeros_da_frente(recursos, pastas, tamanho, zeros):
    documento = _com_zeros(tamanho, zeros)
    paga = vic(
        "90008",
        "1",
        documento,
        STATUS="BAIXADO",
        DT_BAIXA="22/12/2026",
        **{"*CPF/CNPJ": documento.lstrip("0")},
    )
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, paga])
    trocar(
        pastas / "max" / f"MaxSmart_{SUFIXO}.csv", COLUNAS_MAX, lambda ls: [*ls, maximo("90008-1", documento)]
    )
    gravar_blacklist(pastas, (documento, "SEM BAIXA"))
    resumo = rodar(recursos)
    assert "90008-1" not in {r["NUMERO DOC"] for r in ler(recursos, "baixa", "Baixa_VIC_1_extra")}
    assert any("sem os zeros da frente" in aviso for aviso in resumo.avisos)
    assert resumo.numeros["vic_sem_baixa"] == 1


def test_blacklist_padrao_vale_para_cnpj_que_sem_os_zeros_parece_cpf(recursos, pastas):
    documento = _com_zeros(14, 3)
    nova = vic("90008", "1", documento, **{"*CPF/CNPJ": documento.lstrip("0")})
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, nova])
    gravar_blacklist(pastas, (documento, "PADRAO"))
    rodar(recursos)
    inclusao = ler(recursos, "inclusao", "Batimento_VIC_1_extra")
    assert [r["PARCELA"] for r in inclusao] == ["90001-1001", "90001-1002"]


def test_empreendimento_nao_depende_do_acento(recursos, pastas):
    empresa = next(e for e in regras_da_vic().empreendimentos.empreendimentos if sem_acento(e) != e)
    novas = [
        vic("90001", "8", ANA, COLIGADA=empresa),
        vic("90001", "9", ANA, COLIGADA=sem_acento(empresa).lower()),
    ]
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, *novas])
    resumo = rodar(recursos)
    com_acento, sem = ler(recursos, "inclusao", "Batimento_VIC_1_extra")[-2:]
    assert sem["EMPREENDIMENTO"] == com_acento["EMPREENDIMENTO"] != empresa
    assert resumo.avisos == []


def test_empresa_sem_empreendimento_gera_aviso(recursos, pastas):
    nova = vic("90001", "8", ANA, COLIGADA="Empresa Nova")
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, nova])
    resumo = rodar(recursos)
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra")[-1]["EMPREENDIMENTO"] == "EMPRESA NOVA"
    assert "EMPRESA NOVA" in resumo.avisos[0] and "1 parcela(s)" in resumo.avisos[0]


def test_acento_que_separa_duas_empresas_nao_e_ignorado():
    nomes = Empreendimentos(empreendimentos={"SÃO JOSÉ": "A", "SAO JOSE": "B", "SÃO JOÃO": "C"})
    assert [nomes.procurar(e) for e in ("SÃO JOSÉ", "SAO JOSE", "SAO JOSÉ", "SAO JOAO", "OUTRA")] == [
        "A",
        "B",
        None,
        "C",
        None,
    ]


def test_baixa_sem_data_fica_fora_com_aviso_e_nao_e_devolvida(recursos, pastas):
    ruim = vic("90006", "1", FABIO, STATUS="BAIXADO", DT_BAIXA="31/02/2026")
    trocar(pastas / "vic" / "candiotto.csv", COLUNAS_VIC, lambda linhas: [*linhas, ruim])
    assert "sem data de pagamento" in rodar(recursos).avisos[0]
    assert [r["NUMERO DOC"] for r in ler(recursos, "baixa", "Baixa_VIC_1_extra")] == ["90003-1"]
    devolvidas = {r["PARCELA"] for r in ler(recursos, "devolucao", "Devolucao_VIC_1_extra")}
    assert "90006-1" not in devolvidas


def test_dois_batimentos_do_mesmo_dia_ao_mesmo_tempo(recursos, pastas, monkeypatch):
    gerar = rotina._gerar

    def gerar_enquanto_outro_termina(*argumentos):
        (do_cliente(recursos).batimento_saida / DIA.isoformat()).mkdir()
        return gerar(*argumentos)

    monkeypatch.setattr(rotina, "_gerar", gerar_enquanto_outro_termina)
    _falha(recursos, "BATIMENTO_JA_FEITO")


def test_painel_nao_entrega_arquivo_trocado_por_fora(recursos, navegador):
    entrar(navegador)
    navegador.post("/batimento", data={"cliente": CLIENTE, "dia": DIA.isoformat()})
    ciclo(recursos)
    arquivo = next((do_cliente(recursos).batimento_saida / DIA.isoformat() / "max_tratada").iterdir())
    arquivo.write_text("outro")
    assert navegador.get("/batimento/1/arquivos/0").status_code == 409


def test_cada_cliente_tem_as_suas_pastas_e_os_seus_batimentos(recursos, navegador):
    cadastrar(recursos, "Outro")
    cadastrar(recursos, "Parado", ativo=False)
    entrar(navegador)
    tela = navegador.get("/batimento").text
    assert all(f'<option value="{c}"' in tela for c in ("Outro", "Parado", "Vick"))
    for codigo in ("Outro", "Vick"):  # os dois entram na fila; o mesmo cliente, não
        dados = {"cliente": codigo, "dia": DIA.isoformat()}
        assert navegador.post("/batimento", data=dados).status_code == 303
        assert navegador.post("/batimento", data=dados).status_code == 409
    for codigo in ("../fora", "vick", ""):
        dados = {"cliente": codigo, "dia": DIA.isoformat()}
        assert navegador.post("/batimento", data=dados).status_code in (409, 422)
    assert 'http-equiv="refresh"' not in navegador.get("/batimento").text  # apagaria o formulário
    assert ciclo(recursos) == 2

    # O outro cliente não enxerga os arquivos da Vick, e a mensagem mostra onde colocar os dele.
    sem_arquivos = navegador.get("/batimento/1").text
    assert "Batimento Outro" in sem_arquivos and "ENTRADA_AUSENTE" in sem_arquivos
    entrada = recursos.ambiente.batimento_entrada / "Outro" / DIA.isoformat()
    assert str(entrada / "vic") in sem_arquivos
    assert sorted(p.name for p in entrada.iterdir()) == ["acordos", "blacklist", "judicial", "max", "vic"]
    assert (recursos.ambiente.batimento_saida / "Vick" / DIA.isoformat() / "baixa").is_dir()
    assert list((recursos.ambiente.batimento_saida / "Outro").iterdir()) == []

    lista = navegador.get("/batimento?cliente=Vick").text
    assert '<option value="Vick" selected' in lista
    assert "/batimento/2" in lista and "/batimento/1" not in lista
    assert "/batimento/1" in navegador.get("/batimento?cliente=inexistente").text
    with recursos.sessoes() as sessao:
        eventos = sessao.query(IntegracaoHistorico).filter_by(evento="BATIMENTO_SOLICITADO").all()
    assert [e.integracao_id for e in eventos] == [2, 1]


def test_cliente_inativo_tambem_pode(recursos, navegador):
    cadastrar(recursos, "Parado", ativo=False)
    entrar(navegador)
    dados = {"cliente": "Parado", "dia": DIA.isoformat()}
    assert navegador.post("/batimento", data=dados).status_code == 303


def test_refazer_de_um_cliente_nao_invalida_o_do_outro(recursos, navegador):
    cadastrar(recursos, "Outro")
    shutil.copytree(do_cliente(recursos).batimento_entrada, do_cliente(recursos, "Outro").batimento_entrada)
    entrar(navegador)
    for codigo in ("Vick", "Outro"):
        navegador.post("/batimento", data={"cliente": codigo, "dia": DIA.isoformat()})
    ciclo(recursos)
    assert navegador.get("/batimento/1/arquivos/0").status_code == 200
    assert navegador.get("/batimento/2/arquivos/0").status_code == 200


def test_com_um_so_cliente_ele_ja_vem_escolhido(recursos, navegador):
    entrar(navegador)
    tela = navegador.get("/batimento").text
    assert '<option value="Vick" selected' in tela and "Ver batimentos do cliente" not in tela
    assert str(do_cliente(recursos).batimento_entrada) in tela
