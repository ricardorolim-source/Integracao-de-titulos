"""Fábricas compartilhadas. Todos os dados são fictícios."""

from copy import deepcopy
from pathlib import Path

import pytest

from integracao_titulos import usuarios
from integracao_titulos.ambiente import Ambiente
from integracao_titulos.armazenamento import Armazenamento
from integracao_titulos.banco import criar_motor, criar_sessoes
from integracao_titulos.batimento.cadastro import buscar_versao, criar_rascunho, publicar_rascunho
from integracao_titulos.batimento.parametros import regras_da_vic
from integracao_titulos.cadastro import publicar
from integracao_titulos.captura import Recursos
from integracao_titulos.configuracao import Integracao, Layout
from integracao_titulos.contrato import CAMPOS_DESTINO
from integracao_titulos.modelos import Base, agora

CPF_A, CPF_B = "529.982.247-25", "390.533.447-05"
CABECALHO = "NOME;DOC;TITULO;VALOR;VENC"
LINHA_A = f"Ana Fictícia;{CPF_A};T1;1.234,56;10/01/2027"
LINHA_B = f"Beto Fictício;{CPF_B};T2;50,00;11/01/2027"
LINHA_INVALIDA = f"Caio Fictício;{CPF_B};T3;abc;11/01/2027"

LAYOUT_BASE = {
    "nome": "padrao",
    "versao": 1,
    "vigencia_inicio": "2020-01-01",
    "identificacao": {"extensoes": ["csv"]},
    "leitura": {
        "formato": "delimitado",
        "delimitador": ";",
        "codificacao": "utf-8",
        "cabecalho": True,
        "colunas": CABECALHO.split(";"),
    },
    "rejeicao": "parcial",
    "campos": {c: {"fonte": {"vazio": True}} for c in CAMPOS_DESTINO}
    | {
        "ENT_NOME": {"fonte": {"coluna": "NOME"}, "obrigatorio": True, "regras": [{"tipo": "trim"}]},
        "ENT_CNPJ_CPF": {
            "fonte": {"coluna": "DOC"},
            "regras": [{"tipo": "documento"}, {"tipo": "cpf_cnpj"}],
        },
        "TIT_NUMERO": {"fonte": {"coluna": "TITULO"}, "obrigatorio": True},
        "TIT_VALOR": {
            "fonte": {"coluna": "VALOR"},
            "obrigatorio": True,
            "regras": [{"tipo": "valor", "decimal": ",", "saida_decimal": "."}],
        },
        "TIT_VENCIMENTO": {
            "fonte": {"coluna": "VENC"},
            "obrigatorio": True,
            "regras": [{"tipo": "data", "formatos": ["%d/%m/%Y"], "saida": "%Y-%m-%d"}],
        },
    },
}


def dados_layout(campos: dict | None = None, leitura: dict | None = None, **mudancas) -> dict:
    dados = deepcopy(LAYOUT_BASE) | mudancas
    return dados | {
        "campos": dados["campos"] | (campos or {}),
        "leitura": dados["leitura"] | leitura
        if leitura and "formato" not in leitura
        else leitura or dados["leitura"],
    }


def criar_layout(**opcoes) -> Layout:
    return Layout.model_validate(dados_layout(**opcoes))


def dados_integracao(pasta: Path, layouts: list[dict] | None = None, **mudancas) -> dict:
    return {
        "codigo": "piloto",
        "nome": "Cliente piloto",
        "pessoas_id": 10,
        "origens": [
            {
                "nome": "pasta",
                "tipo": "diretorio",
                "caminho": str(pasta),
                "mascaras": ["*"],
                "estabilidade_segundos": 0,
            }
        ],
        "destino": {},
        "layouts": layouts or [dados_layout()],
    } | mudancas


@pytest.fixture(autouse=True)
def _senha_rapida(monkeypatch):
    """O custo real do scrypt só deixaria os testes lentos; o algoritmo é o mesmo."""
    monkeypatch.setitem(usuarios._CUSTO, "n", 2**4)


@pytest.fixture
def entrada(tmp_path: Path) -> Path:
    pasta = tmp_path / "entrada"
    pasta.mkdir()
    return pasta


@pytest.fixture
def recursos(tmp_path: Path):
    ambiente = Ambiente(
        _env_file=None,
        banco_url=f"sqlite:///{(tmp_path / 'teste.db').as_posix()}",
        dados_dir=tmp_path / "dados",
        batimento_entrada=tmp_path / "input",
        batimento_saida=tmp_path / "output",
    )
    motor = criar_motor(ambiente.banco_url)
    Base.metadata.create_all(motor)
    yield Recursos(
        ambiente, criar_sessoes(motor), Armazenamento(ambiente.dados_dir), dormir=lambda _segundos: None
    )
    motor.dispose()


@pytest.fixture
def publicar_config(recursos: Recursos):
    def _publicar(dados: dict) -> int:
        with recursos.sessoes.begin() as sessao:
            return publicar(sessao, Integracao.model_validate(dados), "teste", agora()).id

    return _publicar


def gravar(pasta: Path, nome: str, *linhas: str, codificacao: str = "utf-8") -> Path:
    caminho = pasta / nome
    caminho.write_bytes("\r\n".join(linhas).encode(codificacao))
    return caminho


def publicar_regras(sessao, cliente_id, regras=None):
    criar_rascunho(sessao, cliente_id, (regras or regras_da_vic()).model_dump(mode="json"), "teste", "teste")
    rascunho = buscar_versao(sessao, cliente_id, 0)
    publicar_rascunho(sessao, rascunho, rascunho.revisao, "teste")
