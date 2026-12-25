"""Acompanhamento: etapas registradas, diagnóstico de parada e telas."""

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, update

from conftest import CABECALHO, LINHA_A, LINHA_B, LINHA_INVALIDA, dados_integracao, gravar
from integracao_titulos import fila, processamento
from integracao_titulos.ambiente import Ambiente
from integracao_titulos.andamento import anotar, diagnosticar, formatar_duracao
from integracao_titulos.execucoes import cancelar, excluir
from integracao_titulos.fila import enfileirar_coleta, reivindicar
from integracao_titulos.modelos import IntegracaoExecucao, IntegracaoExecucaoEtapa, Perfil, agora
from integracao_titulos.servico import ciclo
from integracao_titulos.usuarios import salvar_usuario
from integracao_titulos.web.app import criar_app

SENHA = "senha-de-teste-longa"


def enfileirar(recursos, integracao_id=1):
    with recursos.sessoes.begin() as sessao:
        return enfileirar_coleta(sessao, integracao_id, "teste").id


def etapas(recursos):
    with recursos.sessoes() as sessao:
        consulta = select(IntegracaoExecucaoEtapa).order_by(IntegracaoExecucaoEtapa.id)
        return [(e.nivel, e.mensagem) for e in sessao.scalars(consulta)]


def diagnostico(recursos, execucao_id=1, **depois):
    with recursos.sessoes() as sessao:
        execucao = sessao.get_one(IntegracaoExecucao, execucao_id)
        return diagnosticar(sessao, execucao, recursos.ambiente, agora() + timedelta(**depois))


@pytest.fixture
def piloto(recursos, entrada, publicar_config):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
    publicar_config(dados_integracao(entrada))
    return recursos


@pytest.fixture
def navegador(piloto):
    with piloto.sessoes.begin() as sessao:
        salvar_usuario(sessao, "leitor", SENHA, Perfil.CONSULTA)
    with TestClient(criar_app(piloto), headers={"origin": "http://testserver"}) as cliente:
        cliente.post("/login", data={"login": "leitor", "senha": SENHA})
        yield cliente


def test_etapas_contam_a_execucao_do_inicio_ao_fim(piloto):
    enfileirar(piloto)
    ciclo(piloto)
    assert etapas(piloto) == [
        ("INFORMACAO", "Execução iniciada."),
        ("INFORMACAO", "Origem pasta: procurando arquivos."),
        ("INFORMACAO", "Origem pasta: 1 arquivo(s) encontrado(s), 1 para verificar."),
        ("INFORMACAO", "Baixando a.csv."),
        ("INFORMACAO", "a.csv: recebido."),
        ("INFORMACAO", "1 arquivo(s) para processar."),
        ("INFORMACAO", "a.csv: lendo o arquivo e identificando o layout."),
        ("INFORMACAO", "a.csv: conferindo 2 linha(s) com o layout padrao v1."),
        ("INFORMACAO", "a.csv: gravando o resultado."),
        ("AVISO", "a.csv: CSV gerado com 1 de 2 linha(s); 1 rejeitada(s) e 0 descartada(s)."),
        ("INFORMACAO", "Execução concluída."),
    ]


def test_etapas_mostram_duplicado_rejeitado_e_nada_novo(piloto, entrada):
    enfileirar(piloto)
    ciclo(piloto)
    gravar(entrada, "copia.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
    gravar(entrada, "ruim.csv", "A;B", "1;2")
    enfileirar(piloto)
    ciclo(piloto)
    textos = "\n".join(f"{nivel} {mensagem}" for nivel, mensagem in etapas(piloto))
    assert "copia.csv: mesmo conteúdo do arquivo nº 1; não será processado." in textos
    assert "AVISO ruim.csv: [LAYOUT_INCOMPATIVEL]" in textos
    enfileirar(piloto)
    ciclo(piloto)
    assert ("INFORMACAO", "Nenhum arquivo para processar.") in etapas(piloto)


def test_falha_da_origem_aparece_como_erro(recursos, entrada, publicar_config):
    publicar_config(dados_integracao(entrada / "nao-existe"))
    enfileirar(recursos)
    ciclo(recursos)
    erros = [mensagem for nivel, mensagem in etapas(recursos) if nivel == "ERRO"]
    assert "DIRETORIO_INDISPONIVEL" in erros[0]
    assert erros[1:] == ["Execução encerrada com erro."]


def test_falha_ao_anotar_nao_interrompe_a_execucao(piloto):
    with piloto.sessoes() as sessao:
        IntegracaoExecucaoEtapa.__table__.drop(sessao.get_bind())
    enfileirar(piloto)
    ciclo(piloto)
    with piloto.sessoes() as sessao:
        assert sessao.get_one(IntegracaoExecucao, 1).status == "SUCESSO_COM_REJEICOES"


def test_cancelar_registra_a_etapa_e_excluir_apaga_todas(piloto, monkeypatch):
    original = processamento.avaliar

    def avaliar(*argumentos):
        with piloto.sessoes.begin() as sessao:
            cancelar(sessao, 1, "ana")
        return original(*argumentos)

    monkeypatch.setattr(processamento, "avaliar", avaliar)
    enfileirar(piloto)
    ciclo(piloto)
    textos = [mensagem for _, mensagem in etapas(piloto)]
    assert "Cancelamento pedido por ana." in textos and textos[-1] == "Trabalho interrompido."
    excluir(piloto, 1, "ana")
    assert etapas(piloto) == []


# --- Diagnóstico ---


def test_na_fila_avisa_quando_o_agendador_parece_desligado(piloto):
    enfileirar(piloto)
    assert diagnostico(piloto).saude == "NORMAL"
    parado = diagnostico(piloto, minutes=5)
    assert parado.saude == "PARADA" and "agendador parece desligado" in parado.texto


def test_na_fila_atras_de_outra_execucao_e_normal(piloto, entrada, publicar_config):
    publicar_config(dados_integracao(entrada, codigo="outro"))
    enfileirar(piloto)
    reivindicar(piloto.sessoes, agora())
    enfileirar(piloto, 2)
    with piloto.sessoes.begin() as sessao:
        sessao.execute(
            update(IntegracaoExecucao)
            .where(IntegracaoExecucao.id == 2)
            .values(criado_em=agora() - timedelta(hours=1))
        )
    esperando = diagnostico(piloto, 2)
    assert esperando.saude == "NORMAL" and "depois da execução 1" in esperando.texto
    # Se a que está na frente parou de dar sinal, quem espera também está parado.
    assert diagnostico(piloto, 2, minutes=5).saude == "PARADA"


def test_trabalhando_sem_sinal_e_etapa_demorada(piloto):
    enfileirar(piloto)
    reivindicar(piloto.sessoes, agora())
    anotar(piloto.sessoes, 1, "Baixando a.csv.")
    atual = diagnostico(piloto, seconds=20)
    assert (atual.saude, atual.etapa) == ("NORMAL", "Baixando a.csv.")
    assert "Nesta etapa há 2" in atual.texto
    sem_sinal = diagnostico(piloto, minutes=3)
    assert sem_sinal.saude == "PARADA" and "Sem sinal do agendador há 3 min" in sem_sinal.texto
    with piloto.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoExecucao).values(batimento_em=agora() + timedelta(minutes=15)))
    demorada = diagnostico(piloto, minutes=15)
    assert demorada.saude == "ATENCAO" and "mesma etapa há 15 min" in demorada.texto


def test_execucao_terminada_nao_tem_diagnostico(piloto):
    enfileirar(piloto)
    ciclo(piloto)
    assert diagnostico(piloto) is None


@pytest.mark.parametrize(
    ("segundos", "texto"), [(-3, "0 s"), (59, "59 s"), (60, "1 min"), (3599, "59 min"), (7500, "2 h 5 min")]
)
def test_formatar_duracao(segundos, texto):
    assert formatar_duracao(segundos) == texto


# --- Limite de execuções simultâneas ---


def com_limite(recursos, limite):
    return replace(
        recursos, ambiente=recursos.ambiente.model_copy(update={"max_execucoes_simultaneas": limite})
    )


@pytest.fixture
def tres_na_fila(piloto, entrada, publicar_config):
    for codigo in ("outro", "terceiro"):
        publicar_config(dados_integracao(entrada, codigo=codigo))
    for integracao_id in (1, 2, 3):
        enfileirar(piloto, integracao_id)
    return piloto


def mudar(recursos, execucao_id, **valores):
    with recursos.sessoes.begin() as sessao:
        sessao.execute(
            update(IntegracaoExecucao).where(IntegracaoExecucao.id == execucao_id).values(**valores)
        )


@pytest.mark.parametrize(
    ("limite", "iniciadas"), [(0, [1, 2, 3, None]), (1, [1, None]), (2, [1, 2, None]), (9, [1, 2, 3, None])]
)
def test_limite_vale_para_todos_os_agendadores(tres_na_fila, limite, iniciadas):
    assert [reivindicar(tres_na_fila.sessoes, agora(), limite) for _ in iniciadas] == iniciadas


def test_vaga_so_abre_quando_o_trabalho_para_de_fato(tres_na_fila):
    sessoes = tres_na_fila.sessoes
    assert reivindicar(sessoes, agora(), 1) == 1
    # Cancelada, mas ainda usando memória até quem processa perceber.
    mudar(tres_na_fila, 1, status="CANCELADA")
    assert reivindicar(sessoes, agora(), 1) is None
    mudar(tres_na_fila, 1, batimento_em=None)
    assert reivindicar(sessoes, agora(), 1) == 2


def test_cancelada_por_processo_que_morreu_nao_prende_a_vaga(tres_na_fila):
    assert reivindicar(tres_na_fila.sessoes, agora(), 1, 5) == 1
    mudar(tres_na_fila, 1, status="CANCELADA", batimento_em=agora() - timedelta(minutes=6))
    assert reivindicar(tres_na_fila.sessoes, agora(), 1, 5) == 2


def test_ciclo_respeita_o_limite_do_ambiente(tres_na_fila):
    assert reivindicar(tres_na_fila.sessoes, agora()) == 1  # outro agendador trabalhando
    assert ciclo(com_limite(tres_na_fila, 1)) == 0
    assert ciclo(com_limite(tres_na_fila, 2)) == 2


def test_so_um_agendador_por_vez_conta_as_vagas(tres_na_fila):
    """Sem a trava, o segundo contaria antes de o primeiro gravar, e os dois ocupariam a mesma vaga."""
    contou = threading.Event()

    def segundo():
        with tres_na_fila.sessoes.begin() as sessao:
            fila._travar_vagas(sessao)
            ha_vaga = fila._ha_vaga(sessao, agora(), 1, 5)
            contou.set()
            return ha_vaga

    with ThreadPoolExecutor(1) as fio:
        with tres_na_fila.sessoes.begin() as sessao:
            fila._travar_vagas(sessao)
            assert fila._ha_vaga(sessao, agora(), 1, 5)
            resposta = fio.submit(segundo)
            assert not contou.wait(timeout=0.5)
            sessao.execute(
                update(IntegracaoExecucao)
                .where(IntegracaoExecucao.id == 1)
                .values(status="EXECUTANDO", batimento_em=agora())
            )
        assert resposta.result(timeout=10) is False


@pytest.mark.parametrize(("retorno", "travou"), [(0, True), (1, True), (-1, False), (-3, False)])
def test_sql_server_usa_trava_propria(retorno, travou):
    comandos = []

    def executar(comando):
        comandos.append(str(comando))
        return SimpleNamespace(scalar_one=lambda: retorno)

    motor = SimpleNamespace(dialect=SimpleNamespace(name="mssql"))
    assert fila._travar_vagas(SimpleNamespace(get_bind=lambda: motor, execute=executar)) is travou
    assert len(comandos) == 1 and "sp_getapplock" in comandos[0]


def test_vaga_presa_por_execucao_sem_sinal_e_explicada(tres_na_fila):
    limitado = com_limite(tres_na_fila, 1)
    reivindicar(tres_na_fila.sessoes, agora(), 1)
    presa = diagnostico(limitado, 2, minutes=3)
    assert presa.saude == "PARADA" and "a vaga é liberada após 5 min" in presa.texto


def test_espera_por_cancelada_que_ainda_trabalha_e_explicada(tres_na_fila):
    reivindicar(tres_na_fila.sessoes, agora(), 1)
    mudar(tres_na_fila, 1, status="CANCELADA")
    esperando = diagnostico(com_limite(tres_na_fila, 1), 2)
    assert esperando.saude == "NORMAL" and "limite de 1" in esperando.texto


def test_espera_por_causa_do_limite_e_explicada(tres_na_fila):
    limitado = com_limite(tres_na_fila, 1)
    reivindicar(tres_na_fila.sessoes, agora(), 1)
    texto = diagnostico(limitado, 2).texto
    assert "limite de 1 execução(ões) ao mesmo tempo" in texto
    assert "limite" not in diagnostico(com_limite(tres_na_fila, 2), 2).texto


def test_limite_negativo_e_recusado():
    with pytest.raises(ValidationError):
        Ambiente(_env_file=None, max_execucoes_simultaneas=-1)


# --- Telas ---


def test_telas_acompanham_enquanto_esta_ativa_e_param_de_atualizar_no_fim(piloto, navegador, entrada):
    gravar(entrada, "b.csv", CABECALHO, LINHA_B)
    enfileirar(piloto)
    for rota in ("/", "/execucoes/1"):
        tela = navegador.get(rota).text
        assert 'http-equiv="refresh"' in tela and "Na fila há" in tela
    reivindicar(piloto.sessoes, agora())
    anotar(piloto.sessoes, 1, "Baixando <b>a.csv</b>.")
    for rota in ("/", "/execucoes/1"):
        assert "Baixando &lt;b&gt;a.csv" in navegador.get(rota).text
    with piloto.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoExecucao).values(status="AGUARDANDO"))
    ciclo(piloto)
    fim = navegador.get("/execucoes/1").text
    assert 'http-equiv="refresh"' not in fim
    assert fim.index("Execução concluída.") < fim.index("Execução iniciada.")
    assert 'http-equiv="refresh"' not in navegador.get("/").text


def test_painel_resume_a_execucao_parada(piloto, navegador):
    enfileirar(piloto)
    reivindicar(piloto.sessoes, agora() - timedelta(minutes=4))
    anotar(piloto.sessoes, 1, "Baixando a.csv.")
    with piloto.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoExecucaoEtapa).values(ocorrido_em=agora() - timedelta(minutes=4)))
    assert "Parece parada. Abra para ver." in navegador.get("/").text
    assert "Sem sinal do agendador há 4 min" in navegador.get("/execucoes/1").text
