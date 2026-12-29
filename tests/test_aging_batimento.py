# ruff: noqa: F401, F811 - as fixtures dos outros testes chegam por importação
"""Aging do batimento: desligar por etapa, contar de outra data e dividir em campanhas. Dados fictícios."""

import json

import pytest
from pydantic import ValidationError

from integracao_titulos.batimento.cadastro import comparar, conferir_com_arquivos, ler_conteudo
from integracao_titulos.batimento.parametros import RegrasBatimento, regras_da_vic
from integracao_titulos.batimento.parametros_saida import NOMES_GERADOS
from integracao_titulos.modelos import IntegracaoRegrasBatimento
from test_batimento import ANA, BRUNO, GABI, do_cliente, ler, maximo, pastas, recursos, rodar, vic
from test_cadastros import abrir
from test_parametros_batimento import devolvidas, falha, incluidas, na_base, no_max, parcelas
from test_regras_batimento import BASE, mudar

FAIXAS = {"0": "78", "181": "58", "1800": "94"}
ANUENCIA = {"aging_desde": "DATA CONTRATO"}


def desde(contrato, parcela, cpf, data, **mudancas):
    """Uma parcela que vence em 10/08/2026, com outra data para o aging."""
    return vic(contrato, parcela, cpf, **{"DATA CONTRATO": data}, **mudancas)


@pytest.mark.parametrize(
    ("campos", "mensagem"),
    [
        ({"aging_desde": "NADA"}, "não tem a coluna"),
        ({"faixas_aging": {"x": "78"}}, "número de dias"),
        ({"faixas_aging": {"-1": "78"}}, "número de dias"),
        ({"faixas_aging": {"0": "78", "00": "58"}}, "mesmo começo"),
        ({"faixas_aging": {"92": "78"}}, "começar em 91"),
        ({"faixas_aging": {"1": "78"}, "aging_inclusao": False, "aging_devolucao": False}, "começar em 0"),
        ({"faixas_aging": {"91": "78"}, "faixa_conta": "da_parcela"}, "começar em 0"),
        ({"faixas_aging": {"0": "a/b"}}, "pattern"),
        ({"faixas_aging": {"0": "78", "181": "78"}}, "mesmo nome"),
        ({"faixas_aging": {"0": "2_JUD"}}, "mesmo nome"),
        ({"aging_inclusao": False}, "entraria e seria devolvida"),
        ({"dias_incluir": 31}, "entraria e seria devolvida"),
    ],
)
def test_valores_recusados(campos, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        mudar(cobranca=campos)


def test_a_coluna_do_aging_precisa_estar_na_base():
    colunas = {c: v for c, v in regras_da_vic().base.colunas_base.items() if c != "DATA CONTRATO"}
    with pytest.raises(ValidationError, match="o aging conta desde DATA CONTRATO"):
        mudar(base={"colunas_base": colunas}, cobranca=ANUENCIA)
    desligado = {"aging_inclusao": False, "aging_devolucao": False}
    assert mudar(base={"colunas_base": colunas}, cobranca=ANUENCIA | desligado)


def test_nomes_iguais_para_as_faixas_sao_recusados():
    nomes = NOMES_GERADOS | {"inclusao": "inclusao/B_{data}"}
    regras = {"nomes_gerados": nomes, "separar_judicial": False}
    assert mudar(gerados=regras)
    with pytest.raises(ValidationError, match="mesmo nome"):
        mudar(gerados=regras, cobranca={"faixas_aging": FAIXAS})


def test_so_a_devolucao_pode_ter_aging_se_nao_ha_inclusao(recursos, pastas):
    etapas = {"inclusao": False, "contatos": False}
    regras = mudar(cobranca={"aging_inclusao": False, "dias_devolver": 200}, etapas=etapas)
    na_base(pastas, vic("90002", "9", BRUNO))
    no_max(pastas, maximo("90002-9", BRUNO))
    rodar(recursos, regras=regras, autorizar_devolucao=True)
    assert "90002-9" in devolvidas(recursos)


def test_sem_aging_entra_tudo_e_so_volta_quem_saiu_da_base(recursos, pastas):
    recente = {"*VENCIMENTO": "20/12/2026"}
    na_base(pastas, vic("90008", "1", BRUNO, **recente), vic("90008", "2", BRUNO, **recente))
    no_max(pastas, maximo("90008-2", BRUNO, VENCIMENTO="2026-12-20"), maximo("90008-3", BRUNO))
    rodar(recursos)
    assert "90008-1" not in incluidas(recursos)
    rodar(recursos, regras=mudar(cobranca={"aging_inclusao": False, "aging_devolucao": False}), refazer=True)
    assert {"90001-1001", "90001-1002", "90008-1"} <= incluidas(recursos)
    voltam = devolvidas(recursos)
    assert "90008-3" in voltam and "90008-2" not in voltam


def test_aging_so_na_inclusao_nao_devolve_a_recente(recursos, pastas):
    data = {"*VENCIMENTO": "20/12/2026"}
    na_base(pastas, vic("90008", "1", GABI, **data), vic("90008", "2", ANA, **data))
    no_max(pastas, maximo("90001-1001", ANA, STATUS_TITULO="Liquidado com Acordo"))
    por_parcela = {"conta_atraso": "por_parcela"}
    no_max(pastas, maximo("90008-2", ANA, VENCIMENTO="2026-12-20"))
    rodar(recursos, regras=mudar(cobranca=por_parcela))
    assert "90008-2" in devolvidas(recursos)
    rodar(recursos, regras=mudar(cobranca=por_parcela | {"aging_devolucao": False}), refazer=True)
    assert "90008-2" not in devolvidas(recursos) and "90008-1" not in incluidas(recursos)


def test_aging_de_outra_data(recursos, pastas):
    na_base(
        pastas,
        desde("90008", "1", BRUNO, "01/12/2026"),  # venceu há muito, mas o aging é de 22 dias
        desde("90009", "1", ANA, "01/06/2026", **{"*VENCIMENTO": "20/12/2026"}),
        desde("90009", "2", ANA, "01/06/2026", **{"*VENCIMENTO": "20/12/2026"}),
    )
    no_max(pastas, maximo("90009-2", ANA, VENCIMENTO="2026-12-20"), maximo("90008-9", BRUNO))
    rodar(recursos, regras=mudar(cobranca=ANUENCIA | {"conta_atraso": "por_parcela"}))
    assert incluidas(recursos) == {"90009-1"}
    # Pelo vencimento ela seria recente; o que vale é a data da base.
    assert "90009-2" not in devolvidas(recursos)


def test_quem_entrou_pelo_atraso_de_outra_parcela_nao_volta(recursos, pastas):
    na_base(
        pastas,
        desde("90009", "1", BRUNO, "01/06/2026", **{"*VENCIMENTO": "10/03/2027"}),
        desde("90009", "2", BRUNO, "01/12/2026"),
    )
    regras = mudar(cobranca=ANUENCIA | {"so_vencidas": True})
    rodar(recursos, regras=regras)
    assert incluidas(recursos) == {"90009-2"}
    no_max(pastas, maximo("90009-2", BRUNO))  # no dia seguinte
    rodar(recursos, regras=regras, refazer=True)
    assert "90009-2" not in devolvidas(recursos) and not incluidas(recursos)


@pytest.mark.parametrize("data", ["", "31/02/2026"])
def test_sem_a_data_do_aging(recursos, pastas, data):
    todas = lambda c, p, cpf: desde(c, p, cpf, "01/06/2026")  # noqa: E731
    na_base(pastas, todas("90009", "1", ANA), desde("90009", "2", ANA, data), desde("90009", "3", ANA, data))
    no_max(pastas, maximo("90009-3", ANA))
    resumo = rodar(recursos, regras=mudar(cobranca=ANUENCIA))
    assert incluidas(recursos) == {"90009-1"} and "90009-3" not in devolvidas(recursos)
    assert "sem data válida em DATA CONTRATO" in " ".join(resumo.avisos)
    motivos = {p["motivo_inconsistencia"] for p in ler(recursos, "inconsistencias", "vic_inconsistencias")}
    assert "data do aging vazia ou inválida;" in motivos

    regras = mudar(cobranca=ANUENCIA | {"sem_data_aging": "vencimento"})
    resumo = rodar(recursos, regras=regras, refazer=True)
    assert "90009-2" in incluidas(recursos) and "tiveram o aging contado do vencimento" in " ".join(
        resumo.avisos
    )
    parar = mudar(cobranca=ANUENCIA | {"sem_data_aging": "parar"})
    mensagem = falha(recursos, "AGING_SEM_DATA", parar, refazer=True)
    assert "DATA CONTRATO" in mensagem and ANA not in mensagem


def test_faixas_viram_campanhas_da_inclusao(recursos, pastas):
    def vence(parcela, data, cpf=BRUNO):
        return vic("90008", parcela, cpf, **{"*VENCIMENTO": data})

    na_base(
        pastas,
        vence("1", "26/06/2026"),  # 180 dias
        vence("2", "25/06/2026"),  # 181
        vence("3", "19/01/2022"),  # 1799
        vence("4", "18/01/2022"),  # 1800
        vence("5", "10/01/2027"),  # por vencer
        vence("6", "25/06/2026", GABI),  # judicial
    )
    por_parcela = {"faixas_aging": dict(reversed(FAIXAS.items())), "faixa_conta": "da_parcela"}
    resumo = rodar(recursos, regras=mudar(cobranca=por_parcela))

    def campanha(nome):
        return parcelas(recursos, "inclusao", f"Batimento_VIC_{nome}")

    assert campanha("78") == {"90001-1001", "90001-1002", "90008-1", "90008-5"}
    assert campanha("58") == {"90008-2", "90008-3"} and campanha("94") == {"90008-4"}
    assert "90008-6" in campanha("2_jud") and not campanha("1_extra")
    linhas = sum(a.linhas for a in resumo.arquivos if a.caminho.startswith("inclusao/"))
    assert linhas == resumo.numeros["inclusao"]
    assert parcelas(recursos, "baixa", "Baixa_VIC_1_extra", "NUMERO DOC")  # só a inclusão se divide

    rodar(recursos, regras=mudar(cobranca={"faixas_aging": FAIXAS}), refazer=True)
    assert campanha("94") == {f"90008-{n}" for n in range(1, 6)} and not campanha("58")
    rodar(
        recursos,
        regras=mudar(cobranca={"faixas_aging": FAIXAS}, gerados={"separar_judicial": False}),
        refazer=True,
    )
    assert "90008-6" in campanha("58") and not campanha("2_jud")


def test_conferencia_mostra_a_data_do_aging_fora_do_formato(recursos, pastas):
    base = conferir_com_arquivos(do_cliente(recursos), mudar(cobranca=ANUENCIA))[0]
    assert not base[1] and "data do aging que não segue o formato" in base[2]
    assert "aging" not in conferir_com_arquivos(do_cliente(recursos), regras_da_vic())[0][2]


def test_versao_sem_os_campos_e_a_tela(abrir, recursos):
    atual = regras_da_vic().model_dump(mode="json")
    novos = [c for c in atual["cobranca"] if "aging" in c or c == "faixa_conta"]
    assert len(novos) == 7
    antiga = atual | {"cobranca": {c: v for c, v in atual["cobranca"].items() if c not in novos}}
    assert RegrasBatimento.model_validate(antiga) == regras_da_vic()
    with recursos.sessoes.begin() as sessao:
        sessao.query(IntegracaoRegrasBatimento).update({"conteudo_json": json.dumps(antiga)})
    with recursos.sessoes() as sessao:
        assert comparar(ler_conteudo(sessao.query(IntegracaoRegrasBatimento).one()), atual) == []
    nav, pagina = abrir(), f"{BASE}/secoes/cobranca"
    nav.salvar(BASE, f"{BASE}/rascunho")
    nav.salvar(pagina)
    assert "Nada, por enquanto" in nav.http.get(BASE).text
    nav.salvar(pagina, faixas_aging="0 => 78\n181 => 58", aging_desde="data contrato")
    tela = nav.http.get(BASE).text
    assert "Coluna com a data de início do aging: VENCIMENTO → DATA CONTRATO" in tela
    assert "entrou 0 =&gt; 78; 181 =&gt; 58" in tela
    assert nav.enviar(pagina, faixas_aging="100 => 78").status_code == 422
