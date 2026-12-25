"""Arquivo ainda na origem cuja cópia guardada em `dados` foi apagada por fora do sistema."""

import pytest
from sqlalchemy import update

from conftest import CABECALHO, LINHA_A, LINHA_B, dados_integracao, gravar
from integracao_titulos.modelos import (
    IntegracaoArquivo,
    IntegracaoExecucaoEtapa,
    IntegracaoProcessamento,
    IntegracaoSaida,
    agora,
)
from test_fluxo import coletar, marcar_importada, reprocessar, todos


def apagar_do_disco(recursos, *, original=True, csv=True):
    armazenamento = recursos.armazenamento
    if original:
        armazenamento.apagar(todos(recursos, IntegracaoArquivo)[0].caminho)
    if csv:
        armazenamento.apagar(todos(recursos, IntegracaoSaida)[0].caminho)


def etapas(recursos):
    return "\n".join(e.mensagem for e in todos(recursos, IntegracaoExecucaoEtapa))


def marcar_baixada(recursos):
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoSaida).values(baixada_em=agora()))


@pytest.fixture(params=["manter", "mover"])
def processado(request, recursos, entrada, publicar_config):
    """Um arquivo já processado e de volta à pasta de entrada."""
    origem = dados_integracao(entrada)["origens"][0] | {"apos_captura": request.param}
    if request.param == "mover":
        origem |= {"pasta_processados": "lidos"}
    integracao_id = publicar_config(dados_integracao(entrada, origens=[origem]))
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    coletar(recursos, integracao_id)
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    return integracao_id


def test_copia_e_csv_apagados_sao_refeitos(recursos, processado):
    apagar_do_disco(recursos)
    execucao = coletar(recursos, processado)
    assert (execucao.status, execucao.mensagem) == ("SUCESSO", "1 arquivo(s) processado(s).")
    arquivo = todos(recursos, IntegracaoArquivo)[0]
    assert arquivo.status == "PROCESSADO" and recursos.armazenamento.abrir(arquivo.caminho)
    antiga, nova = todos(recursos, IntegracaoSaida)
    assert (antiga.status, nova.status) == ("CANCELADA", "AGUARDANDO_IMPORTACAO")
    assert recursos.armazenamento.abrir(nova.caminho)
    assert "a cópia guardada tinha sumido e foi recuperada; será processado de novo." in etapas(recursos)
    # Recuperado uma vez, volta a ser um arquivo conhecido.
    assert coletar(recursos, processado).mensagem == "Nenhum arquivo novo."


@pytest.mark.parametrize("entregar", [marcar_baixada, marcar_importada])
def test_csv_ja_entregue_nao_e_refeito_sozinho(recursos, processado, entregar):
    entregar(recursos)
    apagar_do_disco(recursos)
    assert coletar(recursos, processado).mensagem == "Nenhum arquivo novo."
    assert len(todos(recursos, IntegracaoSaida)) == 1
    assert "o CSV já foi baixado ou importado" in etapas(recursos)
    # A cópia voltou: quem quiser refazer pode confirmar no painel.
    assert reprocessar(recursos, 1, permitir_reimportacao=True).status == "SUCESSO"


def test_csv_ainda_disponivel_so_recupera_a_copia(recursos, processado):
    apagar_do_disco(recursos, csv=False)
    assert coletar(recursos, processado).mensagem == "Nenhum arquivo novo."
    assert [s.status for s in todos(recursos, IntegracaoSaida)] == ["AGUARDANDO_IMPORTACAO"]
    assert recursos.armazenamento.abrir(todos(recursos, IntegracaoArquivo)[0].caminho)


def test_so_o_csv_apagado_nao_refaz(recursos, processado):
    """Com a cópia guardada no lugar, o caminho é Reprocessar."""
    apagar_do_disco(recursos, original=False)
    assert coletar(recursos, processado).mensagem == "Nenhum arquivo novo."
    assert len(todos(recursos, IntegracaoProcessamento)) == 1


def test_mesmo_conteudo_com_outro_nome_recupera_o_original(recursos, entrada, processado):
    (entrada / "a.csv").unlink()
    gravar(entrada, "outro.csv", CABECALHO, LINHA_A)
    apagar_do_disco(recursos)
    assert coletar(recursos, processado).mensagem == "1 arquivo(s) processado(s)."
    assert [a.nome for a in todos(recursos, IntegracaoArquivo)] == ["a.csv"]


def test_csv_baixado_e_depois_substituido_tambem_conta_como_entregue(recursos, processado):
    """O primeiro CSV pode estar no SQL Server, mesmo cancelado por um reprocessamento confirmado."""
    marcar_baixada(recursos)
    reprocessar(recursos, 1, permitir_reimportacao=True)
    antiga, nova = todos(recursos, IntegracaoSaida)
    assert (antiga.status, nova.baixada_em) == ("CANCELADA", None)
    recursos.armazenamento.apagar(nova.caminho)
    apagar_do_disco(recursos)
    assert coletar(recursos, processado).mensagem == "Nenhum arquivo novo."
    assert len(todos(recursos, IntegracaoSaida)) == 2


@pytest.mark.parametrize(("csv_apagado", "saidas"), [(True, 2), (False, 1)])
def test_importacao_que_falhou_so_e_refeita_sem_o_csv(recursos, processado, csv_apagado, saidas):
    marcar_baixada(recursos)
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoSaida).values(status="IMPORTACAO_COM_ERRO"))
    apagar_do_disco(recursos, csv=csv_apagado)
    coletar(recursos, processado)
    assert len(todos(recursos, IntegracaoSaida)) == saidas


def test_falha_ao_recuperar_nao_para_os_outros_e_e_retomada(recursos, entrada, processado, monkeypatch):
    apagar_do_disco(recursos)
    gravar(entrada, "b.csv", CABECALHO, LINHA_B)

    def falhar(*_):
        raise PermissionError

    with monkeypatch.context() as m:
        m.setattr(type(recursos.armazenamento), "repor", falhar)
        execucao = coletar(recursos, processado)
    assert execucao.status == "ERRO" and "[COPIA_NAO_RECUPERADA]" in execucao.mensagem
    assert [(a.nome, a.status) for a in todos(recursos, IntegracaoArquivo)] == [
        ("a.csv", "ERRO"),
        ("b.csv", "PROCESSADO"),
    ]
    # Com o disco normalizado, a próxima execução conclui o que ficou faltando.
    assert coletar(recursos, processado).status == "SUCESSO"
    assert todos(recursos, IntegracaoArquivo)[0].status == "PROCESSADO"
