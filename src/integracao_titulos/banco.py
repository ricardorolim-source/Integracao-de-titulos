"""Conexão com o banco (SQL Server em produção; SQLite para desenvolvimento e testes)."""

import unicodedata
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.dialects import mssql
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.schema import AddConstraint, CreateIndex, CreateTable, ForeignKeyConstraint

from .modelos import Base

# Sem ela, o SQLite põe "Ágil" depois de "Zebra". O SQL Server já ordena pela colação do banco.
ORDEM_ALFABETICA_SQLITE = "alfabetica"

type Sessoes = sessionmaker[Session]


def _chave_alfabetica(texto: str) -> str:
    decomposto = unicodedata.normalize("NFD", texto.casefold())
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def _comparar(a: str, b: str) -> int:
    chave_a, chave_b = _chave_alfabetica(a), _chave_alfabetica(b)
    return (chave_a > chave_b) - (chave_a < chave_b)


def _minusculas(valor: object) -> object:
    return valor.lower() if isinstance(valor, str) else valor


def criar_motor(url: str) -> Engine:
    endereco = make_url(url)
    if endereco.get_backend_name() != "sqlite":
        return create_engine(endereco, pool_pre_ping=True)

    if endereco.database:
        Path(endereco.database).parent.mkdir(parents=True, exist_ok=True)
    motor = create_engine(endereco, connect_args={"timeout": 30})

    @event.listens_for(motor, "connect")
    def _configurar_sqlite(conexao, _registro) -> None:  # noqa: ANN001
        conexao.execute("PRAGMA foreign_keys = ON")
        conexao.execute("PRAGMA journal_mode = WAL")
        # O lower() do SQLite ignora letras acentuadas; o do SQL Server, não.
        conexao.create_function("lower", 1, _minusculas, deterministic=True)
        conexao.create_collation(ORDEM_ALFABETICA_SQLITE, _comparar)

    return motor


def ligar_batimentos_ao_cliente(motor: Engine) -> None:
    """Atualiza um SQLite criado quando o batimento ainda não era por cliente.

    Com um só cliente, os batimentos antigos são dele. Com vários, não há como saber: ficam sem dono e não
    aparecem no painel.
    """

    colunas = "SELECT name FROM pragma_table_info('IntegracaoBatimentos')"
    with motor.connect() as conexao:
        # Trava antes de olhar: o painel e o agendador podem iniciar juntos. Sem o BEGIN, o driver
        # confirmaria o ALTER sozinho, e uma queda antes do UPDATE deixaria os batimentos sem dono.
        conexao.exec_driver_sql("BEGIN IMMEDIATE")
        if "IntegracaoCliente_ID" not in conexao.exec_driver_sql(colunas).scalars().all():
            conexao.exec_driver_sql(
                "ALTER TABLE IntegracaoBatimentos ADD COLUMN IntegracaoCliente_ID INTEGER "
                "REFERENCES IntegracaoClientes (IntegracaoCliente_ID)"
            )
            conexao.exec_driver_sql(
                "UPDATE IntegracaoBatimentos "
                "SET IntegracaoCliente_ID = (SELECT MIN(IntegracaoCliente_ID) FROM IntegracaoClientes) "
                "WHERE (SELECT COUNT(*) FROM IntegracaoClientes) = 1"
            )
        conexao.commit()


def registrar_entregas(motor: Engine) -> None:
    """Atualiza um SQLite de antes da trava de refazer. Os downloads antigos estão no histórico."""
    colunas = "SELECT name FROM pragma_table_info('IntegracaoBatimentos')"
    with motor.connect() as conexao:
        conexao.exec_driver_sql("BEGIN IMMEDIATE")
        if "BaixadoEm" not in conexao.exec_driver_sql(colunas).scalars().all():
            for nova in (
                "BaixadoEm DATETIME",
                "Importacao VARCHAR(20)",
                "PermitirReimportacao BOOLEAN DEFAULT 0 NOT NULL",
            ):
                conexao.exec_driver_sql(f"ALTER TABLE IntegracaoBatimentos ADD COLUMN {nova}")
            conexao.exec_driver_sql(
                "UPDATE IntegracaoBatimentos SET BaixadoEm = (SELECT MAX(h.OcorridoEm) "
                "FROM IntegracaoHistorico h WHERE h.Evento = 'BATIMENTO_BAIXADO' AND "
                "json_extract(h.DetalheJson, '$.batimento_id') = IntegracaoBatimentos.IntegracaoBatimento_ID)"
            )
        conexao.commit()


def criar_sessoes(motor: Engine) -> Sessoes:
    return sessionmaker(motor, expire_on_commit=False)


def gerar_ddl_sqlserver() -> str:
    """DDL T-SQL gerado dos modelos, para revisão e execução pelo DBA."""
    dialeto = mssql.dialect(deprecate_large_types=True)
    dialeto.server_version_info = (13, 0)  # SQL Server 2016: usa DATE em vez de DATETIME.
    comandos: list[str] = []
    adiadas: list[ForeignKeyConstraint] = []
    for tabela in Base.metadata.sorted_tables:
        comandos.append(str(CreateTable(tabela).compile(dialect=dialeto)).strip())
        indices = sorted(tabela.indexes, key=lambda i: str(i.name))
        comandos += [str(CreateIndex(i).compile(dialect=dialeto)).strip() for i in indices]
        adiadas += [c for c in tabela.foreign_key_constraints if c.use_alter]
    comandos += [str(AddConstraint(c).compile(dialect=dialeto)).strip() for c in adiadas]
    linhas = [linha.rstrip() for c in comandos for linha in (*c.splitlines(), "GO", "")]
    cabecalho = [
        "-- Gerado por: integracao gerar-ddl. Não edite à mão; altere modelos.py e gere de novo.",
        "-- Os índices filtrados exigem QUOTED_IDENTIFIER ON.",
        "SET QUOTED_IDENTIFIER ON;",
        "SET ANSI_NULLS ON;",
        "SET XACT_ABORT ON;",
        "GO",
        "",
    ]
    return "\n".join([*cabecalho, *linhas]).rstrip() + "\n"
