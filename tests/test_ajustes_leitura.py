"""Linhas partidas, arquivos ZIP, telefone, acentos, arredondamento e campo que sai vazio com aviso."""

import json
import zipfile
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from conftest import CABECALHO, LINHA_A, LINHA_B, criar_layout, dados_integracao, dados_layout, gravar
from integracao_titulos.ambiente import Limites
from integracao_titulos.conectores.base import copiar_com_hash
from integracao_titulos.configuracao import ContratoCsv
from integracao_titulos.erros import ErroArquivo
from integracao_titulos.modelos import IntegracaoArquivo, IntegracaoProcessamento, StatusArquivo
from integracao_titulos.motor.regras import FalhaRegra, RegraConfigurada
from integracao_titulos.motor.transformacao import transformar
from integracao_titulos.pacotes import extrair, nome_do_conteudo
from integracao_titulos.parsers import ler_arquivo
from integracao_titulos.parsers.base import Registro
from integracao_titulos.saida import criar_verificador
from test_fluxo import coletar, reprocessar

ADAPTADOR = TypeAdapter(RegraConfigurada)
MEGA = 1024 * 1024


def aplicar(regra: dict, valor):
    return ADAPTADOR.validate_python(regra).aplicar(valor, {})


# --- Linhas partidas ---


def ler(caminho: Path, **leitura):
    layout = criar_layout(leitura={"juntar_linhas_partidas": True} | leitura)
    return ler_arquivo(caminho, layout.leitura, Limites())


def test_junta_linha_partida_e_mantem_o_numero_fisico(tmp_path):
    partida = LINHA_A.replace("Ana Fictícia", "Ana\nFic\ntícia")
    registros = ler(gravar(tmp_path, "a.csv", CABECALHO, partida, LINHA_B, "x;y"))
    assert registros[0].valores["NOME"] == "Ana Fic tícia"
    assert [r.linha for r in registros] == [2, 5, 6]
    assert [[(p.codigo, p.severidade) for p in r.problemas] for r in registros] == [
        [("LINHA_JUNTADA", "AVISO")],
        [],
        [("QUANTIDADE_COLUNAS", "CRITICA")],
    ]


def test_linha_completa_encerrada_so_com_lf_nao_e_colada_a_seguinte(tmp_path):
    arquivo = gravar(tmp_path, "a.csv", CABECALHO, f"{LINHA_A}\n{LINHA_B}", f"\n{LINHA_A}")
    registros = ler(arquivo)
    assert [(r.linha, r.valores["NOME"][:3]) for r in registros] == [(2, "Ana"), (3, "Bet"), (5, "Ana")]
    assert not any(r.problemas for r in registros)


def test_sem_a_opcao_a_linha_partida_continua_rejeitada(tmp_path):
    arquivo = gravar(tmp_path, "a.csv", CABECALHO, LINHA_A.replace(";T1;", ";T\n1;"), LINHA_B)
    registros = ler(arquivo, juntar_linhas_partidas=False)
    assert [bool(r.problemas) for r in registros] == [True, True, False]


def test_arquivo_que_so_usa_lf_nao_e_colado(tmp_path):
    arquivo = tmp_path / "a.csv"
    arquivo.write_bytes("\n".join([CABECALHO, LINHA_A, LINHA_B]).encode())
    assert [r.linha for r in ler(arquivo)] == [2, 3]


def test_junta_depois_de_linhas_ignoradas_e_com_lf_no_fim(tmp_path):
    arquivo = gravar(
        tmp_path, "a.csv", "RELATORIO", CABECALHO, LINHA_A.replace("Ana ", "Ana\n"), LINHA_B + "\n"
    )
    registros = ler(arquivo, linhas_ignoradas=1)
    assert [r.linha for r in registros] == [3, 5]
    assert not any(p.severidade == "CRITICA" for r in registros for p in r.problemas)


# --- Layouts já publicados ---


def test_opcoes_novas_nao_mudam_o_hash_de_layout_publicado():
    antigo = json.dumps(criar_layout().model_dump(mode="json"))
    assert "juntar_linhas_partidas" not in antigo and "excesso_casas" not in antigo
    ligado = criar_layout(leitura={"juntar_linhas_partidas": True})
    assert ligado.hash_conteudo() != criar_layout().hash_conteudo()
    assert type(ligado).model_validate(ligado.model_dump(mode="json")) == ligado


def test_hash_fixo_do_layout_base():
    """Se este valor mudar, os layouts já gravados passam a ser recusados como adulterados."""
    assert (
        criar_layout().hash_conteudo() == "ba5232923cdad1e9fe030c382ee39a5d6212a6de3078abe35351a3e3b5df5c90"
    )


# --- Regras ---


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [("0,0048", "0.00"), ("10,005", "10.01"), ("-0,005", "-0.01"), ("-0,004", "0.00"), ("1,2", "1.20")],
)
def test_valor_arredonda_meio_para_cima(entrada, esperado):
    regra = {"tipo": "valor", "decimal": ",", "saida_decimal": ".", "excesso_casas": "arredondar"}
    assert aplicar(regra, entrada) == esperado


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("(31) 90000-1234", "31900001234"),
        ("(31) 3000-1234", "3130001234"),
        ("031 90000-1234", "31900001234"),
        ("+55 31 90000-1234", "31900001234"),
        ("55 90000-1234", "55900001234"),  # 55 também é um DDD
        ("5531 3000-1234", "3130001234"),
    ],
)
def test_telefone_valido(entrada, esperado):
    assert aplicar({"tipo": "telefone"}, entrada) == esperado


@pytest.mark.parametrize(
    "entrada", ["3000-1234", "(20) 3000-1234", "(31) 80000-1234", "11111111111", "não tem", "31900001234 5"]
)
def test_telefone_invalido(entrada):
    with pytest.raises(FalhaRegra) as falha:
        aplicar({"tipo": "telefone"}, entrada)
    assert falha.value.codigo == "TELEFONE_INVALIDO"


def test_tirar_acentos():
    assert aplicar({"tipo": "sem_acentos"}, "José Conceição Müller nº 1") == "Jose Conceicao Muller nº 1"


@pytest.mark.parametrize("email", ["=a@b.com", "+soma(a)@b.com", "a\x7f@b.com"])
def test_email_que_nao_caberia_no_csv_e_invalido(email):
    with pytest.raises(FalhaRegra):
        aplicar({"tipo": "email"}, email)


# --- Campo que sai vazio, com aviso ---


def rodar_email(valor, **campo):
    layout = criar_layout(
        campos={
            "ENT_EMAIL": {
                "fonte": {"coluna": "NOME"},
                "regras": [{"tipo": "email", "severidade": "LIMPAR"}, {"tipo": "minusculas"}],
            }
            | campo,
            "ENT_NOME": {"fonte": {"constante": "Ana"}},
        }
    )
    linha = {"NOME": valor, "DOC": None, "TITULO": "T1", "VALOR": "1,00", "VENC": "10/01/2027"}
    return transformar([Registro(2, linha)], layout, criar_verificador(ContratoCsv()))


def test_limpar_aceita_a_linha_com_o_campo_vazio_e_um_aviso():
    resultado = rodar_email("@")
    assert resultado.aceitos[0]["ENT_EMAIL"] is None
    assert [(o.codigo, o.severidade) for o in resultado.ocorrencias] == [("EMAIL_INVALIDO", "AVISO")]
    assert "vazio" in resultado.ocorrencias[0].descricao
    assert rodar_email("A@B.com").aceitos[0]["ENT_EMAIL"] == "a@b.com"


def test_limpar_campo_obrigatorio_rejeita_a_linha():
    resultado = rodar_email("@", obrigatorio=True)
    assert [o.codigo for o in resultado.ocorrencias] == ["EMAIL_INVALIDO", "CAMPO_OBRIGATORIO"]
    assert not resultado.aceitos


def test_valor_e_vencimento_nao_podem_sair_vazios():
    regra = {"tipo": "valor", "decimal": ",", "saida_decimal": ".", "severidade": "LIMPAR"}
    with pytest.raises(ValidationError, match="TIT_VALOR exige"):
        criar_layout(campos={"TIT_VALOR": {"fonte": {"coluna": "VALOR"}, "regras": [regra]}})


def test_campo_de_chave_nao_pode_sair_vazio():
    documento = {"fonte": {"coluna": "DOC"}, "regras": [{"tipo": "cpf_cnpj", "severidade": "LIMPAR"}]}
    partes = [{"destino": "ENT_CNPJ_CPF"}, {"coluna": "TITULO"}]
    composto = {"fonte": {"composicao": {"partes": partes, "separador": "", "nulos": "vazio"}}}
    with pytest.raises(ValidationError, match="faz parte de uma chave"):
        criar_layout(campos={"ENT_CNPJ_CPF": documento}, chave_negocio=["ENT_CNPJ_CPF"])
    with pytest.raises(ValidationError, match="faz parte de uma chave"):
        criar_layout(campos={"ENT_CNPJ_CPF": documento, "CONCATENATION": composto})


# --- ZIP ---


def compactar(caminho: Path, **membros: str | bytes) -> Path:
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as pacote:
        for nome, conteudo in membros.items():
            pacote.writestr(nome.replace("__", "/").replace("_csv", ".csv"), conteudo)
    return caminho


TEXTO = "\r\n".join([CABECALHO, LINHA_A, LINHA_B])


def erro_do_zip(caminho: Path, limite: int = MEGA) -> str:
    with pytest.raises(ErroArquivo) as erro:
        extrair(caminho, caminho.with_suffix(".extraido"), limite)
    return erro.value.codigo


def test_zip_usa_so_o_nome_final_e_ignora_arquivos_do_sistema(tmp_path):
    arquivo = tmp_path / "a.zip"
    with zipfile.ZipFile(arquivo, "w") as pacote:
        pacote.mkdir("pasta")
        pacote.writestr("../../pasta/base.csv", TEXTO)
        pacote.writestr("__MACOSX/._base.csv", "x")
        pacote.writestr("pasta/.DS_Store", "x")
    assert nome_do_conteudo(arquivo, "a.zip") == "base.csv"
    extrair(arquivo, tmp_path / "saida", MEGA)
    assert (tmp_path / "saida").read_text(encoding="utf-8", newline="") == TEXTO


def test_zip_recusado(tmp_path):
    dois = compactar(tmp_path / "dois.zip", a_csv=TEXTO, b_csv=TEXTO)
    vazio = compactar(tmp_path / "vazio.zip")
    falso = gravar(tmp_path, "falso.zip", CABECALHO)
    grande = compactar(tmp_path / "grande.zip", a_csv="0" * 5000)
    senha = compactar(tmp_path / "senha.zip", a_csv=TEXTO)
    dados = bytearray(senha.read_bytes())
    dados[6] |= 1
    dados[dados.index(b"PK\x01\x02") + 8] |= 1
    senha.write_bytes(dados)
    corrompido = compactar(tmp_path / "corrompido.zip", a_csv=TEXTO)
    dados = bytearray(corrompido.read_bytes())
    dados[45] ^= 0xFF
    corrompido.write_bytes(dados)
    assert erro_do_zip(dois) == "ZIP_AMBIGUO"
    assert erro_do_zip(vazio) == "ZIP_VAZIO"
    assert erro_do_zip(falso) == "ZIP_INVALIDO"
    assert erro_do_zip(grande, limite=1000) == "EXPANSAO_EXCESSIVA"
    assert erro_do_zip(senha) == "ZIP_PROTEGIDO"
    assert erro_do_zip(corrompido) == "ZIP_INVALIDO"


def arquivos(recursos):
    with recursos.sessoes() as sessao:
        return [
            (a.nome, a.status, a.mensagem)
            for a in sessao.scalars(select(IntegracaoArquivo).order_by(IntegracaoArquivo.id))
        ]


def test_zip_e_processado_e_reconhecido_como_o_mesmo_conteudo(recursos, entrada, publicar_config):
    """A mesma base em ZIP e em CSV não pode gerar títulos duas vezes."""
    integracao_id = publicar_config(dados_integracao(entrada))
    compactar(entrada / "base.zip", base_csv=TEXTO)
    coletar(recursos, integracao_id)
    gravar(entrada, "base.csv", CABECALHO, LINHA_A, LINHA_B)
    coletar(recursos, integracao_id)
    assert [a[:2] for a in arquivos(recursos)] == [
        ("base.zip", StatusArquivo.PROCESSADO),
        ("base.csv", StatusArquivo.DUPLICADO),
    ]
    with recursos.sessoes() as sessao:
        assert sessao.scalars(select(IntegracaoProcessamento.aceitos)).all() == [2]
    assert not list((recursos.ambiente.dados_dir / "temp").iterdir())


def test_zip_defeituoso_e_registrado_e_rejeitado(recursos, entrada, publicar_config):
    integracao_id = publicar_config(dados_integracao(entrada))
    compactar(entrada / "dois.zip", a_csv=TEXTO, b_csv=TEXTO)
    coletar(recursos, integracao_id)
    ((_, status, mensagem),) = arquivos(recursos)
    assert status == StatusArquivo.REJEITADO and "ZIP_AMBIGUO" in mensagem


def test_layout_e_escolhido_pelo_nome_de_dentro_do_zip(recursos, entrada, publicar_config):
    layout = dados_layout(identificacao={"extensoes": ["csv"], "nomes": ["base*"]})
    integracao_id = publicar_config(dados_integracao(entrada, layouts=[layout]))
    compactar(entrada / "base.zip", outro_csv=TEXTO)
    coletar(recursos, integracao_id)
    assert "LAYOUT_NAO_IDENTIFICADO" in arquivos(recursos)[0][2]


def test_copia_sumida_so_e_recuperada_no_mesmo_formato(recursos, entrada, publicar_config):
    """Um ZIP não pode ocupar o lugar da cópia de um CSV, nem o contrário."""
    integracao_id = publicar_config(dados_integracao(entrada))
    gravar(entrada, "base.csv", CABECALHO, LINHA_A, LINHA_B)
    coletar(recursos, integracao_id)
    with recursos.sessoes() as sessao:
        caminho = sessao.scalar(select(IntegracaoArquivo.caminho))
    recursos.armazenamento.apagar(caminho)
    (entrada / "base.csv").unlink()
    compactar(entrada / "base.zip", base_csv=TEXTO)
    coletar(recursos, integracao_id)
    assert not recursos.armazenamento.existe(caminho)
    assert arquivos(recursos)[1][1] == StatusArquivo.DUPLICADO


def test_zip_malformado_nunca_gera_outro_tipo_de_erro(tmp_path):
    """Bytes trocados em qualquer posição: ou o ZIP abre, ou o erro é de arquivo."""
    original = compactar(tmp_path / "a.zip", **{"\u00e7_csv": TEXTO}).read_bytes()
    alvo = tmp_path / "b.zip"
    recusados = 0
    for posicao in range(len(original)):
        for troca in (0x01, 0x80, 0xFF):
            dados = bytearray(original)
            dados[posicao] ^= troca
            alvo.write_bytes(dados)
            try:
                extrair(alvo, tmp_path / "saida", MEGA)
            except ErroArquivo:
                recusados += 1
    assert recusados > len(original)


def test_zip_defeituoso_nao_impede_os_outros_arquivos(recursos, entrada, publicar_config):
    integracao_id = publicar_config(dados_integracao(entrada))
    dados = bytearray(compactar(entrada / "a.zip", a_csv=TEXTO).read_bytes())
    fim = dados.index(b"PK\x05\x06")
    dados[fim + 16 : fim + 20] = b"\xff\xff\xff\x7f"
    (entrada / "a.zip").write_bytes(dados)
    gravar(entrada, "z.csv", CABECALHO, LINHA_A)
    coletar(recursos, integracao_id)
    assert [a[1] for a in arquivos(recursos)] == [StatusArquivo.REJEITADO, StatusArquivo.PROCESSADO]


def test_zip_acima_do_limite_no_recebimento_nao_e_processado_depois(recursos, entrada, publicar_config):
    """O hash registrado seria o do pacote, e a mesma base solta geraria os títulos de novo."""
    integracao_id = publicar_config(dados_integracao(entrada))
    compactar(entrada / "base.zip", base_csv=TEXTO)
    recursos.ambiente.max_arquivo_mb = 0
    with pytest.MonkeyPatch.context() as troca:
        troca.setattr("integracao_titulos.conectores.diretorio.copiar_com_hash", _copiar_sem_limite)
        coletar(recursos, integracao_id)
    assert "EXPANSAO_EXCESSIVA" in arquivos(recursos)[0][2]
    recursos.ambiente.max_arquivo_mb = 100
    reprocessar(recursos, 1)
    assert "ZIP_NAO_CONFERIDO" in arquivos(recursos)[0][2]


def _copiar_sem_limite(origem, destino, _limite):
    return copiar_com_hash(origem, destino, MEGA)
