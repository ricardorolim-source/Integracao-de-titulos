"""Cancelar e excluir execuções: regras, disco e telas."""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from conftest import CABECALHO, LINHA_A, LINHA_B, LINHA_INVALIDA, dados_integracao, gravar
from integracao_titulos import captura, processamento, servico
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.execucoes import cancelar, excluir
from integracao_titulos.fila import enfileirar_coleta, enfileirar_reprocessamento, reivindicar, sinalizar_vida
from integracao_titulos.modelos import (
    IntegracaoArquivo,
    IntegracaoExecucao,
    IntegracaoHistorico,
    IntegracaoProcessamento,
    IntegracaoRegistroErro,
    IntegracaoSaida,
    Perfil,
    agora,
)
from integracao_titulos.servico import ciclo
from integracao_titulos.usuarios import salvar_usuario
from integracao_titulos.web.app import criar_app

SENHA = "senha-de-teste-longa"
RESULTADOS = (
    IntegracaoExecucao,
    IntegracaoArquivo,
    IntegracaoProcessamento,
    IntegracaoRegistroErro,
    IntegracaoSaida,
)


def todos(recursos, modelo):
    with recursos.sessoes() as sessao:
        return sessao.scalars(select(modelo).order_by(modelo.id)).all()


def enfileirar(recursos, integracao_id=1):
    with recursos.sessoes.begin() as sessao:
        return enfileirar_coleta(sessao, integracao_id, "teste").id


def coletar(recursos):
    execucao_id = enfileirar(recursos)
    ciclo(recursos)
    return execucao_id


def reprocessar(recursos, arquivo_id=1, **opcoes):
    with recursos.sessoes.begin() as sessao:
        return enfileirar_reprocessamento(sessao, arquivo_id, "teste", "motivo", **opcoes).id


def cancelar_agora(recursos, execucao_id):
    with recursos.sessoes.begin() as sessao:
        cancelar(sessao, execucao_id, "ana")


def alterar_saidas(recursos, **valores):
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoSaida).values(**valores))


def arquivos_no_disco(recursos):
    return [p for p in recursos.ambiente.dados_dir.rglob("*") if p.is_file()]


@pytest.fixture
def piloto(recursos, entrada, publicar_config):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
    publicar_config(dados_integracao(entrada))
    return recursos


# --- Cancelar ---


def test_cancelar_na_fila_impede_o_processamento_e_libera_nova_execucao(piloto):
    execucao_id = enfileirar(piloto)
    cancelar_agora(piloto, execucao_id)
    assert ciclo(piloto) == 0
    cancelada = todos(piloto, IntegracaoExecucao)[0]
    assert (cancelada.status, cancelada.mensagem) == ("CANCELADA", "Cancelada por ana.")
    assert cancelada.fim_em is not None
    assert todos(piloto, IntegracaoArquivo) == []
    coletar(piloto)
    assert len(todos(piloto, IntegracaoSaida)) == 1


def test_cancelar_durante_o_processamento_descarta_so_o_arquivo_em_curso(piloto, entrada, monkeypatch):
    gravar(entrada, "b.csv", CABECALHO, LINHA_B)
    gravar(entrada, "c.csv", CABECALHO, LINHA_B.replace("T2", "T7"))
    original = processamento.avaliar

    def avaliar(layout, registros, *resto):
        if registros[0].valores["TITULO"] == "T2":
            cancelar_agora(piloto, 1)
        return original(layout, registros, *resto)

    monkeypatch.setattr(processamento, "avaliar", avaliar)
    coletar(piloto)
    assert todos(piloto, IntegracaoExecucao)[0].status == "CANCELADA"
    assert [a.status for a in todos(piloto, IntegracaoArquivo)] == ["PROCESSADO", "BAIXADO", "BAIXADO"]
    # O CSV do arquivo interrompido não fica solto no disco.
    assert len([p for p in arquivos_no_disco(piloto) if p.name.endswith("_manifesto.json")]) == 1

    monkeypatch.setattr(processamento, "avaliar", original)
    coletar(piloto)
    assert [a.status for a in todos(piloto, IntegracaoArquivo)] == ["PROCESSADO"] * 3
    assert len(todos(piloto, IntegracaoSaida)) == 3


def test_cancelar_durante_a_captura_para_antes_do_proximo_arquivo(piloto, entrada, monkeypatch):
    gravar(entrada, "b.csv", CABECALHO, LINHA_B)
    original = captura._ja_capturado

    def ja_capturado(*argumentos):
        cancelar_agora(piloto, 1) if todos(piloto, IntegracaoExecucao)[0].status == "EXECUTANDO" else None
        return original(*argumentos)

    monkeypatch.setattr(captura, "_ja_capturado", ja_capturado)
    coletar(piloto)
    assert todos(piloto, IntegracaoExecucao)[0].status == "CANCELADA"
    assert todos(piloto, IntegracaoArquivo) == []
    assert arquivos_no_disco(piloto) == []


def test_execucao_encerrada_nao_pode_ser_cancelada(piloto):
    execucao_id = coletar(piloto)
    with pytest.raises(ErroOperacao, match="já terminou"):
        cancelar_agora(piloto, execucao_id)
    with pytest.raises(ErroOperacao, match="não encontrada"):
        cancelar_agora(piloto, 99)
    assert todos(piloto, IntegracaoExecucao)[0].status == "SUCESSO_COM_REJEICOES"


# --- Excluir ---


def test_excluir_apaga_resultados_e_arquivos_e_registra_no_historico(piloto):
    execucao_id = coletar(piloto)
    assert arquivos_no_disco(piloto)
    excluir(piloto, execucao_id, "ana")
    for modelo in RESULTADOS:
        assert todos(piloto, modelo) == [], modelo.__name__
    assert arquivos_no_disco(piloto) == []
    evento = todos(piloto, IntegracaoHistorico)[-1]
    assert (evento.evento, evento.usuario) == ("EXECUCAO_EXCLUIDA", "ana")
    detalhe = json.loads(evento.detalhe_json)
    assert (detalhe["execucao_id"], detalhe["arquivos"]) == (execucao_id, ["a.csv"])


def test_arquivo_de_execucao_excluida_volta_a_ser_buscado(piloto):
    excluir(piloto, coletar(piloto), "ana")
    coletar(piloto)
    assert [a.status for a in todos(piloto, IntegracaoArquivo)] == ["PROCESSADO"]


@pytest.mark.parametrize(
    "valores",
    [
        {"status": "IMPORTADA"},
        {"baixada_em": agora()},
        {"baixada_em": agora(), "status": "CANCELADA"},
    ],
)
def test_csv_que_saiu_da_aplicacao_impede_a_exclusao(piloto, valores):
    execucao_id = coletar(piloto)
    alterar_saidas(piloto, **valores)
    antes = arquivos_no_disco(piloto)
    with pytest.raises(ErroOperacao, match="baixado ou importado"):
        excluir(piloto, execucao_id, "ana")
    assert len(todos(piloto, IntegracaoRegistroErro)) == 1
    assert arquivos_no_disco(piloto) == antes


def test_falha_de_importacao_registrada_permite_excluir(piloto):
    execucao_id = coletar(piloto)
    alterar_saidas(piloto, baixada_em=agora(), status="IMPORTACAO_COM_ERRO")
    excluir(piloto, execucao_id, "ana")
    assert todos(piloto, IntegracaoSaida) == []


def test_download_no_meio_da_exclusao_desfaz_tudo(piloto, monkeypatch):
    """A verificação vale no momento de apagar, e não só na abertura da tela."""
    execucao_id = coletar(piloto)
    alterar_saidas(piloto, baixada_em=agora())
    monkeypatch.setattr("integracao_titulos.execucoes.impedimento", lambda *_: None)
    with pytest.raises(ErroOperacao, match="baixado ou importado"):
        excluir(piloto, execucao_id, "ana")
    assert len(todos(piloto, IntegracaoRegistroErro)) == 1


def test_execucao_ativa_precisa_ser_cancelada_antes(piloto):
    execucao_id = enfileirar(piloto)
    with pytest.raises(ErroOperacao, match="Cancele"):
        excluir(piloto, execucao_id, "ana")
    cancelar_agora(piloto, execucao_id)
    excluir(piloto, execucao_id, "ana")
    assert todos(piloto, IntegracaoExecucao) == []


def test_nao_exclui_enquanto_outra_execucao_do_cliente_trabalha(piloto):
    primeira = coletar(piloto)
    enfileirar(piloto)
    reivindicar(piloto.sessoes, agora())
    with pytest.raises(ErroOperacao, match="em andamento"):
        excluir(piloto, primeira, "ana")


def test_excluir_exige_apagar_antes_quem_depende_dos_arquivos(piloto, entrada):
    primeira = coletar(piloto)
    segunda = reprocessar(piloto)
    ciclo(piloto)
    gravar(entrada, "copia.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
    terceira = coletar(piloto)
    with pytest.raises(ErroOperacao, match=f"{segunda}, {terceira}"):
        excluir(piloto, primeira, "ana")
    for execucao_id in (terceira, segunda, primeira):
        excluir(piloto, execucao_id, "ana")
    assert todos(piloto, IntegracaoArquivo) == [] and arquivos_no_disco(piloto) == []


def test_excluir_reprocessamento_preserva_o_arquivo_e_a_situacao_anterior(piloto):
    coletar(piloto)
    segunda = reprocessar(piloto)
    ciclo(piloto)
    with piloto.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoArquivo).values(status="ERRO", mensagem="x"))
    excluir(piloto, segunda, "ana")
    arquivo = todos(piloto, IntegracaoArquivo)[0]
    assert (arquivo.status, arquivo.mensagem) == ("PROCESSADO", None)
    assert piloto.armazenamento.abrir(arquivo.caminho).is_file()
    assert [e.id for e in todos(piloto, IntegracaoExecucao)] == [1]


def test_excluir_quem_processou_devolve_o_arquivo_a_fila(piloto, monkeypatch):
    """O arquivo foi recebido por uma execução cancelada e processado pela seguinte."""
    original = processamento.avaliar
    monkeypatch.setattr(processamento, "avaliar", lambda *a: (cancelar_agora(piloto, 1), original(*a))[1])
    coletar(piloto)
    monkeypatch.setattr(processamento, "avaliar", original)
    segunda = coletar(piloto)
    excluir(piloto, segunda, "ana")
    assert todos(piloto, IntegracaoArquivo)[0].status == "BAIXADO"
    coletar(piloto)
    assert todos(piloto, IntegracaoArquivo)[0].status == "PROCESSADO"


def test_falha_ao_apagar_do_disco_e_informada(piloto, monkeypatch):
    execucao_id = coletar(piloto)

    def falhar(_relativo):
        raise PermissionError

    monkeypatch.setattr(piloto.armazenamento, "apagar", falhar)
    with pytest.raises(ErroOperacao, match="foi excluída, mas"):
        excluir(piloto, execucao_id, "ana")
    assert todos(piloto, IntegracaoExecucao) == []


@pytest.mark.parametrize("relativo", ["", ".", "../fora.txt", "originais/../.."])
def test_apagar_recusa_caminho_fora_do_armazenamento(piloto, relativo):
    fora = piloto.ambiente.dados_dir.parent / "fora.txt"
    fora.write_text("x")
    with pytest.raises(ErroOperacao):
        piloto.armazenamento.apagar(relativo)
    assert fora.exists()


# --- Telas ---


@pytest.fixture
def painel(piloto):
    with piloto.sessoes.begin() as sessao:
        for login, perfil in (("adm", "ADMINISTRADOR"), ("ope", "OPERADOR"), ("con", "CONSULTA")):
            salvar_usuario(sessao, login, SENHA, Perfil(perfil))
    with TestClient(
        criar_app(piloto), headers={"origin": "http://testserver"}, follow_redirects=False
    ) as cliente:

        def entrar(login):
            cliente.cookies.clear()
            assert cliente.post("/login", data={"login": login, "senha": SENHA}).status_code == 303
            return cliente

        yield entrar


def test_operador_cancela_pela_tela(painel, piloto):
    enfileirar(piloto)
    assert "Cancelar" not in painel("con").get("/").text
    assert painel("con").post("/execucoes/1/cancelar").status_code == 403
    navegador = painel("ope")
    for rota in ("/", "/execucoes/1"):
        assert 'action="/execucoes/1/cancelar"' in navegador.get(rota).text
    resposta = navegador.post("/execucoes/1/cancelar")
    assert (resposta.status_code, resposta.headers["location"]) == (303, "/execucoes/1")
    tela = navegador.get("/execucoes/1").text
    assert "Cancelada por ope." in tela and "/cancelar" not in tela
    assert navegador.post("/execucoes/1/cancelar").status_code == 409


def test_so_administrador_exclui_e_confirma_antes(painel, piloto):
    coletar(piloto)
    operador = painel("ope")
    assert "/execucoes/1/excluir" not in operador.get("/").text + operador.get("/execucoes/1").text
    assert operador.get("/execucoes/1/excluir").status_code == 403
    assert operador.post("/execucoes/1/excluir").status_code == 403
    administrador = painel("adm")
    assert "/execucoes/1/excluir" in administrador.get("/").text
    confirmacao = administrador.get("/execucoes/1/excluir").text
    assert "a.csv" in confirmacao and "Excluir definitivamente" in confirmacao
    resposta = administrador.post("/execucoes/1/excluir")
    assert (resposta.status_code, resposta.headers["location"]) == (303, "/")
    assert administrador.get("/execucoes/1").status_code == 404
    assert administrador.get("/execucoes/1/excluir").status_code == 404


def test_tela_de_exclusao_explica_o_bloqueio(painel, piloto):
    coletar(piloto)
    administrador = painel("adm")
    assert administrador.get("/saidas/1/csv").status_code == 200
    tela = administrador.get("/execucoes/1/excluir").text
    assert "baixado ou importado" in tela and "Excluir definitivamente" not in tela
    assert administrador.post("/execucoes/1/excluir").status_code == 409


# --- Cancelar e excluir em sequência ---


def test_so_exclui_depois_que_o_trabalho_cancelado_parou(piloto, monkeypatch):
    original = processamento.avaliar
    recusas = []

    def avaliar(*argumentos):
        cancelar_agora(piloto, 1)
        with pytest.raises(ErroOperacao, match="sendo interrompida") as erro:
            excluir(piloto, 1, "ana")
        recusas.append(erro)
        return original(*argumentos)

    monkeypatch.setattr(processamento, "avaliar", avaliar)
    coletar(piloto)
    assert len(recusas) == 1
    excluir(piloto, 1, "ana")
    assert todos(piloto, IntegracaoExecucao) == [] and arquivos_no_disco(piloto) == []


def test_processo_morto_apos_o_cancelamento_nao_impede_excluir_para_sempre(piloto):
    enfileirar(piloto)
    reivindicar(piloto.sessoes, agora() - timedelta(minutes=6))
    cancelar_agora(piloto, 1)
    excluir(piloto, 1, "ana")
    assert todos(piloto, IntegracaoExecucao) == []


def test_sinal_de_vida_continua_apos_o_cancelamento(piloto):
    enfileirar(piloto)
    reivindicar(piloto.sessoes, agora() - timedelta(minutes=6))
    cancelar_agora(piloto, 1)
    with piloto.sessoes.begin() as sessao:
        sinalizar_vida(sessao, 1, agora())
    with pytest.raises(ErroOperacao, match="sendo interrompida"):
        excluir(piloto, 1, "ana")


def test_falha_de_importacao_seguida_de_reprocessamento_permite_excluir(piloto):
    coletar(piloto)
    alterar_saidas(piloto, baixada_em=agora(), status="IMPORTACAO_COM_ERRO")
    segunda = reprocessar(piloto)
    ciclo(piloto)
    assert [s.status for s in todos(piloto, IntegracaoSaida)] == ["CANCELADA", "AGUARDANDO_IMPORTACAO"]
    for execucao_id in (segunda, 1):
        excluir(piloto, execucao_id, "ana")
    assert todos(piloto, IntegracaoExecucao) == []


def test_excluir_duas_vezes_informa_que_ja_nao_existe(piloto):
    execucao_id = coletar(piloto)
    excluir(piloto, execucao_id, "ana")
    with pytest.raises(ErroOperacao, match="não encontrada"):
        excluir(piloto, execucao_id, "ana")


def test_reprocessamento_cancelado_tarde_mostra_que_o_resultado_vale(painel, piloto, monkeypatch):
    coletar(piloto)
    segunda = reprocessar(piloto)
    original = servico.processar

    def processar(*argumentos):
        desfecho = original(*argumentos)
        cancelar_agora(piloto, segunda)
        return desfecho

    monkeypatch.setattr(servico, "processar", processar)
    ciclo(piloto)
    tela = painel("ope").get(f"/execucoes/{segunda}").text
    assert "já tinha terminado" in tela and "não foi reprocessado" not in tela
