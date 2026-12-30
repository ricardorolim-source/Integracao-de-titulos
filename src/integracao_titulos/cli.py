"""Linha de comando: preparação do banco, publicação, operação e testes de layout."""

import argparse
import getpass
import logging
import signal
import sys
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import uvicorn
from sqlalchemy import Engine, inspect, select, true

from .ambiente import Ambiente
from .armazenamento import Armazenamento
from .banco import (
    criar_motor,
    criar_sessoes,
    gerar_ddl_sqlserver,
    ligar_batimentos_ao_cliente,
    registrar_entregas,
)
from .batimento.cadastro import criar_tabela_de_regras, regras_publicadas
from .batimento.entrega import exigir_que_possa_refazer, troca_travada
from .batimento.fila import registrar_feito
from .batimento.rotina import Opcoes, Resumo, executar_batimento
from .cadastro import ler_origem, publicar
from .captura import Recursos
from .conectores import criar_conector
from .configuracao import carregar_yaml
from .erros import ErroIntegracao, ErroOperacao
from .fila import enfileirar_coleta
from .identificacao import identificar, selecionar_candidatos
from .listas import ler_exclusao
from .modelos import Base, IntegracaoCliente, IntegracaoOrigem, Perfil, agora
from .pacotes import conteudo, nome_do_conteudo
from .processamento import avaliar, avisos_de_homologacao
from .saida import serializar
from .segredos import gravar_segredo
from .servico import ciclo, executar_continuamente
from .usuarios import desativar_usuario, salvar_usuario

OCORRENCIAS_NO_TERMINAL = 50


def _recursos(ambiente: Ambiente) -> Recursos:
    motor = criar_motor(ambiente.banco_url)
    _conferir_tabelas(motor)
    sessoes = criar_sessoes(motor)
    return Recursos(ambiente, sessoes, Armazenamento(ambiente.dados_dir))


def _conferir_tabelas(motor: Engine) -> None:
    """Depois de uma atualização podem faltar tabelas novas. No SQLite elas são criadas aqui mesmo."""
    esperadas = set(Base.metadata.tables)
    faltantes = esperadas - set(inspect(motor).get_table_names())
    if not faltantes:
        _conferir_batimentos(motor)
        return
    if motor.dialect.name != "sqlite":
        raise ErroOperacao(
            "BANCO_DESATUALIZADO",
            f"Faltam tabelas no banco: {', '.join(sorted(faltantes))}. "
            "Execute os scripts da pasta sql com o DBA.",
        )
    if faltantes == esperadas:
        raise ErroOperacao("BANCO_AUSENTE", "O banco ainda não foi criado. Execute: integracao criar-banco")
    if "IntegracaoBatimentos" not in faltantes:
        _conferir_batimentos(motor)
        criar_tabela_de_regras(motor)
    Base.metadata.create_all(motor)


def _conferir_batimentos(motor: Engine) -> None:
    if motor.dialect.name == "sqlite":
        ligar_batimentos_ao_cliente(motor)
        registrar_entregas(motor)
        return
    colunas = {c["name"] for c in inspect(motor).get_columns("IntegracaoBatimentos")}
    if "IntegracaoCliente_ID" not in colunas:
        raise ErroOperacao(
            "BANCO_DESATUALIZADO",
            "A tabela IntegracaoBatimentos é de uma versão anterior. Siga o início de sql/005_batimento.sql.",
        )
    if "BaixadoEm" not in colunas:
        raise ErroOperacao(
            "BANCO_DESATUALIZADO",
            "Faltam colunas em IntegracaoBatimentos. Execute sql/007_entrega_batimento.sql.",
        )


def _criar_banco(args: argparse.Namespace, ambiente: Ambiente) -> None:
    motor = criar_motor(ambiente.banco_url)
    if motor.dialect.name != "sqlite":
        raise ErroOperacao("USE_SCRIPT", "No SQL Server, execute sql/001_criar_tabelas.sql com o DBA.")
    if inspect(motor).has_table("IntegracaoClientes"):
        _conferir_tabelas(motor)  # já existe: atualiza, sem pular o que vem com a tabela nova
    else:
        Base.metadata.create_all(motor)
    print("Banco SQLite pronto.")


def _gerar_ddl(args: argparse.Namespace, ambiente: Ambiente) -> None:
    args.saida.write_text(gerar_ddl_sqlserver(), encoding="utf-8", newline="\n")
    print(f"DDL gravado em {args.saida}")


def _publicar(args: argparse.Namespace, ambiente: Ambiente) -> None:
    config = carregar_yaml(args.config)
    with _recursos(ambiente).sessoes.begin() as sessao:
        registro = publicar(sessao, config, getpass.getuser(), agora())
        print(f"Integração '{registro.codigo}' publicada (nº {registro.id}).")


@contextmanager
def _temporario() -> Iterator[Path]:
    with tempfile.TemporaryDirectory() as pasta:
        yield Path(pasta) / "extraido"


def _testar(args: argparse.Namespace, ambiente: Ambiente) -> None:
    config = carregar_yaml(args.config)
    nome = nome_do_conteudo(args.arquivo, args.arquivo.name)
    candidatos = selecionar_candidatos(config.layouts, nome, args.data)
    with conteudo(args.arquivo, args.arquivo.name, _temporario, ambiente.max_arquivo_bytes) as aberto:
        layout, registros = identificar(candidatos, aberto, ambiente.limites)
    resultado = avaliar(layout, registros, config.destino, ler_exclusao(layout, ambiente))
    print(f"Layout: {layout.nome} v{layout.versao} (rejeição {layout.rejeicao})")
    print(
        f"Lidos: {resultado.lidos} | Válidos: {len(resultado.aceitos)} | "
        f"Inválidos: {len(resultado.linhas_rejeitadas)} | Descartados: {resultado.descartados}"
    )
    if layout.exclusao is not None:
        print(f"Retirados pela lista de clientes: {resultado.excluidos} (já contados nos descartados)")
    for aviso in avisos_de_homologacao(layout, config.destino):
        print(f"AVISO: {aviso}")
    for o in resultado.ocorrencias[:OCORRENCIAS_NO_TERMINAL]:
        print(
            f"  linha {o.linha} | {o.campo or '-'} | {o.severidade} | {o.descricao} {o.valor_mascarado or ''}"
        )
    if (ocultas := len(resultado.ocorrencias) - OCORRENCIAS_NO_TERMINAL) > 0:
        print(f"  ... e mais {ocultas} ocorrência(s)")
    if args.saida is None:
        return
    if resultado.linhas_rejeitadas and layout.rejeicao == "total":
        raise ErroOperacao("REJEICAO_TOTAL", "O layout usa rejeição total; o CSV não foi gerado.")
    args.saida.write_bytes(serializar(resultado.aceitos, config.destino))
    print(f"CSV de teste gravado em {args.saida} (contém dados pessoais sem máscara).")


def _integracao_id(recursos: Recursos, codigo: str) -> int:
    with recursos.sessoes() as sessao:
        identificador = sessao.scalar(select(IntegracaoCliente.id).where(IntegracaoCliente.codigo == codigo))
    if identificador is None:
        raise ErroOperacao("INTEGRACAO_AUSENTE", f"Integração '{codigo}' não encontrada.")
    return identificador


def _testar_conexao(args: argparse.Namespace, ambiente: Ambiente) -> None:
    recursos = _recursos(ambiente)
    integracao_id = _integracao_id(recursos, args.codigo)
    with recursos.sessoes() as sessao:
        registros = sessao.scalars(
            select(IntegracaoOrigem).where(
                IntegracaoOrigem.integracao_id == integracao_id, IntegracaoOrigem.ativo == true()
            )
        ).all()
        origens = [ler_origem(r) for r in registros]
    for origem in origens:
        with criar_conector(origem) as conector:
            print(f"{origem.nome}: conexão ok, {len(conector.listar())} arquivo(s) compatível(is).")


def _executar(args: argparse.Namespace, ambiente: Ambiente) -> None:
    recursos = _recursos(ambiente)
    integracao_id = _integracao_id(recursos, args.codigo)
    with recursos.sessoes.begin() as sessao:
        execucao_id = enfileirar_coleta(sessao, integracao_id, getpass.getuser()).id
    print(f"Execução {execucao_id} enfileirada.")


def _agendador(args: argparse.Namespace, ambiente: Ambiente) -> None:
    recursos = _recursos(ambiente)
    if args.uma_vez:
        print(f"{ciclo(recursos)} execução(ões) concluída(s).")
        return
    parar = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: parar.set())
    signal.signal(signal.SIGTERM, lambda *_: parar.set())
    print("Agendador ativo. Ctrl+C para encerrar.")
    executar_continuamente(recursos, parar)


def _batimento(args: argparse.Namespace, ambiente: Ambiente) -> None:
    opcoes = Opcoes(
        args.confirmar_data,
        args.autorizar_inclusao,
        args.autorizar_devolucao,
        args.refazer,
        args.permitir_reimportacao,
    )
    recursos = _recursos(ambiente)
    cliente_id = _integracao_id(recursos, args.codigo)
    with recursos.sessoes() as sessao:
        publicadas = regras_publicadas(sessao, cliente_id)
    print(f"Regras do batimento: versão {publicadas.versao}.")
    ambiente = ambiente.do_cliente(args.codigo)

    regra, confirmado = publicadas.regras.limites.refazer_entregue, opcoes.permitir_reimportacao
    inicio, usuario = agora(), getpass.getuser()

    @contextmanager
    def trocando(feito: Resumo) -> Iterator[None]:
        with troca_travada(recursos.sessoes, cliente_id, args.data, regra, confirmado) as sessao:
            registrar_feito(sessao, cliente_id, args.data, opcoes, usuario, inicio, feito)
            yield

    with recursos.sessoes() as sessao:  # antes de gerar, para não esperar à toa
        exigir_que_possa_refazer(sessao, cliente_id, args.data, regra, confirmado)
    resumo = executar_batimento(
        ambiente, args.data, publicadas.regras, opcoes, print, publicadas.versao, trocando
    )
    for nome, quantidade in resumo.numeros.items():
        print(f"  {nome}: {quantidade}")
    for aviso in resumo.avisos:
        print(f"AVISO: {aviso}")
    print(f"Arquivos em {ambiente.batimento_saida / resumo.dia} (contêm dados pessoais sem máscara):")
    for arquivo in resumo.arquivos:
        print(f"  {arquivo.caminho} ({arquivo.linhas} linhas)")


def _painel(args: argparse.Namespace, ambiente: Ambiente) -> None:
    from .web.app import criar_app

    uvicorn.run(criar_app(_recursos(ambiente)), host=args.host, port=args.porta, server_header=False)


def _ler_senha(rotulo: str) -> str:
    senha = getpass.getpass(f"{rotulo}: ")
    if senha != getpass.getpass("Repita: "):
        raise ErroOperacao("SENHA_DIVERGENTE", "Os valores digitados são diferentes.")
    return senha


def _usuario(args: argparse.Namespace, ambiente: Ambiente) -> None:
    sessoes = _recursos(ambiente).sessoes
    if args.desativar:
        with sessoes.begin() as sessao:
            desativar_usuario(sessao, args.login)
        print("Usuário desativado.")
        return
    senha = _ler_senha("Senha")
    with sessoes.begin() as sessao:
        salvar_usuario(sessao, args.login, senha, Perfil(args.perfil))
    print("Usuário salvo.")


def _segredo(args: argparse.Namespace, ambiente: Ambiente) -> None:
    gravar_segredo(args.referencia, _ler_senha("Segredo"))
    print("Segredo gravado no cofre do sistema para o usuário atual.")


def _montar_argumentos() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="integracao", description=__doc__)
    comandos = parser.add_subparsers(dest="comando", required=True)

    def comando(nome: str, funcao, ajuda: str) -> argparse.ArgumentParser:  # noqa: ANN001
        sub = comandos.add_parser(nome, help=ajuda)
        sub.set_defaults(funcao=funcao)
        return sub

    comando("criar-banco", _criar_banco, "cria as tabelas em SQLite (desenvolvimento)")
    ddl = comando("gerar-ddl", _gerar_ddl, "gera o script T-SQL das tabelas")
    ddl.add_argument("--saida", type=Path, default=Path("sql/001_criar_tabelas.sql"))
    comando("publicar", _publicar, "valida e publica uma configuração YAML").add_argument("config", type=Path)
    teste = comando("testar", _testar, "aplica um layout a um arquivo, sem usar o banco")
    teste.add_argument("config", type=Path)
    teste.add_argument("arquivo", type=Path)
    teste.add_argument("--data", type=date.fromisoformat, default=date.today(), help="data para a vigência")
    teste.add_argument("--saida", type=Path, help="grava também o CSV")
    comando("testar-conexao", _testar_conexao, "testa as origens de uma integração").add_argument("codigo")
    comando("executar", _executar, "enfileira uma execução manual").add_argument("codigo")
    agendador = comando("agendador", _agendador, "processa agendas e fila continuamente")
    agendador.add_argument("--uma-vez", action="store_true", help="executa um ciclo e termina")
    batimento = comando(
        "batimento", _batimento, "faz o batimento de um cliente na hora, sem passar pela fila"
    )
    batimento.add_argument("codigo", help="código do cliente")
    batimento.add_argument("--data", type=date.fromisoformat, default=date.today(), help="AAAA-MM-DD")
    batimento.add_argument(
        "--confirmar-data", action="store_true", help="aceita a base da VIC gravada em outro dia"
    )
    batimento.add_argument("--autorizar-inclusao", action="store_true", help="aceita inclusão fora do normal")
    batimento.add_argument(
        "--autorizar-devolucao", action="store_true", help="aceita devolução fora do normal"
    )
    batimento.add_argument("--refazer", action="store_true", help="gera de novo e guarda a pasta anterior")
    batimento.add_argument(
        "--permitir-reimportacao", action="store_true", help="refaz mesmo o que já foi baixado ou importado"
    )
    painel = comando("painel", _painel, "inicia o painel web")
    painel.add_argument("--host", default="127.0.0.1")
    painel.add_argument("--porta", type=int, default=8080)
    usuario = comando("usuario", _usuario, "cria, altera ou desativa um usuário do painel")
    usuario.add_argument("login")
    usuario.add_argument("--perfil", choices=[p.value for p in Perfil], default=Perfil.CONSULTA.value)
    usuario.add_argument("--desativar", action="store_true")
    comando("segredo", _segredo, "grava uma credencial no cofre do sistema").add_argument("referencia")
    return parser


def main() -> int:
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("paramiko").setLevel(logging.WARNING)
    args = _montar_argumentos().parse_args()
    try:
        args.funcao(args, Ambiente())
    except ErroIntegracao as erro:
        print(f"Erro [{erro.codigo}]: {erro.mensagem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
