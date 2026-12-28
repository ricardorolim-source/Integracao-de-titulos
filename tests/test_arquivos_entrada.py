# ruff: noqa: F401, F811 - as fixtures dos outros testes chegam por importação
"""Pasta do cliente e nomes dos arquivos de entrada, com um ou vários arquivos. Dados fictícios."""

import csv
import json
import os
import zipfile
from datetime import date, datetime

import pytest
from pydantic import ValidationError

from conftest import publicar_regras
from integracao_titulos.batimento.cadastro import conferir_com_arquivos, ler_conteudo, regras_publicadas
from integracao_titulos.batimento.colunas import COLUNAS_MAX, COLUNAS_VIC
from integracao_titulos.batimento.parametros import aceita_nome, regras_da_vic
from integracao_titulos.batimento.rotina import criar_pastas_entrada
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.modelos import IntegracaoRegrasBatimento
from test_batimento import (
    ANA,
    BRUNO,
    DIA,
    ELISA,
    GABI,
    HUGO,
    SUFIXO,
    cadastrar,
    do_cliente,
    gravar_csv,
    ler,
    maximo,
    pastas,
    recursos,
    rodar,
    vic,
)
from test_cadastros import abrir
from test_regras_batimento import BASE, mudar


def falha(recursos, codigo, **argumentos):
    with pytest.raises(ErroOperacao) as erro:
        rodar(recursos, **argumentos)
    assert erro.value.codigo == codigo, erro.value.mensagem
    return erro.value.mensagem


def dividir(caminho, outro, colunas, onde):
    """Passa para `outro` as linhas a partir de `onde`."""
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        linhas = list(csv.reader(arquivo, delimiter=";"))[1:]
    gravar_csv(caminho, colunas, linhas[:onde])
    gravar_csv(outro, colunas, linhas[onde:])


def saidas(recursos):
    raiz = do_cliente(recursos).batimento_saida / DIA.isoformat()
    return {p.relative_to(raiz): p.read_bytes() for p in raiz.rglob("*.csv")}


# --- Parâmetros --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("campos", "mensagem"),
    [
        ({"arquivos_max": []}, "at least 1"),
        ({"arquivos_max": ["../MaxSmart*.csv"]}, "só o nome"),
        ({"arquivos_max": ["C:MaxSmart.csv"]}, "só o nome"),
        ({"arquivos_base": ["base.xlsx"]}, "terminado em"),
        ({"arquivos_acordos": ["A*", "A*"]}, "repetido"),
        ({"pasta_cliente": "input/Vick"}, "caminho completo"),
        ({"pasta_cliente": os.path.abspath("Vick/2026-12-23")}, "sem a do dia"),
    ],
)
def test_parametros_invalidos(campos, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        mudar(arquivos=campos)


def test_coringas():
    assert aceita_nome("MAXSMART_1.CSV", ("maxsmart*",)) and aceita_nome("a1.csv", ("a?.csv",))
    assert aceita_nome("x[1].csv", ("x[1]*",)) and not aceita_nome("x1.csv", ("x[1]*",))
    assert not aceita_nome("outro.csv", ("MaxSmart*", "Max.zip"))


def test_versao_gravada_antes_dos_nomes_continua_valendo(recursos, abrir):
    with recursos.sessoes.begin() as sessao:
        registro = sessao.query(IntegracaoRegrasBatimento).one()
        antigo = json.loads(registro.conteudo_json)
        del antigo["arquivos"]
        registro.conteudo_json = json.dumps(antigo)
    with recursos.sessoes() as sessao:
        assert regras_publicadas(sessao, 1).regras == regras_da_vic()
        assert ler_conteudo(sessao.query(IntegracaoRegrasBatimento).one())["arquivos"]["pasta_cliente"] == ""
    nav = abrir()
    pagina = nav.http.get(BASE).text
    assert str(do_cliente(recursos).batimento_entrada.resolve()) in pagina and "*.csv, *.zip" in pagina
    nav.salvar(BASE, f"{BASE}/rascunho")
    assert "Nada, por enquanto" in nav.http.get(BASE).text


# --- Vários arquivos ---------------------------------------------------------------------------


def test_partes_dao_o_mesmo_resultado_que_o_arquivo_inteiro(recursos, pastas):
    # Só a base tratada guarda a ordem das linhas; as partes seguem a ordem dos nomes.
    rodar(recursos)
    inteiro = saidas(recursos)
    dividir(pastas / "vic" / "candiotto.csv", pastas / "vic" / "candiotto_2.csv", COLUNAS_VIC, 3)
    dividir(
        pastas / "max" / f"MaxSmart_{SUFIXO}.csv", pastas / "max" / f"MaxSmart_b_{SUFIXO}.csv", COLUNAS_MAX, 4
    )
    gravar_csv(pastas / "judicial" / f"ClientesJudiciais_2_{SUFIXO}.csv", ["CPF"], [[HUGO]])
    gravar_csv(pastas / "judicial" / f"ClientesJudiciais_3_{SUFIXO}.csv", ["CPF"], [[GABI]])
    regras = mudar(
        arquivos={
            "arquivos_base": ["candiotto*.csv"],
            "arquivos_max": ["MaxSmart*"],
            "arquivos_judicial": ["ClientesJudiciais*"],
        }
    )
    resumo = rodar(recursos, regras=regras, refazer=True)
    assert resumo.numeros["clientes_judiciais"] == 2 and resumo.avisos == []
    assert saidas(recursos) == inteiro
    assert resumo.entradas["vic"]["arquivo"] == "candiotto.csv"
    assert resumo.entradas["vic (2)"]["arquivo"] == "candiotto_2.csv"
    assert {"max", "max (2)", "judicial (3)"} <= set(resumo.entradas)


def test_copias_iguais_contam_uma_vez(recursos, pastas):
    solto = pastas / "max" / f"MaxSmart_{SUFIXO}.csv"
    (pastas / "max" / f"Copia_{SUFIXO}.csv").write_bytes(solto.read_bytes())
    with zipfile.ZipFile(pastas / "max" / "sem data.zip", "w") as pacote:
        pacote.write(solto, "outro nome.csv")
    assert "max (2)" not in rodar(recursos).entradas


def test_parcela_da_base_em_dois_arquivos_para(recursos, pastas):
    gravar_csv(pastas / "vic" / "antiga.csv", COLUNAS_VIC, [vic("90002", "1", BRUNO)])
    mensagem = falha(recursos, "ENTRADA_REPETIDA")
    assert "antiga.csv e candiotto.csv" in mensagem and BRUNO not in mensagem
    assert rodar(recursos, regras=mudar(arquivos={"arquivos_base": ["candiotto*"]})).numeros["inclusao"] == 2


def test_poucas_repetidas_entre_as_partes_seguem_como_inconsistencia(recursos, pastas):
    linhas = [vic("80000", str(n), HUGO) for n in range(150)] + [vic("90002", "1", BRUNO)]
    gravar_csv(pastas / "vic" / "parte2.csv", COLUNAS_VIC, linhas)
    assert any("1 parcela(s) em comum" in a for a in rodar(recursos).avisos)
    lidas = ler(recursos, "inconsistencias", "vic_inconsistencias")
    repetidas = [x for x in lidas if "repetida" in x["motivo_inconsistencia"]]
    assert [x["NUMERO_CONTRATO"] for x in repetidas] == ["90002", "90002"]  # a usada e a descartada


def test_uma_parcela_com_outra_situacao_para(recursos, pastas):
    linhas = [vic("80000", str(n), HUGO) for n in range(150)]
    linhas.append(vic("90002", "1", BRUNO, STATUS="BAIXADO", DT_BAIXA="22/12/2026"))
    gravar_csv(pastas / "vic" / "parte2.csv", COLUNAS_VIC, linhas)
    assert "situações diferentes" in falha(recursos, "ENTRADA_REPETIDA")


def test_parte_com_a_data_de_outro_dia_no_nome_para(recursos, pastas):
    gravar_csv(pastas / "max" / "MaxSmart_22_12_26.csv", COLUNAS_MAX, [maximo("97000-1", ANA)])
    assert "MaxSmart_22_12_26.csv" in falha(recursos, "ENTRADA_DE_OUTRO_DIA")


def test_parte_que_pode_ser_de_outro_dia_para(recursos, pastas):
    nova = [vic("95000", "1", ANA)]
    gravar_csv(pastas / "vic" / "parte2.csv", COLUNAS_VIC, nova, dia=date(2026, 12, 22))
    assert "parte2.csv" in falha(recursos, "ENTRADA_DE_OUTRO_DIA")
    # Confirmar aceita outra data, mas a mesma para todas as partes.
    assert "dias diferentes" in falha(recursos, "ENTRADA_DE_OUTRO_DIA", confirmar_data=True)
    ontem = datetime(2026, 12, 22, 12).timestamp()
    os.utime(pastas / "vic" / "candiotto.csv", (ontem, ontem))
    resumo = rodar(recursos, confirmar_data=True)
    assert resumo.entradas["vic (2)"]["arquivo"] == "parte2.csv"
    assert any("foram juntados candiotto.csv, parte2.csv" in a for a in resumo.avisos)
    # No MAX, a data está no nome: um sem data ao lado também é dúvida.
    gravar_csv(pastas / "max" / "resto.csv", COLUNAS_MAX, [maximo("96000-1", ANA)])
    assert "resto.csv" in falha(recursos, "ENTRADA_DE_OUTRO_DIA", confirmar_data=True, refazer=True)


def test_mesmo_nome_em_dois_zips_e_reenvio(recursos, pastas):
    (pastas / "max" / f"MaxSmart_{SUFIXO}.csv").unlink()
    for nome, conteudo in (("a.zip", "x"), ("b.zip", "xy")):
        with zipfile.ZipFile(pastas / "max" / nome, "w") as pacote:
            pacote.writestr(f"MaxSmart_{SUFIXO}.csv", conteudo)
    falha(recursos, "ENTRADA_AMBIGUA")


@pytest.mark.parametrize(("pasta", "coluna"), [("judicial", "CPF_CNPJ"), ("acordos", "CPF_CNPJ")])
def test_uma_lista_vazia_entre_varias_nao_vale(recursos, pastas, pasta, coluna):
    gravar_csv(pastas / pasta / f"Vazia_{SUFIXO}.csv", [coluna], [])
    if pasta == "judicial":
        falha(recursos, "JUDICIAL_VAZIA")
    else:
        assert "veio vazia" in rodar(recursos).avisos[0]


def test_erro_em_uma_das_partes_diz_a_ordem(recursos, pastas):
    ruim = maximo("97000-1", ANA, VENCIMENTO="")
    gravar_csv(pastas / "max" / f"Z_{SUFIXO}.csv", COLUNAS_MAX, [ruim])
    assert f"em: MaxSmart_{SUFIXO}.csv, Z_{SUFIXO}.csv" in falha(recursos, "MAX_INVALIDO")


def test_parte_cortada_pelo_excel(recursos, pastas, monkeypatch):
    monkeypatch.setattr("integracao_titulos.batimento.entradas.LINHAS_DO_EXCEL", 2)
    gravar_csv(pastas / "max" / f"Z_{SUFIXO}.csv", COLUNAS_MAX, [maximo("97000-1", ANA)])
    assert "Excel" in falha(recursos, "ENTRADA_INVALIDA")


# --- Nomes -------------------------------------------------------------------------------------


@pytest.mark.parametrize("pasta", ["base", "max", "judicial", "acordos"])
def test_nome_fora_das_regras_e_explicado(recursos, pastas, pasta):
    mensagem = falha(
        recursos, "ENTRADA_COM_OUTRO_NOME", regras=mudar(arquivos={f"arquivos_{pasta}": ["Certo*.csv"]})
    )
    assert "Certo*.csv" in mensagem


def test_arquivo_ignorado_pelo_nome_gera_aviso(recursos, pastas):
    gravar_csv(pastas / "max" / "MaxSmrt_2.csv", COLUNAS_MAX, [maximo("97000-1", ANA)])
    (pastas / "max" / "~$aberto.csv").write_text("x")
    (pastas / "acordos" / "Thumbs.db").write_text("x")
    (aviso,) = rodar(recursos, regras=mudar(arquivos={"arquivos_max": ["MaxSmart*"]})).avisos
    assert "MaxSmrt_2.csv não foi usado" in aviso and "~$" not in aviso


def test_conferencia_mostra_todos_os_arquivos(recursos, pastas):
    dividir(pastas / "vic" / "candiotto.csv", pastas / "vic" / "c2.csv", COLUNAS_VIC, 3)
    base, _, judicial, acordos = conferir_com_arquivos(do_cliente(recursos), regras_da_vic())
    assert base[1] and "c2.csv" in base[2] and "candiotto.csv" in base[2]
    assert judicial[1:] == (True, f"ClientesJudiciais_{SUFIXO}.csv: 1 cliente(s).") and acordos[1]
    errado = conferir_com_arquivos(do_cliente(recursos), mudar(arquivos={"arquivos_judicial": ["J*"]}))
    assert not errado[2][1] and "J*" in errado[2][2]


# --- Pasta do cliente --------------------------------------------------------------------------


def test_outra_pasta_do_cliente(recursos, pastas, tmp_path):
    ambiente = do_cliente(recursos)
    fora = tmp_path / "recebidos"
    regras = mudar(arquivos={"pasta_cliente": str(fora)})
    ambiente.pastas_permitidas = ""
    with pytest.raises(ErroOperacao, match="INTEG_PASTAS_PERMITIDAS"):
        criar_pastas_entrada(ambiente, DIA, regras)
    recursos.ambiente.pastas_permitidas = str(tmp_path)
    assert "não existe" in falha(recursos, "PASTA_INACESSIVEL", regras=regras)
    assert not fora.exists()
    pastas.parent.rename(fora)
    assert rodar(recursos, regras=regras).numeros["inclusao"] == 2
    assert not pastas.parent.exists()
    assert conferir_com_arquivos(do_cliente(recursos), regras)[0][1]


def test_pasta_de_outro_cliente_nunca(recursos, pastas):
    raiz = recursos.ambiente.batimento_entrada.resolve()
    recursos.ambiente.pastas_permitidas = str(raiz)
    for pasta in (raiz / "Outro", raiz, pastas.parent.resolve() / ".." / "Outro"):
        regras = mudar(arquivos={"pasta_cliente": str(pasta)})
        falha(recursos, "PASTA_DE_OUTRO_CLIENTE", regras=regras)
        ((_, certo, texto),) = conferir_com_arquivos(do_cliente(recursos), regras)
        assert not certo and "só pode usar" in texto


def test_pasta_inacessivel_nao_derruba_as_telas(abrir, recursos, tmp_path, monkeypatch):
    recursos.ambiente.pastas_permitidas = str(tmp_path)
    nav = abrir()
    nav.salvar(BASE, f"{BASE}/rascunho")
    nav.salvar(f"{BASE}/secoes/arquivos", pasta_cliente=str(tmp_path / "rede").replace("rede", ""))
    nav.salvar(BASE, f"{BASE}/publicar")
    nav.salvar(BASE, f"{BASE}/rascunho")

    def negar(_):
        raise PermissionError

    monkeypatch.setattr("pathlib.Path.is_dir", negar)
    for pagina in (BASE, "/batimento?cliente=Vick"):
        resposta = nav.http.get(pagina)
        assert resposta.status_code == 200 and "não está acessível" in resposta.text


def test_dois_clientes_nao_usam_a_mesma_pasta(abrir, recursos, tmp_path):
    recursos.ambiente.pastas_permitidas = str(tmp_path)
    (tmp_path / "a" / "b").mkdir(parents=True)
    outro = cadastrar(recursos, "Outro", com_regras=False)
    with recursos.sessoes.begin() as sessao:
        publicar_regras(sessao, outro, mudar(arquivos={"pasta_cliente": str(tmp_path / "a")}))
    nav = abrir()
    nav.salvar(BASE, f"{BASE}/rascunho")
    for pasta in (tmp_path / "a", tmp_path / "a" / "b", tmp_path):
        recusa = nav.enviar(f"{BASE}/secoes/arquivos", pasta_cliente=str(pasta))
        assert recusa.status_code == 422 and "outro cliente" in recusa.text


def test_pasta_e_nomes_pela_tela(abrir, recursos, pastas):
    nav = abrir()
    propria = str(do_cliente(recursos).batimento_entrada.resolve())
    nav.salvar(BASE, f"{BASE}/rascunho", secao="arquivos")
    secao = f"{BASE}/secoes/arquivos"
    assert propria in nav.http.get(secao).text
    recusa = nav.enviar(secao, pasta_cliente=str(recursos.ambiente.batimento_entrada.resolve() / "Outro"))
    assert recusa.status_code == 422 and "só pode usar" in recusa.text
    assert nav.enviar(secao, arquivos_max="MaxSmart.xlsx").status_code == 422
    assert "Nada, por enquanto" in nav.http.get(BASE).text  # nada do que foi recusado ficou gravado

    nav.salvar(secao, pasta_cliente=propria, arquivos_max="MaxSmart*\r\nMax_*.zip")
    pagina = nav.http.get(BASE).text
    assert "entrou MaxSmart*; Max_*.zip" in pagina and "1 cliente(s)" in pagina
    nav.salvar(BASE, f"{BASE}/publicar")
    with recursos.sessoes() as sessao:
        arquivos = regras_publicadas(sessao, 1).regras.arquivos
    assert (arquivos.pasta_cliente, arquivos.arquivos_max) == (propria, ("MaxSmart*", "Max_*.zip"))
    assert str(pastas.resolve()) in nav.http.get(f"/batimento?cliente=Vick&dia={DIA.isoformat()}").text

    # Quem copia as regras não herda a pasta.
    cadastro = nav.salvar("/cadastros/clientes/novo", codigo="Novo", nome="Cliente novo", pessoas_id="5")
    nova = f"{cadastro}/batimento"
    nav.salvar(nova, f"{nova}/rascunho", origem="1")
    dados = nav.formulario(f"{nova}/secoes/arquivos")
    assert dados["pasta_cliente"] == "" and "MaxSmart*" in dados["arquivos_max"]
