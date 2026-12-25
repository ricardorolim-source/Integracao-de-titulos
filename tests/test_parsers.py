import zipfile
from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import Workbook

from conftest import CABECALHO, LINHA_A, LINHA_B, criar_layout, gravar
from integracao_titulos.ambiente import Limites
from integracao_titulos.erros import ErroArquivo, ErroEstrutura
from integracao_titulos.parsers import ler_arquivo

LIMITE = Limites()
POSICIONAL = {
    "formato": "posicional",
    "codificacao": "cp1252",
    "comprimento_linha": 20,
    "colunas": [
        {"nome": "NOME", "inicio": 1, "tamanho": 6},
        {"nome": "DOC", "inicio": 7, "tamanho": 3},
        {"nome": "TITULO", "inicio": 10, "tamanho": 2},
        {"nome": "VALOR", "inicio": 12, "tamanho": 4},
        {"nome": "VENC", "inicio": 16, "tamanho": 5},
    ],
}
XLSX = {"formato": "xlsx", "cabecalho": True, "colunas": CABECALHO.split(";")}


def ler(caminho, limite=LIMITE, **leitura):
    return ler_arquivo(caminho, criar_layout(leitura=leitura or None).leitura, limite)


def codigo_do_erro(caminho, limite=LIMITE, **leitura):
    with pytest.raises(ErroArquivo) as erro:
        ler(caminho, limite, **leitura)
    return erro.value.codigo


# --- Delimitado ---


def test_csv_ignora_linhas_vazias_e_informa_linha_fisica(tmp_path):
    arquivo = gravar(
        tmp_path, "a.csv", CABECALHO, LINHA_A, "", ";;;;", '"Nome;com', f'quebra"{LINHA_B[13:]}', LINHA_B
    )
    registros = ler(arquivo)
    assert [r.linha for r in registros] == [2, 5, 7]
    assert registros[1].valores["NOME"] == "Nome;com\r\nquebra"
    assert not any(r.problemas for r in registros)


def test_csv_com_bom_e_cabecalho_com_espacos_e_outra_caixa(tmp_path):
    arquivo = gravar(tmp_path, "a.csv", " nome ;Doc;TITULO;valor;venc", LINHA_A, codificacao="utf-8-sig")
    assert ler(arquivo)[0].valores["NOME"] == "Ana Fictícia"


def test_csv_sem_cabecalho_com_linhas_iniciais_ignoradas(tmp_path):
    arquivo = gravar(tmp_path, "a.csv", "RELATORIO", "GERADO EM", LINHA_A)
    registros = ler(arquivo, cabecalho=False, linhas_ignoradas=2)
    assert [(r.linha, r.valores["TITULO"]) for r in registros] == [(3, "T1")]


def test_colunas_repetidas_no_cabecalho_sao_numeradas(tmp_path):
    arquivo = gravar(tmp_path, "a.csv", "NOME;DOC;TITULO;VALOR;VENC;NOME", LINHA_A + ";Outro")
    registros = ler(arquivo, colunas=["NOME", "DOC", "TITULO", "VALOR", "VENC", "NOME#2"])
    assert registros[0].valores["NOME#2"] == "Outro"


@pytest.mark.parametrize(
    "cabecalho",
    ["DOC;NOME;TITULO;VALOR;VENC", CABECALHO + ";NOVA", "NOME;DOC;TITULO;VALOR", CABECALHO.replace(";", ",")],
)
def test_cabecalho_diferente_bloqueia_o_arquivo(tmp_path, cabecalho):
    assert codigo_do_erro(gravar(tmp_path, "a.csv", cabecalho, LINHA_A)) == "LAYOUT_INCOMPATIVEL"


def test_linha_com_colunas_a_mais_vira_problema_do_registro(tmp_path):
    registros = ler(gravar(tmp_path, "a.csv", CABECALHO, LINHA_A, LINHA_B + ";x"))
    assert [bool(r.problemas) for r in registros] == [False, True]


def test_sem_cabecalho_com_separador_errado_bloqueia_o_arquivo(tmp_path):
    arquivo = gravar(tmp_path, "a.csv", "a|b|c|d|e", "f|g|h|i|j")
    assert codigo_do_erro(arquivo, cabecalho=False) == "LAYOUT_INCOMPATIVEL"


def test_encoding_e_conteudo_divergentes(tmp_path):
    latin = gravar(tmp_path, "a.csv", CABECALHO, LINHA_A, codificacao="cp1252")
    utf8 = gravar(tmp_path, "b.csv", CABECALHO, LINHA_A)
    pdf = tmp_path / "c.csv"
    pdf.write_bytes(b"%PDF-1.7 ...")
    vazio = gravar(tmp_path, "d.csv", "")
    aspas = gravar(tmp_path, "e.csv", CABECALHO, '"Ana;1;2;3;4', "resto")
    assert codigo_do_erro(latin) == "ENCODING_DIVERGENTE"
    assert codigo_do_erro(utf8, codificacao="cp1252") == "ENCODING_DIVERGENTE"
    assert ler(latin, codificacao="cp1252")[0].valores["NOME"] == "Ana Fictícia"
    assert codigo_do_erro(pdf) == "CONTEUDO_DIVERGENTE"
    assert codigo_do_erro(vazio) == "ARQUIVO_VAZIO"
    assert codigo_do_erro(aspas) == "CSV_INVALIDO"


# --- Posicional ---


def test_posicional_preserva_zeros_e_acentos(tmp_path):
    arquivo = gravar(tmp_path, "a.txt", "José  007T1005010012", "", "Curta", codificacao="cp1252")
    registros = ler(arquivo, **POSICIONAL)
    assert registros[0].valores == {
        "NOME": "José  ",
        "DOC": "007",
        "TITULO": "T1",
        "VALOR": "0050",
        "VENC": "10012",
    }
    assert registros[1].linha == 3
    assert registros[1].problemas[0].codigo == "COMPRIMENTO_LINHA"


def test_posicional_linha_curta_somente_quando_declarada(tmp_path):
    arquivo = gravar(tmp_path, "a.txt", "Ana   007T10050")
    assert codigo_do_erro(arquivo, **POSICIONAL) == "LAYOUT_INCOMPATIVEL"
    registro = ler(arquivo, **POSICIONAL, aceitar_linha_curta=True)[0]
    assert registro.valores["VENC"] is None
    assert not registro.problemas


# --- XLSX ---


def planilha(caminho, *linhas, abas=()):
    livro = Workbook()
    for linha in linhas:
        livro.active.append(linha)
    for aba in abas:
        livro.create_sheet(aba)
    livro.save(caminho)
    return caminho


def test_xlsx_mantem_tipos_e_numero_da_linha(tmp_path):
    arquivo = planilha(
        tmp_path / "a.xlsx",
        CABECALHO.split(";"),
        ["Ana", 52998224725, "T1", 0.1 + 0.2, date(2027, 1, 10)],
        [None] * 5,
        ["Beto", "007", "T2", 10, datetime(2027, 1, 11, 8, 30)],
        ["Só nome"],
    )
    registros = ler(arquivo, **XLSX)
    assert [r.linha for r in registros] == [2, 4, 5]
    primeiro = registros[0].valores
    assert (primeiro["DOC"], primeiro["VALOR"]) == (Decimal(52998224725), Decimal("0.3"))
    assert primeiro["VENC"] == date(2027, 1, 10)
    assert registros[1].valores["DOC"] == "007"
    assert registros[2].valores["VENC"] is None and not registros[2].problemas


def test_xlsx_formula_sem_valor_e_problema(tmp_path):
    arquivo = planilha(tmp_path / "a.xlsx", CABECALHO.split(";"), ["Ana", "1", "T1", 5, "=A1"])
    problema = ler(arquivo, **XLSX)[0].problemas[0]
    assert (problema.codigo, problema.coluna, problema.severidade) == ("FORMULA_SEM_VALOR", "VENC", "CRITICA")


def test_xlsx_com_varias_abas_exige_a_aba(tmp_path):
    arquivo = planilha(tmp_path / "a.xlsx", CABECALHO.split(";"), ["Ana", "1", "T1", 5, "x"], abas=["Outra"])
    assert codigo_do_erro(arquivo, **XLSX) == "ABA_AMBIGUA"
    assert codigo_do_erro(arquivo, **XLSX, aba="Nada") == "ABA_AUSENTE"
    assert len(ler(arquivo, **XLSX, aba="Sheet")) == 1


def test_xlsx_falso_corrompido_ou_grande_demais(tmp_path):
    texto = gravar(tmp_path, "a.xlsx", CABECALHO)
    pacote = tmp_path / "b.xlsx"
    with zipfile.ZipFile(pacote, "w") as z:
        z.writestr("outro.txt", "x")
    corrompido = tmp_path / "c.xlsx"
    with zipfile.ZipFile(corrompido, "w") as z:
        z.writestr("xl/workbook.xml", "<quebrado")
    valida = planilha(tmp_path / "d.xlsx", CABECALHO.split(";"))
    assert codigo_do_erro(texto, **XLSX) == "CONTEUDO_DIVERGENTE"
    assert codigo_do_erro(pacote, **XLSX) == "CONTEUDO_DIVERGENTE"
    assert codigo_do_erro(corrompido, **XLSX) == "XLSX_INVALIDO"
    assert codigo_do_erro(valida, limite=Limites(xlsx_descompactado=100), **XLSX) == "EXPANSAO_EXCESSIVA"


def test_erro_de_estrutura_e_um_erro_de_arquivo():
    assert issubclass(ErroEstrutura, ErroArquivo)


@pytest.mark.parametrize("formato", ["csv", "txt", "xlsx"])
def test_limite_de_registros(tmp_path, formato):
    if formato == "csv":
        arquivo, leitura = gravar(tmp_path, "a.csv", CABECALHO, LINHA_A, LINHA_B, LINHA_A), {}
    elif formato == "txt":
        arquivo, leitura = gravar(tmp_path, "a.txt", *["x" * 20] * 3), POSICIONAL
    else:
        arquivo, leitura = planilha(tmp_path / "a.xlsx", CABECALHO.split(";"), *[["a"] * 5] * 3), XLSX
    assert len(ler(arquivo, Limites(registros=3), **leitura)) == 3
    assert codigo_do_erro(arquivo, Limites(registros=2), **leitura) == "REGISTROS_EM_EXCESSO"


def adulterar(origem, destino, de, para):
    """Reescreve o XML da primeira aba, como faria um arquivo malicioso ou corrompido."""
    with zipfile.ZipFile(origem) as lido, zipfile.ZipFile(destino, "w") as escrito:
        for nome in lido.namelist():
            conteudo = lido.read(nome)
            if nome == "xl/worksheets/sheet1.xml":
                assert de in conteudo
                conteudo = conteudo.replace(de, para)
            escrito.writestr(nome, conteudo)
    return destino


def test_xlsx_minusculo_que_declara_planilha_gigante(tmp_path):
    base = planilha(tmp_path / "a.xlsx", CABECALHO.split(";"), ["Ana", "1", "T1", 5, "x"])
    linhas = adulterar(base, tmp_path / "b.xlsx", b'<row r="2"', b'<row r="2000000000"')
    colunas = adulterar(base, tmp_path / "c.xlsx", b'r="E2"', b'r="XFD2"')
    assert codigo_do_erro(linhas, **XLSX) == "PLANILHA_EXTENSA"
    assert codigo_do_erro(colunas, **XLSX) == "PLANILHA_EXTENSA"


def test_xlsx_com_celula_corrompida_nao_expoe_o_valor(tmp_path):
    base = planilha(tmp_path / "a.xlsx", CABECALHO.split(";"), ["Ana", "1", "T1", 5, "x"])
    ruim = adulterar(base, tmp_path / "b.xlsx", b"<v>5</v>", b"<v>123.456.789-09</v>")
    with pytest.raises(ErroArquivo) as erro:
        ler(ruim, **XLSX)
    assert erro.value.codigo == "XLSX_INVALIDO" and erro.value.__suppress_context__


def test_xlsx_sem_extensao_no_caminho(tmp_path):
    arquivo = planilha(tmp_path / "a.xlsx", CABECALHO.split(";"), ["Ana", "1", "T1", 5, "x"])
    assert len(ler(arquivo.rename(tmp_path / "temporario"), **XLSX)) == 1


def test_xlsx_formula_com_resultado_vazio_e_aceita(tmp_path):
    base = planilha(tmp_path / "a.xlsx", CABECALHO.split(";"), ["Ana", "1", "T1", 5, "=A1"])
    calculada = adulterar(base, tmp_path / "b.xlsx", b'<c r="E2">', b'<c r="E2" t="str">')
    assert not ler(calculada, **XLSX)[0].problemas


@pytest.mark.parametrize(
    ("valor", "formato", "esperado"),
    [
        (123, "000000", "000123"),
        (1001000, "00000\\-000", "01001000"),
        (1234567890, "000\\.000\\.000\\-00", "01234567890"),
        (5, "0.00", Decimal(5)),
        (5, "General", Decimal(5)),
        (1234567, "000", Decimal(1234567)),
    ],
)
def test_xlsx_preserva_zeros_exibidos_pelo_formato(tmp_path, valor, formato, esperado):
    livro = Workbook()
    livro.active.append(CABECALHO.split(";"))
    livro.active.append(["Ana", valor, "T1", 5, "x"])
    livro.active["B2"].number_format = formato
    livro.save(tmp_path / "a.xlsx")
    assert ler(tmp_path / "a.xlsx", **XLSX)[0].valores["DOC"] == esperado
