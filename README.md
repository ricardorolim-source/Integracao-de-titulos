# Integração de títulos a receber

Motor configurável que captura arquivos de clientes, aplica o layout e as regras de cada um e gera o CSV de
19 colunas para `Candiotto_STD.dbo.TITULORECEBER`. Implementa o MVP da seção 11.1 do
[levantamento](../Relatorio_Levantamento_Integracao_TITULORECEBER.pdf).

A importação no SQL Server continua externa: o contrato do importador ainda não é conhecido.

Para usar as telas, veja o [manual do usuário](docs/Manual_Integracao_Titulos.pdf).

## Decisões que faltam para homologar

| Pendência | Onde entra quando for decidida | Enquanto isso |
|---|---|---|
| Contrato do importador (delimitador, encoding, BOM, aspas, nulo, cabeçalho) | `destino` no YAML; depois `homologado: true` | Usa a sugestão do levantamento e avisa em todo manifesto |
| Formato de data e decimal | regras `data.saida` e `valor.saida_decimal` do layout | O exemplo usa `AAAA-MM-DD` e ponto |
| Os dois campos da `CONCATENATION`, ordem, separador e nulos | `composicao` no layout | O exemplo declara vazia e avisa no manifesto |
| Significado de `PES_EST_CIVIL` e `PES_EST_CIVIL1` | `fonte` de cada campo | Ambos existem e são declarados vazios |
| Rejeição parcial ou total | `rejeicao` do layout, sem valor padrão | O exemplo usa parcial |
| Chave de negócio | `chave_negocio` do layout | Só confere repetição dentro do mesmo arquivo |
| Retenção dos originais e CSVs | ainda não implementada | Nada é apagado |

## Instalação

Requer Python 3.12 ou mais recente.

```powershell
uv venv
```

```powershell
uv pip install -e ".[dev,sqlserver]"
```

Se a rede inspecionar TLS, acrescente `--system-certs` ao segundo comando.

### Banco

Em desenvolvimento, `integracao criar-banco` cria um SQLite em `dados/`.

No SQL Server, o DBA revisa e executa [sql/001_criar_tabelas.sql](sql/001_criar_tabelas.sql). Se as tabelas
ficarem no mesmo banco de `Pessoas`, executa também [sql/002_fk_pessoas.sql](sql/002_fk_pessoas.sql).
Se o 001 já tinha sido executado antes das telas de cadastro, execute só
[sql/003_atualizar_cadastros.sql](sql/003_atualizar_cadastros.sql) e, em seguida, o 004.
Se só faltar a tabela `IntegracaoExecucaoEtapas`, execute
[sql/004_acompanhar_execucoes.sql](sql/004_acompanhar_execucoes.sql). No SQLite, ela é criada ao iniciar.
Se só faltar a tabela `IntegracaoBatimentos`, execute [sql/005_batimento.sql](sql/005_batimento.sql).
Se só faltar a tabela `IntegracaoRegrasBatimento`, execute
[sql/006_regras_batimento.sql](sql/006_regras_batimento.sql).
Se faltar a coluna `BaixadoEm` em `IntegracaoBatimentos`, execute
[sql/007_entrega_batimento.sql](sql/007_entrega_batimento.sql).
Depois, defina no ambiente ou em um arquivo `.env`:

| Variável | Padrão |
|---|---|
| `INTEG_BANCO_URL` | `sqlite:///dados/integracao.db`. SQL Server: `mssql+pyodbc://@SERVIDOR/BANCO?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes` |
| `INTEG_DADOS_DIR` | `dados` (originais, CSVs, relatórios) |
| `INTEG_MAX_ARQUIVO_MB` | `100` |
| `INTEG_MAX_REGISTROS` | `200000` por arquivo; acima disso o arquivo é rejeitado |
| `INTEG_MAX_XLSX_DESCOMPACTADO_MB` | `200` |
| `INTEG_MAX_EXECUCOES_SIMULTANEAS` | `0` (sem limite geral). Máximo de execuções ao mesmo tempo, somando todos os agendadores do mesmo banco; use o mesmo valor em todos os servidores. Cada agendador executa uma por vez |
| `INTEG_PASTAS_PERMITIDAS` | vazio. Pastas que o painel pode usar como origem ou para a lista de clientes a retirar, separadas por `;` |
| `INTEG_SFTP_PERMITIDOS` | vazio. Credencial e servidor que o painel pode combinar, como `REFERENCIA@sftp.cliente.com.br:22`, separados por `;` |
| `INTEG_BATIMENTO_ENTRADA` | `input`. Arquivos recebidos para o batimento, com uma pasta por código de cliente e, dentro dela, uma por data |
| `INTEG_BATIMENTO_SAIDA` | `output`. Arquivos gerados pelo batimento, com uma pasta por código de cliente e, dentro dela, uma por data |
| `INTEG_COOKIE_SEGURO` | `false`; use `true` com HTTPS |

## Uso

### Cadastro pelo painel

1. Crie o administrador: `integracao usuario NOME --perfil ADMINISTRADOR`.
2. Libere as pastas e os servidores SFTP nas variáveis acima. Sem isso, o painel recusa novas origens.
3. Em **Cadastros**, crie o cliente, a origem e o layout. Teste o rascunho com um arquivo real, publique e ative o
   cliente.

| Tabela | Manutenção |
|---|---|
| `IntegracaoClientes`, `IntegracaoOrigens`, `IntegracaoAgendamentos`, `IntegracaoDestinos` | Tela do cliente: alterar e desativar, ou excluir o cliente com tudo o que depende dele |
| `IntegracaoLayouts`, `IntegracaoLayoutCampos`, `IntegracaoRegras` | Por rascunho. Publicar cria uma nova versão; as anteriores não mudam |
| `IntegracaoUsuarios` | Tela de usuários |
| `IntegracaoHistorico`, `IntegracaoExecucoes`, `IntegracaoExecucaoEtapas`, `IntegracaoArquivos`, `IntegracaoProcessamentos`, `IntegracaoRegistrosErros`, `IntegracaoSaidas` | Registram o que aconteceu. O administrador pode excluir uma execução com seus resultados; o histórico nunca é apagado |

A senha do SFTP não passa pelo painel: grave-a com `integracao segredo REFERENCIA`.

### Cadastro por arquivo YAML

Faz o mesmo que as telas. Publicar um YAML substitui o que foi alterado pelo painel naquele cliente, exceto as
versões de layout, então escolha um dos dois caminhos para cada cliente.

1. Copie [exemplos/cliente_exemplo.yaml](exemplos/cliente_exemplo.yaml) e adapte.
2. Teste com um arquivo real, sem usar o banco:
   `integracao testar cliente.yaml amostra.csv --saida teste.csv`
3. Se a origem for SFTP, grave a senha no cofre do Windows: `integracao segredo REFERENCIA`.
   O cofre é por usuário: execute com a mesma conta do agendador. A alternativa é a variável
   `INTEG_SEGREDO_<REFERENCIA>`.
4. Publique: `integracao publicar cliente.yaml`
5. Confira o acesso: `integracao testar-conexao CODIGO`
6. Crie o usuário do painel: `integracao usuario NOME --perfil OPERADOR`
7. Mantenha dois processos ativos: `integracao agendador` e `integracao painel` (http://127.0.0.1:8080).

O perfil `CONSULTA` vê execuções e erros mascarados. O perfil `OPERADOR` também executa, cancela, reprocessa, testa
arquivos e baixa CSVs. O perfil `ADMINISTRADOR` também altera cadastros e usuários e exclui
clientes e execuções.

### Quando o cliente muda o arquivo

O processamento para com `LAYOUT_INCOMPATIVEL`. No painel, abra o layout e use **Criar nova versão**. No YAML,
acrescente uma nova `versao` com `vigencia_inicio`, mantenha a anterior e publique. Versões publicadas não podem ser alteradas. Depois,
reprocesse o arquivo pelo painel.

Para encerrar um layout, publique uma nova versão com `vigencia_fim`. A versão anterior não volta a valer.

### Situações que pedem uma pessoa

| Situação | O que fazer |
|---|---|
| Arquivo em análise (`LAYOUT_AMBIGUO`) | Reprocessar escolhendo o layout |
| Arquivo duplicado | Nada; se for preciso, reprocessar o original |
| Cópia guardada em `dados` apagada por fora | Deixar o arquivo na origem e executar: a cópia é recuperada. Se o CSV também sumiu e não tinha sido baixado nem importado, ele é refeito; senão, só com **Reprocessar** |
| Reprocessar arquivo já importado ou com CSV baixado | Confirmar a nova carga no painel; o importador pode duplicar títulos |
| Execução com erro de conexão | A próxima agenda tenta de novo; ou "Executar agora" |
| Execução parece parada | Abrir a execução: o quadro no topo diz se ela trabalha, espera ou parou |
| Interromper uma execução | **Cancelar** no painel. Os arquivos que faltaram entram na próxima |
| Apagar uma execução | **Excluir** no painel, se o CSV não foi baixado nem importado. Arquivos ainda na origem serão buscados de novo |
| Apagar um cliente | **Excluir** em Cadastros, digitando o código. Apaga cadastro, layouts, execuções, arquivos, CSVs, regras do batimento, batimentos com a pasta de saída, e histórico; fica só o registro `CLIENTE_EXCLUIDO` em `IntegracaoHistorico` |

### Batimento

Compara a base do cliente com o MAX e gera os arquivos de importação. Use **Batimento** no painel (com o agendador
ligado) ou `integracao batimento CODIGO --data AAAA-MM-DD`.

#### Regras de cada cliente

Ficam em **Cadastros**, no cliente, em **Regras do batimento**. Só o administrador as altera:

- pasta do cliente e nomes dos arquivos: base, MAX, judiciais e acordos;
- arquivo da base e relatório do MAX: qual coluna é qual, separador, codificação e formatos de data e valor;
- listas: colunas de CPF/CNPJ e planilha, aba e regras da blacklist;
- situações em aberto e pagas e tipos cobrados;
- aging: dias para incluir e devolver, ligado ou não em cada um, a data de início e as campanhas da inclusão por
  faixa de dias;
- chave da parcela, que precisa ser igual à do MAX;
- o que gerar (inclusão, contatos, baixa, devolução) e quais listas usar;
- CNPJ do credor e códigos dos arquivos gerados, empreendimentos e limites de segurança;
- linhas da base com problema: o que tira a linha, o que só avisa e o que segura o título no MAX;
- títulos do MAX: situações aceitas, sinais de acordo e o que fazer com o que foge disso;
- uso da blacklist: prioridade, regra desconhecida, idade e planilha de outro dia;
- arquivos gerados: pastas, nomes, formato, colunas, ordem e textos.

**Nenhuma regra de negócio nova fica fixa no código:** ela nasce como parâmetro, com o valor inicial igual ao
comportamento de antes. Uma versão publicada antes do parâmetro segue valendo com esse valor inicial.

Um cliente novo começa por uma cópia do modelo da VIC, que tem os valores do
[guia](docs/VIC_como_fazer_o_batimento_a_mao.pdf), ou das regras de outro cliente; o CNPJ do
credor e os nomes de saída não são copiados. O botão **Alterar** de cada parte abre um rascunho, que não vale
até **Publicar**; a tela mostra o que muda e confere o começo dos últimos arquivos recebidos. Cada publicação é uma
versão, e o batimento registra a que usou. **Sem regras publicadas, o cliente não faz batimento.**

As regras são valores. Um cálculo diferente precisa ser programado em
[batimento](src/integracao_titulos/batimento/) e virar opção em
[parametros.py](src/integracao_titulos/batimento/parametros.py). Ficam no código só as proteções (arquivo cortado ou
corrompido, dia futuro, pasta de outro cliente, valor inválido) e as colunas da base tratada, do MAX tratado e das
inconsistências, que são de conferência e não de importação.

#### Pastas

Os arquivos de cada dia ficam em `input/CODIGO/AAAA-MM-DD/`. Outra **Pasta do cliente**, nas regras, troca o
`input/CODIGO`: ela precisa existir e estar em `INTEG_PASTAS_PERMITIDAS`; a pasta do dia continua dentro dela. O botão **Criar as pastas do dia**, na tela Batimento,
prepara as pastas. Ao atualizar uma instalação em que elas ainda não eram separadas por data, mova o conteúdo de
`input/CODIGO` para a pasta do dia dele. Os nomes abaixo são os da VIC.

| Pasta de `input/CODIGO/AAAA-MM-DD` | O que colocar | Qual arquivo vale |
|---|---|---|
| `vic` | `candiotto.csv` ou o ZIP | O gravado no dia do batimento; de outro dia, só com confirmação |
| `max` | `MaxSmart_dd_mm_aa.csv` ou o ZIP | O que tem a data do dia no nome |
| `judicial` | `ClientesJudiciais_dd_mm_aa.csv` ou o ZIP | O que tem a data do dia no nome |
| `acordos` | CSV com a coluna `CPF_CNPJ` e a data no nome | O do dia. **Sem ele, ou vazio, a devolução não é gerada** |
| `blacklist` | `Blacklist_VIC_AAAA-MM-DD.xlsx` | A de data mais nova no nome. Sem nenhuma na pasta do dia, vale a do dia anterior mais próximo que tiver |

Os nomes vêm das regras e aceitam `*`, como `MaxSmart*`; sem mudar nada, vale qualquer CSV ou ZIP. No ZIP, vale o nome
do próprio ZIP. Se mais de um arquivo do dia servir, eles são lidos como partes da mesma entrada:

- cópias iguais contam uma vez só, como o CSV ao lado do ZIP de onde saiu;
- CSV e ZIP diferentes, mais de 1% das parcelas em dois arquivos, uma parcela com situações diferentes ou um arquivo que não é ou
  pode não ser do dia param o batimento;
- um CSV ou ZIP com nome fora das regras não é usado, e o resultado avisa.

Na blacklist, o `*` não junta: vale a planilha mais nova.

A base da VIC tem cerca de 450 MB: ajuste `INTEG_MAX_ARQUIVO_MB` (por exemplo, `1000`).

A saída fica em `output/CODIGO/AAAA-MM-DD/`. Arquivo sem nenhuma linha não é criado.

| Pasta | Arquivos |
|---|---|
| `vic_tratada`, `max_tratada` | As duas bases depois do tratamento |
| `inconsistencias` | `vic_inconsistencias` e `max_inconsistencias` |
| `inclusao` | `Batimento_VIC_1_extra` e `Batimento_VIC_2_jud` |
| `baixa` | `Baixa_VIC_1_extra` e `Baixa_VIC_2_jud` |
| `devolucao` | `Devolucao_VIC_1_extra` e `Devolucao_VIC_1_extra_inconsistencia_em_aberto` |
| `blacklist` | `Devolucao_Blacklist_VIC` (PADRAO) e `Devolucao_Blacklist_Sem_Baixa_VIC`, extra e judicial |
| `contatos` | `Enriquecimento_VIC` |

O batimento para, sem gravar nada, se faltar ou vier estragado um arquivo obrigatório, se a base ou uma lista for
de outro dia, ou se houver vencimento inválido. A inclusão ou a devolução fica
retida, até ser autorizada, se passar do limite das regras (na VIC, 5% dos títulos abertos, ou base que mudou mais de
1% de um dia para o outro). Refazer um dia guarda a pasta anterior com outro nome.

Depois de importar no MAX, abra o batimento e marque **Já importei** (não pode ser desfeito) ou **Não importei nada**.
Um dia importado, ou com arquivo de importação baixado e sem resposta, só é refeito com a confirmação da tela (na linha
de comando, `--permitir-reimportacao`). A regra **Refazer um dia que já foi baixado ou importado**, nos limites do
cliente, também permite proibir ou liberar. O batimento feito pela linha de comando
também aparece no painel. O sistema não vê os arquivos copiados direto da pasta: nesse caso, informe a importação.

A suspeita de revenda (passo 14 do
guia) continua sendo conferida por uma pessoa.

Dado com problema que não para o batimento, mas aparece nos avisos ou nas inconsistências:

- parcela da base com um campo da chave em branco não gera inclusão nem baixa, e vai para `vic_inconsistencias`;
- parcela da base sem CPF/CNPJ, vencimento ou campo da chave segura o título dela: ele não é devolvido até a correção.
  Se a chave está incompleta, ficam todos os títulos do cliente e do contrato. A blacklist continua valendo;
- linha idêntica a outra na lista do MAX é descartada; repetida com alguma diferença vai para `max_inconsistencias`;
- CPF/CNPJ da base sem os zeros da frente vale como o da blacklist sem baixa;
- o empreendimento é achado mesmo se o nome da empresa vier sem acento; sem empreendimento nas regras, sai o nome da
  empresa.

### Filtrar e ordenar

Painel, Arquivos, Saídas, Cadastros e Usuários têm filtro e ordenação pelas colunas. Os dois valem para todos os
registros do banco e ficam no endereço da página, que pode ser salvo nos favoritos. As telas ficam em
[listagem.py](src/integracao_titulos/web/listagem.py).

## Regras disponíveis

`trim`, `normalizar_espacos`, `maiusculas`, `minusculas`, `somente_digitos`, `documento`, `completar_zeros`,
`substituir`, `mapa`, `data`, `valor`, `cpf_cnpj`, `email`, `dominio`, `tamanho_maximo` e `condicional`.
Os parâmetros estão em [regras.py](src/integracao_titulos/motor/regras.py). Cada regra aceita
`severidade: CRITICA` (rejeita o registro, padrão) ou `AVISO` (registra e mantém o valor).

- Um texto que começa como fórmula de planilha (`=`, `@`) rejeita o registro, porque o CSV pode ser aberto no Excel.
- Em planilhas, `valor` e `data` vêm antes das regras de texto; a configuração é recusada se não vierem.
- Linha com estrutura quebrada é rejeitada, e não descartada, mesmo que pareça atender a um descarte.
- `valor` rejeita casas em excesso; com `excesso_casas: arredondar`, arredonda meio para cima, sem aviso.
- `email` com `varios: primeiro` usa o primeiro endereço válido, sem aviso, e só se todo o campo for de endereços.
- `severidade: LIMPAR` aceita o registro com o campo vazio e gera um aviso.
- ZIP: um arquivo por pacote. O layout é escolhido pelo nome de dentro, e o hash é o do conteúdo.
- `exclusao` (layout): retira os clientes marcados em uma planilha XLSX, como os `SEM BAIXA` da blacklist. Vale a mais
  nova da pasta. Sem uma planilha confiável, nenhum CSV é gerado. Os retirados contam nos descartados.
- `juntar_linhas_partidas`: LF sozinho em arquivo CRLF vira espaço.
- `cpf_cnpj` aceita o CNPJ alfanumérico. Use `documento` antes dela, e não `somente_digitos`, que apagaria as letras.

## Estrutura

| Módulo | Papel |
|---|---|
| `configuracao`, `cadastro`, `modelos` | Esquema do YAML, publicação versionada e tabelas |
| `conectores`, `captura` | Diretório e SFTP; hash, estabilidade e duplicidade |
| `parsers`, `identificacao` | CSV/TXT/XLSX para o modelo intermediário; escolha do layout |
| `motor`, `saida` | Mapeamento, regras, validação, CSV e relatório de rejeições |
| `fila`, `servico`, `processamento` | Agenda, fila no banco, execução e resultado |
| `andamento`, `execucoes` | Etapas e diagnóstico de cada execução; cancelar e excluir |
| `manutencao` | Alterações de cadastro e rascunhos de layout |
| `web`, `cli` | Painel e linha de comando |

## Limitações conhecidas

As pastas permitidas são conferidas pelo caminho escrito. Um atalho de pasta (junção) criado dentro de uma delas por
quem tem acesso ao servidor é seguido.

Com `apos_captura: manter`, um arquivo substituído na origem por outro com o mesmo nome, tamanho e data de
modificação não é percebido. Use `mover` quando o cliente reutiliza nomes: nesse modo o conteúdo é conferido.

## Fora desta versão

E-mail, FTP sem criptografia, API REST, SGBD de origem, XLS, PDF, DOC/DOCX e OCR (etapas 3 e 8); alertas, retenção, antivírus e backup (etapa 9). A criptografia em repouso depende do volume em que
ficam `INTEG_DADOS_DIR` e o banco.

## Testes

```powershell
.venv\Scripts\python -m pytest --cov=integracao_titulos
```

Os testes usam SQLite. O script do SQL Server é gerado dos mesmos modelos, mas **ainda não foi executado em um
SQL Server real**.
#   M C S A - I n t e g a c a o - T i t u l o s 
 
 