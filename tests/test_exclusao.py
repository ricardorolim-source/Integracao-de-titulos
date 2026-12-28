"""Excluir um cliente apaga tudo o que é dele, no banco e no disco, e nada dos outros."""

import json
import os
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError

from conftest import (
    CABECALHO,
    LINHA_A,
    LINHA_B,
    LINHA_INVALIDA,
    dados_integracao,
    dados_layout,
    gravar,
    publicar_regras,
)
from integracao_titulos import exclusao
from integracao_titulos.batimento.fila import enfileirar_batimento
from integracao_titulos.batimento.rotina import Opcoes
from integracao_titulos.erros import ErroOperacao
from integracao_titulos.exclusao import excluir_cliente
from integracao_titulos.execucoes import cancelar
from integracao_titulos.fila import enfileirar_coleta, enfileirar_reprocessamento, reivindicar
from integracao_titulos.manutencao import criar_rascunho_novo
from integracao_titulos.modelos import (
    Base,
    IntegracaoBatimento,
    IntegracaoCliente,
    IntegracaoExecucao,
    IntegracaoHistorico,
    IntegracaoProcessamento,
    IntegracaoSaida,
    Perfil,
    agora,
)
from integracao_titulos.servico import ciclo
from integracao_titulos.usuarios import salvar_usuario
from integracao_titulos.web.app import criar_app

SENHA = "senha-de-teste-longa"
SEM_CLIENTE = {"IntegracaoUsuarios"}


def coletar(recursos, cliente_id):
    with recursos.sessoes.begin() as sessao:
        execucao_id = enfileirar_coleta(sessao, cliente_id, "teste").id
    ciclo(recursos)
    return execucao_id


@pytest.fixture
def dois(recursos, publicar_config, tmp_path):
    """Dois clientes com registros em todas as tabelas. O primeiro também tem duplicado e reprocessamento."""
    regra = {"ENT_NOME": {"fonte": {"coluna": "NOME"}, "regras": [{"tipo": "trim"}]}}
    ids = []
    for codigo in ("alvo", "outro"):
        pasta = tmp_path / codigo
        pasta.mkdir()
        gravar(pasta, "a.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
        gravar(pasta, "b.csv", CABECALHO, LINHA_B)
        config = dados_integracao(
            pasta,
            [dados_layout(campos=regra)],
            codigo=codigo,
            nome=f"Cliente {codigo}",
            agendamento={"intervalo_minutos": 60},
        )
        ids.append(publicar_config(config))
        coletar(recursos, ids[-1])
        with recursos.sessoes.begin() as sessao:
            publicar_regras(sessao, ids[-1])
            cliente = sessao.get_one(IntegracaoCliente, ids[-1])
            criar_rascunho_novo(sessao, cliente, "novo", "delimitado", "teste")
            enfileirar_batimento(sessao, codigo, date(2026, 12, 23), Opcoes(), "teste")
        ciclo(recursos)
        ambiente = recursos.ambiente.do_cliente(codigo)
        (ambiente.batimento_saida / "2026-12-23").mkdir(parents=True)
        (ambiente.batimento_saida / "2026-12-23" / "baixa.csv").write_text("x")
        (ambiente.batimento_entrada / "2026-12-23" / "vic" / "base.csv").write_text("x")
    gravar(tmp_path / "alvo", "copia.csv", CABECALHO, LINHA_A, LINHA_INVALIDA)
    coletar(recursos, ids[0])
    with recursos.sessoes.begin() as sessao:
        enfileirar_reprocessamento(sessao, 1, "teste", "conferir", layout_id=1)
    ciclo(recursos)
    return ids


def contagens(recursos):
    with recursos.sessoes() as sessao:
        return {
            nome: sessao.scalar(select(func.count()).select_from(tabela))
            for nome, tabela in Base.metadata.tables.items()
            if nome not in SEM_CLIENTE
        }


def no_disco(recursos, codigo):
    raiz = recursos.ambiente.dados_dir
    return sorted(p for p in raiz.rglob("*") if p.is_file() and codigo in p.relative_to(raiz).parts)


def marcar_baixados(recursos):
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoSaida).values(baixada_em=agora()))


def test_apaga_todas_as_dependencias_e_so_deixa_quem_excluiu(recursos, dois):
    assert all(contagens(recursos).values()), "o cenário precisa ter registros em todas as tabelas"
    for cliente_id in dois:
        excluir_cliente(recursos, cliente_id, "ana", 0)
    restantes = {nome: n for nome, n in contagens(recursos).items() if n}
    assert restantes == {"IntegracaoHistorico": 2}
    with recursos.sessoes() as sessao:
        evento = sessao.scalars(select(IntegracaoHistorico).order_by(IntegracaoHistorico.id)).first()
    assert (evento.integracao_id, evento.usuario, evento.evento) == (None, "ana", "CLIENTE_EXCLUIDO")
    detalhe = json.loads(evento.detalhe_json)
    assert (detalhe["codigo"], detalhe["execucoes"], detalhe["arquivos"]) == ("alvo", 3, 3)


def test_nao_toca_no_outro_cliente_nem_na_pasta_de_origem(recursos, dois, tmp_path):
    antes = no_disco(recursos, "outro")
    assert antes and no_disco(recursos, "alvo")
    excluir_cliente(recursos, dois[0], "ana", 0)
    assert no_disco(recursos, "alvo") == [] and no_disco(recursos, "outro") == antes
    assert not (recursos.ambiente.dados_dir / "originais" / "alvo").exists()
    assert len(list((tmp_path / "alvo").iterdir())) == 3
    with recursos.sessoes() as sessao:
        assert sessao.scalars(select(IntegracaoCliente.codigo)).all() == ["outro"]
        assert sessao.scalars(select(IntegracaoExecucao.integracao_id)).all() == [dois[1]]
    coletar(recursos, dois[1])


def test_leva_a_saida_do_batimento_e_deixa_a_entrada(recursos, dois):
    excluir_cliente(recursos, dois[0], "ana", 0)
    ambiente = recursos.ambiente
    assert [p.name for p in ambiente.batimento_saida.iterdir()] == ["outro"]
    assert [p.name for p in (ambiente.batimento_entrada / "alvo").rglob("*")] == [
        "2026-12-23",
        "vic",
        "base.csv",
    ]


def test_batimento_em_andamento_impede(recursos, dois):
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoBatimento).values(status="EXECUTANDO", sinal_em=agora()))
    with pytest.raises(ErroOperacao, match="batimento 1 está em andamento"):
        excluir_cliente(recursos, dois[0], "ana", 0)


def sobra_de_captura(recursos):
    sobra = recursos.ambiente.dados_dir / "originais" / "alvo" / "2026" / "12" / "interrompida.csv"
    sobra.parent.mkdir(parents=True, exist_ok=True)
    sobra.write_text("x")
    return sobra


def test_apaga_tambem_o_que_ficou_sem_registro(recursos, dois):
    sobra_de_captura(recursos)
    excluir_cliente(recursos, dois[0], "ana", 0)
    assert no_disco(recursos, "alvo") == []


def test_preserva_a_pasta_que_outro_codigo_usa_no_windows(recursos, dois):
    with recursos.sessoes.begin() as sessao:
        sessao.get_one(IntegracaoCliente, dois[1]).codigo = "ALVO"
    sobra = sobra_de_captura(recursos)
    excluir_cliente(recursos, dois[0], "ana", 0)
    assert no_disco(recursos, "alvo") == [sobra]


def test_csv_entregue_exige_confirmacao_propria(recursos, dois):
    marcar_baixados(recursos)
    antes, disco = contagens(recursos), no_disco(recursos, "alvo")
    with pytest.raises(ErroOperacao, match="baixado ou importado"):
        excluir_cliente(recursos, dois[0], "ana", 0)
    assert contagens(recursos) == antes and no_disco(recursos, "alvo") == disco
    with pytest.raises(ErroOperacao, match="confira a quantidade"):
        excluir_cliente(recursos, dois[0], "ana", 1)
    with recursos.sessoes() as sessao:
        do_alvo = select(func.count(IntegracaoSaida.id)).where(
            IntegracaoSaida.processamento.has(IntegracaoProcessamento.execucao.has(integracao_id=dois[0]))
        )
        total = sessao.scalar(do_alvo)
    excluir_cliente(recursos, dois[0], "ana", total)
    assert no_disco(recursos, "alvo") == []


def test_execucao_em_andamento_impede_e_a_que_so_espera_e_apagada(recursos, dois):
    with recursos.sessoes.begin() as sessao:
        execucao_id = enfileirar_coleta(sessao, dois[0], "teste").id
    assert reivindicar(recursos.sessoes, agora()) == execucao_id
    with pytest.raises(ErroOperacao, match="em andamento"):
        excluir_cliente(recursos, dois[0], "ana", 0)
    with recursos.sessoes.begin() as sessao:
        cancelar(sessao, execucao_id, "ana")
    with pytest.raises(ErroOperacao, match="ainda está parando"):
        excluir_cliente(recursos, dois[0], "ana", 0)
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoExecucao).values(status="ERRO", batimento_em=None))
        enfileirar_coleta(sessao, dois[0], "teste")
    excluir_cliente(recursos, dois[0], "ana", 0)
    assert ciclo(recursos) == 0


def test_cliente_inexistente(recursos):
    with pytest.raises(ErroOperacao, match="não existe"):
        excluir_cliente(recursos, 99, "ana", 0)


def test_download_no_meio_da_exclusao_desfaz_tudo(recursos, dois, monkeypatch):
    resumir = exclusao.resumir_cliente

    def resumir_antes_do_download(sessao, *argumentos):
        resumo = resumir(sessao, *argumentos)
        sessao.execute(update(IntegracaoSaida).values(baixada_em=agora()))
        return resumo

    monkeypatch.setattr(exclusao, "resumir_cliente", resumir_antes_do_download)
    antes = contagens(recursos)
    with pytest.raises(ErroOperacao, match="baixado ou importado"):
        excluir_cliente(recursos, dois[0], "ana", 0)
    assert contagens(recursos) == antes


def test_conflito_no_banco_nao_apaga_nada(recursos, dois, monkeypatch):
    def conflitar(*_argumentos):
        raise OperationalError("DELETE", {}, Exception("deadlock"))

    monkeypatch.setattr(exclusao, "_apagar_cadastro", conflitar)
    antes, disco = contagens(recursos), no_disco(recursos, "alvo")
    with pytest.raises(ErroOperacao, match="Tente de novo"):
        excluir_cliente(recursos, dois[0], "ana", 0)
    assert contagens(recursos) == antes and no_disco(recursos, "alvo") == disco


def test_um_arquivo_preso_nao_impede_apagar_os_outros(recursos, monkeypatch):
    pasta = recursos.ambiente.dados_dir / "saidas" / "x"
    pasta.mkdir(parents=True)
    for nome in ("a", "b", "c"):
        (pasta / nome).write_text("x")
    remover = os.unlink

    def prender(caminho, *argumentos, **opcoes):
        if str(caminho).endswith("a"):
            raise PermissionError
        remover(caminho, *argumentos, **opcoes)

    monkeypatch.setattr(os, "unlink", prender)
    with pytest.raises(PermissionError):
        recursos.armazenamento.apagar("saidas/x")
    assert [p.name for p in pasta.iterdir()] == ["a"]


def test_falha_no_disco_e_informada(recursos, dois, monkeypatch):
    def falhar(_relativo):
        raise PermissionError

    monkeypatch.setattr(recursos.armazenamento, "apagar", falhar)
    with pytest.raises(ErroOperacao, match="foi excluído, mas"):
        excluir_cliente(recursos, dois[0], "ana", 0)


@pytest.mark.parametrize("relativo", ["", "..", "originais/../.."])
def test_limpar_pastas_recusa_caminho_de_fora(recursos, relativo):
    with pytest.raises(ErroOperacao):
        recursos.armazenamento.apagar_pastas_vazias(relativo)


@pytest.fixture
def painel(recursos, dois):
    with recursos.sessoes.begin() as sessao:
        for login, perfil in (("adm", "ADMINISTRADOR"), ("ope", "OPERADOR")):
            salvar_usuario(sessao, login, SENHA, Perfil(perfil))
    with TestClient(
        criar_app(recursos), headers={"origin": "http://testserver"}, follow_redirects=False
    ) as navegador:

        def entrar(login):
            navegador.cookies.clear()
            assert navegador.post("/login", data={"login": login, "senha": SENHA}).status_code == 303
            return navegador

        yield entrar


def test_tela_so_do_administrador_e_exige_o_codigo(painel, dois):
    endereco = f"/cadastros/clientes/{dois[0]}/excluir"
    operador = painel("ope")
    assert operador.get(endereco).status_code == 403
    assert operador.post(endereco, data={"codigo": "alvo"}).status_code == 403
    adm = painel("adm")
    assert endereco in adm.get("/cadastros").text
    assert endereco in adm.get(f"/cadastros/clientes/{dois[0]}").text
    tela = adm.get(endereco).text
    assert "Execuções: 3" in tela and "Apagar também" not in tela
    errado = adm.post(endereco, data={"codigo": "outro"})
    assert errado.status_code == 422 and "não é o deste cliente" in errado.text
    resposta = adm.post(endereco, data={"codigo": "alvo"})
    assert (resposta.status_code, resposta.headers["location"]) == (303, "/cadastros")
    assert adm.get(endereco).status_code == 404
    for pagina in ("/", "/arquivos", "/saidas", "/cadastros"):
        resposta = adm.get(pagina)
        assert resposta.status_code == 200 and "Cliente alvo" not in resposta.text


def test_tela_avisa_dos_csvs_entregues_e_do_bloqueio(painel, recursos, dois):
    marcar_baixados(recursos)
    endereco = f"/cadastros/clientes/{dois[0]}/excluir"
    adm = painel("adm")
    assert "Apagar também" in adm.get(endereco).text
    assert adm.post(endereco, data={"codigo": "alvo"}).status_code == 409
    with recursos.sessoes.begin() as sessao:
        execucao_id = enfileirar_coleta(sessao, dois[0], "teste").id
    reivindicar(recursos.sessoes, agora())
    tela = adm.get(endereco).text
    assert f"A execução {execucao_id} está em andamento" in tela and "Excluir definitivamente" not in tela
    with recursos.sessoes.begin() as sessao:
        sessao.execute(update(IntegracaoExecucao).values(status="ERRO", batimento_em=None))
    dados = {"codigo": "alvo", "entregues_confirmados": "3"}
    assert adm.post(endereco, data=dados).status_code == 303
