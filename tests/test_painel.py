from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select

from conftest import CABECALHO, LINHA_A, LINHA_INVALIDA, dados_integracao, dados_layout, gravar
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.fila import enfileirar_coleta
from integracao_titulos.modelos import IntegracaoExecucao, IntegracaoHistorico, IntegracaoSaida, Perfil
from integracao_titulos.servico import ciclo
from integracao_titulos.usuarios import desativar_usuario, salvar_usuario
from integracao_titulos.web.app import criar_app

SENHA = "senha-de-teste-longa"
ORIGEM = {"origin": "http://testserver"}


@pytest.fixture
def cliente(recursos, entrada, publicar_config):
    gravar(entrada, "a.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
    integracao_id = publicar_config(dados_integracao(entrada, nome="<b>Piloto</b>"))
    with recursos.sessoes.begin() as sessao:
        enfileirar_coleta(sessao, integracao_id, "teste")
        salvar_usuario(sessao, "Operadora", SENHA, Perfil.OPERADOR)
        salvar_usuario(sessao, "leitor", SENHA, Perfil.CONSULTA)
    ciclo(recursos)
    with TestClient(criar_app(recursos), headers=ORIGEM, follow_redirects=False) as c:
        yield c


def entrar(cliente, login="operadora"):
    resposta = cliente.post("/login", data={"login": login, "senha": SENHA})
    assert resposta.status_code == 303


@pytest.mark.parametrize("rota", ["/", "/arquivos", "/arquivos/1", "/saidas", "/saidas/1/csv", "/testar"])
def test_sem_login_redireciona(cliente, rota):
    resposta = cliente.get(rota)
    assert (resposta.status_code, resposta.headers["location"]) == (303, "/login")


def test_paginas_abrem_com_html_escapado_e_cabecalhos_de_seguranca(cliente):
    entrar(cliente)
    for rota in (
        "/",
        "/execucoes/1",
        "/arquivos",
        "/arquivos?status=PROCESSADO",
        "/arquivos/1",
        "/saidas",
        "/testar",
    ):
        resposta = cliente.get(rota)
        assert resposta.status_code == 200, rota
        assert "<b>Piloto" not in resposta.text
        assert "frame-ancestors 'none'" in resposta.headers["content-security-policy"]
    assert cliente.get("/arquivos/999").status_code == 404


def test_perfil_de_consulta_nao_opera_nem_baixa_dados(cliente):
    entrar(cliente, "leitor")
    assert cliente.get("/arquivos/1").status_code == 200
    assert cliente.get("/saidas/1/csv").status_code == 403
    assert cliente.get("/testar").status_code == 403
    assert cliente.post("/integracoes/1/executar").status_code == 403
    assert cliente.post("/arquivos/1/reprocessar", data={"motivo": "x"}).status_code == 403
    assert cliente.post("/saidas/1/status", data={"resultado": "IMPORTADA"}).status_code == 403


def test_requisicao_de_outra_origem_e_recusada(cliente):
    entrar(cliente)
    resposta = cliente.post("/integracoes/1/executar", headers={"origin": "http://malicioso.example"})
    assert resposta.status_code == 403
    assert cliente.post("/integracoes/1/executar", headers={"origin": "null"}).status_code == 403


def test_usuario_desativado_perde_o_acesso_na_hora(cliente, recursos):
    entrar(cliente)
    with recursos.sessoes.begin() as sessao:
        desativar_usuario(sessao, "operadora")
    assert cliente.get("/").status_code == 303


def test_login_bloqueia_apos_falhas(cliente):
    for _ in range(5):
        assert cliente.post("/login", data={"login": "operadora", "senha": "errada"}).status_code == 401
    assert cliente.post("/login", data={"login": "operadora", "senha": SENHA}).status_code == 429


def test_senha_curta_e_recusada(recursos):
    with recursos.sessoes() as sessao, pytest.raises(ErroOperacao, match="12"):
        salvar_usuario(sessao, "x", "curta", Perfil.CONSULTA)


def test_ciclo_operacional_baixar_importar_e_reprocessar(cliente, recursos):
    entrar(cliente)
    csv = cliente.get("/saidas/1/csv")
    assert csv.status_code == 200 and "52998224725" in csv.text
    assert cliente.get("/processamentos/1/rejeicoes").status_code == 200
    assert cliente.get("/processamentos/1/manifesto").json()["contagens"]["rejeitados"] == 1
    assert cliente.get("/processamentos/1/outro").status_code == 404

    assert cliente.post("/saidas/1/status", data={"resultado": "CANCELADA"}).status_code == 422
    assert cliente.post("/saidas/1/status", data={"resultado": "IMPORTADA"}).status_code == 303
    assert cliente.post("/saidas/1/status", data={"resultado": "IMPORTACAO_COM_ERRO"}).status_code == 409

    dados = {"motivo": "correção", "layout_id": ""}
    assert cliente.post("/arquivos/1/reprocessar", data=dados).status_code == 409
    assert "já foi importado" in cliente.get("/arquivos/1").text
    aceito = cliente.post("/arquivos/1/reprocessar", data=dados | {"confirmar_reimportacao": "true"})
    assert (aceito.status_code, aceito.headers["location"]) == (303, "/execucoes/2")
    with recursos.sessoes() as sessao:
        assert sessao.get_one(IntegracaoExecucao, 2).solicitado_por == "operadora"
        eventos = set(sessao.scalars(select(IntegracaoHistorico.evento)))
    assert {"CSV_BAIXADO", "IMPORTACAO_INFORMADA", "REPROCESSAMENTO_SOLICITADO"} <= eventos


def test_saida_cancelada_nao_pode_ser_baixada(cliente, recursos):
    entrar(cliente)
    cliente.post("/arquivos/1/reprocessar", data={"motivo": "x"})
    ciclo(recursos)
    assert cliente.get("/saidas/1/csv").status_code == 409
    assert cliente.get("/saidas/2/csv").status_code == 200


def test_testar_arquivo_mostra_previa_sem_gravar(cliente, recursos):
    entrar(cliente)
    conteudo = "\n".join([CABECALHO, LINHA_A, LINHA_INVALIDA]).encode()
    resposta = cliente.post("/testar", data={"layout_id": "1"}, files={"arquivo": ("qualquer.csv", conteudo)})
    assert resposta.status_code == 200
    assert "52998224725" in resposta.text and "Valor monetário inválido" in resposta.text
    incompativel = cliente.post("/testar", data={"layout_id": "1"}, files={"arquivo": ("x.csv", b"A;B")})
    assert incompativel.status_code == 409
    with recursos.sessoes() as sessao:
        assert len(sessao.scalars(select(IntegracaoSaida)).all()) == 1


def test_limite_de_tentativas_vale_para_pedidos_simultaneos(cliente):
    def tentar(_):
        return cliente.post("/login", data={"login": "operadora", "senha": "errada"}).status_code

    with ThreadPoolExecutor(12) as grupo:
        codigos = list(grupo.map(tentar, range(12)))
    assert sorted(codigos) == [401] * 5 + [429] * 7


def test_sair_e_trocar_senha_invalidam_o_cookie(cliente, recursos):
    entrar(cliente)
    cookie = cliente.cookies["session"]
    cliente.post("/sair")
    cliente.cookies.set("session", cookie)
    assert cliente.get("/").status_code == 303

    cliente.cookies.clear()
    entrar(cliente)
    assert cliente.get("/").status_code == 200
    with recursos.sessoes.begin() as sessao:
        salvar_usuario(sessao, "operadora", SENHA + "-nova", Perfil.OPERADOR)
    assert cliente.get("/").status_code == 303


def test_envio_grande_e_recusado_antes_da_leitura(cliente, recursos):
    arquivo = {"arquivo": ("x.csv", b"x" * 200_000)}
    assert cliente.post("/testar", data={"layout_id": "1"}, files=arquivo).status_code == 413
    entrar(cliente)
    assert cliente.post("/testar", data={"layout_id": "1"}, files=arquivo).status_code == 409
    assert cliente.post("/testar", content=iter([b"x"])).status_code == 411


def test_testar_planilha_xlsx(cliente, recursos, publicar_config, entrada):
    colunas = CABECALHO.split(";")
    leitura = {"formato": "xlsx", "cabecalho": True, "colunas": colunas}
    layout = dados_layout(nome="planilha", leitura=leitura)
    publicar_config(dados_integracao(entrada, [layout], codigo="outra"))
    livro, conteudo = Workbook(), BytesIO()
    livro.active.append(colunas)
    livro.active.append(["Ana", "529.982.247-25", "T1", 10.5, date(2027, 1, 10)])
    livro.save(conteudo)
    entrar(cliente)
    arquivo = {"arquivo": ("x.xlsx", conteudo.getvalue())}
    resposta = cliente.post("/testar", data={"layout_id": "2"}, files=arquivo)
    assert resposta.status_code == 200 and "2027-01-10" in resposta.text
