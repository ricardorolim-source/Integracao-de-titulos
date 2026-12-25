"""Clientes retirados do CSV por constarem em uma planilha, como a regra SEM BAIXA da blacklist."""

import json
import os

import pytest
from openpyxl import Workbook
from pydantic import ValidationError
from sqlalchemy import select

from conftest import (
    CABECALHO,
    CPF_A,
    CPF_B,
    LINHA_A,
    LINHA_B,
    criar_layout,
    dados_integracao,
    dados_layout,
    gravar,
)
from integracao_titulos.ambiente import Ambiente
from integracao_titulos.configuracao import ContratoCsv
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.listas import ler_exclusao
from integracao_titulos.manutencao import exigir_pasta_permitida
from integracao_titulos.modelos import (
    IntegracaoArquivo,
    IntegracaoExecucaoEtapa,
    IntegracaoProcessamento,
    StatusArquivo,
)
from integracao_titulos.motor.transformacao import transformar
from integracao_titulos.parsers.base import Registro
from integracao_titulos.saida import criar_verificador
from test_fluxo import coletar, reprocessar

TITULOS = ("CPF/CNPJ", "NOME", "REGRA")
AMBIENTE = Ambiente(_env_file=None)


def planilha(pasta, *linhas, nome="Blacklist_2026-12-18.xlsx", titulos=TITULOS, aba="BLACKLIST"):
    pasta.mkdir(exist_ok=True)
    livro = Workbook()
    livro.active.title = aba
    for linha in (titulos, *linhas):
        livro.active.append(linha)
    livro.save(pasta / nome)
    return pasta / nome


def exclusao(pasta, **mudancas) -> dict:
    return {
        "coluna_documento": "DOC",
        "pasta_lista": str(pasta),
        "nome_lista": "Blacklist_*.xlsx",
        "coluna_lista": "CPF/CNPJ",
        "coluna_regra": "REGRA",
        "valor_regra": "SEM BAIXA",
    } | mudancas


@pytest.fixture
def pasta(tmp_path):
    return tmp_path / "listas"


def ler(pasta, ambiente=AMBIENTE, **mudancas):
    return ler_exclusao(criar_layout(exclusao=exclusao(pasta, **mudancas)), ambiente)


# --- Leitura da planilha ---


def test_so_a_regra_escolhida_entra_na_lista(pasta):
    planilha(pasta, (CPF_A, "Ana", " sem  baixa "), (CPF_B, "Beto", "PADRAO"), (None, None, None))
    lida = ler(pasta)
    assert (lida.contem(CPF_A), lida.contem("52998224725"), lida.contem(CPF_B)) == (True, True, False)
    assert (lida.arquivo, lida.clientes, len(lida.sha256)) == ("Blacklist_2026-12-18.xlsx", 1, 64)


def test_zero_a_esquerda_perdido_no_excel_nao_deixa_o_cliente_passar(pasta):
    planilha(pasta, (1234567890, "Ana", "SEM BAIXA"), (191, "Banco", "SEM BAIXA"))
    lida = ler(pasta)
    assert lida.contem("012.345.678-90")
    assert lida.contem("000.000.001-91")
    assert lida.contem("191")
    assert lida.contem("00.000.000/0001-91")  # O 191 sem zeros pode ser CPF ou CNPJ.
    assert lida.clientes == 2
    for ilegivel in ("", None, "529.982.247-25.0", "CPF 529.982.247-25", "123"):
        assert lida.contem(ilegivel) is None


def test_usa_a_planilha_mais_nova_pela_data_do_nome(pasta):
    antiga = planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"), nome="Blacklist_2026-12-17.xlsx")
    planilha(pasta, (CPF_B, "Beto", "SEM BAIXA"), nome="Blacklist_2026-12-18.xlsx")
    (pasta / "~$Blacklist_2026-12-19.xlsx").write_bytes(b"trava do Excel")
    # Abrir e salvar a antiga não pode fazê-la valer de novo.
    os.utime(antiga, (4e9, 4e9))
    assert ler(pasta).contem(CPF_B)


@pytest.mark.parametrize("nome", ["Blacklist_copia.xlsx", "Blacklist_2099-01-01.xlsx"])
def test_na_duvida_sobre_qual_e_a_mais_nova_recusa(pasta, nome):
    planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"))
    planilha(pasta, (CPF_B, "Beto", "SEM BAIXA"), nome=nome)
    with pytest.raises(ErroOperacao) as erro:
        ler(pasta)
    assert erro.value.codigo == "LISTA_AMBIGUA"


def test_colchetes_no_nome_da_planilha_sao_texto(pasta):
    planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"), nome="Lista [v2].xlsx")
    assert ler(pasta, nome_lista="Lista [v2].xlsx").contem(CPF_A)


def test_sem_data_no_nome_vale_a_modificada_por_ultimo(pasta):
    for nome, cpf, instante in (("Blacklist_b.xlsx", CPF_A, 1e9), ("Blacklist_a.xlsx", CPF_B, 2e9)):
        os.utime(planilha(pasta, (cpf, "X", "SEM BAIXA"), nome=nome), (instante, instante))
    assert ler(pasta).contem(CPF_B)


@pytest.mark.parametrize(
    ("linhas", "mudancas", "codigo"),
    [
        ([], {"nome_lista": "Outra*.xlsx"}, "LISTA_AUSENTE"),
        ([(CPF_A, "Ana", "SEM BAIXA")], {"aba_lista": "OUTRA"}, "LISTA_INVALIDA"),
        ([(CPF_A, "Ana", "SEM BAIXA")], {"coluna_regra": "TIPO"}, "LISTA_INVALIDA"),
        ([(CPF_A, "Ana", "PADRAO")], {}, "LISTA_SEM_CLIENTES"),
        ([(CPF_A, "Ana", "SEM BAIXA"), (None, "Beto", "SEM BAIXA")], {}, "LISTA_INVALIDA"),
        ([(CPF_A, "Ana", "SEM BAIXA"), (CPF_B, "Beto", None)], {}, "LISTA_INVALIDA"),
        ([(CPF_A, "Ana", "SEM BAIXA"), (CPF_B, "Beto", "=A1")], {}, "LISTA_INVALIDA"),
        ([(CPF_A, "Ana", "SEM BAIXA"), (None, "Beto", None)], {}, "LISTA_INVALIDA"),
        ([("123.456.789-00", "Ana", "SEM BAIXA")], {}, "LISTA_INVALIDA"),
    ],
)
def test_lista_que_nao_da_para_confiar_e_recusada(pasta, linhas, mudancas, codigo):
    planilha(pasta, *linhas)
    with pytest.raises(ErroOperacao) as erro:
        ler(pasta, **mudancas)
    assert erro.value.codigo == codigo
    assert CPF_A not in erro.value.mensagem


def test_pasta_inexistente_arquivo_corrompido_e_grande_demais(pasta):
    with pytest.raises(ErroOperacao, match="pasta"):
        ler(pasta)
    planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"))
    with pytest.raises(ErroOperacao, match="limite"):
        ler(pasta, Ambiente(_env_file=None, max_arquivo_mb=0))
    (pasta / "Blacklist_2026-12-20.xlsx").write_bytes(b"nada")
    with pytest.raises(ErroOperacao) as erro:
        ler(pasta)
    assert erro.value.codigo == "LISTA_INVALIDA"


def test_varias_abas_exigem_o_nome_e_layout_sem_lista_nao_le_nada(pasta):
    livro = Workbook()
    livro.create_sheet("OUTRA")
    pasta.mkdir()
    livro.save(pasta / "Blacklist_1.xlsx")
    with pytest.raises(ErroOperacao, match="aba"):
        ler(pasta)
    assert ler_exclusao(criar_layout(), AMBIENTE) is None


# --- Configuração ---


def test_layout_confere_a_coluna_e_a_extensao(pasta):
    with pytest.raises(ValidationError, match="colunas não declaradas"):
        criar_layout(exclusao=exclusao(pasta, coluna_documento="CPF"))
    with pytest.raises(ValidationError, match="caminho completo"):
        criar_layout(exclusao=exclusao("listas"))
    with pytest.raises(ValidationError, match="xlsx"):
        criar_layout(exclusao=exclusao(pasta, nome_lista="lista.csv"))
    assert "exclusao" not in criar_layout().model_dump(mode="json")
    assert "DOC" in criar_layout(exclusao=exclusao(pasta)).colunas_usadas()


def test_pasta_da_lista_precisa_estar_liberada(tmp_path):
    ambiente = Ambiente(_env_file=None, pastas_permitidas=str(tmp_path / "ok"))
    exigir_pasta_permitida([str(tmp_path / "ok" / "listas")], ambiente)
    for caminho in (str(tmp_path / "outra"), str(tmp_path / "ok" / ".." / "outra"), "relativa"):
        with pytest.raises(ErroOperacao):
            exigir_pasta_permitida([caminho], ambiente)


# --- Transformação ---


def test_retirados_contam_como_descartados_e_linha_quebrada_nao_some(pasta):
    planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"))
    layout = criar_layout(exclusao=exclusao(pasta))
    nomes = CABECALHO.split(";")
    registros = [
        Registro(2, dict(zip(nomes, LINHA_A.split(";"), strict=True))),
        Registro(3, dict(zip(nomes, LINHA_B.split(";"), strict=True))),
        Registro(4, dict(zip(nomes, ["Caio", "", "T9", "1,00", "10/01/2027"], strict=True))),
    ]
    verificar = criar_verificador(ContratoCsv())
    resultado = transformar(registros, layout, verificar, ler_exclusao(layout, AMBIENTE))
    assert [r["ENT_CNPJ_CPF"] for r in resultado.aceitos] == ["39053344705"]
    assert [(o.linha, o.codigo) for o in resultado.ocorrencias] == [(4, "DOCUMENTO_NAO_CONFERIDO")]
    assert (resultado.descartados, resultado.excluidos) == (1, 1)
    # Sem a lista, o CSV sairia com quem deveria ser retirado.
    with pytest.raises(AssertionError):
        transformar(registros, layout, verificar)


def test_o_documento_que_sai_no_csv_tambem_e_conferido(pasta):
    """A lista aponta para outra coluna, mas quem sairia no CSV é o cliente a retirar."""
    planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"))
    layout = criar_layout(exclusao=exclusao(pasta, coluna_documento="NOME"))
    valores = dict(zip(CABECALHO.split(";"), [CPF_B, CPF_A, "T1", "1,00", "10/01/2027"], strict=True))
    resultado = transformar(
        [Registro(2, valores)], layout, criar_verificador(ContratoCsv()), ler_exclusao(layout, AMBIENTE)
    )
    assert (resultado.excluidos, len(resultado.aceitos)) == (1, 0)


# --- Fluxo completo ---


def _preparar(entrada, pasta, publicar_config) -> int:
    integracao_id = publicar_config(dados_integracao(entrada, [dados_layout(exclusao=exclusao(pasta))]))
    gravar(entrada, "a.csv", CABECALHO, LINHA_A, LINHA_B)
    return integracao_id


def test_csv_sai_sem_o_cliente_e_o_manifesto_diz_qual_lista_foi_usada(
    recursos, entrada, pasta, publicar_config
):
    planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"))
    coletar(recursos, _preparar(entrada, pasta, publicar_config))
    with recursos.sessoes() as sessao:
        feito = sessao.scalars(select(IntegracaoProcessamento)).one()
        etapas = " ".join(sessao.scalars(select(IntegracaoExecucaoEtapa.mensagem)))
    assert (feito.lidos, feito.aceitos, feito.rejeitados, feito.descartados) == (2, 1, 0, 1)
    manifesto = json.loads(recursos.armazenamento.abrir(feito.caminho_manifesto).read_text("utf-8"))
    assert manifesto["lista_exclusao"]["arquivo"] == "Blacklist_2026-12-18.xlsx"
    assert manifesto["lista_exclusao"]["retirados"] == 1
    assert "Blacklist_2026-12-18.xlsx" in etapas
    assert CPF_A not in etapas


def test_sem_a_lista_nenhum_csv_e_gerado_e_da_para_reprocessar(recursos, entrada, pasta, publicar_config):
    pasta.mkdir()
    coletar(recursos, _preparar(entrada, pasta, publicar_config))
    with recursos.sessoes() as sessao:
        arquivo = sessao.scalars(select(IntegracaoArquivo)).one()
        assert arquivo.status == StatusArquivo.ERRO
        assert "LISTA_AUSENTE" in arquivo.mensagem
    assert not list(recursos.ambiente.dados_dir.rglob("TITULORECEBER*"))
    planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"))
    reprocessar(recursos, 1)
    with recursos.sessoes() as sessao:
        assert sessao.scalars(select(IntegracaoArquivo)).one().status == StatusArquivo.PROCESSADO


def test_quando_todos_saem_a_mensagem_cita_a_lista(recursos, entrada, pasta, publicar_config):
    planilha(pasta, (CPF_A, "Ana", "SEM BAIXA"), (CPF_B, "Beto", "SEM BAIXA"))
    coletar(recursos, _preparar(entrada, pasta, publicar_config))
    with recursos.sessoes() as sessao:
        assert "2 saiu(ram) pela lista" in sessao.scalars(select(IntegracaoArquivo)).one().mensagem
