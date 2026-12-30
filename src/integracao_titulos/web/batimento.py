"""Tela do batimento de cada cliente: pedir, acompanhar e baixar os arquivos."""

import json
from contextlib import suppress
from datetime import date
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, contains_eager, joinedload

from ..batimento.cadastro import clientes_com_regras, regras_publicadas
from ..batimento.entradas import resumo_sha256
from ..batimento.entrega import entregue_no_dia, informar_importacao, registrar_download
from ..batimento.fila import enfileirar_batimento
from ..batimento.rotina import Opcoes, criar_pastas_entrada, na_pasta_do_cliente, pasta_do_dia
from ..cadastro import registrar_historico
from ..captura import Recursos
from ..erros import ErroOperacao
from ..fila import travar_cliente
from ..modelos import ImportacaoBatimento, IntegracaoBatimento, IntegracaoCliente
from .seguranca import Leitor, Operador

BATIMENTOS_NA_LISTA = 30
NUMEROS = {
    "vic_lidas": "Parcelas na base do cliente",
    "vic_tratadas": "Parcelas depois do tratamento",
    "vic_sem_baixa": "Retiradas: clientes SEM BAIXA",
    "max_lidos": "Títulos no MAX",
    "max_tratados": "Títulos depois do tratamento",
    "max_com_erro": "Títulos com chave errada ou repetida",
    "clientes_judiciais": "Clientes judiciais",
    "clientes_com_acordo": "Clientes com acordo aberto",
    "clientes_na_blacklist": "Clientes na blacklist",
    "pode_cobrar": "Parcelas que podem ser cobradas",
    "inclusao": "Inclusão",
    "baixa": "Baixa",
    "candidatas_a_devolver": "Candidatas à devolução",
    "devolucao": "Devolução",
    "devolucao_com_erro": "Devolução de chaves com erro",
    "blacklist": "Devolução pela blacklist",
    "contatos": "Contatos",
}


def _vigente(sessao: Session, pedido: IntegracaoBatimento) -> bool:
    """Refazer troca a pasta do dia: só o último resultado do dia corresponde aos arquivos do disco."""
    ultimo = sessao.scalar(
        select(IntegracaoBatimento.id)
        .where(
            IntegracaoBatimento.integracao_id == pedido.integracao_id,
            IntegracaoBatimento.dia == pedido.dia,
            IntegracaoBatimento.resumo_json.is_not(None),
        )
        .order_by(IntegracaoBatimento.id.desc())
        .limit(1)
    )
    return ultimo == pedido.id


def rotas_batimento(recursos: Recursos, pagina) -> APIRouter:  # noqa: ANN001
    rotas = APIRouter(prefix="/batimento")

    def obter(sessao: Session, batimento_id: int) -> IntegracaoBatimento:
        pedido = sessao.get(
            IntegracaoBatimento, batimento_id, options=[joinedload(IntegracaoBatimento.integracao)]
        )
        if pedido is None or pedido.integracao is None:
            raise HTTPException(404, "Batimento não encontrado.")
        return pedido

    def obter_travado(sessao: Session, batimento_id: int) -> IntegracaoBatimento:
        """Trava o cliente antes do batimento, na mesma ordem de quem pede e de quem troca os arquivos."""
        pedido = obter(sessao, batimento_id)
        travar_cliente(sessao, pedido.integracao_id)
        sessao.refresh(pedido)  # pode ter mudado durante a espera
        return pedido

    @rotas.get("")
    def listar(request: Request, usuario: Leitor, cliente: str = "", dia: str = "") -> Response:
        escolhido = date.today()
        with suppress(ValueError):
            escolhido = min(date.fromisoformat(dia), escolhido)
        with recursos.sessoes() as sessao:
            clientes = sessao.execute(
                select(IntegracaoCliente.id, IntegracaoCliente.codigo, IntegracaoCliente.ativo).order_by(
                    IntegracaoCliente.codigo
                )
            ).all()
            codigos = [c.codigo for c in clientes]
            com_regras = clientes_com_regras(sessao)
            if len(codigos) == 1:
                cliente = codigos[0]
            elif cliente not in codigos:
                cliente = ""
            consulta = (
                select(IntegracaoBatimento)
                .join(IntegracaoBatimento.integracao)
                .options(contains_eager(IntegracaoBatimento.integracao))
                .order_by(IntegracaoBatimento.id.desc())
                .limit(BATIMENTOS_NA_LISTA)
            )
            if cliente:
                consulta = consulta.where(IntegracaoCliente.codigo == cliente)
            pedidos = sessao.scalars(consulta).all()
            pastas, problema, reaproveita = (), "", False
            do_cliente = recursos.ambiente.do_cliente(cliente or "CÓDIGO")
            for c in clientes:
                if c.codigo == cliente and c.id in com_regras:
                    try:
                        regras = regras_publicadas(sessao, c.id).regras
                        do_cliente = na_pasta_do_cliente(do_cliente, regras.arquivos.pasta_cliente)
                        pastas = regras.pastas_entrada
                        reaproveita = regras.etapas.usar_blacklist and regras.blacklist.blacklist_anterior
                    except ErroOperacao as erro:
                        problema = erro.mensagem
        return pagina(
            request,
            "batimentos.html",
            usuario=usuario,
            pedidos=pedidos,
            clientes=clientes,
            cliente=cliente,
            entrada=pasta_do_dia(do_cliente, escolhido).resolve(),
            pastas=pastas,
            reaproveita_blacklist=reaproveita,
            problema=problema,
            com_regras=com_regras,
            dia=escolhido.isoformat(),
            hoje=date.today().isoformat(),
            limite=BATIMENTOS_NA_LISTA,
        )

    @rotas.post("")
    def pedir(
        usuario: Operador,
        cliente: Annotated[str, Form()],
        dia: Annotated[date, Form()],
        confirmar_data: Annotated[bool, Form()] = False,
        autorizar_inclusao: Annotated[bool, Form()] = False,
        autorizar_devolucao: Annotated[bool, Form()] = False,
        refazer: Annotated[bool, Form()] = False,
        permitir_reimportacao: Annotated[bool, Form()] = False,
    ) -> Response:
        opcoes = Opcoes(
            confirmar_data, autorizar_inclusao, autorizar_devolucao, refazer, permitir_reimportacao
        )
        with recursos.sessoes.begin() as sessao:
            batimento_id = enfileirar_batimento(sessao, cliente, dia, opcoes, usuario.login).id
        return RedirectResponse(f"/batimento/{batimento_id}", status_code=303)

    @rotas.post("/pastas")
    def preparar_pastas(
        usuario: Operador, cliente: Annotated[str, Form()], dia: Annotated[date, Form()]
    ) -> Response:
        """Cria as pastas do dia, para a pessoa só copiar os arquivos."""
        if dia > date.today():
            raise ErroOperacao("DIA_FUTURO", "O dia do batimento não pode ser futuro.")
        with recursos.sessoes() as sessao:
            cliente_id = sessao.scalar(
                select(IntegracaoCliente.id).where(IntegracaoCliente.codigo == cliente)
            )
            if cliente_id is None:
                raise ErroOperacao("INTEGRACAO_AUSENTE", "Escolha um cliente da lista.")
            regras = regras_publicadas(sessao, cliente_id).regras
        try:
            criar_pastas_entrada(recursos.ambiente.do_cliente(cliente), dia, regras)
        except OSError as erro:
            raise ErroOperacao(
                "PASTA_INACESSIVEL", f"Não foi possível criar as pastas ({type(erro).__name__})."
            ) from None
        return RedirectResponse(f"/batimento?{urlencode({'cliente': cliente, 'dia': dia})}", status_code=303)

    @rotas.get("/{batimento_id}")
    def ver(request: Request, batimento_id: int, usuario: Leitor) -> Response:
        with recursos.sessoes() as sessao:
            pedido = obter(sessao, batimento_id)
            vigente = _vigente(sessao, pedido)
            outro = entregue_no_dia(sessao, pedido.integracao_id, pedido.dia, exceto=pedido.id)
        resumo = json.loads(pedido.resumo_json) if pedido.resumo_json else None
        return pagina(
            request,
            "batimento.html",
            usuario=usuario,
            pedido=pedido,
            resumo=resumo,
            rotulos=NUMEROS,
            vigente=vigente,
            outro_entregue=outro,
        )

    @rotas.post("/{batimento_id}/importacao")
    def importacao(
        batimento_id: int,
        usuario: Operador,
        resultado: Annotated[ImportacaoBatimento, Form()],
        baixado_em: Annotated[str, Form()] = "",
    ) -> Response:
        with recursos.sessoes.begin() as sessao:
            pedido = obter_travado(sessao, batimento_id)
            if resultado == ImportacaoBatimento.NAO_IMPORTADA and baixado_em != str(pedido.baixado_em or ""):
                raise ErroOperacao(
                    "TELA_DESATUALIZADA",
                    "Alguém baixou arquivos depois que esta tela foi aberta. Abra de novo.",
                )
            informar_importacao(sessao, batimento_id, resultado)
            registrar_historico(
                sessao,
                pedido.integracao_id,
                usuario.login,
                "BATIMENTO_IMPORTACAO",
                batimento_id=batimento_id,
                resultado=resultado,
            )
        return RedirectResponse(f"/batimento/{batimento_id}", status_code=303)

    @rotas.get("/{batimento_id}/arquivos/{posicao}")
    def baixar(batimento_id: int, posicao: int, usuario: Operador) -> Response:
        with recursos.sessoes.begin() as sessao:
            pedido = obter_travado(sessao, batimento_id)
            arquivos = json.loads(pedido.resumo_json)["arquivos"] if pedido.resumo_json else []
            if not 0 <= posicao < len(arquivos):
                raise HTTPException(404, "Arquivo não encontrado.")
            if not _vigente(sessao, pedido):
                raise ErroOperacao(
                    "BATIMENTO_SUBSTITUIDO", "Este batimento foi refeito. Baixe os arquivos do mais recente."
                )
            relativo = arquivos[posicao]["caminho"]
            saida = recursos.ambiente.do_cliente(pedido.integracao.codigo).batimento_saida
            raiz = (saida / pedido.dia.isoformat()).resolve()
            caminho = (raiz / relativo).resolve()
            if not caminho.is_relative_to(raiz) or not caminho.is_file():
                raise ErroOperacao("ARQUIVO_AUSENTE", "O arquivo não está mais na pasta de saída.")
            # Alguém pode ter mexido na pasta por fora: o conteúdo é que decide.
            if resumo_sha256(caminho) != arquivos[posicao]["sha256"]:
                raise ErroOperacao(
                    "ARQUIVO_ALTERADO", "O arquivo da pasta de saída não é mais o deste batimento."
                )
            if arquivos[posicao].get("importar", True):
                registrar_download(sessao, batimento_id)
            registrar_historico(
                sessao,
                pedido.integracao_id,
                usuario.login,
                "BATIMENTO_BAIXADO",
                batimento_id=batimento_id,
                arquivo=relativo,
            )
        return FileResponse(caminho, filename=caminho.name, media_type="text/csv")

    return rotas
