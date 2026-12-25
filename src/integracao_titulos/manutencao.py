"""Manutenção dos cadastros pelo painel. Usa as mesmas validações da publicação por YAML.

Aqui nada é apagado: clientes e origens são desativados, e versões de layout nunca mudam. A exclusão
de um cliente inteiro fica em exclusao.py. Quem chama é responsável pelo commit.
"""

import json
import os
import re
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from pydantic import Field, ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .ambiente import Ambiente
from .cadastro import (
    gravar_agendamento,
    gravar_destino,
    gravar_layout,
    ler_integracao,
    ler_layout,
    ler_origem,
    preencher_origem,
    registrar_historico,
)
from .configuracao import (
    IDENTIFICADOR,
    INTEIRO_MAXIMO,
    Agendamento,
    ContratoCsv,
    Layout,
    Origem,
    OrigemDiretorio,
)
from .contrato import CAMPOS_DESTINO
from .erros import ErroConfiguracao, ErroOperacao
from .modelos import (
    IntegracaoCliente,
    IntegracaoExecucao,
    IntegracaoLayout,
    IntegracaoOrigem,
    IntegracaoRascunho,
    agora,
)
from .motor.regras import Modelo

VAZIO = {"fonte": {"vazio": True}}


class DadosCliente(Modelo):
    nome: str = Field(min_length=1, max_length=200)
    pessoas_id: int = Field(ge=1, le=INTEIRO_MAXIMO)
    descricao: str | None = Field(default=None, max_length=2000)


class NovoCliente(DadosCliente):
    codigo: str = Field(pattern=IDENTIFICADOR)


# --- Clientes --------------------------------------------------------------------------------


def criar_cliente(sessao: Session, dados: NovoCliente, usuario: str) -> IntegracaoCliente:
    """Nasce inativo: só pode ser ativado com origem e layout."""
    if sessao.scalar(
        select(IntegracaoCliente.id).where(func.lower(IntegracaoCliente.codigo) == dados.codigo.lower())
    ):
        raise ErroOperacao("CODIGO_EXISTENTE", "Já existe um cliente com este código.")
    cliente = IntegracaoCliente(**dados.model_dump(), ativo=False)
    sessao.add(cliente)
    sessao.flush()
    gravar_destino(sessao, cliente.id, ContratoCsv())
    registrar_historico(sessao, cliente.id, usuario, "CLIENTE_CRIADO", **dados.model_dump())
    return cliente


def tem_execucoes(sessao: Session, cliente_id: int) -> bool:
    consulta = select(IntegracaoExecucao.id).where(IntegracaoExecucao.integracao_id == cliente_id).limit(1)
    return sessao.scalar(consulta) is not None


def alterar_cliente(sessao: Session, cliente: IntegracaoCliente, dados: DadosCliente, usuario: str) -> None:
    if dados.pessoas_id != cliente.pessoas_id and tem_execucoes(sessao, cliente.id):
        raise ErroOperacao(
            "PESSOA_FIXA", "Pessoas_ID não pode mudar depois da primeira execução. Cadastre outro cliente."
        )
    cliente.nome, cliente.pessoas_id, cliente.descricao = dados.nome, dados.pessoas_id, dados.descricao
    registrar_historico(sessao, cliente.id, usuario, "CLIENTE_ALTERADO", **dados.model_dump())


def ativar_cliente(sessao: Session, cliente: IntegracaoCliente, ativo: bool, usuario: str) -> None:
    cliente.ativo = ativo
    _exigir_completo(sessao, cliente)
    registrar_historico(sessao, cliente.id, usuario, "SITUACAO_ALTERADA", ativo=ativo)


def pendencias_do_cliente(cliente: IntegracaoCliente) -> list[str]:
    faltas = []
    if not any(o.ativo for o in cliente.origens):
        faltas.append("Cadastre ao menos uma origem ativa.")
    if not cliente.layouts:
        faltas.append("Publique ao menos um layout.")
    return faltas


def _exigir_completo(sessao: Session, cliente: IntegracaoCliente) -> None:
    """Um cliente ativo precisa continuar executável depois de qualquer alteração."""
    sessao.flush()
    sessao.expire(cliente)
    if not cliente.ativo:
        return
    if faltas := pendencias_do_cliente(cliente):
        raise ErroOperacao(
            "CADASTRO_INCOMPLETO", "Um cliente ativo não pode ficar assim. " + " ".join(faltas)
        )
    ler_integracao(cliente)


# --- Origens, agenda e destino ---------------------------------------------------------------


def salvar_origem(
    sessao: Session,
    cliente: IntegracaoCliente,
    origem: Origem,
    registro: IntegracaoOrigem | None,
    ambiente: Ambiente,
    usuario: str,
) -> None:
    exigir_origem_permitida(origem, ambiente)
    if registro is None:
        if any(o.nome.lower() == origem.nome.lower() for o in cliente.origens):
            raise ErroOperacao("ORIGEM_EXISTENTE", "Este cliente já tem uma origem com este nome.")
        registro = IntegracaoOrigem(integracao_id=cliente.id, nome=origem.nome, ativo=True)
        sessao.add(registro)
    elif (registro.nome, registro.tipo) != (origem.nome, origem.tipo):
        raise ErroOperacao("ORIGEM_FIXA", "Nome e tipo da origem não podem mudar. Cadastre outra origem.")
    preencher_origem(registro, origem)
    _exigir_completo(sessao, cliente)
    registrar_historico(sessao, cliente.id, usuario, "ORIGEM_SALVA", origem=origem.model_dump(mode="json"))


def ativar_origem(
    sessao: Session, registro: IntegracaoOrigem, ativo: bool, ambiente: Ambiente, usuario: str
) -> None:
    if ativo:
        exigir_origem_permitida(ler_origem(registro), ambiente)
    registro.ativo = ativo
    _exigir_completo(sessao, registro.integracao)
    registrar_historico(
        sessao, registro.integracao_id, usuario, "SITUACAO_ALTERADA", origem=registro.nome, ativo=ativo
    )


def exigir_origem_permitida(origem: Origem, ambiente: Ambiente) -> None:
    """O painel só alcança pastas e servidores liberados por quem administra a máquina.

    Sem isso, um acesso de administrador ao painel leria qualquer pasta da conta do serviço, ou
    enviaria uma credencial guardada no cofre a outro servidor.
    """
    if isinstance(origem, OrigemDiretorio):
        caminhos = [origem.caminho]
        if origem.pasta_processados:
            caminhos.append(os.path.join(origem.caminho, origem.pasta_processados))
        exigir_pasta_permitida(caminhos, ambiente)
        return
    destino = f"{origem.credencial_ref}@{origem.host.strip()}:{origem.porta}".casefold()
    if destino not in _sftp_permitidos(ambiente):
        raise ErroOperacao(
            "SFTP_NAO_PERMITIDO",
            "Esta credencial não está liberada para este servidor e porta. Inclua "
            "CREDENCIAL@servidor:porta em INTEG_SFTP_PERMITIDOS no servidor.",
        )


def exigir_pasta_permitida(caminhos: Sequence[str], ambiente: Ambiente) -> None:
    # Um caminho relativo seria outro no agendador, que pode rodar em outra pasta.
    if not Path(caminhos[0].strip()).is_absolute():
        raise ErroOperacao("PASTA_RELATIVA", "Informe o caminho completo da pasta, com a unidade.")
    raizes = [_normalizar(p) for p in ambiente.pastas_permitidas.split(";") if p.strip()]
    if not all(any(_normalizar(c).is_relative_to(r) for r in raizes) for c in caminhos):
        raise ErroOperacao(
            "PASTA_NAO_PERMITIDA",
            "Pasta não liberada para o painel. Inclua-a em INTEG_PASTAS_PERMITIDAS no servidor.",
        )


def _sftp_permitidos(ambiente: Ambiente) -> set[str]:
    itens = [i.strip().casefold() for i in ambiente.sftp_permitidos.split(";") if i.strip()]
    return {i if ":" in i else f"{i}:22" for i in itens}


def _normalizar(caminho: str) -> Path:
    # Só texto, sem acessar o disco: um caminho de rede não deve provocar conexão.
    return Path(os.path.normcase(os.path.abspath(caminho.strip())))


def salvar_agenda(
    sessao: Session, cliente: IntegracaoCliente, agenda: Agendamento | None, usuario: str
) -> None:
    gravar_agendamento(sessao, cliente.id, agenda, agora())
    detalhe = agenda.model_dump(mode="json") if agenda else None
    registrar_historico(sessao, cliente.id, usuario, "AGENDA_SALVA", agenda=detalhe)


def salvar_destino(sessao: Session, cliente: IntegracaoCliente, contrato: ContratoCsv, usuario: str) -> None:
    gravar_destino(sessao, cliente.id, contrato)
    registrar_historico(
        sessao, cliente.id, usuario, "DESTINO_SALVO", contrato=contrato.model_dump(mode="json")
    )


# --- Rascunhos de layout ---------------------------------------------------------------------


def _criar_rascunho(
    sessao: Session, cliente_id: int, nome: str, conteudo: dict, usuario: str
) -> IntegracaoRascunho:
    existente = sessao.scalar(
        select(IntegracaoRascunho.id).where(
            IntegracaoRascunho.integracao_id == cliente_id,
            func.lower(IntegracaoRascunho.nome) == nome.lower(),
        )
    )
    if existente is not None:
        raise ErroOperacao("RASCUNHO_EXISTENTE", "Já existe um rascunho deste layout. Continue por ele.")
    rascunho = IntegracaoRascunho(
        integracao_id=cliente_id,
        nome=nome,
        conteudo_json=json.dumps(conteudo, ensure_ascii=False),
        atualizado_por=usuario,
    )
    sessao.add(rascunho)
    registrar_historico(sessao, cliente_id, usuario, "RASCUNHO_CRIADO", layout=nome)
    sessao.flush()
    return rascunho


def criar_rascunho_novo(
    sessao: Session, cliente: IntegracaoCliente, nome: str, formato: str, usuario: str
) -> IntegracaoRascunho:
    if any(x.nome.lower() == nome.lower() for x in cliente.layouts):
        raise ErroOperacao(
            "LAYOUT_EXISTENTE", "Já existe um layout com este nome. Abra-o e crie uma nova versão."
        )
    conteudo = {"vigencia_inicio": date.today().isoformat(), "leitura": {"formato": formato}, "campos": {}}
    return _criar_rascunho(sessao, cliente.id, nome, conteudo, usuario)


def criar_rascunho_de(sessao: Session, layout: IntegracaoLayout, usuario: str) -> IntegracaoRascunho:
    """Copia a versão publicada para edição; a vigência recomeça hoje e sem fim."""
    copia = ler_layout(layout).model_dump(mode="json", exclude={"nome", "versao"})
    conteudo = copia | {"vigencia_inicio": date.today().isoformat(), "vigencia_fim": None}
    return _criar_rascunho(sessao, layout.integracao_id, layout.nome, conteudo, usuario)


def ler_conteudo(rascunho: IntegracaoRascunho) -> dict:
    return json.loads(rascunho.conteudo_json)


def gravar_rascunho(
    sessao: Session, rascunho: IntegracaoRascunho, revisao: int, conteudo: dict, usuario: str
) -> None:
    alteradas = sessao.execute(
        update(IntegracaoRascunho)
        .where(IntegracaoRascunho.id == rascunho.id, IntegracaoRascunho.revisao == revisao)
        .values(
            conteudo_json=json.dumps(conteudo, ensure_ascii=False),
            revisao=revisao + 1,
            atualizado_em=agora(),
            atualizado_por=usuario,
        )
        .execution_options(synchronize_session=False)
    ).rowcount
    _exigir_revisao(alteradas)


def exigir_revisao(rascunho: IntegracaoRascunho, revisao: int) -> None:
    _exigir_revisao(rascunho.revisao == revisao)


def avisos_de_vigencia(conteudo: dict) -> list[str]:
    """Efeitos da vigência que não impedem a publicação, mas costumam surpreender."""
    hoje, avisos = date.today(), []
    inicio, fim = (
        date.fromisoformat(d) if (d := conteudo.get(c)) else None for c in ("vigencia_inicio", "vigencia_fim")
    )
    if inicio is not None and inicio < hoje:
        avisos.append(
            f"A vigência começa em {inicio:%d/%m/%Y}: depois de publicar, arquivos recebidos desde então e "
            "ainda não processados, ou reprocessados, usarão esta versão."
        )
    if inicio is not None and inicio > hoje:
        avisos.append(f"Esta versão só passa a valer em {inicio:%d/%m/%Y}.")
    if fim is not None and fim < hoje:
        avisos.append(
            "A vigência já terminou: ao publicar, o layout deixa de valer e a versão anterior não volta."
        )
    return avisos


def _exigir_revisao(alteradas: int) -> None:
    if not alteradas:
        raise ErroOperacao(
            "RASCUNHO_MUDOU", "O rascunho mudou depois que você abriu a página. Abra-o de novo e repita."
        )


def _proxima_versao(sessao: Session, rascunho: IntegracaoRascunho) -> int:
    maior = sessao.scalar(
        select(func.max(IntegracaoLayout.versao)).where(
            IntegracaoLayout.integracao_id == rascunho.integracao_id, IntegracaoLayout.nome == rascunho.nome
        )
    )
    return (maior or 0) + 1


def validar_rascunho(sessao: Session, rascunho: IntegracaoRascunho) -> Layout:
    """Levanta ValidationError enquanto o rascunho estiver incompleto."""
    versao = _proxima_versao(sessao, rascunho)
    return Layout.model_validate(ler_conteudo(rascunho) | {"nome": rascunho.nome, "versao": versao})


def exigir_layout(sessao: Session, rascunho: IntegracaoRascunho) -> Layout:
    try:
        return validar_rascunho(sessao, rascunho)
    except ValidationError as erro:
        raise ErroConfiguracao("O rascunho tem pendências. Abra-o em Cadastros e resolva antes.") from erro


def publicar_rascunho(sessao: Session, rascunho: IntegracaoRascunho, revisao: int, usuario: str) -> Layout:
    layout = exigir_layout(sessao, rascunho)
    _remover_rascunho(sessao, rascunho, revisao)
    gravar_layout(sessao, rascunho.integracao_id, layout)
    registrar_historico(
        sessao, rascunho.integracao_id, usuario, "LAYOUT_PUBLICADO", layout=f"{layout.nome} v{layout.versao}"
    )
    return layout


def descartar_rascunho(sessao: Session, rascunho: IntegracaoRascunho, revisao: int, usuario: str) -> None:
    _remover_rascunho(sessao, rascunho, revisao)
    registrar_historico(sessao, rascunho.integracao_id, usuario, "RASCUNHO_DESCARTADO", layout=rascunho.nome)


def _remover_rascunho(sessao: Session, rascunho: IntegracaoRascunho, revisao: int) -> None:
    removidas = sessao.execute(
        delete(IntegracaoRascunho)
        .where(IntegracaoRascunho.id == rascunho.id, IntegracaoRascunho.revisao == revisao)
        .execution_options(synchronize_session=False)
    ).rowcount
    _exigir_revisao(removidas)


def completar_com_vazios(conteudo: dict) -> dict:
    campos = conteudo.get("campos", {})
    return conteudo | {"campos": {c: campos.get(c, VAZIO) for c in CAMPOS_DESTINO}}


# --- Regras de um campo ----------------------------------------------------------------------


def alterar_regras(regras: list[dict], ramo: str, alterar) -> list[dict]:  # noqa: ANN001
    """Aplica `alterar` à lista principal (ramo vazio) ou a uma condicional ("2.entao", "2.senao")."""
    if not ramo:
        return alterar(regras)
    indice, lado = localizar_ramo(regras, ramo)
    nova = regras[indice] | {lado: alterar(list(regras[indice].get(lado) or []))}
    return [*regras[:indice], nova, *regras[indice + 1 :]]


def localizar_ramo(regras: list[dict], ramo: str) -> tuple[int, str]:
    posicao, _, lado = ramo.partition(".")
    if lado in ("entao", "senao") and re.fullmatch(r"[0-9]{1,4}", posicao):
        indice = int(posicao)
        if indice < len(regras) and regras[indice].get("tipo") == "condicional":
            return indice, lado
    raise ErroOperacao("REGRA_AUSENTE", "Regra não encontrada.")


def listar_ramo(regras: list[dict], ramo: str) -> list[dict]:
    if not ramo:
        return regras
    indice, lado = localizar_ramo(regras, ramo)
    return list(regras[indice].get(lado) or [])


def colocar(regras: list[dict], indice: int | None, regra: dict) -> list[dict]:
    if indice is None:
        return [*regras, regra]
    _exigir_indice(regras, indice)
    return [*regras[:indice], regra, *regras[indice + 1 :]]


def retirar(regras: list[dict], indice: int) -> list[dict]:
    _exigir_indice(regras, indice)
    return [*regras[:indice], *regras[indice + 1 :]]


def subir(regras: list[dict], indice: int) -> list[dict]:
    _exigir_indice(regras, indice)
    if indice == 0:
        return regras
    return [*regras[: indice - 1], regras[indice], regras[indice - 1], *regras[indice + 1 :]]


def _exigir_indice(regras: list[dict], indice: int) -> None:
    if not 0 <= indice < len(regras):
        raise ErroOperacao("REGRA_AUSENTE", "Regra não encontrada.")
