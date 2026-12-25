"""Telas para cancelar (operação) e excluir (administração) execuções."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from ..captura import Recursos
from ..execucoes import cancelar, excluir, resumir_exclusao
from ..modelos import IntegracaoExecucao
from .seguranca import Administrador, Operador


def rotas_execucoes(recursos: Recursos, pagina) -> APIRouter:  # noqa: ANN001
    rotas = APIRouter(prefix="/execucoes/{execucao_id}")

    @rotas.post("/cancelar")
    def cancelar_execucao(execucao_id: int, usuario: Operador) -> Response:
        with recursos.sessoes.begin() as sessao:
            cancelar(sessao, execucao_id, usuario.login)
        return RedirectResponse(f"/execucoes/{execucao_id}", status_code=303)

    @rotas.get("/excluir")
    def confirmar_exclusao(request: Request, execucao_id: int, usuario: Administrador) -> Response:
        with recursos.sessoes() as sessao:
            execucao = sessao.get(IntegracaoExecucao, execucao_id)
            if execucao is None:
                raise HTTPException(404, "Execução não encontrada.")
            resumo = resumir_exclusao(sessao, execucao, recursos.ambiente.execucao_abandonada_minutos)
            return pagina(request, "excluir.html", usuario=usuario, execucao=execucao, resumo=resumo)

    @rotas.post("/excluir")
    def excluir_execucao(execucao_id: int, usuario: Administrador) -> Response:
        excluir(recursos, execucao_id, usuario.login)
        return RedirectResponse("/", status_code=303)

    return rotas
