"""Fluxo completo com banco e disco reais: captura, processamento, idempotência e reprocessamento."""

import json
import os
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text, update

from conftest import CABECALHO, LINHA_A, LINHA_B, LINHA_INVALIDA, dados_integracao, dados_layout, gravar
from integracao_titulos import processamento
from integracao_titulos.erros import ErroConfiguracao, ErroOperacao
from integracao_titulos.fila import (
    encerrar_abandonadas,
    enfileirar_coleta,
    enfileirar_reprocessamento,
    enfileirar_vencidas,
    reivindicar,
)
from integracao_titulos.modelos import (
    IntegracaoAgendamento,
    IntegracaoArquivo,
    IntegracaoExecucao,
    IntegracaoProcessamento,
    IntegracaoRegistroErro,
    IntegracaoSaida,
    agora,
)
from integracao_titulos.servico import ciclo


def coletar(recursos, integracao_id):
    with recursos.sessoes.begin() as sessao:
        execucao_id = enfileirar_coleta(sessao, integracao_id, "teste").id
    ciclo(recursos)
    return obter(recursos, IntegracaoExecucao, execucao_id)


def reprocessar(recursos, arquivo_id, **opcoes):
    with recursos.sessoes.begin() as sessao:
        execucao_id = enfileirar_reprocessamento(sessao, arquivo_id, "teste", "correção", **opcoes).id
    ciclo(recursos)
    return obter(recursos, IntegracaoExecucao, execucao_id)


def obter(recursos, modelo, identificador):
    with recursos.sessoes() as sessao:
        return sessao.get_one(modelo, identificador)


def todos(recursos, modelo):
    with recursos.sessoes() as sessao:
        return sessao.scalars(select(modelo).order_by(modelo.id)).all()


def marcar_importada(recursos):
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoSaida).values(status="IMPORTADA"))


def test_rejeicao_parcial_gera_csv_relatorio_e_manifesto(recursos, entrada, publicar_config):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A, LINHA_INVALIDA, LINHA_B)
    execucao = coletar(recursos, publicar_config(dados_integracao(entrada)))

    assert execucao.status == "SUCESSO_COM_REJEICOES"
    resultado = todos(recursos, IntegracaoProcessamento)[0]
    assert (resultado.lidos, resultado.aceitos, resultado.rejeitados) == (3, 2, 1)
    saida = todos(recursos, IntegracaoSaida)[0]
    assert (saida.status, saida.quantidade) == ("AGUARDANDO_IMPORTACAO", 2)
    conteudo = recursos.armazenamento.abrir(saida.caminho).read_text("utf-8")
    assert len(conteudo.splitlines()) == 3 and "Caio" not in conteudo
    manifesto = json.loads(recursos.armazenamento.abrir(resultado.caminho_manifesto).read_text("utf-8"))
    assert manifesto["layout"]["versao"] == 1
    assert manifesto["saida"]["sha256"] == saida.hash_sha256
    assert len(manifesto["avisos"]) == 2
    erro = todos(recursos, IntegracaoRegistroErro)[0]
    assert (erro.linha, erro.campo, erro.valor_mascarado) == (3, "TIT_VALOR", "***")
    assert (entrada / "a.csv").exists()


def test_rejeicao_total_nao_gera_csv(recursos, entrada, publicar_config):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
    coletar(recursos, publicar_config(dados_integracao(entrada, [dados_layout(rejeicao="total")])))
    resultado = todos(recursos, IntegracaoProcessamento)[0]
    assert (resultado.status, resultado.aceitos, resultado.rejeitados) == ("REJEITADO", 0, 2)
    assert todos(recursos, IntegracaoSaida) == []


def test_nova_coleta_nao_repete_e_conteudo_igual_vira_duplicado(recursos, entrada, publicar_config):
    integracao_id = publicar_config(dados_integracao(entrada))
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    coletar(recursos, integracao_id)
    assert coletar(recursos, integracao_id).mensagem == "Nenhum arquivo novo."
    gravar(entrada, "b.csv", CABECALHO, LINHA_A)
    assert coletar(recursos, integracao_id).status == "SUCESSO"

    arquivos = todos(recursos, IntegracaoArquivo)
    assert [a.status for a in arquivos] == ["PROCESSADO", "DUPLICADO"]
    assert arquivos[1].duplicado_de_id == arquivos[0].id
    assert len(todos(recursos, IntegracaoSaida)) == 1
    with recursos.sessoes() as sessao, pytest.raises(ErroOperacao, match="original"):
        enfileirar_reprocessamento(sessao, arquivos[1].id, "teste", "motivo")


def test_mover_apos_captura(recursos, entrada, publicar_config):
    origem = dados_integracao(entrada)["origens"][0] | {"apos_captura": "mover", "pasta_processados": "lidos"}
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    coletar(recursos, publicar_config(dados_integracao(entrada, origens=[origem])))
    assert not (entrada / "a.csv").exists()
    assert len(list((entrada / "lidos").iterdir())) == 1


def test_arquivo_ainda_em_gravacao_espera_o_proximo_ciclo(recursos, entrada, publicar_config):
    origem = dados_integracao(entrada)["origens"][0] | {"estabilidade_segundos": 5}
    integracao_id = publicar_config(dados_integracao(entrada, origens=[origem]))
    arquivo = gravar(entrada, "a.csv", CABECALHO, LINHA_A)

    def crescer(_segundos):
        with arquivo.open("ab") as f:
            f.write(b"\r\n" + LINHA_B.encode())

    object.__setattr__(recursos, "dormir", crescer)
    coletar(recursos, integracao_id)
    assert todos(recursos, IntegracaoArquivo) == []
    object.__setattr__(recursos, "dormir", lambda _s: None)
    coletar(recursos, integracao_id)
    assert todos(recursos, IntegracaoProcessamento)[0].aceitos == 2


def test_reprocessamento_preserva_o_anterior_e_cancela_a_saida_antiga(recursos, entrada, publicar_config):
    integracao_id = publicar_config(dados_integracao(entrada))
    gravar(entrada, "a.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
    coletar(recursos, integracao_id)
    primeira = recursos.armazenamento.abrir(todos(recursos, IntegracaoSaida)[0].caminho).read_bytes()

    execucao = reprocessar(recursos, 1)
    assert (execucao.tipo, execucao.status) == ("REPROCESSAMENTO", "SUCESSO_COM_REJEICOES")
    saidas = todos(recursos, IntegracaoSaida)
    assert [s.status for s in saidas] == ["CANCELADA", "AGUARDANDO_IMPORTACAO"]
    assert recursos.armazenamento.abrir(saidas[1].caminho).read_bytes() == primeira
    assert len(todos(recursos, IntegracaoProcessamento)) == 2


def test_reprocessar_arquivo_importado_exige_confirmacao(recursos, entrada, publicar_config):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    coletar(recursos, publicar_config(dados_integracao(entrada)))
    marcar_importada(recursos)
    with recursos.sessoes() as sessao, pytest.raises(ErroOperacao, match="já foi importado"):
        enfileirar_reprocessamento(sessao, 1, "teste", "motivo")
    assert reprocessar(recursos, 1, permitir_reimportacao=True).status == "SUCESSO"


def test_importacao_durante_a_espera_impede_a_segunda_saida(recursos, entrada, publicar_config):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    coletar(recursos, publicar_config(dados_integracao(entrada)))
    with recursos.sessoes.begin() as sessao:
        enfileirar_reprocessamento(sessao, 1, "teste", "motivo")
    marcar_importada(recursos)
    ciclo(recursos)
    assert [s.status for s in todos(recursos, IntegracaoSaida)] == ["IMPORTADA"]
    assert "JA_IMPORTADO" in todos(recursos, IntegracaoProcessamento)[1].mensagem


def test_nova_versao_de_layout_e_escolhida_pela_vigencia(recursos, entrada, publicar_config):
    antigo = dados_layout()
    novo = dados_layout(
        versao=2, vigencia_inicio="2021-01-01", leitura={"colunas": [*CABECALHO.split(";"), "NOVA"]}
    )
    futuro = dados_layout(versao=3, vigencia_inicio="2999-01-01")
    publicar_config(dados_integracao(entrada, [antigo, novo, futuro]))
    gravar(entrada, "a.csv", CABECALHO + ";NOVA", LINHA_A + ";x")
    gravar(entrada, "b.csv", CABECALHO, LINHA_B)
    coletar(recursos, 1)
    resultados = todos(recursos, IntegracaoProcessamento)
    assert [r.status for r in resultados] == ["PROCESSADO", "REJEITADO"]
    assert "LAYOUT_INCOMPATIVEL" in resultados[1].mensagem
    # O arquivo antigo é reprocessado com a versão anterior, preservada.
    assert reprocessar(recursos, 2, layout_id=1).status == "SUCESSO"


def test_layout_ambiguo_vai_para_analise(recursos, entrada, publicar_config):
    publicar_config(dados_integracao(entrada, [dados_layout(), dados_layout(nome="gemeo")]))
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    gravar(entrada, "b.pdf", "x")
    coletar(recursos, 1)
    arquivos = todos(recursos, IntegracaoArquivo)
    assert [a.status for a in arquivos] == ["EM_ANALISE", "REJEITADO"]
    assert "LAYOUT_NAO_IDENTIFICADO" in arquivos[1].mensagem
    assert reprocessar(recursos, 1, layout_id=2).status == "SUCESSO"


def test_layout_publicado_e_imutavel_e_adulteracao_e_detectada(recursos, entrada, publicar_config):
    publicar_config(dados_integracao(entrada))
    publicar_config(dados_integracao(entrada, nome="Outro nome"))
    with pytest.raises(ErroConfiguracao, match="nova versão"):
        publicar_config(dados_integracao(entrada, [dados_layout(rejeicao="total")]))
    with recursos.sessoes.begin() as sessao:
        sessao.execute(
            text("UPDATE IntegracaoLayoutCampos SET Obrigatorio = 0 WHERE CampoDestino = 'ENT_NOME'")
        )
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    assert coletar(recursos, 1).status == "ERRO"
    assert "alterado diretamente" in todos(recursos, IntegracaoArquivo)[0].mensagem


def test_falha_inesperada_nao_vaza_dados_nem_para_os_demais(
    recursos, entrada, publicar_config, monkeypatch, caplog
):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    gravar(entrada, "b.csv", CABECALHO, LINHA_B)
    original = processamento.avaliar

    def falhar(layout, registros, *resto):
        if registros[0].valores["TITULO"] == "T1":
            raise RuntimeError("529.982.247-25")
        return original(layout, registros, *resto)

    monkeypatch.setattr(processamento, "avaliar", falhar)
    assert coletar(recursos, publicar_config(dados_integracao(entrada))).status == "ERRO"
    arquivos = todos(recursos, IntegracaoArquivo)
    assert [a.status for a in arquivos] == ["ERRO", "PROCESSADO"]
    assert "529" not in (arquivos[0].mensagem or "") + caplog.text


def test_origem_indisponivel_encerra_com_erro(recursos, entrada, publicar_config):
    integracao_id = publicar_config(dados_integracao(entrada / "nao-existe"))
    execucao = coletar(recursos, integracao_id)
    assert execucao.status == "ERRO" and "DIRETORIO_INDISPONIVEL" in execucao.mensagem


def test_arquivo_acima_do_limite_nao_e_capturado(recursos, entrada, publicar_config):
    recursos.ambiente.max_arquivo_mb = 0
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    execucao = coletar(recursos, publicar_config(dados_integracao(entrada)))
    assert execucao.status == "ERRO" and "ARQUIVO_GRANDE" in execucao.mensagem
    assert os.listdir(recursos.ambiente.dados_dir / "temp") == []


# --- Fila e agenda ---


def test_execucao_interrompida_e_liberada_e_o_arquivo_retomado(
    recursos, entrada, publicar_config, monkeypatch
):
    integracao_id = publicar_config(dados_integracao(entrada))
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    with monkeypatch.context() as m:
        m.setattr("integracao_titulos.servico.processar", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            coletar(recursos, integracao_id)
    assert todos(recursos, IntegracaoArquivo)[0].status == "BAIXADO"
    assert encerrar_abandonadas(recursos.sessoes, agora(), 5) == 0
    assert encerrar_abandonadas(recursos.sessoes, agora() + timedelta(minutes=6), 5) == 1
    assert coletar(recursos, integracao_id).status == "SUCESSO"
    assert todos(recursos, IntegracaoArquivo)[0].status == "PROCESSADO"


def test_uma_execucao_por_integracao_de_cada_vez(recursos, entrada, publicar_config):
    integracao_id = publicar_config(dados_integracao(entrada))
    with recursos.sessoes.begin() as sessao:
        enfileirar_coleta(sessao, integracao_id, "teste")
        with pytest.raises(ErroOperacao, match="aguardando"):
            enfileirar_coleta(sessao, integracao_id, "teste")
    assert reivindicar(recursos.sessoes, agora()) == 1
    with recursos.sessoes.begin() as sessao:
        enfileirar_coleta(sessao, integracao_id, "teste")
    assert reivindicar(recursos.sessoes, agora()) is None


def test_agenda_vencida_dispara_uma_vez_e_avanca(recursos, entrada, publicar_config):
    publicar_config(dados_integracao(entrada, agendamento={"cron": "0 7 * * *"}))
    prevista = todos(recursos, IntegracaoAgendamento)[0].proxima_execucao
    assert prevista.hour == 10  # 7h em São Paulo
    assert enfileirar_vencidas(recursos.sessoes, prevista - timedelta(minutes=1)) == 0
    dias_depois = prevista + timedelta(days=3, minutes=1)
    assert enfileirar_vencidas(recursos.sessoes, dias_depois) == 1
    assert enfileirar_vencidas(recursos.sessoes, dias_depois) == 0
    assert todos(recursos, IntegracaoAgendamento)[0].proxima_execucao == prevista + timedelta(days=4)


def test_politica_de_ignorar_atraso(recursos, entrada, publicar_config):
    agenda = {"intervalo_minutos": 60, "politica_atraso": "ignorar", "tolerancia_minutos": 5}
    publicar_config(dados_integracao(entrada, agendamento=agenda))
    prevista: datetime = todos(recursos, IntegracaoAgendamento)[0].proxima_execucao
    assert enfileirar_vencidas(recursos.sessoes, prevista + timedelta(minutes=30)) == 0
    assert enfileirar_vencidas(recursos.sessoes, prevista + timedelta(minutes=92)) == 1


def test_outro_arquivo_com_mesmo_nome_tamanho_e_data_nao_se_perde(recursos, entrada, publicar_config):
    origem = dados_integracao(entrada)["origens"][0] | {"apos_captura": "mover", "pasta_processados": "lidos"}
    integracao_id = publicar_config(dados_integracao(entrada, origens=[origem]))
    for linha in (LINHA_A, LINHA_A.replace("T1", "T9"), LINHA_A):
        os.utime(gravar(entrada, "a.csv", CABECALHO, linha), (1_700_000_000, 1_700_000_000))
        coletar(recursos, integracao_id)
        assert not (entrada / "a.csv").exists()
    assert [a.status for a in todos(recursos, IntegracaoArquivo)] == ["PROCESSADO", "PROCESSADO"]


def test_reprocessar_com_csv_ja_baixado_exige_confirmacao(recursos, entrada, publicar_config):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    coletar(recursos, publicar_config(dados_integracao(entrada)))
    with recursos.sessoes.begin() as sessao:
        enfileirar_reprocessamento(sessao, 1, "teste", "antes do download")
        sessao.execute(update(IntegracaoSaida).values(baixada_em=agora()))
    ciclo(recursos)
    assert [s.status for s in todos(recursos, IntegracaoSaida)] == ["AGUARDANDO_IMPORTACAO"]
    with recursos.sessoes() as sessao, pytest.raises(ErroOperacao, match="baixado"):
        enfileirar_reprocessamento(sessao, 1, "teste", "motivo")
    assert reprocessar(recursos, 1, permitir_reimportacao=True).status == "SUCESSO"
    assert [s.status for s in todos(recursos, IntegracaoSaida)] == ["CANCELADA", "AGUARDANDO_IMPORTACAO"]


def test_layout_vencido_nao_ressuscita_a_versao_anterior(recursos, entrada, publicar_config):
    vencido = dados_layout(versao=2, vigencia_inicio="2021-01-01", vigencia_fim="2021-12-31")
    integracao_id = publicar_config(dados_integracao(entrada, [dados_layout(), vencido]))
    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    coletar(recursos, integracao_id)
    assert "LAYOUT_NAO_IDENTIFICADO" in todos(recursos, IntegracaoArquivo)[0].mensagem


def test_agenda_com_defeito_nao_para_os_outros_clientes(recursos, entrada, publicar_config):
    agenda = {"intervalo_minutos": 5}
    for codigo in ("a", "b"):
        publicar_config(dados_integracao(entrada, codigo=codigo, agendamento=agenda))
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoAgendamento).values(proxima_execucao=datetime(2026, 1, 1)))
        sessao.execute(
            update(IntegracaoAgendamento).where(IntegracaoAgendamento.id == 1).values(parametros_json="{}")
        )
    ciclo(recursos)
    assert [(e.integracao_id, e.status) for e in todos(recursos, IntegracaoExecucao)] == [(2, "SUCESSO")]
