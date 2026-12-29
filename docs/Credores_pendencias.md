# Credores cadastrados a partir do painel.html: o que falta em cada um

Atualizado em 29/12/2026, depois dos parâmetros novos. São 22 clientes inativos, cada um com as regras em rascunho. A VIC não mudou.

- **Pessoas_ID:** preenchido nos 22 em 29/12/2026. Dez vieram da lista do escritório; os outros doze (Arbore, Conta Simples, Cyrela Pré, EMCCAMP, Jeronimo, LCM, Longitude, Novolar, Pottencial, Realiza, Renault Diniz e SPL) vieram do painel.html e precisam ser confirmados antes da primeira execução.
- **Sem impedimento de regra:** Arbore Engenharia Ltda, Cyrela RJ, Cyrela - Pré Empreendimentos, Deva Veículos, JERONIMO DA VEIGA, Movida, Pottencial Seguradora S.A., SPL ENGENHARIA, VOLL SA. Falta só preencher o que cada um lista em "Falta preencher para publicar". Foram testados de ponta a ponta com dados fictícios, não com os arquivos reais.
- **Longitude:** a devolução foi deixada desligada de propósito. Ligada, o sistema devolveria o que só sumiu da base.
- **Campanhas sem fonte na ficha:** ficaram em branco, para não herdar as da VIC.

| Credor | Código | Regras da ficha | Impedem | Mudam o resultado | Perguntas |
|---|---|---|---|---|---|
| Arbore Engenharia Ltda | Arbore | 67 | 0 | 2 | 10 |
| Conta Simples Sociedade de Crédito Direto S.A. | ContaSimples | 58 | 1 | 3 | 10 |
| Cyrela RJ | CyrelaRJ | 63 | 0 | 4 | 10 |
| Cyrela - Pré Empreendimentos | CyrellaPre | 58 | 0 | 2 | 11 |
| Deva Veículos | Deva | 61 | 0 | 1 | 15 |
| Direcional Engenharia SA | Direcional | 58 | 1 | 6 | 13 |
| DVL | DVL | 52 | 1 | 3 | 14 |
| EMCCAMP RESIDENCIAL S.A. | EMCCAMP | 54 | 1 | 5 | 12 |
| JERONIMO DA VEIGA | Jeronimo | 58 | 0 | 3 | 15 |
| LCM CONSTRUCAO E COMERCIO SA | LCM | 56 | 1 | 6 | 14 |
| Longitude Incorporadora | Longitude | 66 | 6 | 5 | 11 |
| Movida | Movida | 61 | 0 | 3 | 13 |
| Novolar | Novolar | 47 | 1 | 1 | 13 |
| Pottencial Seguradora S.A. | Pottencial | 48 | 0 | 5 | 16 |
| Realiza Construtora Ltda | Realiza | 50 | 2 | 4 | 12 |
| Construtora Renault Diniz Ltda | RenaultDiniz | 44 | 2 | 6 | 15 |
| Sempre Editora | SempreEditora | 33 | 1 | 2 | 7 |
| SPL ENGENHARIA | SPL | 62 | 0 | 1 | 9 |
| 4º Tabelionato de Protesto de Títulos de Belo Horizonte | Tabelionato | 49 | 3 | 4 | 8 |
| Construtora Tenda | Tenda | 40 | 2 | 5 | 12 |
| Vila Brasil | VilaBrasil | 85 | 3 | 2 | 14 |
| VOLL SA | VOLL | 78 | 0 | 2 | 12 |

## Arbore Engenharia Ltda (`Arbore`)

Gera inclusão, devolução, devolução da blacklist e contatos. A base chega por chamado do ClickUp quando a Arbore manda (mediana de 20,5 dias), em duas planilhas: cobrança e dados cadastrais.

**Chave real:** CÓDIGO DO CLIENTE + "-" + TIPO PARC (sem espaço nas pontas, texto como veio) + "-" + PARCELA (inteiro). Se TIPO PARC contém FIADOR, em qualquer caixa, soma "-" + número serial do Excel do VENCIMENTO (dias desde 30/12/1899). O código e o CPF vêm da planilha de dados, pelo nome do cliente. Exemplos fictícios: 12345-P - Parcela-1 e 12345-FIADOR - CEF-3-45900. Linhas 5295-5302, 5541-5551 e 5873.

### Muda o resultado

- **Documento inválido, ou empreendimento diferente no mesmo CPF, para a run.** O sistema não faz essas paradas.
- **Judicial e acordos vêm de consulta ao banco na hora da run.** O sistema precisa dessas listas em arquivo.

### Menor

- **CHAVES: N/A vira Nao, SIM e NÃO em maiúsculas; por CPF vale o primeiro valor de CHAVES e de EMPREENDIMENTO ENTREGUE.** O sistema leva o texto da base como veio.
- **Vários e-mails na mesma célula, separados por vírgula ou ponto e vírgula.** O sistema não divide a célula.
- **Arquivo para a Assertiva (documento e nome dos incluídos, sem acento).** O sistema não gera esse arquivo.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- cobranca.situacoes_pago é obrigatório no sistema, e a base não traz parcela paga. Falta decidir o que pôr. situacoes_aberto também, porque a base não tem situação.
- Campos obrigatórios do sistema sem fonte neste credor: base.delimitador, base.codificacao, base.formato_data e base.formato_valor (a base é Excel; dependem de como for convertida), listas.regra_padrao e listas.regra_sem_baixa (a coluna REGRA não é usada), cobranca.dias_incluir e dias_devolver (não há aging), saida.status_baixa (não há baixa) e limites.*.
- max.formato_valor: o relatório do MAX sai com vírgula, mas com ponto quando a blacklist tem documento (linha 5679). Não foi posto.
- A decisão de 03/12 manda devolver a parcela original e nunca o título AC, mas o código em uso ainda devolve o AC de quem está na blacklist. Qual vale?
- Limites: só há proposta, não decidida (linha 6013, Q-ARB-10): base ±30%, inclusão acima de 125, devolução acima de 62.
- 340 chaves do MAX estão fora do formato atual. O que fazer com elas?
- Repetida em aberto deve mesmo ser devolvida?
- CHAVES com o texto OBRA NÃO ENTREGUE: manter assim?
- De-para de empreendimentos: não há; sai o nome da base em maiúsculas (linha 5475).
- O código de 10/12 ainda não tinha rodado por inteiro com dado real.

### Valores iniciais do sistema, sem confirmação na ficha (67)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Linha dos títulos das colunas dela (Excel).

## Conta Simples Sociedade de Crédito Direto S.A. (`ContaSimples`)

Gera inclusão, devolução e devolução da blacklist, um título por empresa. A base é uma remessa mensal em Excel, anexada a um chamado do ClickUp.

**Chave real:** Número serial do Excel da Data de atraso (dias desde 30/12/1899) + "-" + Saldo atualizado arredondado a 2 casas (meio para cima), com vírgula, sem ponto de milhar, sem zeros no fim e sem vírgula sobrando. Exemplo fictício: 15/03/2023 e 1.234,50 dão 45000-1234,5; 1.500,00 termina em -1500. A comparação com o MAX não usa esta chave, e sim o company_origin_id contra o contrato. Linhas 6830-6833, 7160 e 7203.

### Impede o batimento

- **Inclusão e devolução comparam pelo company_origin_id (contrato), não pela chave.** O sistema compara só pela chave. Quando o saldo muda, incluiria um título novo e devolveria o antigo.

### Muda o resultado

- **Judicial cujo CNPJ já tem outro título aberto não entra e vira aviso.** O sistema incluiria.
- **OBSERVACAO PARCELA junta as marcas Ajuizado, Suspeita de fraude, Acordo ativo na SISMO e ICD assinado com " | ".** O sistema leva uma coluna só, como veio: sairia Sim ou Nao da coluna Ajuizado.
- **company_origin_id ou CNPJ repetido, ou nome vazio, tiram a linha.** O sistema tira a linha por documento, valor ou data inválidos, mas não confere essas repetições.

### Menor

- **Também não inclui se o mesmo CNPJ já tem a mesma chave no MAX.** O sistema olha só a chave.
- **A devolução comum chama Devolucao_ContaSimples_102_<data>, sem _extra.** O nome da campanha é o mesmo em todos os arquivos: sai 102_extra.
- **O judicial da inclusão vai para uma pasta própria.** O sistema põe os dois na mesma pasta, só com nomes diferentes.
- **Nome com códigos de página web (por exemplo &amp;) é decodificado.** O sistema não decodifica.
- **Aviso da blacklist, com quantidade de parcelas e se tinha acordo.** O sistema não gera esse arquivo.
- **Arquivo para a Assertiva (documento e nome dos incluídos, sem acento).** O sistema não gera esse arquivo.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- cobranca.situacoes_pago é obrigatório no sistema, e a base não traz parcela paga. Falta decidir o que pôr. situacoes_aberto também, porque a remessa não tem situação.
- Campos obrigatórios do sistema sem fonte neste credor: base.delimitador, base.codificacao, base.formato_data e base.formato_valor (a base é Excel; dependem de como for convertida), listas.regra_padrao e listas.regra_sem_baixa (a coluna REGRA não é usada), cobranca.dias_incluir e dias_devolver (não há aging), saida.status_baixa (não há baixa) e limites.*. Também listas.colunas_documento (não há lista de judiciais) e saida.observacao_contatos (não há contatos).
- listas.judicial_vazia: sem fonte, porque não existe lista de judiciais em arquivo.
- O relatório do MAX deste credor é diferente (linhas 6741-6776): situação em número (STATUS_CODIGO 0 e 1), contrato em CONTRATO, campanha em CAMPANHA_ID, decimal com ponto e todos os status. Se for ele o arquivo usado, faltam max.colunas_max, situacoes_max_aberto 0, situacoes_max_acordo 1 e outra_situacao_max ignorar. Não foi posto porque depende dessa escolha.
- O formato mudou três vezes. Qual vale daqui para a frente: o tabelão ou o adaptado?
- A remessa é sempre completa? Se for parcial, a devolução devolveria quem não veio.
- O saldo que muda deve atualizar o título no MAX? Hoje o fluxo não faz isso.
- A coluna Situacao do acordo não entra em nenhuma regra (linha 6698). Deve entrar?
- A decisão de 03/12 manda devolver a parcela original e nunca o título AC, mas o código em uso ainda devolve o AC de quem está na blacklist. Qual vale?
- Limites: só há proposta, não decidida (linhas 7017 em diante): parar se a devolução passar de 20% dos abertos ou se a remessa tiver menos de 70% das empresas da anterior.

### Valores iniciais do sistema, sem confirmação na ficha (75)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; Identificação nos arquivos gerados › Status da baixa; Identificação nos arquivos gerados › Observação dos contatos; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se a parcela se repetir na base; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Colunas dos contatos; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Cyrela RJ (`CyrelaRJ`)

Gera inclusão, devolução, devolução da blacklist e contatos. A base é mensal, em duas planilhas anexadas ao chamado do ClickUp: Saldo Devedor e Base Acompanhamento.

**Chave real:** CHAVE da base (unidade, 12 dígitos) + "-" + Nº contrato (texto sem casas decimais, 13 dígitos) + "-" + número serial do Excel da Data de Vencimento (dias desde 30/12/1899, sem a hora). Exemplo fictício: 123401000567-1000001234567-45986. No MAX só vale o formato dígitos-10 ou mais dígitos-dígitos. Linhas 7889-7896, 8201-8208 e 8594.

### Muda o resultado

- **TIPO TELEFONE com 1 MOVEL ou 2 FIXO.** O sistema não tem essa informação: sai vazio.
- **TELEFONE ATIVO e EMAIL ATIVO só na linha do telefone ou do e-mail.** Texto fixo sai em todas as linhas.
- **Só valem os títulos do MAX no formato novo da chave (1.172 antigos fora).** O sistema só confere separador e caracteres proibidos, não a quantidade de dígitos.
- **Judicial e acordos vêm de consulta ao banco na hora da run.** O sistema precisa dessas listas em arquivo.

### Menor

- **OBSERVACAO dos contatos com a data da base.** O sistema usa o dia do batimento.
- **VALOR sem zeros no fim (1234,5).** O sistema sai com duas casas (1234,50).
- **Nome sem acento nos contatos.** O sistema leva o nome com acento.
- **O anexo de outro mês é recusado.** O sistema não confere o mês da base.
- **Aviso da blacklist, com quantidade de parcelas e se tinha acordo.** O sistema não gera esse arquivo.
- **Arquivo para a Assertiva (documento e nome dos incluídos, sem acento).** O sistema não gera esse arquivo.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- cobranca.situacoes_pago é obrigatório no sistema, e a base não traz parcela paga. Falta decidir o que pôr.
- Campos obrigatórios do sistema sem fonte neste credor: base.delimitador, base.codificacao e base.formato_valor (a base é Excel; dependem de como for convertida), listas.regra_padrao e listas.regra_sem_baixa (a coluna REGRA não é usada), cobranca.dias_incluir e dias_devolver (não há aging), saida.status_baixa (não há baixa) e limites.*.
- A decisão de 03/12 manda devolver a parcela original e nunca o título AC, mas o código em uso ainda devolve o AC de quem está na blacklist. Qual vale?
- O contato deve ter 9 colunas (código em uso) ou 6 (decisão D08)?
- O valor deve ser o Devido ou o Valor Atual? Diferem em 629 linhas, todas a vencer.
- Parcela a vencer deve mesmo entrar?
- O tipo da parcela deve sair em maiúsculas?
- Limites: não há no código; só proposta (linhas 8407 em diante): avisar se a devolução passar de 300 parcelas ou de 10% das abertas.
- O layout de 11 colunas nunca foi importado no MAX.
- A chave_proibidos não foi posta: a fonte só dá o formato de dígitos.

### Valores iniciais do sistema, sem confirmação na ficha (74)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Situação da parcela quando a base não diz; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Cyrela - Pré Empreendimentos (`CyrellaPre`)

Gera inclusão, devolução só da blacklist e contatos, numa campanha única. A base é semanal, em duas planilhas do ClickUp (modelo e mailing); o credor está dormente desde 12/08/2026.

**Chave real:** Nº contrato (texto sem casas decimais, 13 dígitos) + "-" + número serial do Excel da Data de Vencimento (parte inteira, dias desde 30/12/1899) + "-" + Principal truncado para inteiro. Exemplo fictício: 1000000012345-45900-500. Linhas 9396-9401, 9699-9715 e 10038.

### Muda o resultado

- **Valor Presente, Multa e Juros saem arredondados a 2 casas, com vírgula.** Essas colunas passam como texto no sistema: saem como vierem na conversão.
- **Arquivo de informações pessoais (5 colunas).** O sistema não gera esse arquivo.

### Menor

- **LEILAO é 1 ou 0, e vazio vira 0.** O sistema leva o que está na coluna Leiloado; o vazio sai vazio.
- **Valores sem zeros no fim (1069; 1436,6).** O sistema sai com duas casas.
- **Nos contatos, nome sem acento e em maiúsculas e e-mail em minúsculas.** O sistema leva como veio da base.
- **Aviso da blacklist, com quantidade de parcelas e se tinha acordo.** O sistema não gera esse arquivo.
- **Arquivo para a Assertiva (documento e nome dos incluídos, sem acento).** O sistema não gera esse arquivo.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- cobranca.situacoes_pago é obrigatório no sistema, e a base não traz parcela paga. Falta decidir o que pôr.
- Campos obrigatórios do sistema sem fonte neste credor: base.delimitador, base.codificacao, base.formato_data e base.formato_valor (a base é Excel; dependem de como for convertida), listas.regra_padrao e listas.regra_sem_baixa (a coluna REGRA não é usada), cobranca.dias_incluir e dias_devolver (não há aging), saida.status_baixa (não há baixa) e limites.*. Também listas.colunas_documento (não há lista de judiciais).
- O credor está em encerramento, com a última run em 12/08/2026 (linha 9370). Vale cadastrar como ativo?
- O que saiu da base fica aberto no MAX (387 títulos em 12/08). Deve haver devolução por ausência?
- A devolução da blacklist nunca rodou com dado real.
- A decisão de 03/12 manda devolver a parcela original e nunca o título AC, mas o código em uso ainda devolve o AC de quem está na blacklist. Qual vale?
- arquivos.exigir_dia_da_base não foi posto: a base é semanal, mas o roteiro manda parar se a data for a mesma da última run (linha 10033).
- O significado de COO e MOD não está confirmado.
- O nome do cliente deve sair sem acento?
- Limites: só há proposta sem base estatística (linha 9876 em diante): 300 inclusões e 1.500 inconsistências.
- chave.chave_proibidos não foi posto: a fonte só dá o formato número-número-número.

### Valores iniciais do sistema, sem confirmação na ficha (75)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Situação da parcela quando a base não diz; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Linha dos títulos das colunas dela (Excel).

## Deva Veículos (`Deva`)

Gera batimento extra e judicial, devolução (comum, de inconsistência e da blacklist) e enriquecimento; não tem baixa. A base é um Excel anexado a uma tarefa do ClickUp, sem dia fixo: 15 runs em 7 dias entre 27/02 e 15/09/2026.

**Chave real:** strip(Nota Fiscal) + '-' + strip(Parcela) + '-' + serial do Excel do Vencimento (dias inteiros desde 30/12/1899). Exemplo fictício: 123456-1-45719. No MAX é a PARCELA inteira, com o espaço especial (nbsp) trocado e as pontas aparadas; aceita A-Z, 0-9, / _ - e ponto. Linhas 11116, 11507 e 11510.

### Muda o resultado

- **Contatos só das inclusões extrajudiciais.** O sistema gera contatos de toda a inclusão, judicial incluído (linha 11546).

### Menor

- **Blacklist devolve também a campanha 51.** O sistema só tem dois nomes de arquivo, extra e judicial (linha 11473). A 51 não tinha linha em 15/09.
- **Raiz do CNPJ/CPF tirada do começo do nome.** Não há essa limpeza no sistema; 59 linhas da base começam com a raiz (linhas 683 e 10953).
- **Só a campanha 29 é devolvida na devolução comum.** O sistema não filtra por campanha: título aberto na 51 ou na 102 sem judicial na lista também voltaria.
- **Lista da Assertiva.** Arquivo que o sistema não gera (linha 11545).

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Q-DEVA-01: não há run desde 15/09/2026 e a frequência da base não está definida.
- Q-DEVA-02: a planilha é a carteira inteira? A devolução depende disso.
- Q-DEVA-03: idade máxima da base.
- Q-DEVA-04: nome com acento (decisão de 02/12) ou sem, como o código faz.
- Q-DEVA-05: devolver as inconsistências abertas do MAX sem olhar a base?
- Q-DEVA-06: a blacklist devolve também a campanha 51?
- Q-DEVA-07: REGRA vazia nas 12 linhas da blacklist.
- Q-DEVA-08: endosso como avalista.
- Q-DEVA-09: há atraso mínimo?
- Q-DEVA-10: falta a coluna TIPO PARCELA?
- Q-DEVA-11: valor com uma casa decimal.
- Q-DEVA-12: limite de volume; nenhum existe hoje, por isso a seção limites não foi preenchida.
- Q-DEVA-13: para que serve o segundo Excel do zip.
- A devolução da blacklist extra sai hoje como 27_jud por erro do código (linha 11584); aqui ficou 27_extra, como o roteiro manda.
- Delimitador e codificação da base não se aplicam (é Excel) e ficaram fora das regras.

### Valores iniciais do sistema, sem confirmação na ficha (74)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Linha dos títulos das colunas dela (Excel).

## Direcional Engenharia SA (`Direcional`)

Gera batimento extra e judicial, devolução (comum e da blacklist) e enriquecimento, cerca de 4,4 runs por semana; a baixa é só uma lista para os negociadores. A base é o relatório BI 4.04, que uma pessoa baixa na VPN da Direcional.

**Chave real:** strip(id_objeto2) + '-' + strip(origem2) + '-' + strip(DS_Classe2) + '-' + serial do Excel de Data_Prc (dias desde 30/12/1899) + '-' + princ_a_rec sem ponto de milhar, vírgula decimal, zeros à direita cortados e zero virando 0. Exemplo fictício: 123-456V-789-46000-1234,56. Linhas 706, 707 e 13042.

### Impede o batimento

- **Parcela paga protegida com chave refeita.** Depois de paga, o principal vai a zero e a chave muda; o fluxo refaz a chave com Valor_Rec e valor_rec2 (linhas 1101 e 13102). No sistema a paga não casaria e seria devolvida.

### Muda o resultado

- **Judicial entra sem a regra do cliente em dia.** O aging do sistema vale para todos (linha 13070).
- **Mensal T.Direta sai só da inclusão.** O sistema filtra o tipo nas duas etapas: título dela aberto no MAX seria devolvido (linha 13099).
- **CNPJ cortado em 11 dígitos completado pelo MAX.** Tratamento temporário que o sistema não faz: o CNPJ cortado passaria como CPF e não casaria com blacklist, acordo e judicial (linhas 13044-13052).
- **NUMERO CONTRATO = Empresa-Obra-Venda.** Cada coluna de saída vem de uma só coluna da base.
- **Até três telefones na mesma coluna, separados por /.** O sistema lê um telefone por coluna (linha 704).
- **Chave repetida em aberto na base passa sem tratamento.** O sistema mantém a primeira ou para; o BI tem 1.144 linhas assim.

### Menor

- **TIPO TELEFONE e EMAIL ATIVO no enriquecimento.** Não há fonte para elas (linhas 13131 e 13134).
- **Data dd-mm-aaaa no nome do arquivo.** Formato que o sistema não tem; usa a data em que o arquivo foi salvo.
- **Listas de recebidos, de parcelas com recebimento e da Assertiva.** Arquivos informativos que o sistema não gera (linhas 13091, 13120 e 13123).

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Q-DIR-02 e Q-DIR-14: o que fazer com chave repetida no MAX e no BI.
- Q-DIR-03: até quando completar o CNPJ cortado, e os documentos cortados da blacklist.
- Q-DIR-05 e Q-DIR-06: principal novo muda a chave da mesma parcela.
- Q-DIR-07: qual é o segundo tipo a excluir, além de Mensal T.Direta.
- Q-DIR-08 e Q-DIR-10: o que vale mais para o judicial, código 55 ou campanha.
- Q-DIR-11 e Q-DIR-17: judicial pago ou fora do BI que segue aberto.
- Q-DIR-12: trava de volume; nenhuma existe, por isso limites não foi preenchido.
- Q-DIR-13: conferir a data do conteúdo do BI, e não só a do arquivo.
- Q-DIR-15: religar a validação da chave.
- Q-DIR-16: MOTIVO e REGRA obrigatórios na blacklist (18 das 19 linhas sem REGRA).
- Q-DIR-18: nome com acento ou sem.
- 87 chaves em status 13 e 4 no MAX saem em toda run e a importação as ignora (linha 13154).
- A fonte não diz se lista judicial vazia para a run (linha 13007 só fala de MAX e acordos).

### Valores iniciais do sistema, sem confirmação na ficha (77)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Formato da base; Arquivo da base do cliente › Aba da base (Excel); Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Aceitar data com hora ou com dia de um algarismo; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Deixar de fora as linhas em que; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Situações, tipos e aging › Situação da parcela quando a base não diz; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Se a parcela se repetir na base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## DVL (`DVL`)

Gera o batimento de remessas numeradas só com títulos novos, o enriquecimento e a devolução da blacklist; não tem baixa nem devolução por ausência. A remessa é uma planilha anexada a uma tarefa do ClickUp, sem dia fixo: 6 em 22 semanas.

**Chave real:** strip(*NÚMERO CONTRATO) + '-' + strip(*PARCELA) + '-' + serial do Excel do *VENCIMENTO (dias desde 30/12/1899); parcela que já vem nesse formato fica como está. Exemplo fictício: 1234567-1-46249. A conferência com o MAX usa mais 4 chaves, com centavos e documento (linhas 14581, 14591 e 14592).

### Impede o batimento

- **A remessa chega em .xls, o Excel antigo.** O sistema lê .xlsx. Abra a remessa no Excel e salve como .xlsx antes de pôr na pasta.

### Muda o resultado

- **Campanha escolhida pelo texto de PRODUTO, com três destinos.** O sistema separa só extra e judicial, por lista. Remessa com passivo ou judicial sairia toda como 20_extra; PRODUTO desconhecido deveria parar a run (linhas 14583 e 14589).
- **Conferência por 5 chaves, com o resultado CONFERIR.** O sistema compara uma chave só: mesma parcela com outro valor ou documento não vai para conferência (linha 14592).
- **Devolução da blacklist pula a campanha 23 e separa 20_extra e 77_passivo.** O sistema devolve todo título aberto do cliente, num arquivo só (linhas 14603 e 14605).

### Menor

- **Número da remessa no nome dos arquivos e na observação.** Não há campo para ele.
- **UF no enriquecimento.** Não há essa fonte nos contatos.
- **Aviso da blacklist em Excel, lista da Assertiva e relatório de conferência.** Arquivos que o sistema não gera (linhas 14605 e 14612).

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Q-DVL-01: status 98 e 2 devem mesmo bloquear a inclusão? A regra de 16/11 diz que só 0 e 1 bloqueiam.
- Os textos exatos das situações 2, 13 e 98 na coluna STATUS_TITULO da consulta da DVL precisam de conferência; os de 3 e 99 não aparecem na fonte.
- Q-DVL-02: devolver ou não o judicial da blacklist.
- Q-DVL-03: enriquecimento com 6 ou 7 colunas (UF).
- Q-DVL-04: remessas 111 a 113 e títulos que entraram no MAX sem o fluxo.
- Q-DVL-05: quem fez as baixas com status 2.
- Q-DVL-06: que texto de PRODUTO identifica judicial e passivo.
- Q-DVL-07: trava de remessa repetida e limite de volume; nenhum existe, por isso limites não foi preenchido.
- Q-DVL-08: devolver a blacklist sem remessa.
- Q-DVL-10: qual enriquecimento da 114 foi importado.
- Q-DVL-11: endereço, CEP, cidade e RG/IE descartados.
- Q-DVL-12: a regra de 17/11 pede ao menos 1 dia de atraso, mas o código não barra parcela a vencer.
- Não há empreendimento na remessa (linha 1111).
- Delimitador e codificação da base não se aplicam (é Excel).

### Valores iniciais do sistema, sem confirmação na ficha (83)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## EMCCAMP RESIDENCIAL S.A. (`EMCCAMP`)

Gera batimento extra e judicial, baixa, devolução (comum, de inconsistência e da blacklist) e enriquecimento, todo dia útil. A base e os pagamentos vêm de duas consultas à API do TOTVS, gravadas em CSV.

**Chave real:** strip(NUM_VENDA) + '-' + strip(ID_PARCELA), os dois como inteiro em texto; o número da parcela não entra. Exemplo fictício: 12345-6789012. No MAX é a PARCELA inteira: 3 ou mais dígitos, hífen e 2 ou mais dígitos. Linhas 15954 e 15962.

### Impede o batimento

- **Baixa e proteção de pagos vêm de uma segunda base.** O sistema lê uma base por cliente. Sem os pagamentos não há DT_BAIXA nem RECEBIDO, a baixa não sai, e a devolução comum levaria títulos pagos com status 98 (linhas 15977 e 15987).

### Muda o resultado

- **A base é baixada por API.** O sistema não chama a API; alguém precisa pôr na pasta o CSV da extração, que ele lê.
- **Blacklist olha seis documentos da linha.** O fluxo compara devedor, CNPJ do empreendimento, três fiadores e segundo comprador; o sistema, só o devedor (linha 15968, Q-EMC-03).
- **Financiamento Fixo e PERMUTA saem só da inclusão.** No sistema o tipo não cobrado também deixa de segurar o título: os 10 já abertos no MAX seriam devolvidos (linhas 15510 e 15983).
- **Baixa só da campanha 41.** O sistema não filtra a campanha do título (linha 15975).
- **Formato da chave do MAX: só dígitos dos dois lados do hífen.** O sistema só proíbe caracteres; parte das inconsistências do MAX seria tratada como título comum (linha 15962).

### Menor

- **Lista da Assertiva.** Arquivo que o sistema não gera (linha 16000).

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Q-EMC-01: a baixa está sendo importada? A última é de 24/11 e as 102 de 21/12 seguem abertas.
- Q-EMC-02: o valor recebido é o honorário, e honorário zero fica fora.
- Q-EMC-03: a blacklist deve olhar fiador, segundo comprador e empreendimento?
- Q-EMC-04: MOTIVO e REGRA da blacklist (REGRA vazia nas 8 linhas).
- Q-EMC-05: o que fazer com as 1.629 inconsistências do MAX.
- Q-EMC-06: Parcela de Acordo, honorários, taxas e custas entram como parcela comum?
- Q-EMC-07: dois e-mails no mesmo campo, contato de fiador e endereço.
- Q-EMC-08 e Q-EMC-09: limites de volume; nenhum existe, por isso limites não foi preenchido.
- Q-EMC-10: horário da run e o que fazer com a API fora.
- Q-EMC-11: parcela de venda QUITADA.
- Nome com acento (decisão de 02/12) ou sem, como o código faz (linha 16049).
- Não há de-para de empreendimento: os 62 nomes saem como vêm (linha 15440), inclusive CONDOMÍNIO e CONDOMINIO.

### Valores iniciais do sistema, sem confirmação na ficha (81)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Formato da base; Arquivo da base do cliente › Aba da base (Excel); Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Aceitar data com hora ou com dia de um algarismo; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Colunas que mudam de formato na chave; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Não incluir clientes com acordo aberto; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## JERONIMO DA VEIGA (`Jeronimo`)

Gera batimento (inclusão), contatos, devolução do que saiu da base e devolução da blacklist, numa campanha só, sem baixa e sem judicial. Roda cerca de um dia por semana, em geral na segunda. A base é exportada do portal COBMAIS por nós na hora da run.

**Chave real:** CONTRATO (sem espaço nas pontas) + "-" + NUMERO (sem espaço nas pontas). Os dois são lidos como número, então perdem o zero à esquerda. Se a combinação se repete, a primeira linha do arquivo fica sem letra e as seguintes ganham B, C, D ... Z, AA, na ordem das linhas e antes de tirar inconsistências e blacklist. Exemplo fictício: 9002-8, 9002-8B, 9002-8C. No MAX compara-se com a PARCELA como está. (linhas 17869, 17870 e 17354)

### Muda o resultado

- **Todos os telefones ativos e os e-mails, das abas Telefones e Emails.** O sistema completa a base com uma só aba: sai o primeiro telefone de cada cliente, sem olhar se está ativo, e nenhum e-mail.
- **Contatos com TIPO TELEFONE, TELEFONE ATIVO e EMAIL ATIVO.** O sistema não tem essas origens; as três colunas ficaram fora.
- **Coluna CHAVES da inclusão (SIM se o CPF tem o marcador CLIENTE COM CHAVES ou CHAVES na aba Marcadores).** O sistema não tem essa origem. A coluna foi deixada fora de conteudo.colunas_inclusao, então o arquivo sai com uma coluna a menos que o do credor.

### Menor

- **Só volta título aberto de campanha cujo nome contém JERONIMO.** O sistema não filtra o MAX pelo nome da campanha; hoje há uma campanha só, então não muda nada.
- **VALOR sai sem o último zero decimal (1234,5).** O sistema não tem essa opção de formato. O número é o mesmo.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- base.delimitador, base.codificacao, base.formato_valor são obrigatórios no cadastro, mas a base real é xlsx, com data e valor em células do Excel: a fonte não diz esses valores. Só dá para preencher depois de decidir como a planilha vira CSV.
- cobranca.dias_incluir e cobranca.dias_devolver são obrigatórios no cadastro. Este credor não tem aging e a fonte não traz número nenhum; com o aging desligado o valor não é usado.
- saida.status_baixa é obrigatório no cadastro. Este credor não tem baixa e a fonte não traz o código.
- listas.regra_sem_baixa é obrigatório no cadastro, mas a fonte não mostra uma regra SEM BAIXA neste credor: a coluna REGRA não muda nada.
- limites.limite_sem_autorizacao e limites.variacao_da_base são obrigatórios no cadastro, mas a fonte diz que o fluxo não tem limite de volume.
- cobranca.situacoes_pago é obrigatório, mas nenhuma situação vale como paga neste credor (linha 17881).
- listas.colunas_documento: a lista de acordos abertos vem de consulta ao MAX, sem arquivo gravado (linha 17839). O cabeçalho do arquivo que o sistema vai ler precisa ser definido.
- gerados.nomes_gerados traz só os arquivos citados na fonte. As outras linhas que o sistema pede (tratadas, inconsistências, blacklist sem baixa e, onde não há, baixa e devolução) ficam para o cadastro. As pastas são as do sistema; só o nome do arquivo vem da fonte.
- Q-JER-01: a parcela PAGA no COBMAIS deveria ter baixa? Hoje ela continua aberta no MAX.
- Q-JER-02 e Q-JER-03: entra cliente em dia, e a chave que saiu do MAX por quebra de acordo volta a entrar. Está certo?
- Q-JER-04: falta decidir um limite de volume.
- Q-JER-06 e Q-JER-07: telefone em BLOCKLIST ou de REFERENCIA, e os marcadores NAO COBRAR e EXECUÇÃO JUDICIAL, não são lidos hoje.
- Q-JER-08: a letra da chave depende da ordem das linhas do arquivo.
- Q-JER-11 e Q-JER-12: acento do nome, caixa do e-mail e layout dos contatos (a decisão D08 fala em 6 colunas; o código gera 9).
- Q-JER-14: o que fazer quando o valor de uma parcela já cadastrada muda.

### Valores iniciais do sistema, sem confirmação na ficha (77)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Colunas que mudam de formato na chave; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Linha dos títulos das colunas dela (Excel).

## LCM CONSTRUCAO E COMERCIO SA (`LCM`)

Gera batimento extra e judicial, contatos e devolução da blacklist; não tem baixa nem devolução do que não veio. Roda uma vez por remessa, a cada 43 a 66 dias. A base é incremental, só com parcelas novas, e vem no anexo de um chamado do ClickUp.

**Chave real:** TIPO DE PARCELA como veio (sem espaço nas pontas, sem mudar maiúsculas) + "-" + PARCELA (sem .0) + "-" + VENCIMENTO em número de série do Excel. Exemplo fictício: P1 - Parcela 1-99-46300. Para comparar com o MAX: documento só em dígitos + "|" + a chave sem nenhum espaço, com maiúscula diferente de minúscula. (linhas 19839, 19475 e 1154)

### Impede o batimento

- **A mesma chave serve para clientes diferentes; a comparação é por documento e chave (276 de 620 parcelas).** O sistema compara só a chave: a parcela de um cliente bloquearia a do outro, ou sairia como repetida.

### Muda o resultado

- **Mesmo documento e chave em duas linhas: as duas saem.** O sistema já tira as duas, mas olhando só a chave: tiraria também a de dois clientes diferentes com a mesma chave.
- **Mesmo CPF, vencimento e valor com outra chave, ou mesma chave em outro CPF: vira CONFERIR e não entra.** O sistema não faz essa segunda comparação.
- **Empreendimento fora do de-para para a run.** O sistema deixa passar o nome que não conhece.
- **TIPO PARCELA sai em maiúsculas, mas a chave usa o tipo como veio.** O sistema guarda um texto só. Pôr TIPO_PARCELA em colunas_maiusculas mudaria a chave, então o tipo sai como veio.
- **Coluna CHAVES da inclusão (vem de CHAVE ENTREGUE e, vazia, do histórico do contrato; senão NÃO INFORMADO).** O sistema não tem essa origem. A coluna foi deixada fora de conteudo.colunas_inclusao, então o arquivo sai com uma coluna a menos que o do credor.
- **Telefone e e-mail do avalista saem no nome do devedor, com AVALISTA e os dados dele na observação.** O sistema não tem colunas nem observação para o avalista; esses contatos não saem.

### Menor

- **É judicial quem está na campanha judicial do MAX ou no Autojur; as duas listas são somadas.** O sistema lê a lista de arquivos prontos na pasta; não faz as consultas nem para quando uma delas falha.
- **Os nomes levam a referência do chamado e a data da última atualização dele; a observação dos contatos também leva a referência.** O sistema só tem cliente, campanha, dia do batimento e base nos nomes.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- base.delimitador, base.codificacao, base.formato_valor e base.formato_data são obrigatórios no cadastro, mas a base real é xlsx, com data e valor em células do Excel: a fonte não diz esses valores. Só dá para preencher depois de decidir como a planilha vira CSV.
- cobranca.dias_incluir e cobranca.dias_devolver são obrigatórios no cadastro. Este credor não tem aging e a fonte não traz número nenhum; com o aging desligado o valor não é usado.
- saida.status_baixa é obrigatório no cadastro. Este credor não tem baixa e a fonte não traz o código.
- listas.regra_sem_baixa é obrigatório no cadastro, mas a fonte não mostra uma regra SEM BAIXA neste credor: a coluna REGRA não muda nada.
- limites.limite_sem_autorizacao e limites.variacao_da_base são obrigatórios no cadastro, mas a fonte diz que o fluxo não tem limite de volume.
- cobranca.situacoes_aberto e situacoes_pago são obrigatórias, mas a base não traz situação.
- listas.colunas_documento: a fonte diz de onde vêm as listas (consultas ao MAX e ao Autojur), mas não traz um arquivo de lista no formato que o sistema lê. O cabeçalho precisa ser definido.
- gerados.nomes_gerados traz só os arquivos citados na fonte. As outras linhas que o sistema pede (tratadas, inconsistências, blacklist sem baixa e, onde não há, baixa e devolução) ficam para o cadastro. As pastas são as do sistema; só o nome do arquivo vem da fonte.
- Se a judicial vier vazia sem falhar, a fonte não diz se para: ela só diz que a falha da consulta para (linha 19818).
- Blacklist com REGRA vazia (1 linha): confirmar que o sistema a trata como regra padrão.
- Q-LCM-01 telefone de 10 dígitos sem o 9; Q-LCM-02 texto estranho em CHAVE ENTREGUE; Q-LCM-03 contrato vazio; Q-LCM-10 valor em texto.
- Q-LCM-04 e Q-LCM-08: não há limite de volume nem trava para o chamado já processado.
- Q-LCM-07: cliente da blacklist que só tem título de acordo; Q-LCM-12: situação usada na campanha judicial.
- Q-LCM-09 e Q-LCM-11: o que fazer com a aba PARCELAS e com as linhas CONFERIR.

### Valores iniciais do sistema, sem confirmação na ficha (79)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Se a parcela se repetir na base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Longitude Incorporadora (`Longitude`)

Gera batimento, baixa e devolução, extra e judicial, devolução da blacklist e contatos. Roda cerca de 12 vezes por semana, em dias úteis. A base é uma planilha fixa do credor (abril de 2026) somada às cargas novas, menos as parcelas já pagas no Sienge.

**Chave real:** Título + "-" + Parc (como veio) + "-" + TC (maiúsculas; se for número, sem zero à esquerda) + "-" + Data vecto em número de série do Excel + "-" + Valor original (vírgula decimal, sem milhar e sem zero final). Exemplo fictício: 99999-12/60C-PM-46101-500,5. Para comparar com o MAX, nos dois lados: maiúsculas, sem espaço, barra invertida e hífen duplo viram hífen, saem -SC, -S e -C antes de hífen, saem as letras depois de número/número e do fim, e -0d- vira -d-. Na baixa, o valor da chave é a Amortização. (linhas 21256, 21263, 20822 e 21287)

### Impede o batimento

- **A base junta três fontes: planilha fixa, cargas novas em CSV e pagamentos do Sienge, que são descontados.** O sistema lê uma base só, num formato só, e não junta nem desconta outra fonte.
- **A base não tem situação: em aberto é o que não aparece no Sienge; pago é o que aparece.** O sistema tira a situação de STATUS_TITULO, que é obrigatório. Nenhuma situação foi inventada.
- **Data de pagamento e valor recebido vêm do Sienge.** A baixa do sistema só usa colunas da base; DT_BAIXA e RECEBIDO não existem nela e o cadastro é recusado com a baixa ligada.
- **A comparação com o MAX usa uma segunda chave, sem -SC, -S, -C e outras diferenças de escrita.** O sistema compara a chave exata: parcelas já cadastradas entrariam de novo.
- **A devolução olha só o MAX: a parcela não volta por ter sumido da base.** O sistema devolve o que está aberto no MAX e saiu da base. Ligada, devolveria títulos que devem ficar.
- **Baixa com dois códigos: 2 para Recebimento e 12 para os outros tipos.** status_baixa aceita um só. Com 2, distrato e reparcelamento entrariam como dinheiro recebido.

### Muda o resultado

- **A baixa casa pela Amortização e usa nome, documento e chave do MAX.** O sistema usa os dados da base e a mesma chave da inclusão.
- **Aba PARCELAS da blacklist bloqueia parcelas pela chave.** O sistema só bloqueia por documento.
- **TIPO PARCELA sai com a descrição do tipo (PM vira Parcelas Mensais), buscada em Tipos de Condições.** O sistema não tem de-para de tipo; sairia o código.
- **Coluna CHAVES da inclusão (Retirou Chaves, da aba Relação Clientes; vazio vira NÃO).** O sistema não tem essa origem. A coluna foi deixada fora de conteudo.colunas_inclusao, então o arquivo sai com uma coluna a menos que o do credor.
- **Chave que é só valor e data vai para uma devolução isolada.** O sistema tem um arquivo só para chave errada ou repetida.

### Menor

- **O empreendimento usa primeiro o nome da linha, e só sem ele o código da empresa.** O sistema usa uma coluna só; ficou o código.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Situações, tipos e aging › Situações que valem como em aberto: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- base.delimitador e base.codificacao: a fonte não diz os do CSV de cargas novas, e a base fixa é xlsx.
- cobranca.situacoes_aberto e situacoes_pago são obrigatórias, mas a base não traz situação (a tratada do fluxo grava ABERTO fixo, linha 20685).
- listas.regra_padrao e listas.regra_sem_baixa são obrigatórias, mas a REGRA está vazia nas 19 linhas da blacklist (linha 20653). Q-LON-13 trata disso.
- limites.limite_sem_autorizacao e limites.variacao_da_base são obrigatórios no cadastro, mas o código não tem limite de volume; os números da linha 21310 são só proposta (Q-LON-03).
- gerados.nomes_gerados traz só os arquivos citados na fonte. As outras linhas que o sistema pede (tratadas, inconsistências, blacklist sem baixa e, onde não há, baixa e devolução) ficam para o cadastro. As pastas são as do sistema; só o nome do arquivo vem da fonte.
- A linha do cabeçalho da aba Base não está escrita na fonte.
- Vencimento inválido: o tratamento manda a linha para as inconsistências (linha 21258) e o aging para a run (linha 20928). Confirmar qual vale no cadastro.
- Q-LON-15: a decisão D06 fala em 9 dias na inclusão; o código usa 8.
- Q-LON-06: o mesmo CPF pode entrar e voltar no mesmo dia, porque a inclusão conta pela base e a devolução pelo MAX.
- Q-LON-07: a lista de baixas confirmadas está parada desde 15/06.
- Também seguem abertas na ficha: Q-LON-01, 05, 09, 10, 11 e 12.

### Valores iniciais do sistema, sem confirmação na ficha (70)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Situações que valem como paga; Situações, tipos e aging › Situação da parcela quando a base não diz; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se a parcela se repetir na base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Movida (`Movida`)

Gera batimento e contatos, extra e judicial, e devolução da blacklist; não tem baixa nem devolução normal. Só há uma carteira conhecida, de outubro de 2026; o nome sugere envio mensal, sem confirmação. A base é uma planilha posta à mão na pasta.

**Chave real:** SAP (só dígitos) + "-" + VENCIMENTO ANTIGO em número de série do Excel, sem hora + "-" + VALOR NOMINAL (vírgula decimal, sem ponto de milhar e sem zero final). Exemplo fictício: 1234567-45408-12345,67. (linha 23345)

### Muda o resultado

- **O MAX vem com os títulos de acordo junto.** Com parcela_de_acordo em parar, o valor atual do sistema, a run para; em ignorar, segue, mas perde a regra acima. É preciso escolher.
- **Título com mesmo contrato e vencimento, ou mesmo documento, vencimento e valor, com outra chave no MAX: não entra.** O sistema compara só a chave.
- **Pessoa ou contrato com registro ruim no MAX fica de fora até a correção.** O sistema não tem essa trava.

### Menor

- **Os contatos saem em um arquivo por campanha.** O nome dos contatos no sistema não separa por campanha.
- **A devolução da blacklist usa 5_extra e 6_jud no nome; o batimento usa 000005_extra e 000006_jud.** Há um texto de campanha só para todos os arquivos; ficou o do batimento.
- **Coluna a mais ou nome repetido no cabeçalho para a run.** aceitar_outras_colunas precisa ficar ligado, porque há colunas sem lugar no sistema; uma coluna nova passaria.
- **A data no nome da carteira é AAAA.MM.DD.** Não é um dos formatos do sistema. Como a data não é conferida, só importa se o sistema passar a exigir.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- base.delimitador, base.codificacao, base.formato_valor e base.formato_data são obrigatórios no cadastro, mas a base real é xlsx, com data e valor em células do Excel: a fonte não diz esses valores. Só dá para preencher depois de decidir como a planilha vira CSV.
- cobranca.dias_incluir e cobranca.dias_devolver são obrigatórios no cadastro. Este credor não tem aging e a fonte não traz número nenhum; com o aging desligado o valor não é usado.
- saida.status_baixa é obrigatório no cadastro. Este credor não tem baixa e a fonte não traz o código.
- listas.regra_sem_baixa é obrigatório no cadastro, mas a fonte não mostra uma regra SEM BAIXA neste credor: a coluna REGRA não muda nada.
- limites.limite_sem_autorizacao e limites.variacao_da_base são obrigatórios no cadastro, mas a fonte diz que o fluxo não tem limite de volume.
- Blacklist com REGRA vazia (11 de 12 linhas): confirmar que o sistema a trata como regra padrão.
- cobranca.situacoes_aberto e situacoes_pago são obrigatórias, mas a carteira não traz situação.
- gerados.nomes_gerados traz só os arquivos citados na fonte. As outras linhas que o sistema pede (tratadas, inconsistências, blacklist sem baixa e, onde não há, baixa e devolução) ficam para o cadastro. As pastas são as do sistema; só o nome do arquivo vem da fonte.
- arquivos.data_nos_arquivos: o formato AAAA.MM.DD não existe nas opções.
- Q-MOV-01: quem manda a carteira, por onde e com que frequência.
- Q-MOV-02: o que fazer com o título que sai da carteira. Q-MOV-03: se deve haver atraso mínimo.
- Q-MOV-04 acento e e-mail; Q-MOV-05 uso de SEGMENTO; Q-MOV-07 título com chave "1" no MAX; Q-MOV-08 linhas da blacklist sem dados.
- Q-MOV-09: o código atual nunca rodou com a base real.

### Valores iniciais do sistema, sem confirmação na ficha (75)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Novolar (`Novolar`)

Gera a inclusão de parcelas em atraso e a devolução dos clientes da blacklist; toda a carteira é judicial, em uma única campanha. Roda sob demanda (houve uma run completa, em 14/08/2026), com planilha xlsx anexada a um chamado do ClickUp ou posta à mão na pasta.

**Chave real:** {'formula': 'N° do Contrato - Serie - Data de Vencimento - Valor Principal', 'transformacoes': ['contrato e série: tira espaço das pontas', 'vencimento: número de série do Excel, sem a hora', 'valor: sempre 2 casas, com vírgula, sem ponto de milhar', 'chave repetida na base: a 1ª ganha -A, a 2ª -B, pela ordem da planilha', 'no MAX, a repetida antiga está sem sufixo (1ª) e com B colado (2ª); a run traduz antes de comparar'], 'exemplo_ficticio': '300123-12-46280-400,00', 'fonte': 'linhas 24051-24056, 24320, 24627-24629'}

### Impede o batimento

- **Letra -A, -B da chave repetida e tradução da forma antiga do MAX.** O sistema põe B na segunda, sem o hífen, e deixa a primeira sem letra. As chaves não casariam (1 chave, 2 linhas em 14/08).

### Muda o resultado

- **Campo obrigatório vazio para a run.** colunas_exigidas só retira a linha. Nome SPE, Código Cliente e Valor Total da Parcela, também obrigatórias, não têm coluna no sistema.

### Menor

- **Baixar a base do chamado do ClickUp.** O arquivo precisa ser posto na pasta à mão.
- **Lista da Assertiva (CPFCNPJ CLIENTE;NOME) e Aviso_Blacklist em xlsx.** O sistema não gera esses arquivos.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Blacklist: o credor não usa PADRAO nem SEM BAIXA; a coluna REGRA não muda nada. listas.regra_padrao e listas.regra_sem_baixa são obrigatórias no cadastro e ficaram sem valor por falta de fonte. Conferir se o sistema trata REGRA em branco como regra desconhecida.
- base.delimitador, codificacao, formato_data e formato_valor não têm fonte: a base não é CSV. Só poderão ser definidos quando existir um CSV (conversão ou arquivo novo do credor).
- Não há baixa: saida.status_baixa, conteudo.colunas_baixa e cobranca.situacoes_pago não têm fonte. O cadastro exige status_baixa e situacoes_pago; o usuário precisa informar.
- cobranca.situacoes_aberto: sem fonte, porque a base não tem situação.
- saida.observacao_contatos: sem fonte, porque não há contatos. O cadastro exige um texto.
- Q-NOV-01: a devolução da blacklist ainda inclui título de acordo (AC) no código em uso; a correção está pronta e sem commit.
- Q-NOV-02: como sai do MAX a parcela que some da base? Hoje não sai.
- Q-NOV-03: exigir no mínimo 1 dia de atraso na entrada?
- Q-NOV-04: parar com MAX vazio, idade da base e variação aceitável? Sem limites definidos.
- Q-NOV-05: a decisão de 02/12 pede maiúsculas com acento; o código tira o acento do nome. As regras seguem o código.
- Q-NOV-06: o que fazer com as 23 parcelas com Bloqueio Cobrança = Cheque Pré-datado? Hoje entram.
- Q-NOV-07: o credor segue ativo e com que frequência?
- Q-NOV-08: o que fazer sem chamado aberto?

### Valores iniciais do sistema, sem confirmação na ficha (87)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Incluir só as parcelas já vencidas; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Identificação nos arquivos gerados › Observação dos contatos; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Se a parcela se repetir na base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Colunas dos contatos; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Pottencial Seguradora S.A. (`Pottencial`)

Gera a inclusão dos sinistros de seguro fiança, a devolução dos que saíram do mailing e a devolução da blacklist; há um título por sinistro. Roda cerca de 4 vezes por semana, em dias úteis, com o mailing xlsx publicado no SharePoint da Pottencial.

**Chave real:** {'formula': 'Nº Sinistro - Apólice', 'transformacoes': ['sinistro: só dígitos (20)', 'apólice: só dígitos (25); com 24 dígitos começando por 3069 ganha o zero da frente', 'se faltar uma parte, a chave fica vazia'], 'exemplo_ficticio': '20240000000012345001-0306920240000000012345000', 'fonte': 'linhas 25067-25072, 25282-25288, 25606'}

### Muda o resultado

- **Zero da frente da apólice que vem com 24 dígitos.** O sistema deixa só os dígitos do sinistro e da apólice, mas não acrescenta esse zero.
- **Aba PARCELAS da blacklist, que bloqueia por chave.** O sistema só bloqueia por CPF/CNPJ. Hoje há 11 chaves na aba e nenhuma estava na base de 18/12.
- **NUMERO CONTRATO com apóstrofo na frente.** O sistema não acrescenta caractere. O contrato sairia sem apóstrofo, diferente do que o MAX guarda em 5.008 de 5.026 títulos.
- **Chave repetida na base: as duas linhas entram.** O sistema fica com a primeira ou para. Não havia repetida em 18/12.
- **Mailing com linha sem chave e sem CPF válido para a devolução inteira.** Com segurar_sem_chave = cliente, o sistema não tem de quem segurar e não há parada equivalente confirmada.

### Menor

- **Baixar o mailing do SharePoint e recusar mailing já usado.** O arquivo precisa ser posto na pasta à mão e a repetição conferida pela pessoa.
- **Lista da Assertiva.** O sistema não gera esse arquivo.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Blacklist: o credor não usa PADRAO nem SEM BAIXA; a coluna REGRA não muda nada. listas.regra_padrao e listas.regra_sem_baixa são obrigatórias no cadastro e ficaram sem valor por falta de fonte. Conferir se o sistema trata REGRA em branco como regra desconhecida.
- base.delimitador, codificacao, formato_data e formato_valor não têm fonte: a base não é CSV. Só poderão ser definidos quando existir um CSV (conversão ou arquivo novo do credor).
- Não há baixa: saida.status_baixa, conteudo.colunas_baixa e cobranca.situacoes_pago não têm fonte. O cadastro exige status_baixa e situacoes_pago; o usuário precisa informar.
- cobranca.situacoes_aberto: sem fonte, porque a base não tem situação.
- saida.observacao_contatos e gerados.nome_judicial: sem fonte (não há contatos nem judicial). O cadastro exige observacao_contatos.
- Q-POT-02: manter o nome sem acento? As regras seguem o código, que tira o acento.
- Q-POT-03: a aba PARCELAS roda em produção sem commit. É regra definitiva?
- Q-POT-04: que atraso do mailing é aceitável? Já houve de 1 a 6 dias.
- Q-POT-05: os limites de volume da ficha (linhas 25457-25462) são proposta, não regra; por isso limites não foi preenchido.
- Q-POT-06: pedir telefone e e-mail à Pottencial?
- Q-POT-07: a OBSERVACAO PARCELA leva só o nome ou a lista de devedores?
- Q-POT-08: o que fazer quando o locatário muda? 176 chaves divergem do MAX.
- Q-POT-09: há aging mínimo ou o sinistro pago já basta para cobrar?
- Q-POT-13: o que fazer com sinistro em célula numérica, que perde os últimos dígitos e gera chave errada?
- Q-POT-14: um título volta em todas as runs, provavelmente em status que a consulta do MAX não traz.
- CPF que perdeu o zero da frente é inválido na base (linha 25603), e não completado.

### Valores iniciais do sistema, sem confirmação na ficha (84)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Incluir só as parcelas já vencidas; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Identificação nos arquivos gerados › Observação dos contatos; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Se a parcela se repetir na base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Colunas dos contatos; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Realiza Construtora Ltda (`Realiza`)

Gera a inclusão da dívida principal e dos reembolsos, os contatos dos compradores e a devolução da blacklist. Houve uma única entrega, com runs só em 03/11/2026; as três planilhas xlsx vêm de um chamado do ClickUp ou são postas à mão na pasta.

**Chave real:** {'formula': 'INCORP: ID CONTRATO TRUE SALE - Parcela - IdCondVenda; REEMBOLSO: IdContratoIncorp - Parcela - IdAReceber', 'transformacoes': ['cada parte é número inteiro, sem zero à esquerda e sem .0', 'sem valor e sem data'], 'exemplo_ficticio': '1234-56-789012 (INCORP); 1234-7-8901 (REEMBOLSO)', 'fonte': 'linhas 26365-26371, 26726-26740'}

### Impede o batimento

- **Duas bases de dívida com layouts diferentes (INCORP e REEMBOLSO).** O sistema aceita um só layout por cliente. Sem a REEMBOLSO, 8.507 linhas ficariam fora do batimento.
- **REEMBOLSO sem coluna de situação.** A situação e o empreendimento dela vêm da INCORP, pelo contrato. O sistema não junta planilhas.

### Muda o resultado

- **Jurídico tira o CPF inteiro das duas bases.** No sistema, só a linha com esse status fica fora; outra parcela do mesmo CPF em Cobrança Normal entraria.
- **Status desconhecido para a run.** No sistema, a situação que não está nas listas só não é cobrada.
- **Contatos vindos da Base Compradores.** São 4 telefones e 3 e-mails, juntados pelo contrato e conferidos pelo CPF, sem o e-mail fictício do ERP. O sistema só tira contatos da própria base.
- **Contrato com mais de um CPF sai.** O sistema tira a linha com documento ou valor inválido, mas não confere isso.

### Menor

- **Devolução da blacklist em qualquer campanha, com um arquivo por campanha.** No sistema depende de o relatório do MAX trazer todas as campanhas; sairia um arquivo só, com 55_extra.
- **Lista da Assertiva, Aviso_Blacklist em xlsx e busca no ClickUp.** O sistema não faz.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Blacklist: o credor não usa PADRAO nem SEM BAIXA; a coluna REGRA não muda nada. listas.regra_padrao e listas.regra_sem_baixa são obrigatórias no cadastro e ficaram sem valor por falta de fonte. Conferir se o sistema trata REGRA em branco como regra desconhecida.
- base.delimitador, codificacao, formato_data e formato_valor não têm fonte: a base não é CSV. Só poderão ser definidos quando existir um CSV (conversão ou arquivo novo do credor).
- Não há baixa: saida.status_baixa, conteudo.colunas_baixa e cobranca.situacoes_pago não têm fonte. O cadastro exige status_baixa e situacoes_pago; o usuário precisa informar.
- Q-REA-01: virão novas bases? Só houve uma entrega.
- Q-REA-02: qual a regra de baixa e de devolução por ausência? Hoje, só inclusão.
- Q-REA-03: o 9º CPF do Jurídico não está na blacklist; é intencional?
- Q-REA-04: título de acordo ainda entra na devolução da blacklist; a correção está sem commit.
- Q-REA-05: manter o nome sem acento? As regras seguem o código.
- Q-REA-06 e Q-REA-08: regras de celular antigo, e-mail em minúsculas e contato do cônjuge.
- Q-REA-07: normalizar as grafias do tipo e do empreendimento?
- Q-REA-12: para qual campanha vai o judicial, se houver?
- Q-REA-13: a regra 'cliente em dia nunca é cobrado' vale aqui?

### Valores iniciais do sistema, sem confirmação na ficha (84)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Situação da parcela quando a base não diz; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Incluir só as parcelas já vencidas; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Colunas que mudam de formato na chave; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Construtora Renault Diniz Ltda (`RenaultDiniz`)

Gera a inclusão de parcelas vencidas e a vencer, os contatos dos incluídos e a devolução da blacklist. Roda à mão, por chamado (runs só em 16/11/2026): a lista de clientes vem de planilhas e as parcelas e contatos vêm da API da UAU na hora.

**Chave real:** {'formula': 'cod_pes - descrição do tipo - NumGeralParcela - DataVencimento - ValorParcela', 'transformacoes': ['tipo: a descrição como a UAU escreve, sem maiúsculas', 'vencimento: número de série do Excel', 'valor: principal, com vírgula e sem zeros no fim (850,50 vira 850,5)', 'compara também sem a 1ª parte, para achar títulos com outro código de cliente'], 'exemplo_ficticio': '1234-Mensal-56-46440-850,5', 'fonte': 'linhas 28051-28058, 28356-28366, 28697, 28703'}

### Impede o batimento

- **Parcelas só existem na API da UAU.** O sistema não consulta API. Hoje não há arquivo de base.
- **Trava por cliente: um título em status 0 ou 1, em qualquer campanha, segura todas as parcelas do CPF.** O sistema compara só por chave. Em 16/11 a trava segurou 1.173 parcelas de 21 CPFs, incluindo clientes com acordo e judiciais.

### Muda o resultado

- **Comparação da chave sem o código do cliente.** O sistema só compara a chave inteira.
- **OBSERVACAO PARCELA = código e descrição do tipo; TIPO PARCELA em maiúsculas.** O sistema não junta colunas na saída, e pôr o tipo em maiúsculas mudaria a chave.
- **Empreendimento: o produto contém o nome do config, e só um pode bater.** O de-para do sistema é por igualdade; produto não listado sai com o nome da UAU em vez de ir para conferência.
- **Devolução da blacklist separada em 91_extra e 101_jud, e inclusão num arquivo só.** separar_judicial vale para todos os arquivos. Desligado, a devolução sai toda em 91_extra.
- **Contatos pela API (DDD + telefone em campos separados).** O sistema só tira contatos da própria base.
- **Tipo desconhecido para a run.** No sistema, o tipo fora da lista só não é cobrado.

### Menor

- **Lista da Assertiva e Aviso_Blacklist em xlsx.** O sistema não gera.

### Falta preencher para publicar

- Arquivo da base do cliente › Ordem da data: preenchimento obrigatório
- Arquivo da base do cliente › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Blacklist: o credor não usa PADRAO nem SEM BAIXA; a coluna REGRA não muda nada. listas.regra_padrao e listas.regra_sem_baixa são obrigatórias no cadastro e ficaram sem valor por falta de fonte. Conferir se o sistema trata REGRA em branco como regra desconhecida.
- base.delimitador, codificacao, formato_data e formato_valor não têm fonte: a base não é CSV. Só poderão ser definidos quando existir um CSV (conversão ou arquivo novo do credor).
- Não há baixa: saida.status_baixa, conteudo.colunas_baixa e cobranca.situacoes_pago não têm fonte. O cadastro exige status_baixa e situacoes_pago; o usuário precisa informar.
- cobranca.situacoes_aberto: sem fonte, porque não há situação.
- problemas.colunas_exigidas e vencimento_invalido: a ficha não diz o que fazer com data inválida da API, e nome vazio não é barrado (linha 28182).
- Porto Rico e Tóquio: qual é o produto exato na UAU? A saída seria PORTO RICO e TÓQUIO.
- Q-REN-01: o comando full para com erro hoje (linha 28637); a correção está sem commit.
- Q-REN-02: a leitura em lote da UAU vira a base, com baixa e devolução por ausência? É o caminho mais próximo de um arquivo único.
- Q-REN-03: a inclusão deve separar judicial, e por qual fonte?
- Q-REN-04: a regra 'cliente em dia nunca é cobrado' vale aqui?
- Q-REN-07: a Renault tem blacklist? O arquivo só tem cabeçalho.
- Q-REN-08: o que é o tipo Custas?
- Q-REN-09: e-mail em minúsculas?
- Q-REN-10: qual a regra para cliente já no MAX com chave não encontrada?
- Q-REN-11: faltam as chaves entregues de Porto Rico e Zurique.

### Valores iniciais do sistema, sem confirmação na ficha (90)

Arquivos de entrada › Arquivo da base do cliente; Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Aceitar colunas que não estão nas regras; Arquivo da base do cliente › Formato da base; Arquivo da base do cliente › Aba da base (Excel); Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Aceitar data com hora ou com dia de um algarismo; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Incluir só as parcelas já vencidas; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Sempre Editora (`SempreEditora`)

Só análise: compara a carteira vencida com o MAX e classifica cada linha; não gera inclusão, baixa, devolução nem contatos. A base é um anexo de chamado do ClickUp, baixado à mão, sem frequência medida.

**Chave real:** strip(Título) + '-' + serial Excel do Vencto (dias desde 30/12/1899). Ex. fictício: 123456-43467 (30407-30408). É candidata, não oficial (Q-SEM-04); colide em 1 par, que Título-/P não colide (30056, 30169).

### Impede o batimento

- **Não há regra aprovada de inclusão, baixa nem devolução.** O credor só tem análise (29888, 30464); com todas as etapas desligadas o batimento não gera nada para importar.

### Muda o resultado

- **A blacklist só marca a linha.** No sistema, o cliente da lista sai da base cobrável.
- **Classificação de cada linha na comparação com o MAX.** O sistema não tem relatório de classes.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Identificação nos arquivos gerados › CNPJ do credor: preenchimento obrigatório
- Identificação nos arquivos gerados › Status da devolução: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório
- Nomes e formato dos arquivos gerados › Texto de {campanha} para os clientes não judiciais: formato inválido

### Perguntas em aberto

- CNPJ do credor não medido (30366): saida.cnpj_credor fica sem valor.
- Situação paga, status de baixa e de devolução, observação de contatos, layouts, nomes de arquivo e nomes extra/judicial: a fonte não traz.
- Delimitador, codificação e formato do valor não existem no xlsx: dependem de como a base virar CSV.
- A coluna Telefone existe, mas a fonte não diz se é residencial, comercial ou celular: não mapeada.
- Campanha 28 (Extrajudicial) ou 50 (Ativos): sem regra para escolher (30367, 29930).
- Perguntas em aberto Q-SEM-01 a Q-SEM-12 (30497-30508), entre elas blacklist, chave oficial, Val Original ou Saldo Apresentação e frequência. Sumir da base não prova pagamento.
- O MAX de hoje é uma extração SQL própria. A fonte não diz se o relatório do MAX usado pelo sistema novo terá as mesmas colunas, textos de situação e títulos.

### Valores iniciais do sistema, sem confirmação na ficha (97)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Situação da parcela quando a base não diz; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Incluir só as parcelas já vencidas; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Não devolver clientes com acordo aberto; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Identificação nos arquivos gerados › Observação dos contatos; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Se a parcela se repetir na base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Se a planilha tiver outra regra; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Pasta e nome de cada arquivo; Nomes e formato dos arquivos gerados › Gerar os clientes judiciais em arquivos separados; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da inclusão; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Colunas da devolução e da blacklist; Colunas e textos dos arquivos gerados › Colunas dos contatos; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## SPL ENGENHARIA (`SPL`)

Gera inclusão extra e judicial, devolução extra e devolução da blacklist; não tem baixa nem contatos. A base é a planilha Carteira_MCSA, anexo de chamado do ClickUp, sem dia fixo (4 bases em 29 dias).

**Chave real:** strip(Código da venda) + '-' + strip(Parcela geral), caixa mantida, comparação exata. Ex. fictício: 12-345AB-678-128 (31374).

### Muda o resultado

- **OBSERVACAO PARCELA = Tipo - Categoria.** Uma coluna de saída aceita uma só fonte; sai só a Categoria (31381, 30990).

### Menor

- **Avisos de campanha errada, acordo, judicial e blacklist; lista da Assertiva; relatório.** O sistema não gera estes arquivos.

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Situações em aberto e paga: a base não tem a coluna; sem valor.
- Delimitador e codificação da entrada não existem no xlsx: dependem da conversão para CSV.
- Status de baixa e observação de contatos: não há baixa nem contatos na fonte.
- Limite de volume: a run não tem; o roteiro só sugere olhar a planilha se a devolução passar muito de 2% (31345, 31412; Q-SPL-02).
- Blacklist e título de acordo: o código devolve também o AC, contra a regra de 03/12 (31433, Q-SPL-05).
- Pasta da devolução da blacklist não vista; nomes em 31393.
- Não se sabe se o sistema trata REGRA vazia como regra desconhecida; a lista está vazia hoje.
- Perguntas em aberto Q-SPL-01 a Q-SPL-10 (31447-31456).
- O MAX de hoje é uma extração SQL própria. A fonte não diz se o relatório do MAX usado pelo sistema novo terá as mesmas colunas, textos de situação e títulos.

### Valores iniciais do sistema, sem confirmação na ficha (73)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Colunas que mudam de formato na chave; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Identificação nos arquivos gerados › Observação dos contatos; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Colunas dos contatos; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## 4º Tabelionato de Protesto de Títulos de Belo Horizonte (`Tabelionato`)

Gera inclusão, baixa e devolução das custas de protesto, com arquivos por campanha de aging (78, 58 e 94), e devolução da blacklist. A base chega por e-mail em dia útil, por volta de 17:29, com um anexo de cobrança e outro de custas recebidas.

**Chave real:** strip(Protocolo), igual em PARCELA e NUMERO CONTRATO. Ex. fictício: 12345678 (32500). Protocolo vazio ou não numérico para a run (32501).

### Impede o batimento

- **TXT de largura fixa em zip ou rar com senha.** O sistema lê CSV e Excel, soltos ou em ZIP sem senha; precisa da conversão antes.
- **Baixa = aberto no MAX, FORA da base e com custas pagas no 2º arquivo; valor = postergadas + cancelamento; data = a do e-mail.** No sistema, baixa é parcela paga na própria base, e não há segundo arquivo. Com a etapa baixa ligada, a publicação é recusada por faltar RECEBIDO e DT_BAIXA na base. Sem isso nenhuma baixa sai e o título pago seria devolvido (32531-32546).
- **Blacklist por PROTOCOLO e MOVIMENTACOES_ID.** O sistema só procura o CPF/CNPJ; 9 das 17 linhas só têm protocolo e seriam ignoradas.

### Muda o resultado

- **Um titular por protocolo: CNPJ antes de CPF, depois a anuência mais recente, depois a ordem.** Com chave repetida o sistema fica com a primeira; 14.458 co-devedores (32505).
- **Protocolo sai se qualquer co-devedor está na blacklist ou, na revisão, com documento incompleto.** O sistema olha só o documento da linha usada (32510-32511).
- **Baixa e devolução em um arquivo por campanha (58, 78, 94).** As faixas do sistema só dividem a inclusão (32528, 32534, 32568).
- **TAB06: baixa gerada antes e ainda aberta no MAX não é devolvida.** O sistema não guarda registro de baixas geradas (32551).

### Menor

- **Batimento e baixa em UTF-8 sem BOM, devolução com BOM.** A codificação de saída é uma só (914, 32568).
- **Entrada acima de 1% dos abertos só avisa; nome do arquivo com a data do e-mail.** O sistema não tem o aviso de entrada e usa o dia do batimento (32477, 32528).

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Situações em aberto e paga: a base não tem a coluna; sem valor.
- dias_devolver: sem fonte, porque a devolução não tem aging; o campo é obrigatório no sistema.
- Colunas da baixa: o layout é NOME CLIENTE, CPF/CNPJ CLIENTE, CNPJ CREDOR, NUMERO DOC, VALOR DA PARCELA, DT. VENCIMENTO, STATUS ACORDO, DT. PAGAMENTO, VALOR RECEBIDO (32537-32545), mas os valores vêm do MAX e das custas. Não foi posto em regras porque o sistema preencheria com a base.
- nome_extra: os nomes reais só levam o número da campanha, e baixa e devolução têm três (2618).
- Observação de contatos: não há contatos.
- Acordo: a regra decidida fala em qualquer documento do protocolo; confirmar se o co-devedor segura (32554).
- Perguntas em aberto Q-TAB-01 a Q-TAB-14 (32608-32617), entre elas nome com acento, campanha da baixa e campanha por documento ou protocolo.
- O MAX de hoje é uma extração SQL própria. A fonte não diz se o relatório do MAX usado pelo sistema novo terá as mesmas colunas, textos de situação e títulos.

### Valores iniciais do sistema, sem confirmação na ficha (85)

Arquivos de entrada › Arquivo da base do cliente; Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Formato da base; Arquivo da base do cliente › Aba da base (Excel); Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Incluir só as parcelas já vencidas; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Chave da parcela › Separador da chave; Chave da parcela › Colunas que mudam de formato na chave; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Observação dos contatos; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se a parcela se repetir na base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Colunas dos contatos; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Construtora Tenda (`Tenda`)

Só devolução, com um CSV por campanha (31 e 72), mais arquivos próprios para chave fora do padrão e blacklist. A base são dois TXT por SFTP, um em cada acesso, disponíveis por volta de 07:02 em dia útil.

**Chave real:** strip(contrato) + '/' + prestação como número, sem zeros à esquerda (tudo zero vira 0). O PARCELA do MAX é separado na última '/' e normalizado do mesmo jeito; a saída leva o original do MAX. Ex. fictício: 9100012345678 e 00000001 = 9100012345678/1 (34053, 34059, 33693-33697).

### Impede o batimento

- **TXT de largura fixa, sem cabeçalho, com dois tipos de registro a unir.** O sistema não lê esse TXT. As regras esperam a planilha Tenda_<ACESSO>_<data>.xlsx, que o programa atual monta.
- **Os zeros à esquerda da prestação também saem na chave do MAX.** O sistema tira os da base, mas lê a do MAX como está: um título gravado como 00000001 não bateria e seria devolvido.

### Muda o resultado

- **Blacklist em CSV, por nome ou documento, sem coluna REGRA.** O sistema exige planilha .xlsx com aba e coluna de regra e só procura documento.
- **Um arquivo por campanha do MAX (31_extra e 72_extra).** O sistema gera uma devolução só, com um nome_extra (34110).
- **CNPJ nunca é devolvido; CPF com algum título sem tipo é segurado inteiro.** O sistema não tem estas travas (34083, 34094-34095).
- **Chave repetida no MAX é segurada, mas a fora do padrão é devolvida em arquivo separado.** devolver_com_erro liga ou desliga as duas juntas (34084-34087).
- **Valor com ponto de milhar (1.234,50).** O sistema não põe separador de milhar (34106).

### Menor

- **Reconsulta dos acordos antes de gravar.** O sistema lê a lista uma vez (34112).

### Falta preencher para publicar

- Relatório do MAX › Delimitador: preenchimento obrigatório
- Relatório do MAX › Codificação: preenchimento obrigatório
- Relatório do MAX › Ordem da data: preenchimento obrigatório
- Relatório do MAX › O que separa os centavos: preenchimento obrigatório
- Relatório do MAX › Colunas do relatório do MAX: preenchimento obrigatório
- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Planilha da blacklist: preenchimento obrigatório
- Listas de clientes › Aba da blacklist: preenchimento obrigatório
- Listas de clientes › Coluna da regra na blacklist: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Situações em aberto e paga: a base não tem a coluna; sem valor.
- Delimitador e formato do valor: não existem no TXT; dependem de como ele virar CSV. formato_data 'amd' também muda se a conversão gravar dd/mm/aaaa.
- dias_incluir: sem fonte, porque não há inclusão; o campo é obrigatório no sistema.
- Planilha e aba da blacklist: existe Blacklist_Tenda_2026-11-29.xlsx, aba BLACKLIST, mas a produção não a lê (33579). Confirmar qual vale.
- Blacklist e título de acordo: a regra é não levar AC, o código leva (34098, 1322, Q-GER-05).
- nome_extra: são dois (31_extra e 72_extra); escolher um enganaria.
- Chave fora do padrão: o exemplo de configuração manda não devolver e a produção devolve (34166, Q-TEN-05).
- Limite de volume: a run não tem (34120, Q-TEN-11).
- Status de baixa e observação de contatos: não há baixa nem contatos.
- Quem inclui as parcelas novas não está na fonte (34067, Q-TEN-08).
- Perguntas em aberto Q-TEN-01 a Q-TEN-17 (34174-34188), entre elas aging na devolução ou só na entrada, prestação /0 e judicial do TXT.
- O MAX de hoje é uma extração SQL própria. A fonte não diz se o relatório do MAX usado pelo sistema novo terá as mesmas colunas, textos de situação e títulos.

### Valores iniciais do sistema, sem confirmação na ficha (89)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Data no nome dos arquivos recebidos; Arquivos de entrada › Exigir que a base do cliente seja do dia do batimento; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Colunas passadas para maiúsculas; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Relatório do MAX › Aceitar colunas que não estão nas regras; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Incluir só as parcelas já vencidas; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Caracteres que a parcela do MAX não pode ter; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Identificação nos arquivos gerados › Observação dos contatos; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Colunas sem as quais a linha sai da base; Linhas da base com problema › Se o vencimento não for uma data; Linhas da base com problema › Se a parcela se repetir na base; Linhas da base com problema › Colunas que geram inconsistência quando vêm vazias; Linhas da base com problema › Se o CPF/CNPJ não for válido; Linhas da base com problema › Se o valor for vazio, inválido, zero ou negativo; Títulos do MAX › Situações do MAX que valem como em aberto; Títulos do MAX › Situações do MAX que valem como transformado em acordo; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Títulos do MAX › Devolver também os títulos com chave errada ou repetida; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Se a planilha tiver outra regra; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Sem blacklist nova, usar a do dia anterior mais próximo; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Uso da blacklist › Data no nome da planilha da blacklist; Nomes e formato dos arquivos gerados › Pasta e nome de cada arquivo; Nomes e formato dos arquivos gerados › Formato de {data}; Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da inclusão; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Colunas dos contatos; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Colunas da base que têm telefone; Colunas e textos dos arquivos gerados › Colunas da base que têm e-mail; Colunas e textos dos arquivos gerados › Texto de TELEFONE PRINCIPAL nas linhas de telefone; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Pôr a data no fim da observação dos contatos; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## Vila Brasil (`VilaBrasil`)

Gera inclusão (extrajudicial e judicial), devolução e contatos, sem baixa nem aging. A base chega uma vez por mês, em Excel, como anexo de tarefa do ClickUp com "candiotto" no nome.

**Chave real:** CONTRATO & "-" & TIPO & "-" & NUMERO & LETRA. CONTRATO = Chave_CodCLiente_x_NumVenda sem espaço nas pontas; TIPO = Tipo Parcela sem espaço nas pontas, com maiúsculas e acentos como vieram; NUMERO = Numero da Parcela, 12.0 vira 12. LETRA: linhas com o mesmo contrato-tipo-número são ordenadas por vencimento, Tipo Custas, Taxa de Juros (vazia por último) e valor corrigido, em ordem estável; a 1ª fica sem letra, a 2ª B, a 3ª C, até Z, depois AA. A letra é dada antes de tirar inconsistências e Colchão. Exemplo da fonte: 12345/6-Custas-3B.

### Impede o batimento

- **Ordem das parcelas antes da letra.** O sistema dá a letra na ordem do arquivo. O fluxo antes ordena por vencimento, Tipo Custas, taxa de juros e valor: fora dessa ordem, a letra troca de parcela.
- **Carteira Colchão.** Contrato com carteira Marcelo Candiotto/Colchão não entra na inclusão e o título dele fica no MAX, abaixo da blacklist. Não há parâmetro de carteira: a parcela seria incluída.
- **Isolamento da parcela que já está no MAX com outra chave.** Mesma parcela com outra letra, mesmo contrato e tipo no mesmo vencimento, ou mesmo número com outro vencimento não entram (97 em 14/12). Importadas, sobrescrevem o título existente: 48 de 49 em 10/11 (linha 37923).

### Muda o resultado

- **Contrato fora da aba de contratos ou carteira vazia ou não cadastrada.** A linha vira inconsistência e sai. O sistema não confere.
- **Célula com vários e-mails.** O fluxo separa por ponto e vírgula, vírgula e barra e valida cada um. O sistema grava a célula inteira.

### Menor

- **Judicial da blacklist por campanha.** O fluxo separa a devolução da blacklist pela campanha do título (54 ou 15); o sistema, pelo CPF estar na lista judicial.
- **Texto das saídas.** TIPO PARCELA sai em maiúsculas com acento; o sistema tira o acento. Nome da devolução sai em maiúsculas; o sistema grava como veio do MAX. VALOR sai com as casas que vieram; o sistema sempre põe duas. O fluxo tira o * do fim do nome.
- **Lista da Assertiva, avisos e isolados.** Enriquecimento_VilaBrasil_Assertiva, Avisos_Vila_Brasil e o arquivo de isolados não existem no sistema.

### Falta preencher para publicar

- Relatório do MAX › Codificação: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Campos obrigatórios do cadastro sem fonte, deixados fora: base.delimitador e base.codificacao (a base é Excel), cobranca.situacoes_pago (a base não traz situação paga), cobranca.dias_incluir e dias_devolver (sem aging), saida.status_baixa (sem baixa), listas.regra_padrao e regra_sem_baixa (blacklist sem linhas).
- limites: a fonte diz que não existe limite de volume. A ficha só propõe 30% de variação da base e 10% dos abertos na devolução, sem decisão (Q-VBR-09).
- base.formato_valor: a célula é número. Vale ponto se a conversão gravar o número puro; se alguém salvar pelo Excel em português, vira vírgula.
- max.codificacao: a fonte diz carregar em UTF-8, na instrução manual; a leitura do código não informa a codificação. Não preenchido.
- Linha do cabeçalho nas abas: a fonte não diz o número da linha.
- O nome da aba de contratos e o da coluna de carteira mudam quase todo mês (Base Atual, Base Dezembro, Escritório Contrato, ESCRITÓRIO).
- acordos_vazia: a fonte diz que a consulta que falha para a run, mas não o que fazer com resultado vazio.
- Q-VBR-01: a base de dezembro só com vencidas foi pedida? A devolução de 18.594 títulos, 16.564 a vencer, foi importada.
- Q-VBR-03: qual o nome alvo de cada empreendimento. Por isso o de-para está vazio.
- Q-VBR-10: a linha com erro deve proteger o título da devolução? Hoje não protege; segurar_titulo = false repete isso e é o lado mais arriscado.
- Q-VBR-11: o valor deve ser o corrigido e com duas casas?
- Q-VBR-16: parcela a vencer pode entrar? A regra de 17/11 (cliente em dia nunca é cobrado) não tem trava neste credor.
- Q-VBR-08 (parar se a base for de outro mês) e Q-VBR-13 (blacklist por parcela) seguem abertas.
- Os tipos de parcela são os de dezembro; a fonte não traz dicionário do credor.

### Valores iniciais do sistema, sem confirmação na ficha (56)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Completar os zeros da frente do CPF/CNPJ; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Situações, tipos e aging › Situação da parcela quando a base não diz; Situações, tipos e aging › Aging para incluir (dias); Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Como contar o aging; Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Coluna com a data de início do aging; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Colunas que mudam de formato na chave; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Se vier um título em outra situação; Títulos do MAX › Começo da parcela que indica acordo; Títulos do MAX › Tipos de parcela que indicam acordo; Títulos do MAX › Se vier uma parcela de acordo; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.

## VOLL SA (`VOLL`)

Gera a inclusão das faturas vencidas e a devolução da blacklist, sem baixa nem devolução por ausência. A base vem em lotes avulsos de planilhas Excel anexadas a chamado do ClickUp; o credor ainda não está em produção.

**Chave real:** Fatura, como texto, só sem os espaços das pontas; caixa, hífen, zeros e o prefixo FAT- ficam como vieram. Formas medidas: FAT- mais 6 dígitos (52 linhas) e 8 dígitos sem prefixo (8 linhas). O CNPJ não entra na chave, mas confere o dono da fatura no MAX.

### Muda o resultado

- **Código no fim do GRUPO C.** O nome do grupo seguido de 10 ou mais dígitos perde o código (18 linhas). Não há parâmetro para cortar texto; o de-para exigiria escrever o código, que a fonte omite por poder ser um documento.
- **Blacklist por campanha do título.** Um arquivo por campanha (57_extra ou campanha17). O sistema grava tudo num arquivo só, com 57_extra no nome.

### Menor

- **Fatura no MAX com outro CNPJ.** Não entra e gera aviso. O sistema também não inclui, porque a chave já existe, mas não avisa.
- **Acordo aberto na inclusão.** A fatura nova de quem tem acordo aberto entra e gera aviso. O sistema inclui sem avisar.
- **Coluna nova na planilha.** O fluxo para em coluna desconhecida, menos Cluster e as opcionais. No sistema é aceitar todas ou nenhuma.
- **Colunas opcionais CHAVES, EMPREENDIMENTO ENTREGUE e LEILAO.** Se vierem, saem na inclusão entre EMPREENDIMENTO e EMPREENDIMENTO2. O sistema não conhece essas colunas. Nunca vieram.
- **Validação da campanha 59, lista da Assertiva e pasta de conferência.** A checagem da campanha no MAX, o Enriquecimento_VOLL_Assertiva, linhas.csv, avisos.csv e aviso_blacklist.csv não existem no sistema.

### Falta preencher para publicar

- Listas de clientes › Nomes da coluna de CPF/CNPJ nas listas de judiciais e de acordos: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar, mas dar baixa: preenchimento obrigatório
- Listas de clientes › Regra: não cobrar nem dar baixa: preenchimento obrigatório
- Limites de segurança › Inclusão ou devolução que exige autorização (% dos abertos no MAX): preenchimento obrigatório
- Limites de segurança › Variação normal da base de um dia para o outro (%): preenchimento obrigatório

### Perguntas em aberto

- Campos obrigatórios do cadastro sem fonte, deixados fora: base.delimitador e base.codificacao (a base é Excel), cobranca.situacoes_aberto e situacoes_pago (não há situação), cobranca.dias_devolver (sem aging na devolução), saida.status_baixa (sem baixa), listas.colunas_documento (sem judicial e sem acordos em uso), listas.regra_padrao e regra_sem_baixa (blacklist sem linhas).
- limites: o config guarda 5% de entrada e 5% de saída, mas o caminho em uso não os aplica (linha 40267). Não preenchido.
- gerados.nome_judicial: não há nome, porque a campanha judicial está desligada.
- Q-VOL-04: a campanha 59 (57_extra) é a definitiva? A outra versão do código inclui na 110 (000108) e manda o judicial para a 59. Se ela valer, mudam nome_extra, usar_judicial e separar_judicial.
- Q-VOL-06: qual das duas versões do código vale. O JSON segue a da pasta principal, que está fora do git.
- Q-VOL-01: como sai do MAX a fatura paga ou retirada. Hoje, só à mão.
- Q-VOL-03: cliente com uma fatura vencida e outra a vencer: só a vencida, como hoje, ou as duas?
- Q-VOL-02: a coluna Cluster vai para o MAX ou fica fora?
- Q-VOL-09: grupo empresarial vazio deve ir para a conferência?
- Frequência: sem rotina medida, só houve um chamado e um lote importado (14/12/2026).
- problemas.segurar_titulo não foi preenchido: sem devolução por ausência ele não tem efeito.
- O relatório do MAX descrito é o da consulta própria da VOLL, com código de status. Se o sistema usar o relatório padrão, com Aberto e Liquidado com Acordo, a seção max e as situações do MAX mudam.

### Valores iniciais do sistema, sem confirmação na ficha (62)

Arquivos de entrada › Relatório do MAX; Arquivos de entrada › Lista de clientes judiciais; Arquivos de entrada › Lista de clientes com acordo; Arquivos de entrada › Nome da pasta de cada arquivo recebido; Arquivos de entrada › Parcelas que podem se repetir entre dois arquivos da mesma entrada (%); Arquivo da base do cliente › Delimitador; Arquivo da base do cliente › Codificação; Arquivo da base do cliente › Linha dos títulos das colunas (Excel); Arquivo da base do cliente › Se dois títulos de coluna forem iguais; Arquivo da base do cliente › Usar só as linhas em que; Arquivo da base do cliente › Deixar de fora as linhas em que; Listas de clientes › Separador das listas de judiciais e de acordos; Listas de clientes › Codificação das listas de judiciais e de acordos; Listas de clientes › Se a lista de judiciais vier vazia; Listas de clientes › Se a lista de acordos vier vazia; Listas de clientes › Receber a lista de judiciais em arquivo; Listas de clientes › É judicial o cliente com linha na base em que; Listas de clientes › Campanhas do MAX que são judiciais; Situações, tipos e aging › Se a base tiver uma situação que não está nas listas; Situações, tipos e aging › O que fazer com a lista de tipos; Situações, tipos e aging › Aging máximo para devolver quem ficou recente (dias); Situações, tipos e aging › Contar no aging a parcela que já virou acordo; Situações, tipos e aging › Se a data de início do aging vier vazia ou inválida; Situações, tipos e aging › Texto da inconsistência de quem está sem a data do aging; Situações, tipos e aging › Campanhas da inclusão por faixa de aging; Situações, tipos e aging › Aging que define a campanha; Chave da parcela › Colunas que mudam de formato na chave; Chave da parcela › Coluna a mais no fim da chave, pelo tipo da parcela; Chave da parcela › Aceitar espaço na parcela do MAX; O que o batimento faz › Se a baixa não é gerada, não devolver a parcela paga; O que o batimento faz › Não incluir clientes com acordo aberto; Identificação nos arquivos gerados › Status da baixa; Limites de segurança › Linhas com problema aceitas na conferência das regras (%); Linhas da base com problema › Não devolver o título da linha com erro; Linhas da base com problema › O que não devolver quando a linha vem sem a chave inteira; Títulos do MAX › Se vier um título em outra situação; Uso da blacklist › Tirar da base as parcelas de quem não pode ser cobrado nem ter baixa; Uso da blacklist › Regra que vale para o cliente que está nas duas; Uso da blacklist › Achar na blacklist o CPF/CNPJ que veio sem os zeros da frente; Uso da blacklist › Avisar se a blacklist for mais antiga que (dias); Nomes e formato dos arquivos gerados › Separador das colunas; Nomes e formato dos arquivos gerados › Codificação dos arquivos; Nomes e formato dos arquivos gerados › Fim de cada linha; Nomes e formato dos arquivos gerados › Datas dentro dos arquivos; Nomes e formato dos arquivos gerados › O que separa os centavos nos arquivos; Nomes e formato dos arquivos gerados › CPF/CNPJ só com números; Colunas e textos dos arquivos gerados › Colunas da baixa; Colunas e textos dos arquivos gerados › Se a baixa não tiver data de pagamento; Colunas e textos dos arquivos gerados › Tipo de parcela, na devolução, quando vem vazio; Colunas e textos dos arquivos gerados › Tipos de parcela que valem como vazio na devolução; Colunas e textos dos arquivos gerados › Gerar contatos só de CPF/CNPJ válido; Colunas e textos dos arquivos gerados › Textos dos arquivos de inconsistências; Planilha que completa a base › Usar outra planilha para completar a base; Planilha que completa a base › Onde ela está; Planilha que completa a base › Pasta dela; Planilha que completa a base › Nome do arquivo dela; Planilha que completa a base › Formato dela; Planilha que completa a base › Aba dela (Excel); Planilha que completa a base › Linha dos títulos das colunas dela (Excel); Planilha que completa a base › Colunas que ligam as duas; Planilha que completa a base › Colunas que ela completa; Planilha que completa a base › Se ela tiver dois dados diferentes para a mesma ligação.
