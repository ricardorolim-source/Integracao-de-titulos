"""Filtro e ordenação das tabelas do Painel."""

import re
from datetime import datetime
from html import unescape
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.dialects import mssql

from conftest import CABECALHO, LINHA_A, LINHA_B, dados_integracao, gravar
from integracao_titulos.fila import enfileirar_coleta
from integracao_titulos.modelos import (
    IntegracaoAgendamento,
    IntegracaoCliente,
    IntegracaoDestino,
    IntegracaoExecucao,
    IntegracaoOrigem,
    IntegracaoUsuario,
    Perfil,
)
from integracao_titulos.servico import ciclo
from integracao_titulos.usuarios import salvar_usuario
from integracao_titulos.web import cadastros, consultas, listagem
from integracao_titulos.web import painel as modulo_painel
from integracao_titulos.web.app import criar_app

SENHA = "senha-de-teste-longa"
EXECUCOES = [  # cliente, tipo, situação, solicitante, criada e fim em UTC
    (1, "MANUAL", "SUCESSO", "ana", datetime(2026, 12, 10, 12), datetime(2026, 12, 10, 13)),
    (2, "AGENDADA", "ERRO", "agendador", datetime(2026, 12, 11, 2, 30), datetime(2026, 12, 12, 12)),
    (1, "REPROCESSAMENTO", "CANCELADA", "Bia", datetime(2026, 12, 9, 12), datetime(2026, 12, 9, 13)),
    (3, "MANUAL", "AGUARDANDO", "ana", datetime(2026, 12, 12, 12), None),
]


@pytest.fixture
def navegador(recursos, entrada, publicar_config):
    for codigo, nome, pessoas in (("a", "JOÃO Lima", 30), ("b", "Beta 100%", 4), ("c", "Casa [Sul]", 200)):
        publicar_config(dados_integracao(entrada, codigo=codigo, nome=nome, pessoas_id=pessoas))
    with recursos.sessoes.begin() as sessao:
        salvar_usuario(sessao, "leitor", SENHA, Perfil.CONSULTA)
        for cliente_id, dia, ativo in ((1, 20, True), (2, 18, True), (3, 1, False)):
            sessao.add(
                IntegracaoAgendamento(
                    integracao_id=cliente_id,
                    parametros_json="{}",
                    proxima_execucao=datetime(2027, 1, dia),
                    ativo=ativo,
                )
            )
        sessao.execute(
            update(IntegracaoDestino).where(IntegracaoDestino.integracao_id == 2).values(homologado=True)
        )
        for cliente_id, tipo, status, quem, criada, fim in EXECUCOES:
            sessao.add(
                IntegracaoExecucao(
                    integracao_id=cliente_id,
                    tipo=tipo,
                    status=status,
                    solicitado_por=quem,
                    criado_em=criada,
                    fim_em=fim,
                )
            )
            sessao.flush()
    with TestClient(criar_app(recursos), headers={"origin": "http://testserver"}) as cliente:
        cliente.post("/login", data={"login": "leitor", "senha": SENHA})
        yield cliente


def abrir(navegador, **parametros):
    resposta = navegador.get("/", params=parametros)
    assert resposta.status_code == 200, resposta.text
    return resposta.text


def execucoes(tela):
    return [int(n) for n in re.findall(r'<td class="num"><a href="/execucoes/(\d+)">', tela)]


def integracoes(tela):
    """Pessoas_ID de cada linha, na ordem exibida."""
    return [int(n) for n in re.findall(r'<td class="num">(\d+)</td>', tela)]


FILTROS_EXECUCOES = [
    ({}, [4, 3, 2, 1]),
    ({"e_numero": "2"}, [2]),
    ({"e_nome": "JOÃO Lima"}, [3, 1]),
    ({"e_nome": "Beta 100%"}, [2]),
    ({"e_nome": "%"}, []),  # a lista procura o valor exato
    ({"e_nome": "Casa [Sul]"}, [4]),
    ({"e_tipo": "MANUAL"}, [4, 1]),
    ({"e_situacao": "ERRO"}, [2]),
    ({"e_solicitante": "Bia"}, [3]),
    # 02:30 UTC do dia 11 ainda é dia 10 em São Paulo.
    ({"e_criada_de": "2026-12-10", "e_criada_ate": "2026-12-10"}, [2, 1]),
    ({"e_criada_de": "2026-12-11"}, [4]),
    ({"e_fim_de": "2026-12-10"}, [2, 1]),
    ({"e_fim_ate": "2026-12-09"}, [3]),
    ({"e_tipo": "MANUAL", "e_solicitante": "ana", "e_situacao": "SUCESSO"}, [1]),
    ({"e_numero": " ", "e_tipo": ""}, [4, 3, 2, 1]),
]


def test_filtra_execucoes(navegador):
    for filtro, esperadas in FILTROS_EXECUCOES:
        tela = abrir(navegador, **filtro)
        assert execucoes(tela) == esperadas, filtro
        assert len(integracoes(tela)) == 3  # a outra tabela não muda


ORDENS_EXECUCOES = [
    ("numero", [1, 2, 3, 4]),
    ("nome", [2, 4, 3, 1]),
    ("tipo", [2, 4, 1, 3]),
    ("situacao", [4, 3, 2, 1]),
    ("criada", [3, 1, 2, 4]),
    ("-criada", [4, 2, 1, 3]),
    ("fim", [3, 1, 2, 4]),
    ("-fim", [2, 1, 3, 4]),  # sem fim fica sempre por último
    ("-solicitante", [3, 4, 1, 2]),
]


def test_ordena_execucoes(navegador):
    for ordem, esperadas in ORDENS_EXECUCOES:
        assert execucoes(abrir(navegador, e_ordem=ordem)) == esperadas, ordem


CASOS_INTEGRACOES = [
    ({}, [4, 200, 30]),
    ({"i_nome": "JOÃO Lima"}, [30]),
    ({"i_pessoas": "4"}, [4]),
    ({"i_proxima": "agendada"}, [4, 30]),
    ({"i_proxima": "manual"}, [200]),
    ({"i_contrato": "sim"}, [4]),
    ({"i_contrato": "nao"}, [200, 30]),
    ({"i_ordem": "-nome"}, [30, 200, 4]),
    ({"i_ordem": "pessoas"}, [4, 30, 200]),
    ({"i_ordem": "proxima"}, [4, 30, 200]),
    ({"i_ordem": "-proxima"}, [30, 4, 200]),
    ({"i_ordem": "contrato"}, [4, 200, 30]),
    ({"i_ordem": "-contrato"}, [200, 30, 4]),
]


def test_filtra_e_ordena_integracoes(navegador):
    for parametros, esperadas in CASOS_INTEGRACOES:
        tela = abrir(navegador, **parametros)
        assert integracoes(tela) == esperadas, parametros
        assert len(execucoes(tela)) == 4


def test_integracao_inativa_conta_como_somente_manual(navegador, recursos):
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoCliente).where(IntegracaoCliente.id == 1).values(ativo=False))
    assert integracoes(abrir(navegador, i_proxima="manual")) == [200, 30]


ENDERECOS_INVALIDOS = [
    {"e_numero": "abc"},
    {"e_numero": "9999999999"},
    {"e_numero": "²"},
    {"i_pessoas": "-1"},
    {"e_tipo": "OUTRO"},
    {"e_criada_de": "31/12/2026"},
    {"e_criada_ate": "9999-12-31"},
    {"e_nome": "x" * 4001},
    {"e_ordem": "senha"},
    {"i_ordem": "--nome"},
    {"i_nome": "\0zzz"},
]


def test_endereco_adulterado_recebe_mensagem(navegador):
    for parametros in ENDERECOS_INVALIDOS:
        resposta = navegador.get("/", params=parametros)
        assert resposta.status_code == 422 and "inválid" in resposta.text, parametros


def test_cada_tabela_preserva_a_escolha_da_outra(navegador):
    tela = abrir(navegador, i_ordem="-nome", e_tipo="MANUAL", e_ordem="fim", abrir="execucoes")
    assert '<input type="hidden" name="i_ordem" value="-nome">' in tela
    assert '<input type="hidden" name="e_ordem" value="fim">' in tela
    assert '<option value="MANUAL" selected>' in tela
    # Ordenar as integrações mantém o filtro das execuções; clicar de novo inverte.
    assert 'href="/?e_tipo=MANUAL&amp;e_ordem=fim&amp;i_ordem=nome#integracoes"' in tela
    assert "e_ordem=-fim&amp;abrir=execucoes#execucoes" in tela
    assert 'aria-sort="ascending"' in tela and 'aria-sort="descending"' in tela


def test_filtro_aplicado_aparece_e_pode_ser_limpo(navegador):
    tela = abrir(navegador, e_nome="<b>x", e_criada_de="2026-12-01")
    assert "Integração: &lt;b&gt;x · Criada a partir de: 01/12/2026" in tela and "<b>x" not in tela
    assert "Nenhuma execução encontrada com este filtro." in tela
    assert 'href="/#execucoes">Limpar filtro' in tela
    assert "Nenhuma integração encontrada com este filtro." in abrir(navegador, i_nome="zzz")


def test_atualizacao_automatica_espera_o_filtro_ser_preenchido(navegador):
    assert 'http-equiv="refresh"' in abrir(navegador)
    # Mesmo que o filtro esconda a execução ativa, o painel segue se atualizando.
    assert 'http-equiv="refresh"' in abrir(navegador, e_tipo="AGENDADA")
    aberto = abrir(navegador, abrir="integracoes")
    assert 'http-equiv="refresh"' not in aberto and "atualização automática espera" in aberto


def test_limite_e_aplicado_depois_do_filtro(navegador, monkeypatch):
    monkeypatch.setattr(modulo_painel, "EXECUCOES_POR_PAGINA", 2)
    tela = abrir(navegador)
    assert execucoes(tela) == [4, 3] and "Mostrando 2 de 4." in tela
    antiga = abrir(navegador, e_numero="1")
    assert execucoes(antiga) == [1] and "Mostrando" not in antiga


def test_consultas_compilam_para_o_sql_server():
    pares = (
        (modulo_painel._tabela_integracoes(), modulo_painel._consultar_integracoes()),
        (modulo_painel._tabela_execucoes(str), modulo_painel._consultar_execucoes()),
        (consultas.tabela_arquivos(str), consultas.consultar_arquivos()),
        (consultas.tabela_saidas(str), consultas.consultar_saidas()),
        (cadastros.tabela_clientes(), cadastros.consultar_clientes()),
        (cadastros.tabela_usuarios(), select(IntegracaoUsuario)),
    )
    exemplos = {"numero": "1", "data": "2026-12-01", "texto": "a[b"}
    for tabela, consulta in pares:
        filtros = {
            tabela.parametro(f.nome): exemplos.get(f.tipo) or next(iter(f.opcoes)) for f in tabela.filtros
        }
        for filtro in (f for f in tabela.filtros if f.lista is not None):
            sql = str(tabela.ler({}).consultar_lista(consulta, filtro).compile(dialect=mssql.dialect()))
            # Com DISTINCT, o SQL Server só ordena pelo que está no SELECT.
            coluna = f"[{filtro.lista.class_.__tablename__}].[{filtro.lista.name}]"
            assert re.match(rf"SELECT DISTINCT TOP \S+ {re.escape(coluna)} ", sql), sql
            assert sql.rsplit("ORDER BY", 1)[1].strip().removesuffix(" DESC").removesuffix(" ASC") == coluna
        for coluna in tabela.colunas:
            escolha = tabela.ler(filtros | {tabela.parametro("ordem"): coluna.nome})
            sql = str(escolha.ordenar(escolha.filtrar(consulta)).limit(30).compile(dialect=mssql.dialect()))
            assert "TOP" in sql and " IS 1" not in sql and "NULLS" not in sql
            # O SQL Server recusa a mesma coluna duas vezes na ordenação.
            chave = f"[{tabela.chave.class_.__tablename__}].[{tabela.chave.name}]"
            assert re.split(r",\s*", sql.rsplit("ORDER BY", 1)[1].strip()).count(f"{chave} DESC") <= 1
            if coluna.ordem is tabela.chave:
                assert sql.rsplit("ORDER BY", 1)[1].count(chave) == 1


def test_codigo_nao_compara_booleano_com_is():
    """`.is_(True)` vira `IS 1`, que o SQL Server não aceita. Use `== true()`."""
    pasta = Path(modulo_painel.__file__).parents[1]
    for arquivo in pasta.rglob("*.py"):
        assert not re.search(r"\.is(_not)?_?\((True|False)\)", arquivo.read_text("utf-8")), arquivo


# --- Arquivos, Saídas e Cadastros ---


@pytest.fixture
def listas(recursos, entrada, publicar_config):
    """Dois clientes, três arquivos (um rejeitado) e duas saídas; quem navega é administrador."""
    gravar(entrada, "b.csv", CABECALHO, LINHA_A)
    gravar(entrada, "a.csv", CABECALHO, LINHA_A, LINHA_B)
    gravar(entrada, "ruim.csv", "A;B", "1;2")
    publicar_config(dados_integracao(entrada, codigo="zeta", nome="Ágil", pessoas_id=7))
    publicar_config(dados_integracao(entrada / "x", codigo="alfa", nome="Zebra", pessoas_id=90))
    with recursos.sessoes.begin() as sessao:
        enfileirar_coleta(sessao, 1, "teste")
        sessao.execute(update(IntegracaoCliente).where(IntegracaoCliente.id == 2).values(ativo=False))
        sessao.execute(
            update(IntegracaoOrigem).where(IntegracaoOrigem.integracao_id == 2).values(ativo=False)
        )
        for login, perfil in (("adm", "ADMINISTRADOR"), ("bia", "OPERADOR"), ("caio", "CONSULTA")):
            salvar_usuario(sessao, login, SENHA, Perfil(perfil))
        sessao.execute(update(IntegracaoUsuario).where(IntegracaoUsuario.login == "caio").values(ativo=False))
    ciclo(recursos)
    with TestClient(criar_app(recursos), headers={"origin": "http://testserver"}) as cliente:
        cliente.post("/login", data={"login": "adm", "senha": SENHA})
        yield cliente


PRIMEIRA_CELULA = {
    "/arquivos": r'<a href="/arquivos/\d+">\d+</a></td><td>([^<]+)</td>',
    "/saidas": r'<a href="/arquivos/\d+">([^<]+)</a>',
    "/cadastros": r'<a href="/cadastros/clientes/\d+">([^<]+)</a>',
    "/cadastros/usuarios": r"<tr><td>([^<]+)</td>",
}


CASOS_LISTAS = [
    ("/arquivos", {"ordem": "arquivo"}, "a.csv b.csv ruim.csv"),
    ("/arquivos", {"ordem": "-arquivo"}, "ruim.csv b.csv a.csv"),
    ("/arquivos", {"ordem": "mensagem"}, "ruim.csv * *"),
    ("/arquivos", {"status": "REJEITADO"}, "ruim.csv"),
    ("/arquivos", {"arquivo": "b.csv"}, "b.csv"),
    ("/arquivos", {"cliente": "Ágil", "status": "REJEITADO"}, "ruim.csv"),
    ("/arquivos", {"cliente": "Zebra"}, ""),
    ("/arquivos", {"recebido_ate": "2020-01-01"}, ""),
    ("/arquivos", {"recebido_de": "2020-01-01", "ordem": "arquivo"}, "a.csv b.csv ruim.csv"),
    ("/saidas", {"ordem": "registros"}, "b.csv a.csv"),
    ("/saidas", {"ordem": "-registros"}, "a.csv b.csv"),
    ("/saidas", {"ordem": "arquivo"}, "a.csv b.csv"),
    ("/saidas", {"registros": "2"}, "a.csv"),
    ("/saidas", {"arquivo": "b.csv"}, "b.csv"),
    ("/saidas", {"status": "IMPORTADA"}, ""),
    ("/saidas", {"gerada_ate": "2020-01-01"}, ""),
    ("/cadastros", {}, "Ágil Zebra"),
    ("/cadastros", {"ordem": "codigo"}, "Zebra Ágil"),
    ("/cadastros", {"ordem": "-pessoas"}, "Zebra Ágil"),
    ("/cadastros", {"ordem": "situacao"}, "Ágil Zebra"),
    ("/cadastros", {"ordem": "origens"}, "Zebra Ágil"),
    ("/cadastros", {"nome": "Ágil"}, "Ágil"),
    ("/cadastros", {"codigo": "alfa"}, "Zebra"),
    ("/cadastros", {"pessoas": "7"}, "Ágil"),
    ("/cadastros", {"situacao": "inativo"}, "Zebra"),
    ("/cadastros", {"origens": "0"}, "Zebra"),
    ("/cadastros", {"layouts": "1", "rascunhos": "0", "situacao": "ativo"}, "Ágil"),
    ("/cadastros", {"rascunhos": "1"}, ""),
    ("/cadastros/usuarios", {}, "adm bia caio"),
    ("/cadastros/usuarios", {"ordem": "-login"}, "caio bia adm"),
    ("/cadastros/usuarios", {"ordem": "-perfil"}, "bia caio adm"),
    ("/cadastros/usuarios", {"ordem": "-situacao"}, "caio * *"),
    ("/cadastros/usuarios", {"perfil": "OPERADOR"}, "bia"),
    ("/cadastros/usuarios", {"situacao": "inativo"}, "caio"),
    ("/cadastros/usuarios", {"login": "I"}, "bia caio"),
]


def test_listas_filtram_e_ordenam(listas):
    for rota, parametros, esperadas in CASOS_LISTAS:
        resposta = listas.get(rota, params=parametros)
        assert resposta.status_code == 200, (rota, parametros)
        linhas, nomes = re.findall(PRIMEIRA_CELULA[rota], resposta.text), esperadas.split()
        assert len(linhas) == len(nomes), (rota, parametros, linhas)
        iguais = [n in ("*", linha) for n, linha in zip(nomes, linhas, strict=True)]
        assert all(iguais), (rota, parametros, linhas)
        if not nomes:
            assert "com este filtro" in resposta.text


def test_listas_recusam_filtro_invalido_e_mostram_o_formulario(listas):
    for rota in PRIMEIRA_CELULA:
        assert listas.get(rota, params={"ordem": "senha_hash"}).status_code == 422, rota
        tela = listas.get(rota).text
        assert "Aplicar filtro" not in tela and '#lista">Filtro</a>' in tela, rota
        aberta = listas.get(rota, params={"abrir": "lista"})
        assert (
            "Aplicar filtro" in aberta.text
            and f'href="{rota}' in aberta.text
            and ">Fechar</a>" in aberta.text
        )


def test_registrar_resultado_volta_para_a_lista_filtrada(listas):
    tela = listas.get("/saidas", params={"arquivo": "a&b", "ordem": "arquivo"}).text
    assert "Nenhuma saída encontrada com este filtro." in tela
    tela = listas.get("/saidas", params={"arquivo": "a.csv", "ordem": "arquivo"}).text
    assert 'name="filtro" value="arquivo=a.csv&amp;ordem=arquivo"' in tela
    dados = {"resultado": "IMPORTADA", "filtro": "arquivo=.csv&ordem=arquivo"}
    resposta = listas.post("/saidas/1/status", data=dados, follow_redirects=False)
    assert resposta.headers["location"] == "/saidas?arquivo=.csv&ordem=arquivo"
    dados = {"resultado": "IMPORTADA", "filtro": "//mal.exemplo\r\nX-Mal: 1"}
    resposta = listas.post("/saidas/2/status", data=dados, follow_redirects=False)
    assert resposta.headers["location"].startswith("/saidas?") and "x-mal" not in resposta.headers


def test_alterar_usuario_volta_para_a_lista_filtrada(listas):
    tela = listas.get("/cadastros/usuarios", params={"perfil": "OPERADOR", "ordem": "-login"}).text
    assert tela.count('name="filtro" value="perfil=OPERADOR&amp;ordem=-login"') == 3
    dados = {"perfil": "OPERADOR", "ativo": "true", "filtro": "perfil=OPERADOR&ordem=-login"}
    resposta = listas.post("/cadastros/usuarios/2/acesso", data=dados, follow_redirects=False)
    assert resposta.headers["location"] == "/cadastros/usuarios?perfil=OPERADOR&ordem=-login"


def test_atualizacao_automatica_mantem_a_escolha_e_dispensa_a_ancora(navegador):
    """Com âncora no endereço, o Chrome não recarrega a página."""
    tela = abrir(navegador, i_ordem="-nome", e_tipo="MANUAL", e_ordem="fim")
    assert 'content="10;url=/?i_ordem=-nome&amp;e_tipo=MANUAL&amp;e_ordem=fim"' in tela
    assert 'content="10;url=/"' in abrir(navegador)


def test_data_em_outro_formato_volta_ao_formulario_no_formato_do_campo(navegador):
    assert 'value="2026-12-10"' in abrir(navegador, e_criada_de="20261210", abrir="execucoes")


def opcoes(tela, campo):
    """Os valores oferecidos por uma lista, sem o "Todos"."""
    lista = re.search(rf'<select name="{campo}">(.*?)</select>', tela, re.S)
    assert lista, campo
    todos, *valores = re.findall(r'<option value="([^"]*)"', lista[1])
    assert todos == ""
    return [unescape(v) for v in valores]


def test_painel_oferece_os_valores_que_existem(navegador):
    integracoes_ = abrir(navegador, abrir="integracoes")
    assert opcoes(integracoes_, "i_nome") == ["Beta 100%", "Casa [Sul]", "JOÃO Lima"]
    # O filtro em uso não esconde os outros valores.
    execucoes_ = abrir(navegador, abrir="execucoes", e_numero="1")
    assert opcoes(execucoes_, "e_numero") == ["4", "3", "2", "1"]
    assert opcoes(execucoes_, "e_nome") == ["Beta 100%", "Casa [Sul]", "JOÃO Lima"]
    assert opcoes(execucoes_, "e_solicitante") == ["agendador", "ana", "Bia"]
    assert '<option value="1" selected>1</option>' in execucoes_


def test_valor_que_deixou_de_existir_continua_escolhido(navegador):
    tela = abrir(navegador, abrir="execucoes", e_nome="<b>Antigo")
    assert opcoes(tela, "e_nome")[0] == "<b>Antigo" and "<b>Antigo" not in tela


def test_arquivos_saidas_e_cadastros_oferecem_os_valores_que_existem(listas):
    def tela(rota):
        return listas.get(rota, params={"abrir": "lista"}).text

    arquivos = tela("/arquivos")
    assert opcoes(arquivos, "numero") == ["3", "2", "1"]
    assert opcoes(arquivos, "arquivo") == ["a.csv", "b.csv", "ruim.csv"]
    assert opcoes(arquivos, "cliente") == ["Ágil"]
    (mensagem,) = opcoes(arquivos, "mensagem")
    filtrada = listas.get("/arquivos", params={"mensagem": mensagem}).text
    assert re.findall(PRIMEIRA_CELULA["/arquivos"], filtrada) == ["ruim.csv"]
    saidas = tela("/saidas")
    assert opcoes(saidas, "numero") == ["2", "1"]
    assert opcoes(saidas, "arquivo") == ["a.csv", "b.csv"]
    assert opcoes(saidas, "registros") == ["1", "2"]
    clientes = tela("/cadastros")
    assert opcoes(clientes, "nome") == ["Ágil", "Zebra"]
    assert opcoes(clientes, "codigo") == ["alfa", "zeta"]
    assert opcoes(clientes, "pessoas") == ["7", "90"]


def test_nome_com_espacos_nas_pontas_pode_ser_escolhido(navegador, recursos):
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoCliente).where(IntegracaoCliente.id == 3).values(nome=" Casa\u00a0"))
    (nome,) = [v for v in opcoes(abrir(navegador, abrir="execucoes"), "e_nome") if "Casa" in v]
    assert execucoes(abrir(navegador, e_nome=nome)) == [4]


def test_lista_longa_avisa_que_foi_cortada(navegador, monkeypatch):
    assert "Há mais valores" not in abrir(navegador, abrir="execucoes")
    monkeypatch.setattr(listagem, "VALORES_POR_LISTA", 2)
    tela = abrir(navegador, abrir="execucoes")
    assert opcoes(tela, "e_numero") == ["4", "3"] and "Há mais valores" in tela
