# ruff: noqa: F401, F811 - as fixtures dos outros testes chegam por importação
"""Regras do batimento por cliente: outros layouts, etapas, versões e telas. Dados fictícios."""

import csv
import os
import zipfile
from datetime import date, datetime

import pytest
from pydantic import ValidationError

from conftest import publicar_regras
from integracao_titulos.batimento.cadastro import (
    comparar,
    conferir_com_arquivos,
    criar_rascunho,
    regras_publicadas,
)
from integracao_titulos.batimento.fila import enfileirar_batimento
from integracao_titulos.batimento.parametros import RegrasBatimento, regras_da_vic
from integracao_titulos.batimento.rotina import Opcoes
from integracao_titulos.batimento.valores import ler_data, ler_valor
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.modelos import IntegracaoBatimento, IntegracaoHistorico, IntegracaoRegrasBatimento
from integracao_titulos.servico import ciclo
from test_batimento import (
    ANA,
    BRUNO,
    CARLA,
    DAVI,
    DIA,
    ELISA,
    GABI,
    HUGO,
    SUFIXO,
    cadastrar,
    do_cliente,
    gravar_blacklist,
    gravar_csv,
    ler,
    pastas,
    recursos,
    rodar,
)
from test_cadastros import abrir


def mudar(regras=None, **secoes):
    """As regras da VIC com alguns campos trocados: mudar(cobranca={"dias_incluir": 31})."""
    dados = (regras or regras_da_vic()).model_dump(mode="json")
    return RegrasBatimento.model_validate(
        dados | {secao: dados[secao] | campos for secao, campos in secoes.items()}
    )


# --- Regras ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("secao", "campos", "mensagem"),
    [
        ("base", {"pasta_base": "max"}, "outra pasta"),
        ("base", {"pasta_base": "../fora"}, "pattern"),
        ("base", {"colunas_base": {"PARCELA": "P"}}, "falta dizer"),
        ("base", {"delimitador": '"'}, "pattern"),
        ("listas", {"regra_padrao": "sem  baixa"}, "nomes diferentes"),
        ("listas", {"planilha_blacklist": "../x.xlsx"}, "só o nome"),
        ("cobranca", {"dias_devolver": 91}, "menos que"),
        ("cobranca", {"situacoes_pago": ["em aberto"]}, "mesma situação"),
        ("cobranca", {"tipos_cobrados": []}, "quais tipos"),
        ("cobranca", {"tipos_cobrados": ["ITBI", "itbi"]}, "repetido"),
        ("chave", {"chave_campos": ["NAO_EXISTE"]}, "não tem a coluna"),
        ("etapas", {"inclusao": False}, "contatos"),
        ("etapas", {"usar_judicial": False}, "judicial"),
        ("saida", {"nome_nos_arquivos": "../x"}, "pattern"),
        ("saida", {"cnpj_credor": "123"}, "pattern"),
        ("limites", {"limite_sem_autorizacao": 0}, "greater than"),
        ("empreendimentos", {"empreendimentos": {"A": "x", " a ": "y"}}, "repetida"),
    ],
)
def test_regras_incoerentes_sao_recusadas(secao, campos, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        mudar(**{secao: campos})


def test_o_que_depende_de_duas_partes():
    colunas = regras_da_vic().base.colunas_base
    sem = lambda *nomes: {c: v for c, v in colunas.items() if c not in nomes}  # noqa: E731
    with pytest.raises(ValidationError, match="a baixa precisa de DT_BAIXA"):
        mudar(base={"colunas_base": sem("DT_BAIXA")})
    with pytest.raises(ValidationError, match="a chave usa NUMERO_CONTRATO"):
        mudar(base={"colunas_base": sem("NUMERO_CONTRATO")})
    with pytest.raises(ValidationError, match="não tem a coluna TIPO_PARCELA"):
        mudar(base={"colunas_base": sem("TIPO_PARCELA")})
    assert mudar(base={"colunas_base": sem("DT_BAIXA")}, etapas={"baixa": False})
    assert mudar(base={"colunas_base": sem("TIPO_PARCELA")}, cobranca={"tipos_cobrados": []})


@pytest.mark.parametrize(
    ("campos", "separador", "certas", "erradas"),
    [
        (["NUMERO_CONTRATO", "PARCELA"], "-", ["1-2", "a-b"], ["12", "1.0-2", "1 -2", "1/1-2"]),
        (["PARCELA"], "", ["12", "1-2"], ["1.2", "", "1 2"]),
        (["NUMERO_CONTRATO", "PARCELA"], "/", ["1/2"], ["1-2", "1 /2", "1.0/2"]),
    ],
)
def test_formato_da_chave_no_max(campos, separador, certas, erradas):
    padrao = mudar(chave={"chave_campos": campos, "chave_separador": separador}).chave.padrao_no_max
    assert all(padrao.fullmatch(c) for c in certas)
    assert not any(padrao.fullmatch(c) for c in erradas)


def test_formatos_de_data_e_de_valor():
    assert ler_data("12/31/2026", "mda") == ler_data("20261231", "amd") == date(2026, 12, 31)
    assert ler_data("2026-12-31", "mda") == ler_data("2026-12-31", "amd") == date(2026, 12, 31)
    assert ler_data("20261231") is None and ler_data("31/12/2026", "amd") is None
    assert ler_data("31/12/2026", "mda") is None
    assert (ler_valor("1,234.5", "ponto"), ler_valor("1.234,5", "virgula")) == ("1234,50", "1234,50")
    assert ler_valor("1.234,5", "ponto") is None and ler_valor("1,5", "ponto") is None


# --- Batimento com regras de outro cliente -----------------------------------------------------

COLUNAS_OUTRO = {
    "CPFCNPJ_CLIENTE": "documento",
    "NOME_RAZAO_SOCIAL": "cliente",
    "PARCELA": "titulo",
    "VENCIMENTO": "vence_em",
    "VALOR": "valor",
    "STATUS_TITULO": "situacao",
    "RECEBIDO": "pago",
    "VALOR ORIGINAL": "valor",
    "DT_BAIXA": "pago_em",
}


def regras_do_outro(**secoes):
    """Um cliente com arquivo próprio: vírgula, cp1252, data americana, ponto e chave de um campo só."""
    base = {
        "pasta_base": "erp",
        "delimitador": ",",
        "codificacao": "cp1252",
        "formato_data": "mda",
        "formato_valor": "ponto",
        "aceitar_outras_colunas": True,
        "colunas_base": COLUNAS_OUTRO,
    }
    padrao = {
        "base": base,
        "cobranca": {
            "situacoes_aberto": ["vencido", "a vencer"],
            "situacoes_pago": ["quitado"],
            "tipos_cobrados": [],
            "dias_incluir": 31,
            "dias_devolver": 30,
        },
        "chave": {"chave_campos": ["PARCELA"], "chave_separador": ""},
        "etapas": {
            "usar_judicial": False,
            "judicial_impede_devolucao": False,
            "acordo_impede_devolucao": False,
            "usar_blacklist": False,
        },
        "saida": {
            "nome_nos_arquivos": "OUTRO",
            "cnpj_credor": "11.222.333/0001-81",
            "status_baixa": "7",
            "status_devolucao": "55",
            "observacao_contatos": "Base Outro",
        },
        "limites": {"limite_sem_autorizacao": 100},
    }
    return mudar(**(padrao | secoes))


@pytest.fixture
def outro(recursos):
    """As colunas do arquivo estão em outra ordem, com uma que o sistema não conhece."""
    raiz = do_cliente(recursos).batimento_entrada / DIA.isoformat()
    linhas = [
        ["situacao", "titulo", "documento", "cliente", "vence_em", "valor", "pago", "pago_em", "extra"],
        ["Vencido", "T1", ANA, "josé", "11/01/2026", "1,234.50", "", "", "x"],
        ["Quitado", "T2", BRUNO, "bia", "11/01/2026", "10.00", "11.25", "12/22/2026", "x"],
        ["A vencer", "T3", CARLA, "caio", "12/01/2026", "20.00", "", "", "x"],
    ]
    caminho = raiz / "erp" / "base.csv"
    caminho.parent.mkdir(parents=True)
    with caminho.open("w", encoding="cp1252", newline="") as arquivo:
        csv.writer(arquivo).writerows(linhas)
    instante = datetime(DIA.year, DIA.month, DIA.day, 12).timestamp()
    os.utime(caminho, (instante, instante))
    colunas = list(regras_da_vic().max.colunas_max)
    titulo = dict.fromkeys(colunas, "") | {
        "STATUS_TITULO": "Aberto",
        "VALOR": "10.00",
        "NOME_RAZAO_SOCIAL": "N",
    }

    def do_max(chave, cpf, vencimento):
        dados = {"PARCELA": chave, "CPFCNPJ_CLIENTE": cpf, "VENCIMENTO": vencimento}
        return list((titulo | dados).values())

    gravar_csv(
        raiz / "max" / f"Max_{SUFIXO}.csv",
        colunas,
        [
            do_max("T2", BRUNO, "2026-11-01"),
            do_max("T3", CARLA, "2026-12-01"),
            do_max("T9", GABI, "2026-01-01"),
        ],
    )
    return raiz


def test_cliente_com_outro_layout_e_outras_regras(recursos, outro):
    resumo = rodar(recursos, regras=regras_do_outro())

    assert set(resumo.entradas) == {"erp", "max"} and resumo.avisos == []
    assert sorted(p.name for p in outro.iterdir()) == ["erp", "max"]
    (inclusao,) = ler(recursos, "inclusao", "Batimento_OUTRO_1_extra")
    assert (inclusao["PARCELA"], inclusao["VALOR"]) == ("T1", "1234,50")
    assert (inclusao["VENCIMENTO"], inclusao["NOME / RAZAO SOCIAL"]) == ("01/11/2026", "JOSE")
    assert inclusao["CNPJ CREDOR"] == "11.222.333/0001-81"
    (baixa,) = ler(recursos, "baixa", "Baixa_OUTRO_1_extra")
    assert (baixa["VALOR RECEBIDO"], baixa["DT. PAGAMENTO"]) == ("11,25", "22/12/2026")
    assert (baixa["VALOR DA PARCELA"], baixa["STATUS ACORDO"]) == ("10,00", "7")
    devolucao = ler(recursos, "devolucao", "Devolucao_OUTRO_1_extra")
    assert [(d["PARCELA"], d["STATUS"]) for d in devolucao] == [("T3", "55"), ("T9", "55")]
    tratada = ler(recursos, "erp_tratada", "erp_tratada")
    assert [t["CHAVE"] for t in tratada] == ["T1", "T2", "T3"] and tratada[0]["CIDADE"] == ""
    # Não ter a coluna de empresa não é um erro de cada parcela.
    assert ler(recursos, "inconsistencias", "erp_inconsistencias") is None


def test_valor_que_so_vale_em_outro_formato_nao_passa(recursos, outro):
    caminho = outro / "erp" / "base.csv"
    caminho.write_bytes(caminho.read_bytes().replace(b'"1,234.50"', b'"1234,50"'))
    with pytest.raises(ErroOperacao) as erro:
        rodar(recursos, regras=regras_do_outro(), confirmar_data=True)
    assert erro.value.codigo == "VALOR_INVALIDO"


def test_coluna_nova_so_passa_se_as_regras_deixarem(recursos, outro):
    rigida = mudar(regras_do_outro(), base={"aceitar_outras_colunas": False})
    with pytest.raises(ErroOperacao, match="1 coluna"):
        rodar(recursos, regras=rigida)


def test_etapas_desligadas_nao_geram_arquivo(recursos, pastas):
    regras = mudar(etapas={"inclusao": False, "contatos": False, "baixa": False, "devolucao": False})
    resumo = rodar(recursos, regras=regras)
    assert {a.caminho.split("/")[0] for a in resumo.arquivos} == {
        "max_tratada",
        "inconsistencias",
        "vic_tratada",
        "blacklist",
    }
    assert resumo.desligadas == ["inclusão", "contatos", "baixa", "devolução"]
    assert resumo.avisos == []  # sem devolução, a lista de acordos não faz falta


def test_parcela_paga_nao_e_devolvida_mesmo_sem_gerar_a_baixa(recursos, pastas):
    rodar(recursos, regras=mudar(etapas={"baixa": False}))
    devolvidas = {r["PARCELA"] for r in ler(recursos, "devolucao", "Devolucao_VIC_1_extra")}
    assert "90003-1" not in devolvidas and "90002-1" in devolvidas


def test_judicial_e_acordo_podem_nao_impedir_a_devolucao(recursos, pastas):
    regras = mudar(etapas={"judicial_impede_devolucao": False, "acordo_impede_devolucao": False})
    rodar(recursos, regras=regras)
    extra = {r["PARCELA"] for r in ler(recursos, "devolucao", "Devolucao_VIC_1_extra")}
    judicial = {r["PARCELA"] for r in ler(recursos, "devolucao", "Devolucao_VIC_2_jud")}
    assert "90005-1" in extra and judicial == {"90007-1"}


def test_limite_e_prazo_vem_das_regras(recursos, pastas):
    resumo = rodar(recursos, regras=mudar(limites={"limite_sem_autorizacao": 0.5}))
    assert "passa de 0,5%" in " ".join(resumo.avisos)
    assert ler(recursos, "inclusao", "Batimento_VIC_1_extra") is None


# --- Pasta de entrada por data -----------------------------------------------------------------


def test_so_vale_o_arquivo_da_pasta_do_dia(recursos, pastas):
    outra = pastas.with_name("2026-12-22")
    outra.mkdir()
    (pastas / "max").rename(outra / "max")
    with pytest.raises(ErroOperacao) as erro:
        rodar(recursos)
    assert erro.value.codigo == "ENTRADA_AUSENTE" and str(pastas / "max") in erro.value.mensagem


def test_blacklist_vale_ate_chegar_outra(recursos, pastas):
    antiga, velha, futura = (pastas.with_name(d) for d in ("2026-12-21", "2026-12-14", "2026-12-24"))
    planilha = pastas / "blacklist" / "Blacklist_VIC_2026-12-18.xlsx"
    (antiga / "blacklist").mkdir(parents=True)
    planilha.rename(antiga / "blacklist" / planilha.name)
    for pasta in (velha, futura, pastas.with_name("anotações")):
        pasta.mkdir()
        gravar_blacklist(pasta, (HUGO, "PADRAO"))
    resumo = rodar(recursos)
    assert resumo.entradas["blacklist"]["arquivo"].endswith("(da pasta 2026-12-21)")
    assert ler(recursos, "blacklist", "Devolucao_Blacklist_Sem_Baixa_VIC_1_extra")[0]["PARCELA"] == "90004-1"

    gravar_blacklist(pastas, (ELISA, "PADRAO"))
    assert "pasta" not in rodar(recursos, refazer=True).entradas["blacklist"]["arquivo"]


def test_blacklist_com_nome_errado_nao_cai_na_antiga(recursos, pastas):
    antiga = pastas.with_name("2026-12-10")
    antiga.mkdir()
    gravar_blacklist(antiga, (HUGO, "PADRAO"))
    planilha = next((pastas / "blacklist").iterdir())
    errada = planilha.rename(planilha.with_name("Blacklist VIC nova.xlsx"))
    with pytest.raises(ErroOperacao, match="nenhum com o nome"):
        rodar(recursos)
    errada.unlink()
    assert "há 13 dias" in " ".join(rodar(recursos).avisos)


def test_paga_de_quem_esta_na_blacklist_volta_se_nao_ha_baixa(recursos, pastas):
    gravar_blacklist(pastas, (CARLA, "PADRAO"))
    resumo = rodar(recursos, regras=mudar(etapas={"baixa": False}))
    voltam = ler(recursos, "blacklist", "Devolucao_Blacklist_VIC_1_extra")
    assert [r["PARCELA"] for r in voltam] == ["90003-1"] and resumo.numeros["baixa"] == 0


def test_zip_com_dados_estragados_e_explicado(recursos, pastas):
    solto = pastas / "max" / f"MaxSmart_{SUFIXO}.csv"
    pacote = solto.with_suffix(".zip")
    with zipfile.ZipFile(pacote, "w", zipfile.ZIP_DEFLATED) as aberto:
        aberto.write(solto, solto.name)
    solto.unlink()
    dados = bytearray(pacote.read_bytes())
    inicio = 30 + len(solto.name)
    dados[inicio : inicio + 40] = b"\xff" * 40
    pacote.write_bytes(dados)
    assert "não foi possível ler" in conferir_com_arquivos(do_cliente(recursos), regras_da_vic())[1][2]


def test_sem_nenhuma_blacklist_diz_onde_colocar(recursos, pastas):
    next((pastas / "blacklist").iterdir()).unlink()
    with pytest.raises(ErroOperacao) as erro:
        rodar(recursos)
    assert erro.value.codigo == "LISTA_AUSENTE" and str(pastas / "blacklist") in erro.value.mensagem


# --- Versões -----------------------------------------------------------------------------------


def test_comparar_mostra_so_o_que_mudou():
    antes = regras_da_vic().model_dump(mode="json")
    depois = mudar(
        cobranca={"dias_incluir": 120, "tipos_cobrados": ["ITBI", "PROSOLUTO", "TAXA"]},
        chave={"chave_campos": ["PARCELA", "NUMERO_CONTRATO"]},
    ).model_dump(mode="json")
    mudancas = {m.campo: m for m in comparar(antes, depois)}
    assert set(mudancas) == {"dias_incluir", "tipos_cobrados", "chave_campos"}
    assert (mudancas["dias_incluir"].antes, mudancas["dias_incluir"].depois) == (91, 120)
    assert mudancas["tipos_cobrados"].entrou == ("TAXA",)
    assert mudancas["tipos_cobrados"].saiu == ("EVOLUCAO DE OBRA",)
    assert mudancas["chave_campos"].depois == "PARCELA, NUMERO_CONTRATO"
    nomes = antes["empreendimentos"]["empreendimentos"]
    invertido = antes | {"empreendimentos": {"empreendimentos": dict(reversed(nomes.items()))}}
    assert comparar(antes, invertido) == []


def test_conferencia_usa_os_ultimos_arquivos_sem_mostrar_dados(recursos, pastas):
    ambiente = do_cliente(recursos)
    base, do_max, *_ = conferir_com_arquivos(ambiente, regras_da_vic())
    assert base[1] and "205 primeiras linhas" in base[2]
    assert do_max[1] and "1 com parcela fora do formato" in do_max[2]  # uma só não é erro das regras
    ruins = mudar(
        base={"formato_data": "amd", "formato_valor": "ponto"},
        cobranca={"situacoes_aberto": ["X"], "situacoes_pago": ["Y"], "tipos_cobrados": ["Z"]},
        max={"colunas_max": regras_da_vic().max.colunas_max | {"PARCELA": "TITULO"}},
    )
    base, do_max, *_ = conferir_com_arquivos(ambiente, ruins)
    assert not base[1] and base[2].count("205") == 4 and "204 com valor" in base[2]
    assert not do_max[1] and "TITULO" in do_max[2]
    vazio = recursos.ambiente.do_cliente("sem-nada")
    assert all(certo and "Ainda não há" in texto for _, certo, texto in conferir_com_arquivos(vazio, ruins))


def test_versao_antiga_que_nao_vale_mais_e_explicada(recursos, abrir):
    with recursos.sessoes.begin() as sessao:
        sessao.query(IntegracaoRegrasBatimento).update({"conteudo_json": "{}"})
    with recursos.sessoes() as sessao, pytest.raises(ErroOperacao, match="versão 1"):
        regras_publicadas(sessao, 1)
    tela = abrir().http.get("/batimento")
    assert tela.status_code == 200 and "não vale mais" in tela.text


# --- Telas -------------------------------------------------------------------------------------

BASE = "/cadastros/clientes/1/batimento"


def test_cada_parte_tem_o_seu_botao_de_alterar(abrir):
    nav = abrir()
    assert nav.http.get(BASE).text.count('name="secao"') == 15
    assert nav.http.post(f"{BASE}/rascunho", data={"origem": "atual", "secao": "nada"}).status_code == 404
    dados = {"origem": "atual", "secao": "cobranca"}
    resposta = nav.http.post(f"{BASE}/rascunho", data=dados, follow_redirects=False)
    assert resposta.headers["location"] == f"{BASE}/secoes/cobranca"
    nav.salvar(f"{BASE}/secoes/cobranca", dias_incluir="121")
    com_rascunho = nav.http.get(BASE).text
    assert "→ 121" in com_rascunho and f'action="{BASE}/publicar"' in com_rascunho
    assert com_rascunho.count(f'href="{BASE}/secoes/') == 15


def test_alterar_conferir_e_publicar_pela_tela(abrir, recursos, pastas):
    nav = abrir()
    pagina = nav.http.get(BASE).text
    assert "Versão 1" in pagina and "CPFCNPJ_CLIENTE =&gt; *CPF/CNPJ" in pagina
    assert nav.salvar(BASE, f"{BASE}/rascunho") == BASE
    assert nav.http.post(f"{BASE}/rascunho", data={"origem": "atual"}).status_code == 409
    assert "Nada, por enquanto" in nav.http.get(BASE).text
    revisao = nav.formulario(BASE, f"{BASE}/descartar")["revisao"]
    igual = nav.http.post(f"{BASE}/publicar", data={"revisao": revisao})
    assert igual.status_code == 409 and "igual à versão publicada" in igual.text

    nav.salvar(f"{BASE}/secoes/cobranca", dias_incluir="121")
    nav.salvar(f"{BASE}/secoes/limites", variacao_da_base="2,5")
    pagina = nav.http.get(BASE).text
    assert "Dias de atraso para incluir: 91 → 121" in pagina and ": 1 → 2,5" in pagina
    assert "205 primeiras linhas" in pagina
    with recursos.sessoes() as sessao:  # até publicar, vale a versão 1
        assert regras_publicadas(sessao, 1).regras == regras_da_vic()

    nav.salvar(BASE, f"{BASE}/publicar")
    with recursos.sessoes() as sessao:
        publicadas = regras_publicadas(sessao, 1)
        evento = sessao.query(IntegracaoHistorico).filter_by(evento="REGRAS_BATIMENTO_PUBLICADAS").all()[-1]
    assert (publicadas.versao, publicadas.regras.cobranca.dias_incluir) == (2, 121)
    assert evento.usuario == "admin" and "cobranca.dias_incluir" in evento.detalhe_json
    assert "91 → 121" in nav.http.get(BASE).text
    antiga = nav.http.get(f"{BASE}/versoes/1")
    assert antiga.status_code == 200 and "<td>91</td>" in antiga.text
    assert (
        nav.http.get(f"{BASE}/versoes/0").status_code == nav.http.get(f"{BASE}/versoes/9").status_code == 404
    )

    nav.http.post("/batimento", data={"cliente": "Vick", "dia": DIA.isoformat()})
    ciclo(recursos)
    assert "Regras do batimento: versão 2" in nav.http.get("/batimento/1").text


def test_abrir_e_salvar_cada_parte_nao_muda_nada(abrir, recursos):
    nav = abrir()
    nav.salvar(BASE, f"{BASE}/rascunho")
    for secao in RegrasBatimento.model_fields:
        nav.salvar(f"{BASE}/secoes/{secao}")
    assert "Nada, por enquanto" in nav.http.get(BASE).text


def test_erros_na_tela_nao_gravam(abrir, recursos):
    nav = abrir()
    nav.salvar(BASE, f"{BASE}/rascunho")
    secao = f"{BASE}/secoes/base"
    dados = nav.formulario(secao)
    colunas = dados["colunas_base"].replace("NUMERO_CONTRATO =>", "NUMERO_CONTRATO =")
    resposta = nav.http.post(secao, data=dados | {"colunas_base": colunas})
    assert resposta.status_code == 422 and "cada linha precisa de um único" in resposta.text
    assert "NUMERO_CONTRATO =" in resposta.text  # o que foi digitado não se perde
    assert nav.enviar(f"{BASE}/secoes/limites", limite_sem_autorizacao="x").status_code == 422
    assert nav.enviar(f"{BASE}/secoes/limites", limite_sem_autorizacao="0").status_code == 422

    # Vale na própria parte, mas não junto das outras: aparece na página e impede a publicação.
    nav.salvar(f"{BASE}/secoes/chave", chave_campos="BAIRRO")
    nav.salvar(
        secao, colunas_base="\n".join(x for x in dados["colunas_base"].split("\r\n") if "BAIRRO" not in x)
    )
    pagina = nav.http.get(BASE).text
    assert "a chave usa BAIRRO" in pagina and f'action="{BASE}/publicar"' not in pagina
    revisao = nav.formulario(BASE, f"{BASE}/descartar")["revisao"]
    assert nav.http.post(f"{BASE}/publicar", data={"revisao": revisao}).status_code == 409


def test_duas_pessoas_no_mesmo_rascunho(abrir, recursos):
    nav = abrir()
    nav.salvar(BASE, f"{BASE}/rascunho")
    velho = nav.formulario(f"{BASE}/secoes/limites")
    nav.salvar(f"{BASE}/secoes/limites", variacao_da_base="3")
    atrasada = nav.http.post(f"{BASE}/secoes/limites", data=velho)
    assert atrasada.status_code == 422 and "mudou depois" in atrasada.text
    assert nav.http.post(f"{BASE}/publicar", data={"revisao": velho["revisao"]}).status_code == 409
    assert nav.http.post(f"{BASE}/descartar", data={"revisao": velho["revisao"]}).status_code == 409
    nav.salvar(BASE, f"{BASE}/descartar")
    assert "Versão 1" in nav.http.get(BASE).text
    assert nav.http.get(f"{BASE}/secoes/limites").status_code == 409
    # A página do rascunho descartado não publica o que veio depois.
    primeira = str(int(velho["revisao"]) + 1)
    nav.salvar(BASE, f"{BASE}/rascunho")
    assert nav.http.post(f"{BASE}/descartar", data={"revisao": primeira}).status_code == 409


def test_cliente_novo_comeca_pelo_modelo_ou_por_outro_cliente(abrir, recursos):
    with recursos.sessoes.begin() as sessao:
        sessao.query(IntegracaoRegrasBatimento).delete()
        publicar_regras(sessao, 1, mudar(cobranca={"dias_incluir": 200}))
    nav = abrir()
    cadastro = nav.salvar("/cadastros/clientes/novo", codigo="Novo", nome="Cliente novo", pessoas_id="5")
    pagina = f"{cadastro}/batimento"
    assert pagina in nav.http.get(cadastro).text
    assert "ainda não tem regras" in nav.http.get("/batimento?cliente=Novo").text
    for caminho in ("/batimento", "/batimento/pastas"):
        recusa = nav.http.post(caminho, data={"cliente": "Novo", "dia": DIA.isoformat()})
        assert recusa.status_code == 409 and "não tem regras" in recusa.text

    for origem, dias in (("vic", 91), ("1", 200)):
        nav.salvar(pagina, f"{pagina}/rascunho", origem=origem)
        assert nav.formulario(f"{pagina}/secoes/cobranca")["dias_incluir"] == str(dias)
        nav.salvar(pagina, f"{pagina}/descartar")
    for origem, codigo in (("atual", 409), ("99", 409), ("x", 422), ("²", 422)):
        assert nav.http.post(f"{pagina}/rascunho", data={"origem": origem}).status_code == codigo

    nav.salvar(pagina, f"{pagina}/rascunho", origem="vic")
    # O que identifica o cliente não vem da cópia, e sem isso não publica.
    tela = nav.http.get(pagina).text
    assert "Identificação nos arquivos gerados › CNPJ do credor" in tela
    assert f'action="{pagina}/publicar"' not in tela
    saida = {"nome_nos_arquivos": "NOVO", "cnpj_credor": "11.222.333/0001-81"}
    nav.salvar(f"{pagina}/secoes/saida", **saida, observacao_contatos="Base Novo")
    nav.salvar(pagina, f"{pagina}/publicar")
    criadas = nav.http.post("/batimento/pastas", data={"cliente": "Novo", "dia": DIA.isoformat()})
    assert criadas.headers["location"] == "/batimento?cliente=Novo&dia=2026-12-23"
    raiz = do_cliente(recursos, "Novo").batimento_entrada / "2026-12-23"
    assert sorted(p.name for p in raiz.iterdir()) == ["acordos", "blacklist", "judicial", "max", "vic"]
    tela = nav.http.get(criadas.headers["location"]).text
    assert str(raiz) in tela and 'value="2026-12-23"' in tela
    assert nav.http.get("/batimento?cliente=Novo&dia=").status_code == 200


def test_regras_so_para_administrador(abrir, recursos):
    nav = abrir("operadora")
    assert nav.http.get(BASE).status_code == 403
    assert nav.http.post(f"{BASE}/rascunho", data={"origem": "vic"}).status_code == 403
    futuro = {"cliente": "Vick", "dia": "2999-01-01"}
    assert nav.http.post("/batimento/pastas", data=futuro).status_code == 409
    assert (
        nav.http.post("/batimento/pastas", data=futuro | {"cliente": "x", "dia": "2026-12-23"}).status_code
        == 409
    )


def test_pedido_na_fila_usa_as_regras_do_momento_em_que_comeca(recursos, pastas):
    with recursos.sessoes.begin() as sessao:
        pedido = enfileirar_batimento(sessao, "Vick", DIA, Opcoes(), "teste").id
        sessao.query(IntegracaoRegrasBatimento).update({"versao": 5})
    ciclo(recursos)
    with recursos.sessoes() as sessao:
        assert '"versao_regras": 5' in sessao.get(IntegracaoBatimento, pedido).resumo_json


def test_rascunho_nao_libera_o_batimento(recursos):
    novo = cadastrar(recursos, "Novo", com_regras=False)
    with recursos.sessoes.begin() as sessao:
        criar_rascunho(sessao, novo, regras_da_vic().model_dump(mode="json"), "teste", "teste")
        with pytest.raises(ErroOperacao, match="não tem regras"):
            regras_publicadas(sessao, novo)
