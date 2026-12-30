"""Artefatos entregues com o projeto: DDL, exemplo, linha de comando e credenciais."""

import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import publicar_regras
from integracao_titulos import cli, segredos
from integracao_titulos.banco import criar_motor, criar_sessoes, gerar_ddl_sqlserver
from integracao_titulos.batimento.cadastro import RegrasPublicadas, regras_publicadas
from integracao_titulos.batimento.parametros import regras_da_vic
from integracao_titulos.configuracao import carregar_yaml
from integracao_titulos.erros import ErroConexao, ErroConfiguracao, ErroOperacao
from integracao_titulos.modelos import Base, IntegracaoBatimento

RAIZ = Path(__file__).parent.parent
EXEMPLO = RAIZ / "exemplos" / "cliente_exemplo.yaml"
# Fictício: 3 linhas válidas, 2 inválidas (documento e vencimento) e 1 descartada (CANCELADO).
CSV_EXEMPLO = """\
NOME;TIPO;DOCUMENTO;CONTRATO;PARCELA;VALOR;VENCIMENTO;EMAIL;CELULAR;CEP;SITUACAO
Pessoa Fictícia Um;F;529.982.247-25;1001;1;1.234,56;10/01/2027;um@example.com;(11) 90000-0001;01001-000;ABERTO
Empresa Fictícia Ltda;J;11.222.333/0001-81;1002;1;R$ 890,00;15/01/2027;;(11) 90000-0002;01310-100;ABERTO
Pessoa Fictícia Dois;F;111.111.111-11;1003;1;50,00;20/01/2027;dois@example.com;;04538-132;ABERTO
Pessoa Fictícia Três;F;390.533.447-05;1004;1;75,10;31/02/2027;tres@example.com;;04538-132;ABERTO
Pessoa Fictícia Quatro;F;390.533.447-05;1005;1;75,10;25/01/2027;invalido;;04538-132;ABERTO
Pessoa Fictícia Cinco;F;390.533.447-05;1006;1;10,00;25/01/2027;;;04538-132;CANCELADO
"""


@pytest.fixture
def csv_exemplo(tmp_path):
    caminho = tmp_path / "entrada" / "titulos_exemplo.csv"
    caminho.parent.mkdir()
    caminho.write_text(CSV_EXEMPLO, "utf-8")
    return caminho


@pytest.fixture
def executar_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("INTEG_BANCO_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    monkeypatch.setenv("INTEG_DADOS_DIR", str(tmp_path / "dados"))
    monkeypatch.chdir(RAIZ)

    def executar(*argumentos) -> tuple[int, str]:
        monkeypatch.setattr(sys, "argv", ["integracao", *map(str, argumentos)])
        codigo = cli.main()
        capturado = capsys.readouterr()
        return codigo, capturado.out + capturado.err

    return executar


def test_script_sql_esta_em_dia_com_os_modelos():
    ddl = gerar_ddl_sqlserver()
    assert (RAIZ / "sql" / "001_criar_tabelas.sql").read_text("utf-8") == ddl
    assert "NTEXT" not in ddl
    assert "WHERE Status = 'EXECUTANDO'" in ddl
    assert "TITULORECEBER" not in ddl  # sem FK para a staging, conforme o levantamento


def test_exemplo_pela_linha_de_comando(executar_cli, csv_exemplo, tmp_path):
    destino = tmp_path / "saida.csv"
    codigo, texto = executar_cli("testar", EXEMPLO, csv_exemplo, "--saida", destino)
    assert codigo == 0
    assert "Lidos: 6 | Válidos: 3 | Inválidos: 2 | Descartados: 1" in texto
    assert len(destino.read_text("utf-8").splitlines()) == 4


def test_ciclo_completo_pela_linha_de_comando(executar_cli, csv_exemplo, tmp_path):
    config = tmp_path / "cliente.yaml"
    texto_yaml = EXEMPLO.read_text("utf-8")
    assert "caminho: exemplos/entrada" in texto_yaml
    config.write_text(
        texto_yaml.replace("caminho: exemplos/entrada", f"caminho: {csv_exemplo.parent.as_posix()}"), "utf-8"
    )
    assert executar_cli("criar-banco")[0] == 0
    assert executar_cli("publicar", config)[0] == 0
    assert "conexão ok, 1 arquivo" in executar_cli("testar-conexao", "cliente-exemplo")[1]
    assert executar_cli("executar", "cliente-exemplo")[0] == 0
    assert "1 execução(ões)" in executar_cli("agendador", "--uma-vez")[1]
    codigo, texto = executar_cli("executar", "inexistente")
    assert codigo == 1 and "INTEGRACAO_AUSENTE" in texto


def test_codigo_que_so_difere_em_maiusculas_e_recusado(executar_cli, tmp_path):
    outro = tmp_path / "outro.yaml"
    outro.write_text(
        EXEMPLO.read_text("utf-8").replace("codigo: cliente-exemplo", "codigo: CLIENTE-exemplo"), "utf-8"
    )
    executar_cli("criar-banco")
    assert executar_cli("publicar", EXEMPLO)[0] == 0
    codigo, texto = executar_cli("publicar", outro)
    assert codigo == 1 and "maiúsculas" in texto
    assert executar_cli("publicar", EXEMPLO)[0] == 0


def test_yaml_invalido_mostra_o_campo_com_problema(tmp_path):
    ruim = tmp_path / "x.yaml"
    ruim.write_text(EXEMPLO.read_text("utf-8").replace("cron: ", "cronn: "), "utf-8")
    with pytest.raises(ErroConfiguracao, match="agendamento"):
        carregar_yaml(ruim)


def test_senha_no_yaml_e_recusada(tmp_path):
    ruim = tmp_path / "x.yaml"
    ruim.write_text(
        EXEMPLO.read_text("utf-8").replace("tipo: diretorio", "tipo: diretorio\n    senha: x"), "utf-8"
    )
    with pytest.raises(ErroConfiguracao, match="senha"):
        carregar_yaml(ruim)


def test_credencial_ausente(monkeypatch):
    monkeypatch.setattr(segredos.keyring, "get_password", lambda *_: None)
    with pytest.raises(ErroConexao, match="não encontrada"):
        segredos.obter_segredo("nao-existe")


def test_atualizacao_do_banco_cria_a_mesma_tabela_do_script_completo():
    completo, atualizacao = (
        (RAIZ / "sql" / nome).read_text("utf-8")
        for nome in ("001_criar_tabelas.sql", "003_atualizar_cadastros.sql")
    )
    tabela = atualizacao[atualizacao.index("CREATE TABLE") :].strip()
    assert tabela in completo
    assert "CHECK (Perfil IN ('CONSULTA', 'OPERADOR', 'ADMINISTRADOR'))" in completo


@pytest.mark.parametrize(
    "nome", ["004_acompanhar_execucoes.sql", "005_batimento.sql", "006_regras_batimento.sql"]
)
def test_script_de_atualizacao_cria_a_mesma_tabela_do_script_completo(nome):
    completo = (RAIZ / "sql" / "001_criar_tabelas.sql").read_text("utf-8")
    atualizacao = (RAIZ / "sql" / nome).read_text("utf-8")
    comandos = atualizacao[atualizacao.index("CREATE TABLE") :].strip().split("\nGO")
    assert [c for c in comandos if c.strip()]
    assert all(c.strip() in completo for c in comandos)


def test_banco_local_antigo_ganha_a_tabela_nova_sem_perder_dados(executar_cli, tmp_path):
    codigo, texto = executar_cli("executar", "x")
    assert codigo == 1 and "criar-banco" in texto
    executar_cli("criar-banco")
    executar_cli("publicar", EXEMPLO)
    with sqlite3.connect(tmp_path / "cli.db") as banco:
        banco.execute("DROP TABLE IntegracaoExecucaoEtapas")
    banco.close()
    assert executar_cli("executar", "cliente-exemplo")[0] == 0
    with sqlite3.connect(tmp_path / "cli.db") as banco:
        assert banco.execute("SELECT COUNT(*) FROM IntegracaoExecucaoEtapas").fetchone() == (0,)
        assert banco.execute("SELECT COUNT(*) FROM IntegracaoClientes").fetchone() == (1,)
    banco.close()


@pytest.mark.parametrize(("outro_cliente", "dono"), [(False, 1), (True, None)])
def test_batimentos_antigos_passam_para_o_unico_cliente(executar_cli, tmp_path, outro_cliente, dono):
    executar_cli("criar-banco")
    executar_cli("publicar", EXEMPLO)
    with sqlite3.connect(tmp_path / "cli.db") as banco:
        banco.execute("DROP INDEX IX_IntegracaoBatimentos_Cliente")
        banco.execute("DROP TABLE IntegracaoBatimentos")
        banco.execute("CREATE TABLE IntegracaoBatimentos (IntegracaoBatimento_ID INTEGER PRIMARY KEY)")
        banco.execute("INSERT INTO IntegracaoBatimentos VALUES (7)")
        if outro_cliente:
            banco.execute(
                "INSERT INTO IntegracaoClientes (Pessoas_ID, Codigo, Nome, Ativo, CriadoEm) "
                "VALUES (2, 'b', 'B', 1, '2026-01-01')"
            )
    banco.close()
    for _ in range(2):
        assert "INTEGRACAO_AUSENTE" in executar_cli("executar", "inexistente")[1]
    with sqlite3.connect(tmp_path / "cli.db") as banco:
        assert banco.execute("SELECT * FROM IntegracaoBatimentos").fetchall() == [(7, dono, None, None, 0)]
    banco.close()


def test_downloads_antigos_contam_para_a_trava(executar_cli, tmp_path):
    executar_cli("criar-banco")
    executar_cli("publicar", EXEMPLO)
    with sqlite3.connect(tmp_path / "cli.db") as banco:
        for coluna in ("BaixadoEm", "Importacao", "PermitirReimportacao"):
            banco.execute(f"ALTER TABLE IntegracaoBatimentos DROP COLUMN {coluna}")
        for dia in (22, 23):
            banco.execute(
                "INSERT INTO IntegracaoBatimentos (IntegracaoCliente_ID, Dia, Status, ConfirmarData, "
                "AutorizarInclusao, AutorizarDevolucao, Refazer, SolicitadoPor, CriadoEm) "
                f"VALUES (1, '2026-12-{dia}', 'SUCESSO', 0, 0, 0, 0, 'x', '2026-12-{dia}')"
            )
        banco.execute(
            "INSERT INTO IntegracaoHistorico "
            "(IntegracaoCliente_ID, OcorridoEm, Usuario, Evento, DetalheJson) "
            "VALUES (1, '2026-12-24 10:00:00.000000', 'x', 'BATIMENTO_BAIXADO', '{\"batimento_id\": 2}')"
        )
    banco.close()
    for _ in range(2):
        assert "INTEGRACAO_AUSENTE" in executar_cli("executar", "inexistente")[1]
    sessoes = criar_sessoes(criar_motor(f"sqlite:///{tmp_path / 'cli.db'}"))
    with sessoes.begin() as sessao:
        antigos = sessao.query(IntegracaoBatimento).order_by(IntegracaoBatimento.id).all()
        assert [bool(b.baixado_em) for b in antigos] == [False, True]
        assert not any(b.permitir_reimportacao for b in antigos)
        publicar_regras(sessao, 1)
    pedido = ("batimento", "cliente-exemplo", "--data", "2026-12-23", "--refazer")
    assert "BATIMENTO_ENTREGUE" in executar_cli(*pedido)[1]
    assert "BATIMENTO_ENTREGUE" not in executar_cli(*pedido, "--permitir-reimportacao")[1]


def test_sql_server_desatualizado_pede_o_script(monkeypatch):
    motor = SimpleNamespace(dialect=SimpleNamespace(name="mssql"))
    presentes = [t for t in Base.metadata.tables if t != "IntegracaoExecucaoEtapas"]
    monkeypatch.setattr(cli, "inspect", lambda _motor: SimpleNamespace(get_table_names=lambda: presentes))
    with pytest.raises(ErroOperacao, match="IntegracaoExecucaoEtapas"):
        cli._conferir_tabelas(motor)
    inspetor = SimpleNamespace(
        get_table_names=lambda: list(Base.metadata.tables), get_columns=lambda _tabela: [{"name": "Dia"}]
    )
    monkeypatch.setattr(cli, "inspect", lambda _motor: inspetor)
    with pytest.raises(ErroOperacao, match="005_batimento"):
        cli._conferir_tabelas(motor)
    inspetor.get_columns = lambda _tabela: [{"name": "Dia"}, {"name": "IntegracaoCliente_ID"}]
    with pytest.raises(ErroOperacao, match="007_entrega_batimento"):
        cli._conferir_tabelas(motor)


def test_batimento_pela_linha_de_comando(executar_cli, monkeypatch, tmp_path):
    monkeypatch.setenv("INTEG_BATIMENTO_ENTRADA", str(tmp_path / "input"))
    monkeypatch.setenv("INTEG_BATIMENTO_SAIDA", str(tmp_path / "output"))
    executar_cli("criar-banco")
    codigo, texto = executar_cli("batimento", "cliente-exemplo", "--data", "2026-12-23")
    assert codigo == 1 and "INTEGRACAO_AUSENTE" in texto
    executar_cli("publicar", EXEMPLO)
    codigo, texto = executar_cli("batimento", "cliente-exemplo", "--data", "2026-12-23")
    assert codigo == 1 and "REGRAS_AUSENTES" in texto
    with criar_sessoes(criar_motor(f"sqlite:///{tmp_path / 'cli.db'}")).begin() as sessao:
        publicar_regras(sessao, 1)
    codigo, texto = executar_cli("batimento", "cliente-exemplo", "--data", "2026-12-23")
    assert codigo == 1 and "ENTRADA_AUSENTE" in texto and "versão 1" in texto
    assert (tmp_path / "input" / "cliente-exemplo" / "2026-12-23" / "vic").is_dir()


def test_quem_ja_fazia_batimento_ganha_as_regras_de_antes(executar_cli, tmp_path):
    """Um banco anterior às regras: só o cliente que já tinha batimento recebe a versão 1."""
    executar_cli("criar-banco")
    executar_cli("publicar", EXEMPLO)
    with sqlite3.connect(tmp_path / "cli.db") as banco:
        banco.execute("DROP TABLE IntegracaoRegrasBatimento")
        banco.execute(
            "INSERT INTO IntegracaoClientes (Pessoas_ID, Codigo, Nome, Ativo, CriadoEm) "
            "VALUES (2, 'b', 'B', 1, '2026-01-01')"
        )
        banco.execute(
            "INSERT INTO IntegracaoBatimentos (IntegracaoCliente_ID, Dia, Status, ConfirmarData, "
            "AutorizarInclusao, AutorizarDevolucao, Refazer, SolicitadoPor, CriadoEm) "
            "VALUES (1, '2026-12-23', 'SUCESSO', 0, 0, 0, 0, 'x', '2026-12-23')"
        )
    banco.close()
    assert executar_cli("criar-banco")[0] == 0  # também atualiza
    assert "INTEGRACAO_AUSENTE" in executar_cli("executar", "inexistente")[1]
    with criar_sessoes(criar_motor(f"sqlite:///{tmp_path / 'cli.db'}"))() as sessao:
        assert regras_publicadas(sessao, 1) == RegrasPublicadas(1, regras_da_vic())
        with pytest.raises(ErroOperacao, match="não tem regras"):
            regras_publicadas(sessao, 2)
