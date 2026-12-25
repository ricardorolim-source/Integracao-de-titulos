"""Configuração do ambiente, lida de variáveis INTEG_* ou de um arquivo .env."""

from dataclasses import dataclass
from pathlib import Path
from typing import Self

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

MEGABYTE = 1024 * 1024


@dataclass(frozen=True)
class Limites:
    """Limites de leitura, para que um arquivo malformado não esgote a memória nem trave a fila."""

    registros: int = 200_000
    xlsx_descompactado: int = 200 * MEGABYTE


class Ambiente(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INTEG_", env_file=".env", extra="ignore")

    banco_url: str = "sqlite:///dados/integracao.db"
    dados_dir: Path = Path("dados")
    max_arquivo_mb: int = 100
    max_xlsx_descompactado_mb: int = 200
    max_registros: int = 200_000
    intervalo_agendador_segundos: int = 15
    execucao_abandonada_minutos: int = 5
    # Soma de todos os agendadores que usam o mesmo banco. Zero: sem limite geral.
    max_execucoes_simultaneas: int = Field(default=0, ge=0)
    cookie_seguro: bool = False
    # Batimento: pastas dos arquivos recebidos e gerados. Dentro delas, há uma pasta por código de cliente.
    batimento_entrada: Path = Path("input")
    batimento_saida: Path = Path("output")
    # Separados por ponto e vírgula. Limitam as origens que podem ser cadastradas pelo painel.
    pastas_permitidas: str = ""
    sftp_permitidos: str = ""  # cada item: CREDENCIAL@servidor ou CREDENCIAL@servidor:porta

    def do_cliente(self, codigo: str) -> Self:
        """O mesmo ambiente, com as pastas do batimento deste cliente."""
        return self.model_copy(
            update={
                "batimento_entrada": self.batimento_entrada / codigo,
                "batimento_saida": self.batimento_saida / codigo,
            }
        )

    @property
    def max_arquivo_bytes(self) -> int:
        return self.max_arquivo_mb * MEGABYTE

    @property
    def limites(self) -> Limites:
        return Limites(self.max_registros, self.max_xlsx_descompactado_mb * MEGABYTE)
