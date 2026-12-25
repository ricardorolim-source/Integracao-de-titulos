"""Erros previstos. As mensagens nunca devem conter valores lidos dos arquivos (dados pessoais)."""


class ErroIntegracao(Exception):
    """Erro com código estável e mensagem segura para exibição e log."""

    def __init__(self, codigo: str, mensagem: str) -> None:
        super().__init__(mensagem)
        self.codigo = codigo
        self.mensagem = mensagem


class ErroConfiguracao(ErroIntegracao):
    def __init__(self, mensagem: str, codigo: str = "CONFIGURACAO_INVALIDA") -> None:
        super().__init__(codigo, mensagem)


class ErroArquivo(ErroIntegracao):
    """O conteúdo do arquivo não pode ser lido com segurança."""


class ErroEstrutura(ErroArquivo):
    """O arquivo não corresponde ao layout (colunas, aba, comprimento)."""


class ErroConexao(ErroIntegracao):
    """Falha de acesso à origem. `transitorio` indica se vale tentar de novo."""

    def __init__(self, codigo: str, mensagem: str, transitorio: bool = False) -> None:
        super().__init__(codigo, mensagem)
        self.transitorio = transitorio


class ErroOperacao(ErroIntegracao):
    """A operação solicitada não é permitida no estado atual."""


class ExecucaoEncerrada(ErroOperacao):
    """A execução foi cancelada, excluída ou encerrada por outro processo: o trabalho deve parar."""

    def __init__(self) -> None:
        super().__init__("EXECUCAO_PERDIDA", "A execução foi cancelada ou encerrada por outro processo.")
