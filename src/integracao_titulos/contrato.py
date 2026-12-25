"""Contrato de saída: os 19 campos de Candiotto_STD.dbo.TITULORECEBER, na ordem do DDL, sem o ID."""

CAMPOS_DESTINO: tuple[str, ...] = (
    "ENT_NOME",
    "ENT_CNPJ_CPF",
    "ENT_INSC_MUNICIPAL_RG",
    "TIT_NUMERO",
    "TIT_VALOR",
    "TIT_VENCIMENTO",
    "ENT_EMAIL",
    "ENT_FONE",
    "ENT_CELULAR",
    "ENT_CELULAR2",
    "ENT_CEP",
    "CONCATENATION",
    "PES_EST_CIVIL",
    "PES_SEXO",
    "PES_EST_CIVIL1",
    "PES_RENDA",
    "ENT_COMPLEMENTO",
    "ENT_LOGRADOURO",
    "PES_PROFISSAO",
)

TAMANHO_MAXIMO_CAMPO = 300
