"""Gera e lê formulários HTML a partir dos modelos de configuração, sem repetir campos em cada tela."""

import types
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal, Union, get_args, get_origin

from annotated_types import MinLen
from pydantic import ValidationError
from pydantic.fields import FieldInfo

from ..configuracao import ColunaPosicional
from ..motor.regras import SEPARADOR_MAPA, Condicional, Modelo, Regra, RegraSimples

NAO_APARAR = {"aba", "descricao", "de", "para", "separador", "constante", "padrao"}

REGRAS: dict[str, type[Regra]] = {
    get_args(classe.model_fields["tipo"].annotation)[0]: classe
    for classe in (*get_args(get_args(RegraSimples)[0]), Condicional)
}
NOMES_REGRAS = {
    "trim": "Remover espaços das pontas",
    "normalizar_espacos": "Remover espaços repetidos",
    "maiusculas": "Converter para maiúsculas",
    "minusculas": "Converter para minúsculas",
    "sem_acentos": "Tirar acentos",
    "somente_digitos": "Manter só os dígitos",
    "documento": "Limpar pontuação de CPF/CNPJ",
    "completar_zeros": "Completar com zeros à esquerda",
    "substituir": "Substituir texto",
    "mapa": "Trocar por tabela de correspondência",
    "data": "Validar e formatar data",
    "valor": "Validar e formatar valor",
    "cpf_cnpj": "Validar CPF/CNPJ",
    "email": "Validar e-mail",
    "telefone": "Limpar e validar telefone",
    "dominio": "Aceitar só valores da lista",
    "tamanho_maximo": "Limitar tamanho",
    "condicional": "Condição (se / então / senão)",
}

ROTULOS = {
    "aba_lista": "Aba da planilha",
    "abas": "Aba",
    "aba": "Aba da planilha",
    "aceitar": "Aceitar",
    "aceitar_linha_curta": "Aceitar linha mais curta",
    "apos_captura": "Depois de capturar",
    "aspas": "Aspas",
    "ausente": "Valor fora da tabela",
    "bom": "Incluir BOM",
    "cabecalho": "Tem linha de cabeçalho",
    "caminho": "Pasta",
    "casas": "Casas decimais",
    "chave_host_sha256": "Impressão digital do servidor (SHA-256)",
    "chave_negocio": "Campos que identificam um título repetido",
    "codificacao": "Codificação",
    "codigo": "Código",
    "coluna": "Coluna",
    "coluna_documento": "Coluna do CPF/CNPJ no arquivo do cliente",
    "coluna_lista": "Coluna do CPF/CNPJ na planilha",
    "coluna_regra": "Coluna que diz quem retirar",
    "colunas": "Colunas do arquivo",
    "comprimento_linha": "Tamanho da linha",
    "constante": "Valor fixo",
    "credencial_ref": "Referência da credencial",
    "cron": "Expressão cron",
    "de": "Texto procurado",
    "decimal": "Separador decimal no arquivo",
    "delimitador": "Delimitador",
    "descricao": "Descrição",
    "estabilidade_segundos": "Espera para o arquivo estabilizar (segundos)",
    "excesso_casas": "Se vier com mais casas decimais",
    "extensoes": "Extensões aceitas",
    "formato": "Formato do arquivo",
    "formatos": "Formatos aceitos",
    "fuso": "Fuso horário",
    "homologado": "Contrato homologado com o importador",
    "host": "Servidor",
    "ignorar_cabecalho_repetido": "Ignorar cabeçalho repetido no meio do arquivo",
    "inicio": "Início",
    "intervalo_minutos": "Intervalo em minutos",
    "juntar_linhas_partidas": "Juntar linhas partidas",
    "linhas_ignoradas": "Linhas ignoradas no início",
    "mascaras": "Nomes de arquivo aceitos",
    "maximo": "Máximo de caracteres",
    "minimo": "Valor mínimo",
    "nome": "Nome",
    "nome_lista": "Nome da planilha",
    "nomes": "Nomes de arquivo deste layout",
    "nulo": "Texto para campo sem valor",
    "nulos": "Se faltar uma parte da composição",
    "obrigatorio": "Obrigatório: sem valor, a linha é rejeitada",
    "operador": "Condição",
    "origem": "De onde vem o valor",
    "padrao": "Valor padrão quando vier vazio",
    "para": "Trocar por",
    "partes": "Partes da composição",
    "pasta": "Pasta no servidor",
    "pasta_lista": "Pasta da planilha",
    "pasta_processados": "Pasta de processados",
    "pessoas_id": "Pessoas_ID",
    "politica_atraso": "Se a execução atrasar",
    "porta": "Porta",
    "posicao": "Posição da coluna",
    "quebra_linha": "Quebra de linha",
    "rejeicao": "Quando houver linha inválida",
    "saida": "Formato de saída",
    "saida_decimal": "Separador decimal na saída",
    "separador": "Separador da composição",
    "severidade": "Se a regra falhar",
    "subpastas": "Incluir subpastas",
    "tamanho": "Tamanho",
    "tentativas": "Tentativas de conexão",
    "timeout_segundos": "Tempo limite (segundos)",
    "tolerancia_minutos": "Tolerância de atraso (minutos)",
    "usuario": "Usuário",
    "valor_regra": "Retirar quando o valor for",
    "valores": "Valores",
    "varios": "Se houver mais de um e-mail",
    "vigencia_fim": "Vale até",
    "vigencia_inicio": "Vale a partir de",
    # Regras do batimento
    "pasta_cliente": "Pasta do cliente",
    "arquivos_base": "Arquivo da base do cliente",
    "arquivos_max": "Relatório do MAX",
    "arquivos_judicial": "Lista de clientes judiciais",
    "arquivos_acordos": "Lista de clientes com acordo",
    "pasta_base": "Pasta da base do cliente",
    "formato_data": "Ordem da data",
    "formato_valor": "O que separa os centavos",
    "aceitar_outras_colunas": "Aceitar colunas que não estão nas regras",
    "colunas_base": "Colunas da base",
    "colunas_max": "Colunas do relatório do MAX",
    "colunas_documento": "Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos",
    "planilha_blacklist": "Planilha da blacklist",
    "aba_blacklist": "Aba da blacklist",
    "coluna_blacklist": "Coluna do CPF/CNPJ na blacklist",
    "coluna_regra_blacklist": "Coluna da regra na blacklist",
    "regra_padrao": "Regra: não cobrar, mas dar baixa",
    "regra_sem_baixa": "Regra: não cobrar nem dar baixa",
    "situacoes_aberto": "Situações que valem como em aberto",
    "situacoes_pago": "Situações que valem como paga",
    "tipos_cobrados": "Lista de tipos de parcela",
    "dias_incluir": "Aging para incluir (dias)",
    "dias_devolver": "Aging máximo para devolver quem ficou recente (dias)",
    "chave_campos": "Colunas que formam a chave",
    "chave_separador": "Separador da chave",
    "inclusao": "Gerar a inclusão",
    "contatos": "Gerar os contatos",
    "baixa": "Gerar a baixa",
    "devolucao": "Gerar a devolução",
    "usar_blacklist": "Usar a blacklist",
    "usar_judicial": "Usar a lista de clientes judiciais",
    "judicial_impede_devolucao": "Não devolver clientes judiciais",
    "acordo_impede_devolucao": "Não devolver clientes com acordo aberto",
    "nome_nos_arquivos": "Nome do cliente nos arquivos",
    "cnpj_credor": "CNPJ do credor",
    "status_baixa": "Status da baixa",
    "status_devolucao": "Status da devolução",
    "observacao_contatos": "Observação dos contatos",
    "empreendimentos": "Empresas e empreendimentos",
    "limite_sem_autorizacao": "Inclusão ou devolução que exige autorização (% dos abertos no MAX)",
    "variacao_da_base": "Variação normal da base de um dia para o outro (%)",
    "pastas": "Nome da pasta de cada arquivo recebido",
    "data_nos_arquivos": "Data no nome dos arquivos recebidos",
    "exigir_dia_da_base": "Exigir que a base do cliente seja do dia do batimento",
    "repeticao_entre_partes": "Parcelas que podem se repetir entre dois arquivos da mesma entrada (%)",
    "colunas_maiusculas": "Colunas passadas para maiúsculas",
    "delimitador_listas": "Separador das listas de judiciais e de acordos",
    "codificacao_listas": "Codificação das listas de judiciais e de acordos",
    "judicial_vazia": "Se a lista de judiciais vier vazia",
    "acordos_vazia": "Se a lista de acordos vier vazia",
    "conta_atraso": "Como contar o aging",
    "so_vencidas": "Incluir só as parcelas já vencidas",
    "acordo_conta_atraso": "Contar no aging a parcela que já virou acordo",
    "aging_inclusao": "Usar aging na inclusão",
    "aging_devolucao": "Usar aging na devolução",
    "aging_desde": "Coluna com a data de início do aging",
    "sem_data_aging": "Se a data de início do aging vier vazia ou inválida",
    "texto_sem_aging": "Texto da inconsistência de quem está sem a data do aging",
    "faixas_aging": "Campanhas da inclusão por faixa de aging",
    "faixa_conta": "Aging que define a campanha",
    "chave_proibidos": "Caracteres que a parcela do MAX não pode ter",
    "devolver_blacklist": "Devolver os títulos de quem está na blacklist",
    "paga_impede_devolucao": "Se a baixa não é gerada, não devolver a parcela paga",
    "formato_base": "Formato da base",
    "aba_base": "Aba da base (Excel)",
    "linha_cabecalho": "Linha dos títulos das colunas (Excel)",
    "cabecalho_repetido": "Se dois títulos de coluna forem iguais",
    "ignorar_hora": "Aceitar data com hora ou com dia de um algarismo",
    "completar_documento": "Completar os zeros da frente do CPF/CNPJ",
    "linhas_aceitas": "Usar só as linhas em que",
    "linhas_recusadas": "Deixar de fora as linhas em que",
    "usar_complemento": "Usar outra planilha para completar a base",
    "onde_complemento": "Onde ela está",
    "pasta_complemento": "Pasta dela",
    "arquivos_complemento": "Nome do arquivo dela",
    "formato_complemento": "Formato dela",
    "aba_complemento": "Aba dela (Excel)",
    "cabecalho_complemento": "Linha dos títulos das colunas dela (Excel)",
    "ligacao_complemento": "Colunas que ligam as duas",
    "colunas_complemento": "Colunas que ela completa",
    "complemento_repetido": "Se ela tiver dois dados diferentes para a mesma ligação",
    "judicial_em_arquivo": "Receber a lista de judiciais em arquivo",
    "judicial_na_base": "É judicial o cliente com linha na base em que",
    "campanhas_judiciais": "Campanhas do MAX que são judiciais",
    "situacao_vazia": "Situação da parcela quando a base não diz",
    "outra_situacao": "Se a base tiver uma situação que não está nas listas",
    "quais_tipos": "O que fazer com a lista de tipos",
    "acordo_impede_inclusao": "Não incluir clientes com acordo aberto",
    "chave_formatos": "Colunas que mudam de formato na chave",
    "chave_extra": "Coluna a mais no fim da chave, pelo tipo da parcela",
    "chave_com_espaco": "Aceitar espaço na parcela do MAX",
    "documento_invalido": "Se o CPF/CNPJ não for válido",
    "valor_invalido": "Se o valor for vazio, inválido, zero ou negativo",
    "regra_vazia": "Se a linha da planilha estiver sem regra",
    "blacklist_vazia": "Se a planilha não tiver nenhum cliente",
    "tipos_sem_valor": "Tipos de parcela que valem como vazio na devolução",
    "refazer_entregue": "Refazer um dia que já foi baixado ou importado",
    "tolerancia_conferencia": "Linhas com problema aceitas na conferência das regras (%)",
    "colunas_exigidas": "Colunas sem as quais a linha sai da base",
    "vencimento_invalido": "Se o vencimento não for uma data",
    "parcela_repetida": "Se a parcela se repetir na base",
    "colunas_avisadas": "Colunas que geram inconsistência quando vêm vazias",
    "segurar_titulo": "Não devolver o título da linha com erro",
    "segurar_sem_chave": "O que não devolver quando a linha vem sem a chave inteira",
    "situacoes_max_aberto": "Situações do MAX que valem como em aberto",
    "situacoes_max_acordo": "Situações do MAX que valem como transformado em acordo",
    "outra_situacao_max": "Se vier um título em outra situação",
    "prefixos_acordo": "Começo da parcela que indica acordo",
    "tipos_acordo": "Tipos de parcela que indicam acordo",
    "parcela_de_acordo": "Se vier uma parcela de acordo",
    "devolver_com_erro": "Devolver também os títulos com chave errada ou repetida",
    "sem_baixa_sai_da_base": "Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa",
    "prioridade_blacklist": "Regra que vale para o cliente que está nas duas",
    "regra_desconhecida": "Se a planilha tiver outra regra",
    "completar_zeros": "Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente",
    "blacklist_anterior": "Sem blacklist nova, usar a do dia anterior mais próximo",
    "dias_blacklist": "Avisar se a blacklist for mais antiga que (dias)",
    "data_na_blacklist": "Data no nome da planilha da blacklist",
    "nomes_gerados": "Pasta e nome de cada arquivo",
    "separar_judicial": "Gerar os clientes judiciais em arquivos separados",
    "nome_extra": "Texto de {campanha} para os clientes não judiciais",
    "nome_judicial": "Texto de {campanha} para os clientes judiciais",
    "data_nos_nomes": "Formato de {data}",
    "delimitador_saida": "Separador das colunas",
    "codificacao_saida": "Codificação dos arquivos",
    "quebra_saida": "Fim de cada linha",
    "data_na_saida": "Datas dentro dos arquivos",
    "decimal_na_saida": "O que separa os centavos nos arquivos",
    "documento_so_numeros": "CPF/CNPJ só com números",
    "colunas_inclusao": "Colunas da inclusão",
    "colunas_baixa": "Colunas da baixa",
    "colunas_devolucao": "Colunas da devolução e da blacklist",
    "colunas_contatos": "Colunas dos contatos",
    "baixa_sem_data": "Se a baixa não tiver data de pagamento",
    "tipo_vazio": "Tipo de parcela, na devolução, quando vem vazio",
    "contatos_telefones": "Colunas da base que têm telefone",
    "contatos_emails": "Colunas da base que têm e-mail",
    "marca_telefone": "Texto de TELEFONE PRINCIPAL nas linhas de telefone",
    "contatos_so_validos": "Gerar contatos só de CPF/CNPJ válido",
    "observacao_com_data": "Pôr a data no fim da observação dos contatos",
    "textos_inconsistencias": "Textos dos arquivos de inconsistências",
}
AJUDAS = {
    "refazer_entregue": "Importar os dois resultados pode repetir títulos no MAX.",
    "aba": "Deixe vazio só se a planilha tiver uma única aba.",
    "aba_lista": "Deixe vazio só se a planilha tiver uma única aba.",
    "chave_host_sha256": "Começa com SHA256:. Confirme com o cliente por outro canal.",
    "codigo": "Letras, números, hífen e sublinhado. Não muda depois.",
    "colunas": "Uma por linha, todas e na ordem do arquivo.",
    "credencial_ref": "Nome usado em: integracao segredo NOME. A senha não é digitada aqui.",
    "cron": "Cinco campos. Exemplo: 0 7,13 * * 1-5. Use cron ou intervalo, não os dois.",
    "extensoes": "Uma por linha, como csv. Para arquivo dentro de ZIP, vale a extensão do arquivo de dentro.",
    "juntar_linhas_partidas": "Para arquivos com linhas quebradas no meio de um campo. A quebra vira espaço.",
    "formatos": "Um por linha. Exemplo: %d/%m/%Y.",
    "homologado": "Marque só depois da confirmação de quem mantém o importador.",
    "mascaras": "Um por linha. O asterisco vale por qualquer texto: titulos_*.csv.",
    "nome_lista": "Exemplo: Blacklist_VIC_*.xlsx. Vale a mais nova, pela data AAAA-MM-DD do nome.",
    "nomes": "Um por linha. O asterisco vale por qualquer texto.",
    "partes": "Uma por linha: coluna:NOME (valor do arquivo) ou destino:CAMPO (valor já tratado).",
    "pasta_lista": "Caminho completo. Precisa estar em INTEG_PASTAS_PERMITIDAS.",
    "pasta_processados": "Preencha só quando o arquivo for movido.",
    "saida": "Exemplo: %Y-%m-%d.",
    "varios": "O primeiro só é usado se tudo no campo for endereço de e-mail.",
    "valor_regra": "Exemplo: SEM BAIXA. Maiúsculas não importam.",
    # Regras do batimento
    "pasta_cliente": "Caminho completo, sem a pasta do dia. Vazio, usa a pasta indicada acima.",
    "arquivos_base": "Um nome por linha. Exemplo: *candiotto*. Se vierem vários, são juntados.",
    "arquivos_max": "Exemplo: MaxSmart*. Se vierem vários do dia, são juntados.",
    "arquivos_judicial": "Exemplo: ClientesJudiciais*. Se vierem vários do dia, são juntados.",
    "arquivos_acordos": "Exemplo: Acordos*. Se vierem vários do dia, são juntados.",
    "pasta_base": "Nome da pasta dentro de input, no cliente e no dia. Também dá nome à base tratada.",
    "formato_data": "Datas como 2026-12-23 são sempre aceitas.",
    "aceitar_outras_colunas": "Desmarcado, o batimento para se o arquivo tiver coluna nova.",
    "colunas_base": (
        "Uma por linha: a do sistema => a do arquivo. Apague a linha da que o arquivo não tem. Se o título "
        "muda, use Nome* para o começo dele ou Valor | Saldo para um ou outro."
    ),
    "aba_base": "Vazia, a única que tem as colunas. Com asterisco, juntam-se todas as que têm: Base*.",
    "cabecalho_repetido": "Numerado, o segundo igual vira Nome (2).",
    "ignorar_hora": "Para vencimento como 23/12/2026 00:00:00 ou 5/8/2026.",
    "completar_documento": "Só quando os dígitos verificadores dão um único CPF ou CNPJ.",
    "linhas_aceitas": (
        "Uma por linha: coluna do sistema => texto. Exemplo: ORIGEM => 0-Normal. Para mais de um, separe por "
        "barra vertical; o asterisco vale por qualquer texto: *-55-*. O que "
        "fica de fora é como se não estivesse na base: o título pode voltar."
    ),
    "linhas_recusadas": "Do mesmo jeito. Basta uma delas servir para a linha ficar de fora.",
    "complemento_repetido": "Usar a primeira pega, de cada coluna, o primeiro dado preenchido.",
    "arquivos_complemento": "Um por linha. Só vale se ela está na própria pasta.",
    "ligacao_complemento": "Uma por linha: a do sistema, na base => a desta planilha.",
    "colunas_complemento": "Uma por linha: a do sistema => a desta planilha.",
    "judicial_na_base": "Uma por linha: coluna do sistema => texto. Exemplo: PLANO => Sim.",
    "campanhas_judiciais": "Uma por linha, como no relatório. O asterisco vale por qualquer texto: 000107*.",
    "situacao_vazia": "Exemplo: EM ABERTO. Vale também se a base não tem a coluna. Repita-a numa das listas.",
    "acordo_impede_inclusao": "Marcado, a inclusão só sai se a lista de acordos vier.",
    "chave_formatos": (
        "Uma por linha: coluna => formato. Formatos: serial_excel (a data em número do Excel), "
        "valor_duas_casas (1234,50), valor_sem_zeros (1234,5), valor_inteiro (1234), so_digitos e sem_zeros "
        "(sem os zeros da frente)."
    ),
    "chave_extra": "Uma por linha: texto que o tipo tem => coluna. Exemplo: FIADOR => VENCIMENTO.",
    "blacklist_vazia": "Aceita, o batimento segue e avisa.",
    "colunas_max": "Uma por linha: a do sistema => a do relatório. Apague a linha da que ele não tem.",
    "colunas_documento": "Um por linha. Vale o primeiro que estiver no arquivo.",
    "planilha_blacklist": "Exemplo: Blacklist_VIC*.xlsx. Vale a mais nova, pela data AAAA-MM-DD do nome.",
    "situacoes_aberto": "Uma por linha. Maiúsculas não importam.",
    "situacoes_pago": "Uma por linha. Maiúsculas não importam.",
    "tipos_cobrados": "Um por linha. O campo seguinte diz se são os cobrados ou os que ficam de fora.",
    "dias_incluir": "Entra quem tem esse aging ou mais. Só vale com o aging na inclusão.",
    "dias_devolver": (
        "Volta quem tem esse aging ou menos, e também quem não chega ao de incluir. "
        "Precisa ser menor que ele."
    ),
    "chave_campos": "Uma por linha, na ordem. Precisa dar o mesmo texto da coluna PARCELA do MAX.",
    "acordo_impede_devolucao": "Marcado, a devolução só sai se a lista de acordos vier.",
    "cnpj_credor": "Com pontuação: 00.000.000/0000-00.",
    "nome_nos_arquivos": "Exemplo: VIC gera Baixa_VIC_1_extra. Sem espaços nem acentos.",
    "pastas": "Uma por linha: a entrada => a pasta. A da base fica em Arquivo da base do cliente.",
    "data_nos_arquivos": "Sem data no nome, vale o dia em que o arquivo foi gravado.",
    "exigir_dia_da_base": "Desmarcado, uma base sem data no nome é aceita mesmo se gravada em outro dia.",
    "repeticao_entre_partes": "Acima disso, o batimento para: um deles pode ser uma versão antiga.",
    "colunas_maiusculas": "Uma por linha, com o nome que tem no sistema.",
    "acordos_vazia": "Uma lista vazia pode ser um relatório que falhou. Aceitá-la libera a devolução.",
    "judicial_vazia": "Uma lista vazia pode ser um relatório que falhou.",
    "chave_proibidos": "Digite todos juntos. O separador da chave sempre é aceito.",
    "colunas_exigidas": "Uma por linha, com o nome que tem no sistema. O CPF/CNPJ é obrigatório.",
    "colunas_avisadas": "Uma por linha. A parcela continua no batimento.",
    "segurar_titulo": "Ele fica no MAX até o cliente corrigir a linha.",
    "situacoes_max_aberto": "Uma por linha. Maiúsculas não importam.",
    "situacoes_max_acordo": "Uma por linha. A parcela delas não é incluída de novo.",
    "outra_situacao_max": "Ignorado, é como se não estivesse no MAX. Impedindo, a parcela não entra.",
    "parcela_de_acordo": "Ignorado, o título é como se não estivesse no MAX.",
    "prefixos_acordo": "Um por linha. Vazio, nenhum.",
    "tipos_acordo": "Um por linha. Vazio, nenhum.",
    "nomes_gerados": "Uma por linha: arquivo => pasta/nome. O .csv é acrescentado.",
    "decimal_na_saida": "Sem separar os milhares. Vale para os arquivos de importação.",
    "data_na_saida": "Vale para os arquivos de importação e a base com inconsistência.",
    "documento_so_numeros": "Vale para os arquivos de importação.",
    "aging_inclusao": (
        "Desmarcado, o atraso não importa: entram até as que vão vencer. As outras regras continuam valendo."
    ),
    "aging_devolucao": "Desmarcado, o título só volta se sair da base ou deixar de ser cobrável.",
    "aging_desde": (
        "O nome no sistema, como VENCIMENTO. Para outra data do arquivo, ligue a coluna dela, nas Colunas da "
        "base, a uma que não esteja em uso, como DATA CONTRATO."
    ),
    "faixas_aging": (
        "Uma por linha: a partir de quantos dias => texto de {campanha}. Exemplo: 0 => 78. Vazio, sem "
        "faixas. A primeira começa em 0 ou, se o aging é o do cliente, até no de "
        "incluir. Os judiciais continuam no arquivo deles, se saem separados."
    ),
    "so_vencidas": "As que já estão no MAX não voltam por causa disso.",
    "completar_zeros": "Desmarcado, um cliente da blacklist pode passar; o resultado avisa.",
    "colunas_inclusao": "Uma por linha, na ordem: título da coluna => de onde vem.",
    "colunas_baixa": "Uma por linha, na ordem: título da coluna => de onde vem.",
    "colunas_devolucao": "Uma por linha, na ordem: título da coluna => de onde vem.",
    "colunas_contatos": "Uma por linha, na ordem: título da coluna => de onde vem.",
    "baixa_sem_data": "Fora do arquivo, ela aparece nos avisos.",
    "contatos_telefones": "Uma por linha. Vazio, nenhum telefone.",
    "contatos_emails": "Uma por linha. Vazio, nenhum e-mail.",
    "textos_inconsistencias": "Uma por linha: situação => texto. Não apague nenhuma linha.",
    "observacao_contatos": "A data é acrescentada se as regras de colunas mandarem.",
    "empreendimentos": "Uma por linha: empresa => empreendimento. As outras saem com o próprio nome.",
}
AJUDA_POSICOES = "Uma por linha: NOME;início;tamanho. A primeira posição é 1."
AJUDA_MAPA = "Uma por linha: valor do arquivo => valor de saída."
AJUDA_TABULACAO = "Um caractere. Para tabulação, digite \\t."

OPCOES = {
    "delimitado": "CSV ou TXT delimitado",
    "xlsx": "Excel (XLSX)",
    "posicional": "TXT posicional",
    "CRITICA": "Rejeitar a linha",
    "AVISO": "Só avisar",
    "LIMPAR": "Deixar o campo vazio e avisar",
    "arredondar": "Arredondar",
    "ambos": "CPF ou CNPJ",
    "cpf": "Só CPF",
    "cnpj": "Só CNPJ",
    "coluna": "Coluna do arquivo",
    "posicao": "Posição da coluna",
    "constante": "Valor fixo",
    "composicao": "Composição de campos",
    "vazio": "Vazio",
    "preenchido": "Preenchido",
    "igual": "Igual a",
    "diferente": "Diferente de",
    "em": "Um destes valores",
    "manter": "Manter",
    "mover": "Mover",
    "rejeitar": "Rejeitar",
    "total": "Rejeitar o arquivo inteiro",
    "parcial": "Rejeitar só a linha",
    "primeiro": "Usar o primeiro válido",
    "executar_uma_vez": "Executar uma vez",
    "ignorar": "Ignorar",
    "minimas": "Só quando necessário",
    "todas": "Em todos os campos",
    "nenhuma": "Nunca",
    "crlf": "Windows (CRLF)",
    "lf": "Unix (LF)",
    "\t": "Tabulação",
    ";": "Ponto e vírgula (;)",
    ",": "Vírgula (,)",
    ".": "Ponto (.)",
    "|": "Barra vertical (|)",
    "": "Nada",
    "dma": "Dia, mês e ano (31/12/2026)",
    "mda": "Mês, dia e ano (12/31/2026)",
    "amd": "Ano, mês e dia (20261231)",
    "virgula": "Vírgula (1.234,56)",
    "ponto": "Ponto (1,234.56)",
    "dd_mm_aa": "dd_mm_aa (31_12_26)",
    "dd_mm_aaaa": "dd_mm_aaaa (31_12_2026)",
    "ddmmaaaa": "ddmmaaaa (31122026)",
    "aaaa-mm-dd": "aaaa-mm-dd (2026-12-31)",
    "aaaa_mm_dd": "aaaa_mm_dd (2026_12_31)",
    "aaaammdd": "aaaammdd (20261231)",
    "dd/mm/aaaa": "dd/mm/aaaa (31/12/2026)",
    "mm/dd/aaaa": "mm/dd/aaaa (12/31/2026)",
    "nenhuma_data": "O nome não diz o dia",
    "utf-8-sig": "UTF-8 com BOM (abre certo no Excel)",
    "parar": "Parar o batimento",
    "aceitar": "Aceitar e continuar",
    "nao_devolver": "Não gerar a devolução",
    "retirar": "Tirar a linha e continuar",
    "primeira": "Ficar com a primeira",
    "por_cliente": "Pela parcela mais antiga do cliente; entram todas as dele",
    "por_parcela": "Cada parcela pelo próprio vencimento",
    "cliente_e_contrato": "Todos os títulos do cliente e do contrato",
    "cliente": "Todos os títulos do cliente",
    "contrato": "Todos os títulos do contrato",
    "vencimento": "Contar do vencimento",
    "maior_do_cliente": "O maior entre as parcelas do cliente",
    "da_parcela": "O de cada parcela",
    "ninguem": "Nenhum: só avisar",
    "sem_baixa": "Não cobrar nem dar baixa",
    "padrao": "Não cobrar, mas dar baixa",
    "reter": "Deixar fora do arquivo e avisar",
    "gerar": "Gerar assim mesmo",
    "csv": "CSV",
    "excel": "Excel (XLSX)",
    "numerar": "Numerar os repetidos",
    "na_pasta": "Na pasta dela, dentro da pasta do dia",
    "confirmar": "Só com confirmação",
    "impedir": "Não deixar",
    "permitir": "Deixar, sem pedir nada",
    "no_arquivo_da_base": "Em outra aba do arquivo da base",
    "nao_cobrar": "Não cobrar",
    "em_aberto": "Tratar como em aberto",
    "so_os_da_lista": "Cobrar só os da lista",
    "todos_menos_os_da_lista": "Cobrar todos, menos os da lista",
    "avisar": "Só avisar",
    "nenhuma_delas": "Tirar todas as repetidas",
    "letras": "Pôr uma letra na chave: a segunda ganha B, a terceira C",
    "impedir_inclusao": "Não incluir a parcela dele",
}

MENSAGENS = {
    "missing": "preenchimento obrigatório",
    "string_too_short": "preenchimento obrigatório",
    "string_too_long": "texto longo demais",
    "string_pattern_mismatch": "formato inválido",
    "too_short": "informe ao menos {min_length}",
    "int_parsing": "informe um número inteiro",
    "dict_type": "cada linha precisa de um único =>, sem repetir o valor da esquerda",
    "decimal_parsing": "informe um número, com ponto decimal",
    "float_parsing": "informe um número",
    "greater_than": "precisa ser mais que {gt}",
    "greater_than_equal": "o mínimo é {ge}",
    "less_than_equal": "o máximo é {le}",
    "literal_error": "escolha uma das opções",
    "date_from_datetime_parsing": "data inválida",
    "date_parsing": "data inválida",
    "union_tag_not_found": "escolha uma das opções",
}


@dataclass(frozen=True)
class Entrada:
    nome: str
    rotulo: str
    tipo: str  # texto, numero, data, marcar, opcoes, varias, linhas
    valor: Any
    opcoes: tuple[tuple[str, str], ...] = ()
    obrigatorio: bool = False
    ajuda: str = ""


Opcoes = Mapping[str, Sequence[str]]


def _tipo_base(anotacao: Any) -> tuple[Any, bool]:
    if get_origin(anotacao) in (Union, types.UnionType):
        partes = [a for a in get_args(anotacao) if a is not types.NoneType]
        if len(partes) == 1:
            return partes[0], True
    return anotacao, False


def _constante(campo: FieldInfo) -> str | None:
    """Discriminadores como `tipo: Literal["sftp"]` não aparecem na tela."""
    base, _ = _tipo_base(campo.annotation)
    opcoes = get_args(base) if get_origin(base) is Literal else ()
    return opcoes[0] if len(opcoes) == 1 and campo.is_required() else None


def montar(
    modelo: type[Modelo],
    valores: Mapping[str, Any] | None = None,
    *,
    opcoes: Opcoes | None = None,
    omitir: Sequence[str] = (),
    prefixo: str = "",
) -> list[Entrada]:
    """`opcoes` dá os valores possíveis de campos que dependem do contexto, como nomes de colunas."""
    valores, opcoes = valores or {}, opcoes or {}
    entradas: list[Entrada] = []
    for nome, campo in modelo.model_fields.items():
        if nome in omitir or _constante(campo) is not None:
            continue
        base, _ = _tipo_base(campo.annotation)
        if isinstance(base, type) and issubclass(base, Modelo):
            entradas += montar(base, valores.get(nome), opcoes=opcoes, prefixo=f"{prefixo}{nome}.")
            continue
        padrao = None if campo.is_required() else campo.get_default()
        entradas.append(_entrada(prefixo + nome, nome, campo, valores.get(nome, padrao), opcoes.get(nome)))
    return entradas


def _entrada(chave: str, nome: str, campo: FieldInfo, valor: Any, possiveis: Sequence[str] | None) -> Entrada:
    base, opcional = _tipo_base(campo.annotation)
    rotulo, ajuda, origem = ROTULOS.get(nome, nome), AJUDAS.get(nome, ""), get_origin(base)
    # Ter valor inicial não torna o campo opcional: apagá-lo pode ser inválido.
    minimo = any(isinstance(m, MinLen) for m in campo.metadata)
    obrigatorio = campo.is_required() or (not opcional and (minimo or base is int or origem is Literal))
    if possiveis is not None and origem is tuple:
        return Entrada(chave, rotulo, "varias", tuple(valor or ()), tuple((p, p) for p in possiveis))
    if possiveis is not None:
        atual = [valor] if valor and valor not in possiveis else []
        vazia = [("", "Escolha")] if not valor or opcional else []
        lista = (*vazia, *((p, p) for p in (*possiveis, *atual)))
        return Entrada(chave, rotulo, "opcoes", valor or "", lista, obrigatorio)
    if origem is Literal:
        vazia = [("-", "Nenhuma")] if opcional else [("-", "Escolha")] if valor is None else []
        lista = (*vazia, *((str(o), OPCOES.get(o, str(o))) for o in get_args(base)))
        return Entrada(chave, rotulo, "opcoes", "-" if valor is None else valor, lista, obrigatorio, ajuda)
    if base is bool:
        return Entrada(chave, rotulo, "marcar", bool(valor), ajuda=ajuda)
    if origem is tuple and get_args(base)[0] is ColunaPosicional:
        texto = "\n".join(
            ";".join(str(c.get(k, "")) for k in ColunaPosicional.model_fields) for c in valor or ()
        )
        return Entrada(chave, rotulo, "linhas", texto, obrigatorio=obrigatorio, ajuda=AJUDA_POSICOES)
    if origem is tuple:
        return Entrada(chave, rotulo, "linhas", "\n".join(valor or ()), obrigatorio=obrigatorio, ajuda=ajuda)
    if origem is dict:
        # Uma lista é a tabela como foi digitada, quando não pôde ser interpretada.
        linhas = (
            valor
            if isinstance(valor, list)
            else [f"{k} {SEPARADOR_MAPA} {v}" for k, v in (valor or {}).items()]
        )
        texto = "\n".join(linhas)
        return Entrada(chave, rotulo, "linhas", texto, obrigatorio=obrigatorio, ajuda=ajuda or AJUDA_MAPA)
    if nome == "delimitador":
        visivel = "\\t" if valor == "\t" else valor or ""
        return Entrada(chave, rotulo, "texto", visivel, obrigatorio=obrigatorio, ajuda=AJUDA_TABULACAO)
    if nome == "descricao":
        return Entrada(chave, rotulo, "linhas", valor or "", obrigatorio=obrigatorio)
    tipo = {int: "numero", date: "data", str: "texto", Decimal: "texto", float: "texto"}[base]
    if base is float and isinstance(valor, float):
        valor = f"{valor:g}".replace(".", ",")
    return Entrada(chave, rotulo, tipo, "" if valor is None else valor, (), obrigatorio, ajuda)


def ler(
    modelo: type[Modelo],
    formulario: Mapping[str, Any],
    *,
    opcoes: Opcoes | None = None,
    omitir: Sequence[str] = (),
    prefixo: str = "",
) -> dict[str, Any]:
    """Converte o formulário em dados ainda não validados, próprios para `model_validate`."""
    dados: dict[str, Any] = {}
    for nome, campo in modelo.model_fields.items():
        if nome in omitir:
            continue
        chave = prefixo + nome
        base, opcional = _tipo_base(campo.annotation)
        constante = _constante(campo)
        if constante is not None:
            dados[nome] = constante
        elif isinstance(base, type) and issubclass(base, Modelo):
            dados[nome] = ler(base, formulario, prefixo=f"{chave}.")
        elif base is bool:
            dados[nome] = _texto(formulario, chave) == "true"
        elif get_origin(base) is tuple and nome in (opcoes or {}):
            dados[nome] = [v for v in formulario.getlist(chave) if isinstance(v, str)]
        else:
            valor = _ler_valor(nome, base, _texto(formulario, chave))
            if valor in ("", "-") and get_origin(base) is Literal and "" not in get_args(base):
                valor = None
            if opcional and valor == "":
                valor = None
            if valor is not None or opcional:
                dados[nome] = valor
    return dados


def _texto(formulario: Mapping[str, Any], chave: str) -> str:
    valor = formulario.get(chave, "")
    return valor.replace("\r\n", "\n") if isinstance(valor, str) else ""


def _ler_valor(nome: str, base: Any, texto: str) -> Any:
    origem = get_origin(base)
    if origem in (tuple, dict):
        linhas = [x.strip() for x in texto.split("\n") if x.strip()]
        if origem is dict:
            pares = [[p.strip() for p in linha.split(SEPARADOR_MAPA)] for linha in linhas]
            valida = all(len(p) == 2 for p in pares) and len({p[0] for p in pares}) == len(pares)
            return dict(pares) if valida else linhas
        if get_args(base)[0] is ColunaPosicional:
            nomes = tuple(ColunaPosicional.model_fields)
            return [dict(zip(nomes, map(str.strip, x.rsplit(";", 2)), strict=False)) for x in linhas]
        return linhas
    if base is float:
        return texto.strip().replace(",", ".")
    if nome == "delimitador" and base is str:
        return "\t" if texto == "\\t" else texto
    return texto if nome in NAO_APARAR or origem is Literal else texto.strip()


def traduzir_erros(erro: ValidationError, secoes: Mapping[str, str] | None = None) -> list[str]:
    """Mensagens em português, sem o valor digitado. `secoes` dá o nome da primeira parte do caminho."""
    mensagens = []
    for item in erro.errors(include_url=False, include_input=False):
        mensagem = MENSAGENS.get(item["type"], item["msg"].removeprefix("Value error, "))
        if item["type"] in MENSAGENS:
            mensagem = mensagem.format(**item.get("ctx", {}))
        partes = [_nome_da_parte(p) for p in item["loc"] if p not in REGRAS and p not in _DISCRIMINADORES]
        if secoes and item["loc"] and item["loc"][0] in secoes:
            partes[0] = secoes[item["loc"][0]]
        mensagens.append(f"{' › '.join(partes)}: {mensagem}" if partes else mensagem)
    return list(dict.fromkeys(mensagens))


_DISCRIMINADORES = {"delimitado", "xlsx", "posicional", "diretorio", "sftp"}
_SECOES = {"leitura": "Leitura", "campos": "Campos", "identificacao": "Identificação", "regras": "Regras"}


def _nome_da_parte(parte: int | str) -> str:
    if isinstance(parte, int):
        return f"item {parte + 1}"
    return _SECOES.get(parte) or ROTULOS.get(parte, parte)


def resumir_regra(regra: Mapping[str, Any]) -> str:
    """Parâmetros da regra em uma linha, para listas."""
    partes = []
    for nome, valor in regra.items():
        if nome in ("tipo", "entao", "senao") or valor in (None, (), [], ""):
            continue
        partes.append(f"{ROTULOS.get(nome, nome)}: {_resumir_valor(nome, valor)}")
    return "; ".join(partes)


def _resumir_valor(nome: str, valor: Any) -> str:
    if nome == "se":
        return resumir_condicao(valor)
    if isinstance(valor, Mapping):
        return f"{len(valor)} correspondências"
    if isinstance(valor, list | tuple):
        return ", ".join(map(str, valor))
    return OPCOES.get(valor, str(valor)) if isinstance(valor, str) else str(valor)


def resumir_condicao(condicao: Mapping[str, Any]) -> str:
    operador = OPCOES.get(condicao["operador"], condicao["operador"]).lower()
    return f"{condicao['coluna']} {operador} {', '.join(condicao.get('valores') or ())}".strip()


def resumir_exclusao(lista: Mapping[str, Any]) -> str:
    return (
        f"{lista['nome_lista']}, em {lista['pasta_lista']}: retira os clientes com "
        f"{lista['coluna_regra']} igual a {lista['valor_regra']}"
    )


def resumir_fonte(fonte: Mapping[str, Any]) -> str:
    if fonte.get("vazio"):
        return "Vazio"
    if fonte.get("coluna") is not None:
        return f"Coluna {fonte['coluna']}"
    if fonte.get("posicao") is not None:
        return f"{fonte['posicao']}ª coluna"
    if fonte.get("constante") is not None:
        return f"Valor fixo: {fonte['constante']}"
    partes = fonte["composicao"]["partes"]
    nomes = [p.get("coluna") or p.get("destino") for p in partes]
    return f"Composição de {' + '.join(nomes)}"
