"""Telas de cadastro, usadas como um navegador usaria: lendo o formulário exibido e enviando-o."""

from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from conftest import CABECALHO, LINHA_A, dados_integracao, dados_layout, gravar
from integracao_titulos.cadastro import ler_integracao, ler_layout
from integracao_titulos.configuracao import carregar_yaml
from integracao_titulos.modelos import (
    IntegracaoAgendamento,
    IntegracaoCliente,
    IntegracaoHistorico,
    IntegracaoLayout,
    IntegracaoOrigem,
    IntegracaoRascunho,
    IntegracaoSaida,
    IntegracaoUsuario,
    Perfil,
)
from integracao_titulos.servico import ciclo
from integracao_titulos.usuarios import salvar_usuario
from integracao_titulos.web.app import criar_app

SENHA = "senha-de-teste-longa"
RAIZ = Path(__file__).parent.parent


class Formularios(HTMLParser):
    """Coleta os formulários da página com os valores que o navegador enviaria."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.lista: list[dict] = []
        self._select = self._texto = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.lista.append({"action": a.get("action"), "dados": {}})
        if not self.lista:
            return
        dados = self.lista[-1]["dados"]
        if tag == "input" and a.get("name"):
            if a.get("type") != "checkbox":
                dados[a["name"]] = a.get("value", "")
            elif "checked" in a:
                dados.setdefault(a["name"], []).append(a["value"])
        elif tag == "select":
            self._select = a["name"]
        elif tag == "option" and self._select:
            if "selected" in a or self._select not in dados:
                dados[self._select] = a["value"]
        elif tag == "textarea":
            self._texto, dados[a["name"]] = a["name"], ""

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None
        elif tag == "textarea":
            dados = self.lista[-1]["dados"]
            dados[self._texto] = dados[self._texto].removeprefix("\n").replace("\n", "\r\n")
            self._texto = None

    def handle_data(self, data):
        if self._texto:
            self.lista[-1]["dados"][self._texto] += data


class Navegador:
    def __init__(self, cliente: TestClient) -> None:
        self.http = cliente

    def formulario(self, pagina: str, acao: str | None = None) -> dict:
        resposta = self.http.get(pagina)
        assert resposta.status_code == 200, resposta.text
        # Sem ação declarada, o formulário envia para a própria página; o primeiro da página é "Sair".
        for formulario in Formularios(resposta.text).lista[1:]:
            if formulario["action"] == acao or (acao is None and formulario["action"] == pagina):
                return formulario["dados"]
        raise AssertionError(f"{pagina} não tem formulário para {acao}")

    def enviar(self, pagina: str, acao: str | None = None, **mudancas):
        dados = self.formulario(pagina, acao) | mudancas
        return self.http.post(acao or pagina, data=dados)

    def salvar(self, pagina: str, acao: str | None = None, **mudancas) -> str:
        resposta = self.enviar(pagina, acao, **mudancas)
        assert resposta.status_code == 303, resposta.text
        return resposta.headers["location"].partition("#")[0]


@pytest.fixture
def abrir(recursos, entrada):
    recursos.ambiente.pastas_permitidas = str(entrada)
    with recursos.sessoes.begin() as sessao:
        salvar_usuario(sessao, "admin", SENHA, Perfil.ADMINISTRADOR)
        salvar_usuario(sessao, "operadora", SENHA, Perfil.OPERADOR)
    clientes = []

    def _abrir(login="admin") -> Navegador:
        cliente = TestClient(
            criar_app(recursos), headers={"origin": "http://testserver"}, follow_redirects=False
        )
        clientes.append(cliente)
        assert cliente.post("/login", data={"login": login, "senha": SENHA}).status_code == 303
        return Navegador(cliente)

    yield _abrir
    for cliente in clientes:
        cliente.close()


def um(recursos, tabela):
    with recursos.sessoes() as sessao:
        return sessao.scalars(select(tabela)).one()


def test_cliente_criado_so_pelas_telas_gera_o_csv(abrir, recursos, entrada):
    nav = abrir()
    pagina = nav.salvar("/cadastros/clientes/novo", codigo="piloto", nome="Piloto", pessoas_id="10")
    recusa = nav.http.post(f"{pagina}/situacao", data={"ativo": "true"})
    assert recusa.status_code == 409 and "origem ativa" in recusa.text

    nav.salvar(f"{pagina}/origens/diretorio", nome="pasta", caminho=str(entrada), mascaras="*.csv",
               estabilidade_segundos="0")  # fmt: skip
    r = nav.salvar(f"{pagina}/layouts/novo", nome="padrao", formato="delimitado")
    nav.salvar(r, f"{r}/geral", vigencia_inicio="2020-01-01", rejeicao="parcial", extensoes="csv",
               chave_negocio=["ENT_CNPJ_CPF", "TIT_NUMERO"])  # fmt: skip
    nav.salvar(r, f"{r}/leitura", delimitador=";", codificacao="utf-8", cabecalho="true",
               colunas="\r\n".join(CABECALHO.split(";")))  # fmt: skip
    for campo, coluna in {"ENT_NOME": "NOME", "ENT_CNPJ_CPF": "DOC", "TIT_NUMERO": "TITULO",
                          "TIT_VALOR": "VALOR", "TIT_VENCIMENTO": "VENC"}.items():  # fmt: skip
        nav.salvar(f"{r}/campos/{campo}", origem="coluna", coluna=coluna, obrigatorio="true")
    nav.salvar(r, f"{r}/vazios")
    assert "TIT_VALOR exige a regra" in nav.http.get(r).text
    for campo, tipo, dados in (
        ("ENT_CNPJ_CPF", "documento", {}),
        ("TIT_VALOR", "valor", {"decimal": ",", "saida_decimal": "."}),
        ("TIT_VENCIMENTO", "data", {"formatos": "%d/%m/%Y", "saida": "%Y-%m-%d"}),
    ):
        acao = f"{r}/campos/{campo}/regras"
        resposta = nav.http.post(acao, data=nav.formulario(f"{acao}?tipo={tipo}", acao) | dados)
        assert resposta.status_code == 303, resposta.text

    previa = nav.http.post(
        "/testar", data={"layout_id": "r1"}, files={"arquivo": ("a.csv", f"{CABECALHO}\n{LINHA_A}")}
    )
    assert "1234.56" in previa.text
    nav.salvar(r, f"{r}/publicar")
    nav.salvar(pagina, f"{pagina}/situacao")

    gravar(entrada, "a.csv", CABECALHO, LINHA_A)
    assert nav.http.post("/integracoes/1/executar").status_code == 303
    ciclo(recursos)
    csv = recursos.armazenamento.abrir(um(recursos, IntegracaoSaida).caminho).read_text("utf-8")
    assert "Ana Fictícia;52998224725;;T1;1234.56;2027-01-10" in csv


def _reenviar_tudo(nav: Navegador, rascunho: str, layout) -> None:
    for secao in ("geral", "leitura"):
        nav.salvar(rascunho, f"{rascunho}/{secao}")
    for destino, campo in layout.campos.items():
        pagina = f"{rascunho}/campos/{destino}"
        nav.salvar(pagina)
        for indice, regra in enumerate(campo.regras):
            enderecos = [f"{pagina}/regras?indice={indice}"]
            for lado in ("entao", "senao"):
                quantas = len(getattr(regra, lado, ()))
                enderecos += [f"{pagina}/regras?indice={i}&ramo={indice}.{lado}" for i in range(quantas)]
            for endereco in enderecos:
                nav.salvar(endereco, f"{pagina}/regras")


@pytest.mark.parametrize("variacao", ["exemplo", "posicional", "xlsx"])
def test_abrir_e_salvar_sem_mudar_nada_preserva_o_layout(abrir, recursos, entrada, publicar_config, variacao):
    layout = carregar_yaml(RAIZ / "exemplos/cliente_exemplo.yaml").layouts[0].model_dump(mode="json")
    if variacao == "posicional":
        nomes = layout["leitura"]["colunas"]
        layout["leitura"] = {
            "formato": "posicional",
            "codificacao": "cp1252",
            "comprimento_linha": 200,
            "colunas": [{"nome": n, "inicio": i * 10 + 1, "tamanho": 10} for i, n in enumerate(nomes)],
        }
        layout["campos"]["ENT_NOME"]["regras"] += [
            {"tipo": "mapa", "valores": {"1": "a = b", "2": ""}, "ausente": "manter"},
            {"tipo": "substituir", "de": " ", "para": " "},
            {"tipo": "dominio", "valores": ["A", "B"], "severidade": "AVISO"},
        ]
    if variacao == "xlsx":
        layout["leitura"] = {"formato": "xlsx", "cabecalho": True, "colunas": layout["leitura"]["colunas"]}
        layout["campos"]["ENT_FONE"] = {"fonte": {"posicao": 9}, "padrao": "0"}
        layout["campos"]["PES_SEXO"] = {"fonte": {"constante": " X"}}
    publicar_config(dados_integracao(entrada, [layout]))
    nav = abrir()
    antes = ler_primeiro(recursos)

    rascunho = nav.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    _reenviar_tudo(nav, rascunho, antes)
    nav.salvar(rascunho, f"{rascunho}/publicar")

    with recursos.sessoes() as sessao:
        depois = ler_layout(sessao.get_one(IntegracaoLayout, 2))
        assert sessao.scalar(select(IntegracaoRascunho)) is None
    assert depois.versao == 2
    ignorar = {"versao", "vigencia_inicio", "vigencia_fim"}
    assert depois.model_dump(exclude=ignorar) == antes.model_dump(exclude=ignorar)
    assert ler_primeiro(recursos) == antes


def ler_primeiro(recursos):
    with recursos.sessoes() as sessao:
        return ler_layout(sessao.get_one(IntegracaoLayout, 1))


@pytest.mark.parametrize("parte", ["", "/origens", "/agenda", "/destino"])
def test_salvar_sem_mudar_nada_preserva_o_cliente(abrir, recursos, entrada, publicar_config, parte):
    destino = {"delimitador": "\t", "nulo": "NULL", "bom": True}
    agenda = {"cron": "0 7 * * *"}
    publicar_config(dados_integracao(entrada, destino=destino, agendamento=agenda))
    nav = abrir()

    def configuracao():
        with recursos.sessoes() as sessao:
            return ler_integracao(sessao.get_one(IntegracaoCliente, 1))

    antes = configuracao()
    nav.salvar("/cadastros/origens/1" if parte == "/origens" else f"/cadastros/clientes/1{parte}")
    assert configuracao() == antes


@pytest.fixture
def pronto(abrir, entrada, publicar_config) -> Navegador:
    publicar_config(dados_integracao(entrada))
    return abrir()


def test_so_administrador_acessa_os_cadastros(pronto, abrir, recursos):
    operadora = abrir("operadora")
    # O FastAPI recente guarda o roteador incluído em vez de copiar as rotas dele para o aplicativo.
    todas = [
        x
        for r in operadora.http.app.routes
        for x in getattr(getattr(r, "original_router", None), "routes", [r])
    ]
    rotas = [r for r in todas if getattr(r, "path", "").startswith("/cadastros")]
    assert len(rotas) > 25
    for rota in rotas:
        caminho = rota.path.replace("{destino}", "ENT_NOME").replace("{tipo}", "sftp")
        caminho = caminho.replace("{acao}", "subir")
        for nome in ("cliente_id", "origem_id", "layout_id", "rascunho_id", "usuario_id"):
            caminho = caminho.replace(f"{{{nome}}}", "1")
        for metodo in rota.methods:
            assert operadora.http.request(metodo, caminho).status_code == 403, (metodo, caminho)
    assert 'href="/cadastros"' not in operadora.http.get("/").text
    pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    assert operadora.http.post(
        "/testar", data={"layout_id": "r1"}, files={"arquivo": ("a.csv", "x")}
    ).status_code == 422  # fmt: skip


def test_erro_reexibe_o_formulario_preenchido_em_portugues(pronto):
    pagina = "/cadastros/clientes/1/agenda"
    resposta = pronto.enviar(pagina, cron="<i>errado", intervalo_minutos="")
    assert resposta.status_code == 422
    assert "expressão cron inválida" in resposta.text
    assert 'value="&lt;i&gt;errado"' in resposta.text
    resposta = pronto.enviar("/cadastros/clientes/1", nome="", pessoas_id="x")
    assert "Nome: preenchimento obrigatório" in resposta.text
    assert "Pessoas_ID: informe um número inteiro" in resposta.text


def test_pasta_fora_da_lista_e_recusada(pronto, recursos, entrada):
    for mudanca in (
        {"caminho": str(entrada.parent)},
        {"caminho": str(entrada / ".." / "outra")},
        {"caminho": str(entrada) + "-vizinha"},
        {"caminho": r"\\servidor\share"},
        {"apos_captura": "mover", "pasta_processados": "../fora"},
        {"apos_captura": "mover", "pasta_processados": str(entrada.parent / "fora")},
    ):
        resposta = pronto.enviar("/cadastros/origens/1", **mudanca)
        assert resposta.status_code == 422 and "INTEG_PASTAS_PERMITIDAS" in resposta.text, mudanca
    assert "caminho completo" in pronto.enviar("/cadastros/origens/1", caminho="exemplos").text
    pronto.salvar("/cadastros/clientes/1", "/cadastros/clientes/1/situacao")
    pronto.salvar("/cadastros/clientes/1", "/cadastros/origens/1/situacao")
    recursos.ambiente.pastas_permitidas = ""
    assert pronto.enviar("/cadastros/origens/1").status_code == 422
    assert pronto.enviar("/cadastros/clientes/1", "/cadastros/origens/1/situacao").status_code == 409


def test_sftp_so_em_servidor_liberado(pronto, recursos):
    dados = {
        "nome": "remoto",
        "mascaras": "*.csv",
        "host": "sftp.exemplo.com.br",
        "usuario": "integracao",
        "credencial_ref": "ref",
        "chave_host_sha256": "SHA256:" + "A" * 43,
        "pasta": "/saida",
    }
    pagina = "/cadastros/clientes/1/origens/sftp"
    assert "INTEG_SFTP_PERMITIDOS" in pronto.enviar(pagina, **dados).text
    recursos.ambiente.sftp_permitidos = "outra@sftp.exemplo.com.br; REF@SFTP.exemplo.com.br"
    assert "INTEG_SFTP_PERMITIDOS" in pronto.enviar(pagina, **dados, porta="2222").text
    pronto.salvar(pagina, **dados)
    assert "já tem uma origem" in pronto.enviar(pagina, **dados).text
    with recursos.sessoes() as sessao:
        assert sessao.get_one(IntegracaoOrigem, 2).credencial_ref == "ref"


def test_cliente_ativo_nao_perde_a_ultima_origem(pronto, recursos):
    acao = "/cadastros/origens/1/situacao"
    assert pronto.enviar("/cadastros/clientes/1", acao).status_code == 409
    assert um(recursos, IntegracaoOrigem).ativo
    pronto.salvar("/cadastros/clientes/1", "/cadastros/clientes/1/situacao")
    pronto.salvar("/cadastros/clientes/1", acao)
    assert not um(recursos, IntegracaoOrigem).ativo


def test_agenda_vazia_deixa_o_cliente_manual(pronto, recursos):
    pagina = "/cadastros/clientes/1/agenda"
    pronto.salvar(pagina, intervalo_minutos="30")
    assert um(recursos, IntegracaoAgendamento).ativo
    pronto.salvar(pagina, intervalo_minutos="", cron="")
    assert not um(recursos, IntegracaoAgendamento).ativo


def test_pessoas_id_fica_fixo_depois_da_primeira_execucao(pronto):
    pronto.salvar("/cadastros/clientes/1", pessoas_id="11")
    pronto.http.post("/integracoes/1/executar")
    assert "Pessoas_ID não pode mudar" in pronto.enviar("/cadastros/clientes/1", pessoas_id="12").text
    pronto.salvar("/cadastros/clientes/1", nome="Outro nome")


def test_edicao_simultanea_do_rascunho_nao_sobrescreve(pronto):
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    antigo = pronto.formulario(r, f"{r}/publicar")
    pronto.salvar(f"{r}/campos/ENT_FONE", origem="coluna", coluna="DOC")
    for acao in ("publicar", "descartar", "vazios"):
        resposta = pronto.http.post(f"{r}/{acao}", data=antigo)
        assert resposta.status_code == 409 and "mudou depois" in resposta.text
    assert pronto.enviar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao").status_code == 409


def test_rascunho_com_pendencia_nao_publica(pronto, recursos):
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    acao = f"{r}/campos/TIT_VALOR/regras"
    pronto.salvar(f"{r}/campos/TIT_VALOR", f"{acao}/remover")
    assert "Falta para publicar" in pronto.http.get(r).text
    revisao = pronto.formulario(r, f"{r}/descartar")
    assert pronto.http.post(f"{r}/publicar", data=revisao).status_code == 409
    assert um(recursos, IntegracaoLayout).versao == 1
    pronto.salvar(r, f"{r}/descartar")
    assert pronto.http.get(r).status_code == 404


def test_regras_condicao_e_descarte(pronto, recursos):
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    campo = f"{r}/campos/ENT_NOME"
    acao = f"{campo}/regras"

    def incluir(tipo, ramo="", **dados):
        pagina = f"{acao}?tipo={tipo}&ramo={ramo}"
        assert pronto.http.post(acao, data=pronto.formulario(pagina, acao) | dados).status_code == 303

    incluir("condicional", **{"se.coluna": "DOC", "se.operador": "em", "se.valores": "1\r\n2"})
    incluir("maiusculas", "1.entao")
    incluir("trim", "1.entao")
    pagina = pronto.http.get(campo).text
    assert "DOC um destes valores 1, 2" in pagina
    formularios = [f for f in Formularios(pagina).lista if f["action"] == f"{acao}/subir"]
    no_ramo = next(f["dados"] for f in formularios if f["dados"]["ramo"] == "1.entao")
    assert pronto.http.post(f"{acao}/subir", data=no_ramo).status_code == 303
    assert pronto.http.get(f"{acao}?tipo=condicional&ramo=1.entao").status_code == 404
    assert pronto.http.get(f"{acao}?indice=9").status_code == 404
    assert pronto.http.get(f"{acao}?tipo=trim&ramo=0.entao").status_code == 409

    descarte = {"coluna": "NOME", "operador": "vazio", "valores": ""}
    pronto.salvar(r, f"{r}/descartes", **descarte)
    pronto.salvar(r, f"{r}/descartes", **descarte)
    pronto.salvar(r, f"{r}/descartes/remover")
    pronto.salvar(r, f"{r}/publicar")
    with recursos.sessoes() as sessao:
        layout = ler_layout(sessao.get_one(IntegracaoLayout, 2))
    assert [x.tipo for x in layout.campos["ENT_NOME"].regras[1].entao] == ["trim", "maiusculas"]
    assert len(layout.descartes) == 1


def test_lista_de_clientes_a_retirar_pela_tela(pronto, recursos, tmp_path):
    recursos.ambiente.pastas_permitidas = str(tmp_path)
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    acao = f"{r}/exclusao"
    dados = {
        "coluna_documento": "DOC",
        "pasta_lista": str(tmp_path / "listas"),
        "nome_lista": "Blacklist_*.xlsx",
        "coluna_lista": "CPF/CNPJ",
        "coluna_regra": "REGRA",
        "valor_regra": "SEM BAIXA",
    }

    def recusar(**mudancas) -> str:
        resposta = pronto.http.post(acao, data=pronto.formulario(r, acao) | dados | mudancas)
        assert resposta.status_code == 422
        assert "Blacklist_*.xlsx" in resposta.text or "nome_lista" in mudancas
        return resposta.text

    assert "não liberada" in recusar(pasta_lista="C:\\Windows")
    assert "caminho completo" in recusar(pasta_lista="listas")
    assert "terminado em .xlsx" in recusar(nome_lista="../b.xlsx")
    pronto.salvar(r, acao, **dados)
    assert pronto.formulario(r, acao)["valor_regra"] == "SEM BAIXA"
    pronto.salvar(r, f"{acao}/remover")
    assert "exclusao" not in um(recursos, IntegracaoRascunho).conteudo_json
    pronto.salvar(r, acao, **dados)
    pronto.salvar(r, f"{r}/publicar")
    with recursos.sessoes() as sessao:
        assert ler_layout(sessao.get_one(IntegracaoLayout, 2)).exclusao.coluna_documento == "DOC"
    assert "REGRA igual a SEM BAIXA" in pronto.http.get("/cadastros/layouts/2").text


def test_composicao_pela_tela(pronto):
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    pagina = f"{r}/campos/CONCATENATION"
    dados = {"origem": "composicao", "partes": "coluna:DOC\r\ndestino:TIT_NUMERO", "separador": " - "}
    assert "se faltar uma parte" in pronto.enviar(pagina, **dados).text
    assert "coluna: ou destino:" in pronto.enviar(pagina, **dados | {"partes": "DOC", "nulos": "vazio"}).text
    pronto.salvar(pagina, **dados, nulos="rejeitar")
    assert pronto.formulario(pagina)["separador"] == " - "
    assert "Composição de DOC + TIT_NUMERO" in pronto.http.get(r).text


def test_usuarios(pronto, abrir, recursos):
    pagina = "/cadastros/usuarios"
    novo = {"login": "Nova", "senha": SENHA, "perfil": "CONSULTA"}
    assert pronto.http.post(pagina, data=novo | {"senha": "curta"}).status_code == 409
    assert pronto.http.post(pagina, data=novo).status_code == 303
    assert pronto.http.post(pagina, data=novo).status_code == 409

    nova = abrir("nova")
    assert nova.http.get("/cadastros").status_code == 403
    assert pronto.http.post(f"{pagina}/3/acesso", data={"perfil": "OPERADOR"}).status_code == 303
    assert nova.http.get("/").status_code == 303  # desativada: perdeu a sessão

    proprio = pronto.http.post(f"{pagina}/1/acesso", data={"perfil": "CONSULTA"})
    assert proprio.status_code == 409
    nova_senha = {"senha": SENHA + "-3"}
    assert pronto.http.post(f"{pagina}/1/senha", data=nova_senha).status_code == 409
    assert pronto.http.post(f"{pagina}/2/senha", data={"senha": SENHA + "-2"}).status_code == 303
    with recursos.sessoes() as sessao:
        eventos = sessao.scalars(select(IntegracaoHistorico)).all()
        assert [u.ativo for u in sessao.scalars(select(IntegracaoUsuario))] == [True, True, False]
    assert not any(SENHA in e.detalhe_json for e in eventos)
    assert {"USUARIO_ALTERADO", "SENHA_REDEFINIDA"} <= {e.evento for e in eventos}


def test_publicacao_por_yaml_continua_valendo_depois_das_telas(pronto, recursos, entrada, publicar_config):
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    pronto.salvar(r, f"{r}/publicar")
    publicar_config(dados_integracao(entrada, [dados_layout()], nome="Pelo YAML"))
    assert um(recursos, IntegracaoCliente).nome == "Pelo YAML"


def test_repetir_o_envio_apos_conflito_continua_recusado(pronto, recursos, tmp_path):
    recursos.ambiente.pastas_permitidas = str(tmp_path)
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    campo = f"{r}/campos/ENT_NOME"
    regra = f"{campo}/regras"
    telas = {
        f"{r}/geral": r,
        f"{r}/leitura": r,
        f"{r}/descartes": r,
        f"{r}/exclusao": r,
        campo: campo,
        regra: f"{regra}?indice=0",
    }
    abertas = {acao: pronto.formulario(tela, acao) for acao, tela in telas.items()}
    abertas[f"{r}/descartes"] |= {"coluna": "NOME", "operador": "vazio"}
    abertas[f"{r}/exclusao"] |= {
        "coluna_documento": "DOC",
        "pasta_lista": str(tmp_path),
        "nome_lista": "b.xlsx",
        "coluna_lista": "CPF",
        "coluna_regra": "REGRA",
        "valor_regra": "X",
    }
    pronto.salvar(r, f"{r}/geral", rejeicao="total")
    for acao, dados in abertas.items():
        for _ in range(2):
            resposta = pronto.http.post(acao, data=dados)
            assert resposta.status_code == 422 and "mudou depois" in resposta.text, acao
            dados = next(
                f["dados"] for f in Formularios(resposta.text).lista[1:] if f["action"] in (acao, None)
            )
    assert '"rejeicao": "total"' in um(recursos, IntegracaoRascunho).conteudo_json


def test_tabela_de_correspondencia_mal_digitada_e_recusada(pronto):
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    acao = f"{r}/campos/ENT_NOME/regras"
    for texto in ("A -> 1", "A => 1\r\nA => 2", "A => B => C"):
        dados = pronto.formulario(f"{acao}?tipo=mapa", acao) | {"valores": texto}
        resposta = pronto.http.post(acao, data=dados)
        assert resposta.status_code == 422 and "um único" in resposta.text
        assert texto.split("\r")[0].replace(">", "&gt;") in resposta.text


@pytest.mark.parametrize(
    ("pagina", "mudanca"),
    [
        ("/agenda", {"intervalo_minutos": "99999999999"}),
        ("/agenda", {"intervalo_minutos": "5", "tolerancia_minutos": "9" * 15}),
        ("/agenda", {"cron": "0 0 30 2 *"}),
        ("/agenda", {"cron": "0 7 * * *", "fuso": "America"}),
        ("", {"pessoas_id": "3000000000"}),
        ("", {"pessoas_id": "9" * 30}),
    ],
)
def test_numeros_e_datas_impossiveis_sao_recusados(pronto, pagina, mudanca):
    assert pronto.enviar(f"/cadastros/clientes/1{pagina}", **mudanca).status_code == 422


def test_descricao_com_varias_linhas_nao_muda(pronto, recursos):
    pronto.salvar("/cadastros/clientes/1", descricao="uma\r\nduas\r\n")
    pronto.salvar("/cadastros/clientes/1")
    assert um(recursos, IntegracaoCliente).descricao == "uma\nduas\n"


def test_nomes_que_so_mudam_em_maiusculas_sao_o_mesmo(pronto, entrada):
    novo = pronto.enviar("/cadastros/clientes/1/layouts/novo", nome="PADRAO", formato="xlsx")
    assert "Já existe um layout" in novo.text
    origem = pronto.enviar(
        "/cadastros/clientes/1/origens/diretorio", nome="PASTA", caminho=str(entrada), mascaras="*"
    )
    assert "já tem uma origem" in origem.text
    cliente = pronto.enviar("/cadastros/clientes/novo", codigo="PILOTO", nome="x", pessoas_id="1")
    assert "Já existe um cliente" in cliente.text


def test_avisos_antes_de_publicar(pronto):
    r = pronto.salvar("/cadastros/layouts/1", "/cadastros/layouts/1/nova-versao")
    assert "vigência começa" not in pronto.http.get(r).text
    vazio = pronto.enviar(r, f"{r}/geral", nomes="")
    assert "Nomes de arquivo deste layout: informe ao menos 1" in vazio.text
    pronto.salvar(r, f"{r}/geral", vigencia_inicio="2021-01-01", vigencia_fim="2021-02-01")
    texto = pronto.http.get(r).text
    assert "A vigência começa em 01/01/2021" in texto and "A vigência já terminou" in texto
    pronto.salvar(r, f"{r}/publicar")
    assert "já existe a v2" in pronto.http.get("/cadastros/layouts/1").text
    assert "já existe" not in pronto.http.get("/cadastros/layouts/2").text


def test_formulario_grande_so_com_sessao(pronto, recursos):
    grande = {"nome": "x" * 200_000}
    assert pronto.http.post("/cadastros/clientes/1", data=grande).status_code == 422
    pronto.http.post("/sair")
    assert pronto.http.post("/cadastros/clientes/1", data=grande).status_code == 413
