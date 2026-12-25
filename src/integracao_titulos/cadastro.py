"""Publica configurações no banco e as reconstrói. Versões de layout publicadas são imutáveis."""

import json
from datetime import datetime

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .calendario import proxima_execucao
from .configuracao import Agendamento, ContratoCsv, Integracao, Layout, Origem
from .erros import ErroConfiguracao
from .modelos import (
    IntegracaoAgendamento,
    IntegracaoCliente,
    IntegracaoDestino,
    IntegracaoHistorico,
    IntegracaoLayout,
    IntegracaoLayoutCampo,
    IntegracaoOrigem,
    IntegracaoRegra,
)
from .motor.regras import Modelo

_ORIGEM: TypeAdapter[Origem] = TypeAdapter(Origem)


def _json(dados: object) -> str:
    return json.dumps(dados, ensure_ascii=False, sort_keys=True)


def _json_modelo(modelo: Modelo) -> str:
    return _json(modelo.model_dump(mode="json"))


def registrar_historico(
    sessao: Session, integracao_id: int | None, usuario: str, evento: str, **detalhe: object
) -> None:
    sessao.add(
        IntegracaoHistorico(
            integracao_id=integracao_id, usuario=usuario, evento=evento, detalhe_json=_json(detalhe)
        )
    )


def publicar(sessao: Session, config: Integracao, usuario: str, instante: datetime) -> IntegracaoCliente:
    """Cria ou atualiza a integração. Quem chama é responsável pelo commit."""
    registro = sessao.scalar(select(IntegracaoCliente).where(IntegracaoCliente.codigo == config.codigo))
    if registro is None:
        # No Windows, os dois códigos usariam as mesmas pastas.
        parecido = select(IntegracaoCliente.codigo).where(
            func.lower(IntegracaoCliente.codigo) == config.codigo.lower()
        )
        if (existente := sessao.scalar(parecido)) is not None:
            raise ErroConfiguracao(f"Já existe o código '{existente}', que só difere em maiúsculas.")
        registro = IntegracaoCliente(codigo=config.codigo, pessoas_id=config.pessoas_id, nome=config.nome)
        sessao.add(registro)
    elif registro.pessoas_id != config.pessoas_id:
        raise ErroConfiguracao("Pessoas_ID não pode mudar em integração existente; use outro código.")
    registro.nome, registro.descricao, registro.ativo = config.nome, config.descricao, config.ativo
    sessao.flush()

    novos = [layout for layout in config.layouts if gravar_layout(sessao, registro.id, layout)]
    _publicar_origens(sessao, registro.id, config)
    gravar_agendamento(sessao, registro.id, config.agendamento, instante)
    gravar_destino(sessao, registro.id, config.destino)
    registrar_historico(
        sessao,
        registro.id,
        usuario,
        "CONFIGURACAO_PUBLICADA",
        layouts_novos=[f"{x.nome} v{x.versao}" for x in novos],
        configuracao=config.model_dump(mode="json", exclude={"layouts"}),
    )
    sessao.flush()
    return registro


def gravar_layout(sessao: Session, integracao_id: int, layout: Layout) -> bool:
    existente = sessao.scalar(
        select(IntegracaoLayout).where(
            IntegracaoLayout.integracao_id == integracao_id,
            IntegracaoLayout.nome == layout.nome,
            IntegracaoLayout.versao == layout.versao,
        )
    )
    if existente is not None:
        if existente.hash_conteudo != layout.hash_conteudo():
            raise ErroConfiguracao(
                f"O layout {layout.nome} v{layout.versao} já foi publicado e mudou. Crie uma nova versão.",
                "LAYOUT_IMUTAVEL",
            )
        return False

    dados = layout.model_dump(mode="json")
    campos = dados.pop("campos")
    registro = IntegracaoLayout(
        integracao_id=integracao_id,
        nome=layout.nome,
        versao=layout.versao,
        formato=layout.leitura.formato,
        vigencia_inicio=layout.vigencia_inicio,
        vigencia_fim=layout.vigencia_fim,
        rejeicao=layout.rejeicao,
        parametros_json=_json(dados),
        hash_conteudo=layout.hash_conteudo(),
    )
    for ordem, (destino, campo) in enumerate(campos.items(), start=1):
        registro.campos.append(
            IntegracaoLayoutCampo(
                ordem=ordem,
                campo_destino=destino,
                fonte_json=_json(campo["fonte"]),
                obrigatorio=campo["obrigatorio"],
                valor_padrao=campo["padrao"],
            )
        )
        for posicao, regra in enumerate(campo["regras"], start=1):
            registro.regras.append(
                IntegracaoRegra(
                    campo_destino=destino,
                    ordem=posicao,
                    tipo=regra.pop("tipo"),
                    severidade=regra.pop("severidade"),
                    parametros_json=_json(regra),
                )
            )
    sessao.add(registro)
    return True


def preencher_origem(registro: IntegracaoOrigem, origem: Origem) -> None:
    registro.tipo = origem.tipo
    registro.credencial_ref = getattr(origem, "credencial_ref", None)
    registro.parametros_json = _json_modelo(origem)


def _publicar_origens(sessao: Session, integracao_id: int, config: Integracao) -> None:
    existentes = {
        o.nome: o
        for o in sessao.scalars(
            select(IntegracaoOrigem).where(IntegracaoOrigem.integracao_id == integracao_id)
        )
    }
    for origem in config.origens:
        registro = existentes.pop(origem.nome, None)
        if registro is None:
            registro = IntegracaoOrigem(integracao_id=integracao_id, nome=origem.nome)
            sessao.add(registro)
        preencher_origem(registro, origem)
        registro.ativo = True
    for removida in existentes.values():
        removida.ativo = False


def gravar_agendamento(
    sessao: Session, integracao_id: int, agenda: Agendamento | None, instante: datetime
) -> None:
    registro = sessao.scalar(
        select(IntegracaoAgendamento).where(IntegracaoAgendamento.integracao_id == integracao_id)
    )
    if agenda is None:
        if registro is not None:
            registro.ativo = False
        return
    parametros = _json_modelo(agenda)
    if registro is None:
        registro = IntegracaoAgendamento(integracao_id=integracao_id, ativo=False)
        sessao.add(registro)
    if not registro.ativo or registro.parametros_json != parametros:
        registro.parametros_json = parametros
        registro.proxima_execucao = proxima_execucao(agenda, instante)
        registro.ativo = True


def gravar_destino(sessao: Session, integracao_id: int, contrato: ContratoCsv) -> None:
    registro = sessao.scalar(
        select(IntegracaoDestino).where(IntegracaoDestino.integracao_id == integracao_id)
    )
    if registro is None:
        registro = IntegracaoDestino(integracao_id=integracao_id)
        sessao.add(registro)
    registro.contrato_json = _json_modelo(contrato)
    registro.homologado = contrato.homologado


def ler_layout(registro: IntegracaoLayout) -> Layout:
    """Reconstrói o layout das tabelas e recusa conteúdo alterado fora do aplicativo."""
    regras: dict[str, list[dict]] = {}
    for regra in registro.regras:
        regras.setdefault(regra.campo_destino, []).append(
            {"tipo": regra.tipo, "severidade": regra.severidade, **json.loads(regra.parametros_json)}
        )
    campos = {
        campo.campo_destino: {
            "fonte": json.loads(campo.fonte_json),
            "obrigatorio": campo.obrigatorio,
            "padrao": campo.valor_padrao,
            "regras": regras.get(campo.campo_destino, []),
        }
        for campo in registro.campos
    }
    layout = Layout.model_validate({**json.loads(registro.parametros_json), "campos": campos})
    if layout.hash_conteudo() != registro.hash_conteudo:
        raise ErroConfiguracao(
            f"O layout {registro.nome} v{registro.versao} foi alterado diretamente no banco.",
            "LAYOUT_ADULTERADO",
        )
    return layout


def ler_origem(registro: IntegracaoOrigem) -> Origem:
    return _ORIGEM.validate_json(registro.parametros_json)


def ler_agendamento(registro: IntegracaoAgendamento) -> Agendamento:
    return Agendamento.model_validate_json(registro.parametros_json)


def ler_contrato(registro: IntegracaoCliente) -> ContratoCsv:
    if registro.destino is None:
        raise ErroConfiguracao("Integração sem contrato de saída.")
    return ContratoCsv.model_validate_json(registro.destino.contrato_json)


def ler_integracao(registro: IntegracaoCliente) -> Integracao:
    """Remonta e valida a configuração inteira, como se viesse de um YAML."""
    agenda = registro.agendamento
    return Integracao(
        codigo=registro.codigo,
        nome=registro.nome,
        pessoas_id=registro.pessoas_id,
        descricao=registro.descricao,
        ativo=registro.ativo,
        origens=tuple(ler_origem(o) for o in registro.origens if o.ativo),
        agendamento=ler_agendamento(agenda) if agenda is not None and agenda.ativo else None,
        destino=ler_contrato(registro),
        layouts=tuple(ler_layout(x) for x in registro.layouts),
    )
