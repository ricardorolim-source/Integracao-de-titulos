"""Refazer um batimento que já pode ter sido importado: só com confirmação, ou nem assim."""

import json
import re
import shutil
import threading
from types import SimpleNamespace

import pytest

from integracao_titulos import cli
from integracao_titulos.batimento import fila, rotina
from integracao_titulos.batimento.entrega import exigir_que_possa_refazer
from integracao_titulos.batimento.parametros import RegrasBatimento
from integracao_titulos.batimento.rotina import Opcoes
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.modelos import IntegracaoBatimento, IntegracaoHistorico, IntegracaoRegrasBatimento
from integracao_titulos.servico import ciclo
from test_batimento import (  # noqa: F401 - as fixtures são usadas pelo nome
    CLIENTE,
    DIA,
    do_cliente,
    entrar,
    navegador,
    pastas,
    recursos,
    regras_da_vic,
)

PEDIDO = {"cliente": CLIENTE, "dia": DIA.isoformat()}
REFAZER = PEDIDO | {"refazer": "true"}
CONFIRMADO = REFAZER | {"permitir_reimportacao": "true"}


@pytest.fixture
def feito(recursos, navegador):  # noqa: F811
    entrar(navegador)
    assert navegador.post("/batimento", data=PEDIDO).status_code == 303
    assert ciclo(recursos) == 1
    return navegador


def obter(recursos, numero=1):  # noqa: F811
    with recursos.sessoes() as sessao:
        return sessao.get(IntegracaoBatimento, numero)


def posicao(recursos, trecho, numero=1):  # noqa: F811
    arquivos = json.loads(obter(recursos, numero).resumo_json)["arquivos"]
    return next(i for i, a in enumerate(arquivos) if trecho in a["caminho"])


def baixar(navegador, recursos, trecho, numero=1):  # noqa: F811
    endereco = f"/batimento/{numero}/arquivos/{posicao(recursos, trecho, numero)}"
    assert navegador.get(endereco).status_code == 200


def informar(navegador, resultado, numero=1):  # noqa: F811
    """Como a tela aberta agora: leva junto o último download que ela mostrou."""
    visto = re.search(r'name="baixado_em" value="(.*?)"', navegador.get(f"/batimento/{numero}").text)
    dados = {"resultado": resultado, "baixado_em": visto[1] if visto else ""}
    return navegador.post(f"/batimento/{numero}/importacao", data=dados)


def mudar_regra(recursos, valor):  # noqa: F811
    with recursos.sessoes.begin() as sessao:
        for registro in sessao.query(IntegracaoRegrasBatimento):
            conteudo = json.loads(registro.conteudo_json)
            conteudo["limites"]["refazer_entregue"] = valor
            registro.conteudo_json = json.dumps(conteudo)


def test_sem_baixar_refaz_como_antes(feito, recursos):  # noqa: F811
    baixar(feito, recursos, "max_tratada")  # é de conferência: não vai para o MAX
    assert obter(recursos).baixado_em is None
    assert feito.post("/batimento", data=REFAZER).status_code == 303


def test_baixado_so_refaz_com_confirmacao(feito, recursos):  # noqa: F811
    baixar(feito, recursos, "inclusao/")
    recusado = feito.post("/batimento", data=REFAZER)
    assert recusado.status_code == 409 and "já teve arquivo baixado" in recusado.text
    assert obter(recursos, 2) is None
    assert feito.post("/batimento", data=CONFIRMADO).status_code == 303
    ciclo(recursos)
    assert obter(recursos, 2).resumo_json
    assert "nº 1" in feito.get("/batimento/2").text  # o aviso fica à vista de quem vai importar
    with recursos.sessoes() as sessao:
        evento = sessao.query(IntegracaoHistorico).filter_by(evento="BATIMENTO_SOLICITADO").all()[-1]
    assert json.loads(evento.detalhe_json)["permitir_reimportacao"] is True
    # O primeiro continua contando, mesmo que ninguém baixe o segundo.
    assert feito.post("/batimento", data=REFAZER).status_code == 409


def test_pasta_apagada_nao_escapa_da_trava(feito, recursos):  # noqa: F811
    baixar(feito, recursos, "inclusao/")
    shutil.rmtree(do_cliente(recursos).batimento_saida / DIA.isoformat())
    assert feito.post("/batimento", data=PEDIDO).status_code == 409


def test_informar_a_importacao(feito, recursos):  # noqa: F811
    baixar(feito, recursos, "inclusao/")
    assert informar(feito, "OUTRA").status_code == 422
    assert informar(feito, "NAO_IMPORTADA").status_code == 303
    assert feito.post("/batimento", data=REFAZER).status_code == 303  # nada entrou no MAX
    ciclo(recursos)
    baixar(feito, recursos, "inclusao/", 2)
    assert informar(feito, "NAO_IMPORTADA", 2).status_code == 303
    baixar(feito, recursos, "inclusao/", 2)  # baixou de novo: a resposta anterior não vale mais
    assert obter(recursos, 2).importacao is None
    assert informar(feito, "IMPORTADA", 2).status_code == 303
    assert informar(feito, "NAO_IMPORTADA", 2).status_code == 409
    assert "Importado" in feito.get("/batimento/2").text and "Importado" in feito.get("/batimento").text
    assert feito.post("/batimento", data=REFAZER).status_code == 409


def test_importado_sem_baixar_pelo_painel(feito, recursos):  # noqa: F811
    assert informar(feito, "IMPORTADA").status_code == 303  # pegou o arquivo direto da pasta
    assert feito.post("/batimento", data=REFAZER).status_code == 409


def test_quem_so_consulta_nao_informa(feito, recursos):  # noqa: F811
    entrar(feito, "leitor")
    assert informar(feito, "IMPORTADA").status_code == 403
    assert "Já importei" not in feito.get("/batimento/1").text


def test_sem_resultado_nao_ha_o_que_importar(recursos, navegador):  # noqa: F811
    entrar(navegador)
    navegador.post("/batimento", data=PEDIDO)
    assert informar(navegador, "IMPORTADA").status_code == 409
    assert informar(navegador, "IMPORTADA", 9).status_code == 404


def test_regra_do_cliente_pode_impedir_ou_permitir(feito, recursos):  # noqa: F811
    baixar(feito, recursos, "inclusao/")
    mudar_regra(recursos, "impedir")
    recusado = feito.post("/batimento", data=CONFIRMADO)
    assert recusado.status_code == 409 and "não permitem" in recusado.text
    mudar_regra(recursos, "permitir")
    assert feito.post("/batimento", data=REFAZER).status_code == 303
    assert regras_da_vic().limites.refazer_entregue == "confirmar"
    assert "refazer_entregue" in RegrasBatimento.model_fields["limites"].annotation.model_fields


def test_baixado_enquanto_refaz_nao_troca_os_arquivos(feito, recursos, monkeypatch):  # noqa: F811
    assert feito.post("/batimento", data=REFAZER).status_code == 303
    executar = fila.executar_batimento

    def baixar_no_meio(*argumentos, **nomeados):
        baixar(feito, recursos, "inclusao/")
        return executar(*argumentos, **nomeados)

    monkeypatch.setattr(fila, "executar_batimento", baixar_no_meio)
    ciclo(recursos)
    assert "BATIMENTO_ENTREGUE" in obter(recursos, 2).mensagem
    assert not list(do_cliente(recursos).batimento_saida.glob("*_substituida_*"))
    baixar(feito, recursos, "inclusao/")  # o primeiro continua valendo


def test_tela_antiga_nao_apaga_o_download_de_outra_pessoa(feito, recursos):  # noqa: F811
    baixar(feito, recursos, "inclusao/")
    antiga = {"resultado": "NAO_IMPORTADA", "baixado_em": ""}
    assert feito.post("/batimento/1/importacao", data=antiga).status_code == 409
    assert obter(recursos).importacao is None


def test_durante_a_troca_ninguem_baixa(feito, recursos, monkeypatch):  # noqa: F811
    """Baixado entre a conferência e a troca, o arquivo novo sairia registrado no batimento antigo."""
    assert feito.post("/batimento", data=REFAZER).status_code == 303
    publicar, pedidos = rotina._publicar, []
    endereco = f"/batimento/1/arquivos/{posicao(recursos, 'inclusao/')}"

    def baixar_na_troca(*argumentos):
        pedidos.append(threading.Thread(target=lambda: respostas.append(feito.get(endereco).status_code)))
        pedidos[0].start()
        pedidos[0].join(1)
        assert pedidos[0].is_alive()  # espera a troca terminar
        publicar(*argumentos)

    respostas = []
    monkeypatch.setattr(rotina, "_publicar", baixar_na_troca)
    ciclo(recursos)
    pedidos[0].join(30)
    assert respostas == [409] and obter(recursos).baixado_em is None
    assert obter(recursos, 2).status in ("SUCESSO", "SUCESSO_COM_REJEICOES")


def test_dado_por_interrompido_nao_troca_os_arquivos(feito, recursos, monkeypatch):  # noqa: F811
    assert feito.post("/batimento", data=REFAZER).status_code == 303
    gerar = rotina._gerar

    def encerrar_no_fim(*argumentos):
        resultado = gerar(*argumentos)
        with recursos.sessoes.begin() as sessao:
            sessao.get(IntegracaoBatimento, 2).status = "ERRO"
        return resultado

    monkeypatch.setattr(rotina, "_gerar", encerrar_no_fim)
    ciclo(recursos)
    assert obter(recursos, 2).resumo_json is None
    assert not list(do_cliente(recursos).batimento_saida.glob("*_substituida_*"))


def test_queda_depois_da_troca_deixa_o_resultado_registrado(feito, recursos, monkeypatch):  # noqa: F811
    assert feito.post("/batimento", data=REFAZER).status_code == 303
    atualizar = fila._atualizar
    monkeypatch.setattr(fila, "_atualizar", lambda *a, **v: True if "status" in v else atualizar(*a, **v))
    ciclo(recursos)
    assert obter(recursos, 2).status == "EXECUTANDO" and obter(recursos, 2).resumo_json
    baixar(feito, recursos, "inclusao/", 2)


def test_o_importado_aparece_antes_do_so_baixado(feito, recursos):  # noqa: F811
    baixar(feito, recursos, "inclusao/")
    assert "Se nada foi importado" in feito.post("/batimento", data=REFAZER).text
    assert informar(feito, "IMPORTADA").status_code == 303
    assert feito.post("/batimento", data=CONFIRMADO).status_code == 303
    ciclo(recursos)
    baixar(feito, recursos, "inclusao/", 2)
    recusado = feito.post("/batimento", data=REFAZER).text
    assert "nº 1" in recusado and "já foi importado" in recusado and "Se nada" not in recusado


def test_pela_linha_de_comando_tambem_conta(recursos, navegador, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cli, "_recursos", lambda _ambiente: recursos)

    def rodar(**opcoes):
        valores = dict.fromkeys(
            (
                "confirmar_data",
                "autorizar_inclusao",
                "autorizar_devolucao",
                "refazer",
                "permitir_reimportacao",
            ),
            False,
        )
        cli._batimento(SimpleNamespace(codigo=CLIENTE, data=DIA, **valores | opcoes), recursos.ambiente)

    rodar()
    entrar(navegador)
    assert obter(recursos).status in ("SUCESSO", "SUCESSO_COM_REJEICOES")
    assert informar(navegador, "IMPORTADA").status_code == 303
    with pytest.raises(ErroOperacao, match="já foi importado"):
        rodar(refazer=True)
    rodar(refazer=True, permitir_reimportacao=True)
    assert obter(recursos, 2).resumo_json


def test_outro_dia_e_outro_cliente_nao_contam(feito, recursos):  # noqa: F811
    baixar(feito, recursos, "inclusao/")
    with recursos.sessoes() as sessao:
        exigir_que_possa_refazer(sessao, 1, DIA.replace(day=22), "confirmar", False)
        exigir_que_possa_refazer(sessao, 99, DIA, "confirmar", False)
        with pytest.raises(ErroOperacao, match="baixado"):
            exigir_que_possa_refazer(sessao, 1, DIA, "confirmar", False)
    assert Opcoes().permitir_reimportacao is False
