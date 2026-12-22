<!-- Editado por: Gemini | Data: 2026-12-19 19:33 -->

# NOTES: análise exploratória (HybridBugRank)

Data da execução: 2026-10-06. Rótulos: **(fato)** medido pelo script citado; **(inferência)**; **(não confirmado)**. Saídas completas em `outputs/NN_*.txt`, geradas por `scripts/NN_*.py`. Reexecução do zero: `scripts/run_all.py` (cerca de 45 s no WSL, 3 a 4 min no Windows; antes era `run_all.sh`, ver `AMBIENTE_WINDOWS.md`).

## Proveniência do dump

- Arquivo: `SQL_BugDatabase_Dump.7z`, 16.033.854 bytes, SHA-256 `ae1f9670e90c71b35090aed9ecf2db021c1385a2e317651a83225414f3d3b19d`.
- (fato) O arquivo veio de um `git clone` do repositório, não de um download avulso. O mtime local é 2026-10-06 13:46; o commit que o adicionou é de 2019-02-09. Data de aquisição registrada: 2026-10-06.
- (fato) O README diz "dataset.zip" e "dataset folder"; o arquivo é `.7z` e contém um único arquivo, `SQL_BugDatabase_Dump.sql` (167.009.039 bytes), sem pasta. Inconsistência registrada.
- Cópia somente leitura em `data/raw/`; extração em `data/interim/` (ambos fora do git).

## Etapa 1 e 2: restauração, schema e identificação de projeto (scripts 01, 02, 03)

**Feito.** Inspecionado o cabeçalho; construído um parser próprio que carrega o dump em SQLite (`data/interim/bugs.sqlite`, tabelas `<banco>__<tabela>`).

- (fato) SGBD exigido: MySQL, `mysqldump 10.13 Distrib 8.0.12`, servidor 8.0.12, plataforma Win64. Engines MyISAM (e InnoDB nas tabelas extras de `eclipse_platform_ui`), `DEFAULT CHARSET=latin1` com colunas de texto declaradas utf8.
- (fato) O dump cria 7 bancos: `tomcat, birt, aspectj, api_descriptions, eclipse_platform_ui, jdt, swt`. São 35 tabelas ao todo (listadas em `outputs/02_schema.txt`).
- (fato) Validação do parser: toda tupla INSERT tem o número de colunas do CREATE TABLE e nenhum byte ficou sem consumir; o `AUTO_INCREMENT` do dump bate com as contagens (ex.: JDT `bug_commit` 10.494 linhas contra `AUTO_INCREMENT=10495`). Limite: não foi feita comparação com uma restauração real em MySQL (não confirmado que valores de campos, como strings com escapes raros, sejam idênticos).
- (fato) Schema de `bug_commit`: as 16 colunas, tipos e ordem do README conferem nos quatro projetos. Nenhuma divergência. Não há coluna de data de resolução nem de atribuição.
- (fato) Além de `bug_commit`, cada projeto tem `bug_and_files` (1 linha por bug, com texto stemizado, `commit`, `files`, timestamps em float, sem assignee/author/importance/log) e `file_history`. `eclipse_platform_ui` tem ainda `appcommits`, `commitfilechanges`, `migrationmapping` (vazia), `repositories`, `validationtype`. `api_descriptions` tem descrições de API por projeto.
- (fato) Identificação do projeto: **pelo banco**, não por coluna. `bug_commit` não tem coluna de projeto. `product` não separa: o produto majoritário cobre 98,6% (BIRT), 85,8% (UI, "Platform"), 93,9% (JDT) e 99,1% (SWT, "Platform") dos bugs, e há de 11 a 27 valores de `product` por projeto.
- (fato) Alguns `bug_id` aparecem em mais de um banco (74 entre UI e JDT, 43 UI e SWT, 25 JDT e SWT, 2 BIRT com JDT e SWT). A chave do bug deve ser (projeto, `bug_id`).

**Contagens (script 03).**

| Projeto | linhas bug_commit | bugs distintos bug_commit | bugs `bug_and_files` | Alkhazi | DevRanker |
|---|---|---|---|---|---|
| BIRT | 8.913 | 6.820 | 4.178 | 4.952 | 4.178 |
| Eclipse UI | 13.090 | 9.424 | 6.495 | 6.670 | 6.495 |
| JDT | 10.494 | 8.620 | 6.274 | 6.528 | 6.274 |
| SWT | 8.565 | 5.917 | 4.151 | 4.266 | 4.151 |
| Total | 41.062 | 30.781 | 21.098 | 22.416 | 21.098 |

- (fato) `bug_and_files` tem exatamente os valores de DevRanker por projeto (21.098 no total) e é subconjunto de `bug_commit` (todos os bug_id estão contidos). Não reproduz os valores de Alkhazi.
- (fato) `bug_commit` tem 30.781 bugs distintos (1,22 a 1,45 linhas por bug; máximo 142 linhas em um bug). Há pares (bug_id, commit) repetidos (359 em BIRT, 5 UI, 6 JDT, 13 SWT), sempre com `files` idênticos.
- (inferência) A origem dos 21.098 de DevRanker parece ser `bug_and_files`; o critério de filtro que gerou `bug_and_files` a partir de `bug_commit` não está no dump.
- (não confirmado) A causa da diferença 22.416 vs 21.098. O único filtro testado (status com FIXED, 29.383 bugs) não explica; falta o critério de Alkhazi (INVALID, desenvolvedores ativos).
- Muda para o desenho: a população-base (30.781 em `bug_commit` ou 21.098 em `bug_and_files`) precisa ser decidida.

## Etapa 3: status (script 04)

- (fato) Em `bug_commit` (bugs distintos): 29.383 com resolução FIXED (RESOLVED, VERIFIED ou CLOSED), 574 com outra resolução (WONTFIX 242, WORKSFORME 203, INVALID 122, NOT_ECLIPSE 7), 545 abertos (NEW 345, ASSIGNED 120, REOPENED 80) e 279 com status vazio. O status é consistente por bug.
- (fato) A hipótese "só bugs fechados" é refutada para `bug_commit`. Em `bug_and_files` só há `fixed` e `wontfix` (21.098: 20.934 fixed, 164 wontfix).
- (fato) Nenhuma linha de `bug_commit` tem `commit` vazio.
- (inferência) Bugs atribuídos que nunca tiveram commit não estão no dump e o workload seria subestimado (limitação 2). (não confirmado) magnitude: o dump não traz essa população.

## Etapa 4: `importance` (script 05)

- (fato) 100% dos 30.781 bugs seguem `P<1-5> <severidade>` (regex `^P([1-5]) (blocker|critical|major|normal|minor|trivial|enhancement)$`). Zero nulos, vazios ou fora do padrão. Separação por parsing sem perda. O valor é constante por bug.
- (fato) Distribuição concentrada: P3 representa 81% a 93% e "normal" 69% a 73% dos bugs por projeto. "enhancement" ocupa a posição de severidade.
- (não confirmado) Se o valor é o inicial ou o final: o dump não tem histórico.
- Muda para o desenho: os dois scores do Ramo B são viáveis em termos de dado; a baixa variância é um risco a medir depois.

## Etapa 5: rótulo do desenvolvedor (script 06)

- (fato) `assignee == author` (string exata), nível linha: BIRT 32,2%, UI 61,8%, JDT 65,6%, SWT 81,1%.
- (fato) Nível bug, entre bugs com assignee não genérico, o assignee é um dos authors do bug em 34,1% (BIRT), 71,6% (UI), 77,0% (JDT), 88,0% (SWT).
- (fato) Os identificadores têm formatos distintos: BIRT tem 46 de 74 authors sem espaço (parecem logins) e 47 authors que nunca aparecem como assignee. A igualdade de strings subestima a concordância real.
- (fato) Contas genéricas (regex `inbox|triaged|^birt-`, heurística minha, não validada): 224 bugs em BIRT, 845 UI, 1.153 JDT, 183 SWT (3,1% a 13,4%). Mais frequentes: `Project Inbox` e `Platform UI Triaged` (UI), `JDT-UI-Inbox` e `JDT-Text-Inbox` (JDT), `Platform-SWT-Inbox` (SWT). Listas em `outputs/06_label.txt`.
- (não confirmado) Se `author` é quem corrigiu e o mapeamento login para nome.
- Muda para o desenho: a escolha do rótulo depende de resolver identidades (DECISIONS 2 e 10).

## Etapa 6: período (script 07)

- (fato) `report_time` vai de 2001-10-10 (UI, JDT) e 2005-06-14 (BIRT) até 2014-01-17. O maior `commit_time` é 2014-01-17.
- (fato) Volume por ano: BIRT concentra 2005 a 2009 (6.359 de 6.820 bugs); UI e SWT são mais uniformes; JDT é decrescente após 2005. O 80º percentil de `report_time` cai em 2009-03 (BIRT), 2010-03 (UI), 2007-11 (JDT), 2009-05 (SWT).
- (inferência) Dados com 12 anos de idade em relação a 2026: ameaça de validade externa. Fuso de origem de `report_time` e `commit_time` não confirmado.

## Etapa 7: desenvolvedores (script 08)

- (fato) Desenvolvedores distintos (assignee / author): BIRT 148 / 74, UI 180 / 143, JDT 163 / 55, SWT 109 / 42. O assignee inclui contas genéricas (sem elas: 126, 155, 139, 91).
- (fato) Cauda longa: a mediana de bugs por assignee é 2 a 4; 80 a 100 assignees por projeto têm até 5 bugs. Top 10 assignees cobrem 43% (BIRT), 64% (UI), 78% (JDT), 85% (SWT) dos bugs.
- (fato) Desenvolvedores que só aparecem após o corte de 80%: 12 a 33 por projeto (assignee) e 14 a 65 (author). Itens pós-corte de desenvolvedores nunca vistos: 1,2% a 6,3% (assignee) e 2,9% a 10,0% (author).
- (inferência) SWT e JDT têm poucos authors (42 e 55), o que é consistente com a literatura citada no CLAUDE.md e deve ser declarado como limitação.

## Etapa 8: intervalo report-commit (script 09)

- (fato) Mediana por bug (primeiro commit) de 4,7 dias (BIRT), 6,9 (UI), 6,2 (JDT), 9,2 (SWT); q95 de 148 a 649 dias; máximos de 1.900 a 4.138 dias.
- (fato) Negativos: 8 (BIRT), 62 (UI), 42 (JDT), 43 (SWT) bugs por primeiro commit (0,1% a 0,7%); mínimo de -3.437 dias; a maioria é de magnitude muito pequena. Entre 405 e 1.218 bugs por projeto têm intervalo < 1 hora.
- (não confirmado) Causa dos negativos (fuso, commit anterior ao bug, vínculo errado).
- Confirma a limitação 1: não há data de resolução ou de atribuição; o intervalo é o único proxy e mistura fila, correção e atraso até o commit.

## Etapa 9: vazamento temporal (script 10)

Corte 80/10/10 por `report_time`, todos os bugs de teste (sem amostragem, logo sem semente).

- (fato) De 85% a 100% dos bugs de teste têm ao menos um bug de treino com commit posterior ao seu `report_time`. Em média, de 6 a 41 bugs por bug de teste (0,2% a 0,6% do treino). Para o primeiro bug de teste: 20 a 92 bugs de treino com primeiro commit posterior.
- (inferência) O vazamento existe e é pequeno em magnitude porque o commit costuma vir poucos dias após o report. Não medido: o efeito nas métricas do Ramo B.

## Etapa 10: texto (script 11)

- (fato) Nenhum nulo SQL; `summary` nunca vazio; `description` vazia em 26,3% (BIRT), 19,9% (UI), 15,1% (JDT), 22,1% (SWT) dos bugs.
- (fato) Mediana de palavras: summary 10 a 12; description 41 a 51 (q90 de 136 a 176; q99 de 301 a 594). Descrições com mais de 300 palavras: 1,0% a 3,4%.
- (fato, heurística não validada) stack trace (2 ou mais linhas `at ...(Arquivo.java:N)`) em 5,6% (SWT) a 11,2% (JDT) das descrições; classe Exception/Error em 5,3% a 10,9%.
- (fato) 31 a 86 descrições por projeto têm caracteres não ASCII. (não confirmado) se houve perda de acentos na exportação original (colunas utf8 em tabelas com DEFAULT CHARSET latin1).
- (não confirmado) Razão entre tokens WordPiece e palavras.

## Etapa 11: mensagens de commit (script 12)

- (fato) `log` preenchido em 100% das linhas e dos bugs nos quatro projetos (41.062 linhas); `files` preenchido em 99,9% a 100%. Mediana de 7 a 13 palavras por mensagem.
- Nada implementado. (não confirmado) O que φ19 a φ22 exigem.

## Etapa 12: D8, inspeção de `ExtractedFeatures.zip` e `SVMrank_Models.zip` (script 13)

Aquisição: ambos vieram do `git clone` (mtime 2026-10-06; commits de 2019). SHA-256 `ExtractedFeatures.zip` = `729430abeea966c455529d52cd5b6ff20f5ccc755c1bcd93621170837f21421a` (21.161.853 bytes); `SVMrank_Models.zip` = `9f42557c94c52149f513a70bbcbac6d5700385e6e60b15e6e4ad006d1285e737` (23.993.991 bytes). Extraídos em `data/interim/zips/` (fora do git). Não foi treinado nem avaliado nenhum modelo.

**Conteúdo (fato).**
- `ExtractedFeatures`: 6 CSV sem cabeçalho (`OurNewApproach` e `PreviousApproach`, `Fold1..3`), todos com 171.536 linhas. Colunas por linha: 3 identificadores, 18 features (14 em `PreviousApproach`) e uma coluna final em {0,1}. Leitura do layout como qid, bug_id, nome do desenvolvedor e rótulo é inferência minha (não há documentação nem cabeçalho). As 14 features de `PreviousApproach` são idênticas às 14 primeiras de `OurNewApproach`, e o rótulo também.
- Estrutura: 1.208 queries por fold, 142 candidatos por query (171.536 = 1.208 x 142), 890 `bug_id` distintos. Faixas de qid: 1 a 1378 (fold 1), 1379 a 2714 (fold 2), 2715 a 3986 (fold 3), com lacunas. A sequência de `bug_id` por query é idêntica nos três folds. 96,9% dos bugs têm tantas queries quanto linhas em `bug_commit` (inferência: uma query por par bug-commit).
- `SVMrank_Models`: os 6 `.dat` de entrada (mesmas linhas e qid dos CSV, rank 1 ou 2, nome do desenvolvedor como comentário) e 4 modelos SVM-light V6.20 (`TrainedOnFold2` e `TrainedOnFold3`, nas duas abordagens), todos com kernel linear, índice máximo de feature 19 (nova) e 15 (anterior). Não há modelo treinado no fold 1. Não confirmado: o significado de "training documents" (48 a 54), muito menor que 1.208 queries.
- Ordem das queries: decrescente pelo último `commit_time` do bug no dump (fato, fold 1).

**Mapeamento para o dump (fato).**
- Os 890 bugs existem todos em `eclipse_platform_ui.bug_commit` (890 de 9.424, 9,4%); 622 estão em `bug_and_files`. Os outros três projetos têm no máximo coincidências de `bug_id` (3 JDT, 8 SWT, 0 BIRT; 10 ids ambíguos entre projetos). Os CSV cobrem só Eclipse UI.
- Os 142 candidatos são quase o conjunto de `author` de UI no dump (139 dos 143 authors); só 55 coincidem com algum `assignee` (de 180).
- Fold 1: o desenvolvedor positivo é um dos `author` do bug no dump em 1.196 de 1.196 queries com positivo (100%); é igual ao `assignee` em 823 (68,8%). 12 queries do fold 1 não têm positivo. Inferência: o rótulo usado é `author` do commit, e as 12 queries sem positivo têm o autor fora dos candidatos.
- Folds 2 e 3: a sequência de `bug_id` é a mesma do fold 1, mas o positivo está entre os `author` do bug no dump em apenas 145 de 1.208 (12,0%) e 159 de 1.208 (13,2%). Os positivos se concentram em 21 e 18 desenvolvedores (um deles com 40%), contra 91 no fold 1 (maior com 22,4%). Testei deslocamentos de posição de -2 a +2 e o casamento não melhora (fora do script, exploração descartável).
- Linhas com as 18 features todas zero: 36,6% (fold 1), 58,5% (fold 2) e 60,4% (fold 3).

**Leitura (rotulada).**
- (inferência) Os folds 2 e 3 não são alinháveis ao dump pela coluna `bug_id` (talvez a coluna tenha sido copiada do fold 1 na exportação). Não confirmado; seria preciso o código de geração ou os autores.
- (fato) Os CSV têm 18 features, não 22. (inferência) Logo φ19 a φ22 (mensagens de commit) não estão nos arquivos liberados; o que as features 15 a 18 são não está confirmado.
- Condição do CLAUDE.md para o teste de sanidade: "as linhas mapearem para `bug_id` e o split ser recuperável". Mapeamento: sim para o fold 1 (Eclipse UI), não para os folds 2 e 3. Split recuperável: **não**; não há definição de quais bugs pertencem a cada fold, nem a data de corte, e os folds 2 e 3 contradizem o dump. Por isso **o teste de sanidade não foi tentado** (treino e avaliação estão fora do escopo da fase de qualquer forma).
- Muda para o desenho: uma comparação numérica com os resultados do ICPC 2019 não é viável a partir destes arquivos. O fold 1 serve apenas como corroboração independente de que `author` é o rótulo de Alkhazi, restrita a Eclipse UI.

## Etapa 13: verificação do SQLite contra uma restauração real em MySQL (script 14)

- (fato) Docker ficou disponível em 2026-10-13. Imagem `mysql:8.0.12` (digest `sha256:8fdc47e9ccb8112a62148032ae70484e3453b628ab6fe02bccf159e2966b750e`), contêiner `bugdump-mysql` (porta 127.0.0.1:33306, `--character-set-server=latin1`, dump montado somente leitura). O contêiner `jellyfin` que já existia não foi tocado.
- (fato) Comando: `mysql -uroot < /dump/SQL_BugDatabase_Dump.sql`. Restauração concluída sem nenhum erro em cerca de 76 s.
- (fato) `14_verify_mysql.py`: para cada uma das 35 tabelas, contagem de linhas e SHA-256 do conteúdo (hash por linha, ordenado) no MySQL real e no SQLite. Resultado: **35 de 35 tabelas idênticas**, 0 divergentes. Detalhe por tabela em `outputs/14_verify_mysql.txt`.
- Limites da comparação (fato): floats comparados com 6 casas decimais; datetimes comparados como texto `YYYY-MM-DD HH:MM:SS`; leitura via conexão utf8mb4. A identidade vale entre o que o MySQL guardou e o que o meu parser leu; não diz nada sobre perdas anteriores ao dump.
- (não confirmado) Se houve perda de acentos na exportação original (colunas utf8 em tabelas com DEFAULT CHARSET latin1). Tanto o MySQL quanto o parser leram os mesmos caracteres, então a perda, se existe, está no próprio arquivo.
- Muda para o desenho: as análises 02 a 13 feitas sobre o SQLite valem para o MySQL; nenhum número precisa ser refeito. O script 14 não está em `run_all.sh` porque exige o contêiner ativo. Dependência instalada: `pymysql`.
- Operação: contêiner parado ao final (`docker stop bugdump-mysql`); para reusar, `docker start bugdump-mysql` (os dados ficam no contêiner). Senha de root `local_only_pw` é local, exposta só em 127.0.0.1.

**Segunda verificação, independente desta.** Existe no repositório um par `scripts/01b_verify_mysql.py` e `outputs/01b_verify_mysql.txt` que não foi produzido nesta sessão (mtime 2026-10-14 00:43 e 00:46). (fato, por inspeção dos arquivos e de `docker ps`) Ele compara o mesmo SQLite com um contêiner distinto, `bugtriage-mysql`, imagem `mysql:8.0`, e sua saída declara servidor 8.0.46. O método também difere: MD5 por linha via `docker exec mysql`, comparando multiconjuntos de hashes e **excluindo as colunas float/double** (duas por tabela `bug_and_files`), o que permite contar linhas divergentes em vez de só comparar um hash agregado. A saída reporta 35 de 35 tabelas com hashes idênticos e 0 linhas divergentes no total.

(fato) Não executei esse script; o que afirmo acima vem da leitura do código e da saída gravada. (inferência) As duas verificações são independentes em servidor (8.0.12 e 8.0.46), em método (SHA-256 agregado com floats a 6 casas, e MD5 por linha sem floats) e em contêiner, e chegam à mesma conclusão, o que é uma corroboração mais forte do que qualquer uma isolada. A cobertura é complementar: o script 14 compara as colunas float e o 01b conta as linhas divergentes.

(pendência) Há colisões de numeração a resolver, todas decisão do pesquisador. Primeira: `01b_verify_mysql` e `14_verify_mysql` cumprem a mesma finalidade, e `01b` não entra em `run_all.sh` porque não casa com os globs `0[2-9]_*.py` nem `1[0-3]_*.py`. Segunda: existe `scripts/14_alkhazi_filter.py` (mtime 2026-10-14 00:46), que disputa o número 14 com `14_verify_mysql.py`. (fato) Esse script faz uma busca em grade de filtros sobre `bug_commit` para tentar reproduzir os tamanhos de Alkhazi (D9) e **não possui saída em `outputs/`**, ou seja, não foi executado. Não o executei, para não gerar evidência sobre uma decisão aberta a partir de um script cuja versão final não me foi confirmada.

## Etapa 14: infraestrutura de registro para a dissertação (2026-10-14)

**Feito.** Configurada a captura automática do que é feito no projeto e um agente que a transforma em material de escrita. Nenhuma análise nova; nenhum número desta etapa.

Componentes:

- `scripts/registro_sessao.sh`: captura bruta e mecânica, sem julgamento. Nos hooks `SessionStart` e `SessionEnd` de `.claude/settings.json`, grava em `registro/sessoes.log` (append-only) o intervalo de HEAD, os commits novos, os arquivos tocados desde o início da sessão e o `git status` final. Testado por pipe com JSON sintético; sai sempre com 0 para nunca interromper a sessão.
- `.claude/agents/registro-dissertacao.md`: agente que lê o log bruto, o git e as saídas de `outputs/`, e escreve em `NOTES.md`, `DECISIONS.md` e `dissertacao/`. A definição herda as regras do CLAUDE.md: rotular fato, inferência e não confirmado; não decidir método; não inventar; não gravar nomes de desenvolvedores; não fazer commit.
- `.claude/commands/registro.md`: comando `/registro` para invocar o agente.
- `dissertacao/`: material agrupado por seção da dissertação (`metodologia.md`, `resultados.md`, `ameacas_validade.md`, `caminhos_descartados.md`, `proveniencia.md`), semeado nesta etapa com as etapas 1 a 13 reorganizadas. `NOTES.md` segue cronológico e `dissertacao/` é por seção, então um mesmo fato aparece nos dois com recortes diferentes; os números devem coincidir.

**Decisões do pesquisador registradas nesta etapa** (respostas às alternativas apresentadas): manter `NOTES.md` e `DECISIONS.md` como registro primário e acrescentar material por seção; captura automática por hook com curadoria sob demanda; registrar também os caminhos descartados, em seção separada.

**Itens novos em `dissertacao/caminhos_descartados.md`**: além das hipóteses refutadas já em `NOTES.md`, ficaram registrados os erros do executor corrigidos no caminho (C7 a C9), entre eles a afirmação errada de que o dump era ASCII puro.

**Pendência operacional**: hooks e definições de agente são carregados no início da sessão, e `.claude/` não existia quando esta sessão começou. A captura automática e o `/registro` passam a valer **na próxima sessão**. Nada a fazer além de reiniciar.

**Não confirmado**: o comportamento do hook `SessionEnd` em encerramentos abruptos (queda do terminal, `kill`). O pipe-test cobre a invocação normal.

## Etapa 13: decisões do pesquisador, restauração em MySQL real e D9 (2026-10-14; scripts 01b e 14)

- Decisões registradas em `DECISIONS.md`: D1 (MySQL real), D2 (author), D4 (primeiro commit), D6 (report_time com corte por commit_time no Ramo B), D10 (`bug_commit` com FIXED), D13 (todos os authors positivos).
- (fato) Restauração em MySQL 8.0.46 (Docker, container `bugtriage-mysql`): dump carregado sem erros em cerca de 33 s. Comparação com o SQLite (`01b_verify_mysql`): 35 de 35 tabelas idênticas em contagem e em hash MD5 de linha, exceto as colunas float (`report_timestamp`, `commit_timestamp` em `bug_and_files`), não comparadas. Imagem `mysql:8.0` baixada (rede usada só para isso); o container permanece ativo e sem porta publicada.
- (fato) D9, `14_alkhazi_filter`: nenhuma das 608 configurações testadas reproduz os tamanhos de Alkhazi (nem um único projeto). A causa continua não confirmada.
- (fato) Consequência da D10: a base passa a ter 29.383 bugs (BIRT 6.658, UI 8.854, JDT 8.277, SWT 5.594), 8.285 a mais que a referência DevRanker (21.098) e 6.967 a mais que Alkhazi (22.416). A comparação de tamanho com a literatura deve ser feita com essa ressalva.

## Etapa 15: dados pessoais, amostras e visualizador (2026-10-16; scripts 15, 16, 17)

- (fato) `15_pii_scan`: 4.012 nomes distintos nas colunas `reporter`, `assignee` e `author` (3.965 não genéricos); a maioria é de `reporter` (686 a 1.499 por projeto), isto é, usuários que abriram bugs, não só desenvolvedores. E-mails em `summary` e `description`: 0. Em `log`: 8 linhas (3 UI, 4 JDT, 1 SWT). Nomes completos de desenvolvedores conhecidos aparecem em 0,6% das descrições (174 de 30.781) e em 1,0% dos logs (422 de 41.062); 15 logs têm Signed-off-by/Contributed by/Reviewed-by. Limite: só se detectam nomes completos já conhecidos, não nomes parciais nem de terceiros.
- (fato) `16_make_samples`: amostras em `data/samples/` (semente 42): 50 bugs por projeto com todas as linhas bug-commit (278 linhas), 136 linhas de `bug_and_files` (dos 200 bugs, 136 existem nessa tabela), e 20 queries do fold 1 de cada abordagem de features (2.840 linhas, só fold 1 por causa de D8). Nomes trocados por `dev_<8 hex>` (HMAC-SHA256, chave em `data/interim/pseudonym.key`, fora do git, sem colisões); contas genéricas ficam legíveis; colunas `*_stemmed` omitidas. Verificação por busca exata: 0 nomes reais restantes nos 4 CSV. Tamanho total cerca de 1,2 MB.
- (fato) Isto é pseudonimização, não anonimização: `bug_id`, hash do commit e datas são públicos e permitem reidentificar pelo Bugzilla e pelo GitHub.
- (fato) `17_build_viewer`: gera `data/samples/visualizador.html` (1,7 MB, offline), com uma aba por saída de `outputs/` e as quatro amostras com busca, filtro, ordenação e paginação. Conferido: 0 nomes completos reais e só endereços de caixas genéricas no HTML; sintaxe do JavaScript checada com `node --check`. Não testado em navegador por mim.
- Correção operacional: `run_all.sh` incluía `14_verify_mysql.py` pelo glob, o que falharia sem o contêiner; agora ignora `*verify_mysql*` e roda até o script 17.

## Etapa 16: análise exploratória consolidada na base decidida (2026-10-23; script 18)

- (fato) `18_eda_base.py` recalcula os descritivos sobre a base das decisões D10 (FIXED, chave (projeto, `bug_id`)), D2/D13 (author, todos positivos) e D4/D6: base de 29.383 bugs e 30.572 pares bug-author; distribuição do rótulo; cold-start sob 80/10/10 por `report_time` (bugs de teste sem nenhum author no treino: BIRT 6,3%, UI 19,8%, JDT 3,6%, SWT 12,0%); pool de authors ativos nos 365 dias anteriores (mediana 26, 36, 8, 13); deriva temporal; tempo até o primeiro commit; variação de prioridade, severidade e tempo entre authors; pureza do componente em relação ao author (em amostra, otimista); texto.
- (fato) Achado novo: 100% dos `summary` começam com "Bug <n> – " e `<n>` é o próprio `bug_id`. Descrição não contém o id. (inferência) Entra como feature textual e proxy do tempo se não for removido; os comprimentos de texto de 11_text incluem esse prefixo (3 palavras), os de 18 não.
- `outputs/analise_exploratoria.md`: documento único e autocontido (17 KB, sem nomes de desenvolvedores) com contexto, decisões, números e perguntas em aberto, para anexar a um Claude Project. Não decide método.
- `run_all.sh` passa a rodar até o script 18.
- `outputs/analise_exploratoria_short.md`: versão enxuta (cerca de 6 KB), folha de consulta do que a base permite, distinguindo campos conhecidos no report de campos só do histórico (`assignee`, `status`, `commit`, `commit_time`, `log`, `files` vêm da atribuição final e do commit de correção). Mesmos números de `analise_exploratoria.md`, sem as seções de proveniência e decisões.

## Etapa 17: recálculo de período, desenvolvedores e texto na população FIXED, e tabela da Seção 3.8 (scripts 19 a 22; scripts editados em 2026-11-23, registro em 2026-12-09)

**Feito.** Os descritivos de 07_period, 08_developers e 11_text tinham sido calculados sobre as 30.781 bugs brutos de `bug_commit`. Como a D10 fixou a base em resolução FIXED (29.383 bugs), foram criados `19_period_fixed.py`, `20_developers_fixed.py` e `21_text_fixed.py` (mesmos cálculos, sobre a população FIXED) e `22_table_38_fixed.py` (tabela consolidada para a Seção 3.8 da dissertação). Os quatro scripts estavam sem versionar e as saídas `outputs/19..22_*.txt` também. `run_all.sh` passou a rodar 02..22 (glob `0[2-9]_*.py 1[0-9]_*.py 2[0-2]_*.py`). O arquivo `qq` na raiz é um `git log` colado, sem relação com a análise, e foi ignorado.

**Situação do log bruto.** `registro/sessoes.log` só tem a entrada da sessão de 2026-10-14; não há entrada das sessões posteriores. Esta etapa foi reconstruída a partir do `git status`, das datas de edição dos scripts e das saídas, não de captura de hook.

**Conferência.** (fato) Reexecutei os quatro scripts nesta sessão de registro e comparei com `cmp` as saídas com as cópias anteriores: idênticas byte a byte nos quatro casos. (fato, 22) Pares bug-author: 6.954 (BIRT), 9.220 (UI), 8.525 (JDT), 5.873 (SWT), total 30.572, igual ao `18_eda_base`.

**Auditoria do filtro FIXED (19 e 22).**

| Projeto | Linhas brutas | Bugs brutos | Linhas FIXED | Bugs FIXED | Bugs removidos | Retidos |
|---|---|---|---|---|---|---|
| BIRT | 8.913 | 6.820 | 8.713 | 6.658 | 162 | 97,62% |
| Eclipse UI | 13.090 | 9.424 | 12.079 | 8.854 | 570 | 93,95% |
| JDT | 10.494 | 8.620 | 10.075 | 8.277 | 343 | 96,02% |
| SWT | 8.565 | 5.917 | 8.058 | 5.594 | 323 | 94,54% |
| Total | 41.062 | 30.781 | 38.925 | 29.383 | 1.398 | 95,46% |

**Período (19).**
- (fato) Na população FIXED o `report_time` mínimo não muda (2001-10-10 UI e JDT; 2005-06-14 BIRT; 2002-02-19 SWT). O `report_time` máximo de UI cai de 2014-01-17 (bruto, 07) para 2014-01-06; os de JDT e BIRT não mudam; o de SWT fica no mesmo dia (2014-01-17) com horário anterior. O maior `commit_time` é 2014-01-17 14:21:51 (SWT).
- (fato) BIRT concentra 6.216 dos 6.658 bugs FIXED (93,4%) entre 2005 e 2009 por `report_time`. O ano 2014 tem 9 bugs FIXED no total (UI 1, JDT 1, SWT 7).
- (fato) 80º percentil de `report_time`: 2009-03-18 (BIRT), 2010-03-10 (UI), 2007-11-29 (JDT), 2009-05-24 (SWT). No bruto (07) eram 2009-03-18, 2010-03-23, 2007-11-26 e 2009-05-20: diferenças de 0 a 13 dias, sem mudar o mês.
- (não confirmado) Fuso de origem de `report_time` e `commit_time` (DATETIME sem fuso).

**Desenvolvedores (20).** Corte de 80% de `report_time` por projeto, sobre bugs FIXED. As contagens de authors são **provisórias até a D11** (identidades heterogêneas podem inflar o número).
- (fato) Authors distintos, bruto (08) para FIXED (20): BIRT 74 para 74, UI 143 para 138, JDT 55 para 53, SWT 42 para 41. Assignees: 148 para 132, 180 para 168, 163 para 148, 109 para 97.
- (fato) Mediana de bugs por author (pares bug-author) em FIXED: 25,5 (BIRT), 3 (UI), 2 (JDT), 12 (SWT); no bruto SWT era 10. Máximo por author: 727, 1.704, 1.951, 1.346. Os 10 maiores authors cobrem 60,6%, 72,6%, 92,7%, 90,3% dos pares.
- (fato) Authors só após o corte: 15, 64, 25, 13 (bruto: 15, 65, 27, 14). Itens pós-corte de author não visto: 3,8%, 11,4%, 2,8%, 6,9% (bruto: 3,7%, 10,0%, 2,9%, 6,8%). UI é o único projeto em que a fração sobe mais de um ponto percentual.
- (fato) Authors com ao menos 10 bugs: 47, 44, 22, 21; com ao menos 100: 21, 19, 12, 11.
- (fato) Assignee excluindo contas genéricas (regex de 06): 117, 146, 134, 86 distintos; 1.871 bugs removidos (bruto: 2.405 em 08).
- (fato) Soma dos authors distintos por projeto: 306; união por string idêntica entre os quatro projetos: 284 (22 strings repetidas entre projetos). (inferência) Podem ser a mesma pessoa em mais de um projeto ou homônimos de login; não resolvido (D11).

**Texto (21).**
- (fato) Na população FIXED: 0 nulos SQL, 0 bugs com `summary` ou `description` diferentes entre suas linhas, 0 `summary` vazios, 0 bugs com ambos vazios. `description` vazia: 1.758 (26,4%) BIRT, 1.756 (19,8%) UI, 1.245 (15,0%) JDT, 1.243 (22,2%) SWT; total 6.002 (20,427%).
- (fato) Medianas de palavras em `description`: 46, 40, 48, 51; q90: 136, 148, 153, 174; q99: 298, 418, 356, 588. Mais de 300 palavras: 1,0%, 2,0%, 1,8%, 3,3%. Stack trace (heurística de 11): 6,1%, 9,8%, 11,2%, 5,6%. Exception/Error: 8,5%, 9,3%, 10,8%, 5,2%. Descrições com não ASCII: 84, 27, 39, 50.
- (fato) O comprimento de `summary` inclui o prefixo `Bug <id> - ` (igual a 11; em 18 é medido sem o prefixo).

**Tabela da Seção 3.8 (22).** Consolida, por projeto: bugs FIXED, authors (provisório), mediana e máximo de bugs por author, período de `report_time`, último commit, `summary` vazio e `description` vazia. (fato) Períodos de `report_time` por projeto: BIRT 2005-06-14 a 2013-12-06, UI 2001-10-10 a 2014-01-06, JDT 2001-10-10 a 2014-01-03, SWT 2002-02-19 a 2014-01-17; último commit 2013-12-19, 2014-01-17, 2014-01-14, 2014-01-17. A linha consolidada traz mediana 5 e máximo 1.951 sobre os pares (projeto, author). (inferência, leitura do código de 22) Essa mediana consolidada é calculada sobre os pares (projeto, author), não sobre bugs.

**O que muda para o desenho.**
- (inferência) Os números do Capítulo de Dados que ainda citem 07, 08 ou 11 devem passar a citar 19, 20, 21 e 22, porque a base decidida (D10) é a FIXED. As diferenças são pequenas na maioria das células, mas não nulas (por exemplo, SWT: mediana de bugs por author de 10 para 12; UI: itens pós-corte de author não visto de 10,0% para 11,4%).
- (não confirmado) A tabela só será definitiva quando a D11 fechar, pois depende da contagem de authors.
- Não há decisão nova de método. D2, D10, D11 e a nota do `run_all.sh` não mudaram de status.

## Itens que precisam do pesquisador

Ver `DECISIONS.md`. Pendências desta etapa: população-base, resolução de identidades, tratamento de contas genéricas e de bugs não fechados, e teste de sanidade com os arquivos de features (D8 inspecionado e encerrado; ver Etapa 12).

## Observações operacionais

- `outputs/` contém só contagens agregadas. Nenhum nome de desenvolvedor aparece; a lista de contas genéricas contém endereços de caixas de componente (ex.: `Birt-Data-inbox@eclipse.org`), que não são pessoais.
- Dependências instaladas (rede só para isso): `py7zr`, `pandas` (`2.2.3`), `numpy` (`2.2.4`), `scikit-learn` (`1.10.0`), `scipy` (`1.18.1`), `nltk` (`3.10.4` + `stopwords` em `.venv/nltk_data`), `pyarrow` (`26.0.1`) em `.venv/`.

## Etapa 23 e 24 (concluída): preparação experimental (D11 e E3.01)

**Feito.**
- Criado `PLAN.md` com o protocolo consolidado da fase experimental (`DECISIONS.md` D1 a D18) e atualizado `CLAUDE.md` para apontar o `PLAN.md` após o encerramento da fase exploratória (`01_` a `22_`).
- **D11 fechada e executada (`scripts/23_d11_identities_gem.py`):** gerados `28` pares candidatos (`BIRT 18`, `Eclipse UI 4`, `JDT 1`, `SWT 5`) em `data/interim/d11_proposals.csv`. Após revisão e aprovação pelo pesquisador em `2026-12-15` (`15` fusões aprovadas: `BIRT 7`, `Eclipse UI 4`, `JDT 1`, `SWT 3`; `13` pares rejeitados), `--apply` reduziu `306` strings brutas de `author` para `291` `canonical_author` (`BIRT 67`, `Eclipse UI 134`, `JDT 52`, `SWT 38`) e gravou `data/interim/d11_author_map.csv` e `outputs/23_d11_identities_applied_gem.txt` (`0` nomes reais completos).
- **E3.01 definitiva concluída (`scripts/24_e301_build_base_gem.py`):** gerados `data/interim/e301_base.sqlite`, `data/interim/e301_splits.csv` e `outputs/24_e301_build_base_gem.txt` (`0` PII). Contagens medidas: `29.383` bugs `FIXED` (`BIRT 6.658`, `Eclipse UI 8.854`, `JDT 8.277`, `SWT 5.594`), `38.541` commits deduplicados (`0` conflitos de `canonical_author` ou `commit_time`), `30.569` positivos em `bug_authors` (`BIRT 6.954`, `Eclipse UI 9.220`, `JDT 8.525`, `SWT 5.870`) e `894.181` pares candidatos `C(b)` (`BIRT 315.469`, `Eclipse UI 333.226`, `JDT 150.578`, `SWT 94.908`), com `0` vazamentos temporais.
- **Dependências e D16:** instaladas `scikit-learn 1.10.0`, `scipy 1.18.1`, `nltk 3.10.4` (com `stopwords` em `.venv/nltk_data`, `198` palavras em inglês) e `pyarrow 26.0.1` preservando `pandas 2.2.3` e `numpy 2.2.4`; atualizado `requirements.txt`. Registrada em `DECISIONS.md` a reversão da D16 para `11` atributos estritamente temporais.

## Etapa 25 (Bloco 1 da replicação de Alkhazi et al., 2020): indexação histórica e TF-IDF (`25_alkhazi_history_gem.py`)

**Feito.**
- Implementado e executado `scripts/25_alkhazi_history_gem.py` em modo estritamente somente leitura sobre `data/interim/e301_base.sqlite` (`uri=True, ?mode=ro`), com validação de consistência contra `data/interim/e301_splits.csv` e tempo total de execução de `17,82 s` (Intel G4560).
- Gravados `24` artefatos intermediários em `data/interim/alkhazi_*` (`4` tabelas `.parquet` pseudonimizadas com `author_pseudo` e `20` arquivos TF-IDF esparsos `.npz` + vocabulário `.json` para os `4` projetos) e o relatório agregado `outputs/25_alkhazi_history_gem.txt` (`0` e-mails pessoais e `0` nomes reais auditados contra `3.856` identificadores).

**Resultados medidos (`outputs/25_alkhazi_history_gem.txt`).**
- (fato) Deduplicação de `bug_commits` (`38.541` linhas) por `(project, commit)` produziu `37.078` commits únicos (`BIRT 7.626`, `Eclipse UI 11.899`, `JDT 9.763`, `SWT 7.790`), com `0` conflitos de `author_pseudo`, `commit_time`, `log` ou `files`. O histórico bug-desenvolvedor (`dev_bug_history`) tem exatamente `30.569` linhas (igual a `bug_authors`).
- (fato) Separação de `bug_commits.files` estritamente por `\n` (nunca por espaço, pois `6.346` commits em Eclipse UI e `7.566` em SWT contêm espaços nos caminhos) produziu `48.338` triplas únicas `(project, author_pseudo, file_name)`.
- (fato) Pré-processamento NLTK/Porter (`198` stopwords em `.venv/nltk_data`, cache de `106.018` formas únicas, `5,70 s`): `0` bugs e `0` logs vazios pós-pré-processamento.
- (fato) TF-IDF por projeto pela Eq. 1 (`log(N / DF)` natural, sem suavização e sem `+1`) ajustado estritamente antes do primeiro `report_time` da validação: `BIRT` (`N_fit=11.235`, vocab `19.657`, OOV val/teste `5,21%`), `Eclipse UI` (`N_fit=16.238`, vocab `27.665`, OOV `4,29%`), `JDT` (`N_fit=14.027`, vocab `28.083`, OOV `4,28%`, `1` bug e `6` logs pós-corte totalmente OOV), `SWT` (`N_fit=10.522`, vocab `34.168`, OOV `6,24%`, `1` log pós-corte totalmente OOV).
- (fato) Regex de $\phi_{18}$ (Opção 2 aprovada pelo pesquisador em `2026-12-19`: `[A-Z][A-Za-z0-9_]*\.java` + qualificados com `>= 2` segmentos de pacote convertidos para `Classe.java`): cobertura de extração por projeto de `12,29%` (BIRT), `17,29%` (Eclipse UI), `20,60%` (JDT) e `15,71%` (SWT); bugs com ao menos `1` arquivo presente em `bug_commits.files` do projeto: `10,68%`, `15,52%`, `15,66%` e `14,14%`. A exigência de inicial maiúscula eliminou `860` fragmentos truncados de quebras de linha de stack traces (ex.: os `5` fragmentos de SWT `bug_id=27644`) ao custo de apenas `3` interfaces XPCOM em SWT (`0,01%` da base).

**Itens pendentes / próximo passo.**
- (fato) Portão de conferência da regex de $\phi_{18}$ concluído com adoção da Opção 2; Bloco 2 executado na Etapa 26.

## Etapa 26 (Bloco 2 da replicação de Alkhazi et al., 2020): extração dos 11 atributos e auditoria anti-vazamento (`26_alkhazi_features_gem.py`)

**Feito.**
- Implementado e executado `scripts/26_alkhazi_features_gem.py` em modo somente leitura sobre `data/interim/e301_base.sqlite` (`?mode=ro`) e os artefatos esparsos `data/interim/alkhazi_*`, com tempo total de `165,95 s` (Intel G4560).
- Gravados `data/interim/alkhazi_features.parquet` (`894.181` linhas, `49,19 MB`) e o relatório agregado `outputs/26_alkhazi_features_gem.txt` (`0` e-mails pessoais e `0` nomes reais auditados contra `3.856` identificadores).

**Resultados medidos (`outputs/26_alkhazi_features_gem.txt`).**
- (fato) Pares candidatos processados: `894.181` (`BIRT 315.469`, `Eclipse UI 333.226`, `JDT 150.578`, `SWT 94.908`), totalizando `28.956` positivos em `C(b)`.
- (fato) Fração de zeros pré-escala nos `894.181` pares: `8,14%` em $\phi_9$ a $\phi_{12}$, `43,69%` em $\phi_{13}$, `0,00%` em $\phi_{14}$, `96,53%` em $\phi_{18}$ e `28,62%` em $\phi_{19}$ a $\phi_{22}$.
- (fato) **Portão 3 (auditoria anti-vazamento em `200` pares sorteados, semente `20261210`):** `0` eventos com `commit_time >= report_time(b)`, `0` divergências acima de `1e-10` e erro absoluto máximo de `0.000e+00` (`7,26 s`). Portão aprovado.
- (fato) Normalização *min-max* por consulta em `C(b)` concluída em `1,55 s`, sem `NaN`/`Inf` e sem saturação monotônica (`pct_uns` entre `3,25%` e `3,38%` em $\phi_9$–$\phi_{13}$ e $\phi_{19}$–$\phi_{22}$).

**Próximo passo.**
- Bloco 3 executado na Etapa 27.

## Etapa 27 (Bloco 3 da replicação de Alkhazi et al., 2020): treino `LinearSVC` pareado simétrico (`27_alkhazi_rank_gem.py`)

**Feito.**
- Implementado e executado `scripts/27_alkhazi_rank_gem.py` (`48,31 s` no Intel G4560), gravando escores no contrato `(project, bug_id, candidate_pseudo, score)` em `data/interim/alkhazi_scores_{val,test}.parquet` (`L2R+`) e `data/interim/alkhazi_l2r_scores_{val,test}.parquet` (`L2R`), e relatório agregado `outputs/27_alkhazi_rank_gem.txt` (`0` PII).

**Resultados medidos (`outputs/27_alkhazi_rank_gem.txt`).**
- (fato) **Portão 4a (teste unitário sintético):** diferença absoluta entre a perda *hinge* pareada simétrica e a canônica igual a `1.421e-14`, `n_iter = 136/10000`, `cos(w_hat, w_true) = 0,9974` e `MRR = 1,0000`. Aprovado.
- (fato) Pares de treino gerados (`split='train'`, peso `1 / (|P_b| * |N_b|)`, alternância determinística de sinal): `BIRT 239.779` (`5.132` consultas válidas; `170` sem positivo e `5` sem negativo), `Eclipse UI 203.592` (`6.522`; `460` sem positivo), `JDT 104.263` (`6.335`; `206` sem positivo e `1` sem negativo), `SWT 63.318` (`4.321`; `147` sem positivo e `1` sem negativo).
- (fato) **Portão 4b (seleção por `MRR` na validação e convergência):** todos os `8` modelos selecionados convergiram com `n_iter_ < 10000` e `0` `ConvergenceWarning`:
  - `BIRT`: `L2R+` `C=10.0` (`val_MRR=0,5614`, `n_iter=2067`) vs `L2R` `C=1.0` (`0,5413`, `n_iter=149`).
  - `Eclipse UI`: `L2R+` `C=0.01` (`val_MRR=0,6899`, `n_iter=18`) vs `L2R` `C=0.10` (`0,6859`, `n_iter=48`).
  - `JDT`: `L2R+` `C=1.0` (`val_MRR=0,7291`, `n_iter=535`) vs `L2R` `C=1.0` (`0,7216`, `n_iter=156`).
  - `SWT`: `L2R+` `C=0.10` (`val_MRR=0,5743`, `n_iter=235`) vs `L2R` `C=10.0` (`0,5832`, `n_iter=7401`).
- (fato) Nos `4` projetos, $\phi_{14}$ (recência) recebeu o maior peso absoluto em `L2R+` (`+1,8109`, `+1,2636`, `+2,3345`, `+1,4569`).

**Próximo passo.**
- Bloco 4 executado na Etapa 28.

## Etapa 28 (Bloco 4 da replicação de Alkhazi et al., 2020): avaliação no teste e Portão 5 (`28_alkhazi_eval_gem.py`)

**Feito.**
- Implementado e executado `scripts/28_alkhazi_eval_gem.py` (`2,80 s`), gravando `data/interim/alkhazi_rr_test.parquet` (`2.940` linhas, `29,0 KB`) e `outputs/28_alkhazi_eval_gem.txt` (`0` PII).

**Resultados medidos (`outputs/28_alkhazi_eval_gem.txt`).**
- (fato) **Portão 5 (sanidade `L2R+ > Random` em `top-1` nos 4 projetos):** aprovado em todos os projetos:
  - `BIRT` (`666` bugs, `12` sem positivo em `C(b)`): `L2R+` `top-1=0,4159` (`IC 95% [0,3784, 0,4535]`), `top-3=0,6967`, `MRR=0,5794` (`[0,5502, 0,6082]`), `Acc@5=0,7868`, `Acc@10=0,8769`; `L2R` `MRR=0,5403`; `Random` `top-1=0,0150`, `MRR=0,0776`.
  - `Eclipse UI` (`886` bugs, `101` sem positivo em `C(b)`): `L2R+` `top-1=0,4255` (`[0,3928, 0,4594]`), `top-3=0,6501`, `MRR=0,5611` (`[0,5349, 0,5878]`), `Acc@5=0,7404`, `Acc@10=0,8149`; `L2R` `MRR=0,5475`; `Random` `top-1=0,0113`, `MRR=0,0586`.
  - `JDT` (`828` bugs, `47` sem positivo em `C(b)`): `L2R+` `top-1=0,5097` (`[0,4758, 0,5435]`), `top-3=0,8720`, `MRR=0,6899` (`[0,6662, 0,7134]`), `Acc@5=0,9263`, `Acc@10=0,9408`; `L2R` `MRR=0,6825`; `Random` `top-1=0,0543`, `MRR=0,1602`.
  - `SWT` (`560` bugs, `13` sem positivo em `C(b)`): `L2R+` `top-1=0,4625` (`[0,4214, 0,5036]`), `top-3=0,7482`, `MRR=0,6285` (`[0,5985, 0,6596]`), `Acc@5=0,8643`, `Acc@10=0,9554`; `L2R` `MRR=0,6257`; `Random` `top-1=0,0321`, `MRR=0,1378`.
- (fato) Ablação interna `L2R+` vs `L2R` (ganho das mensagens de commit $\phi_{19}$–$\phi_{22}$ no teste): `BIRT` (`ΔMRR=+0,0391`, `p=1,24e-10`), `Eclipse UI` (`ΔMRR=+0,0136`, `p=1,01e-04`), `JDT` (`ΔMRR=+0,0074`, `p=0,2195`) e `SWT` (`ΔMRR=+0,0028`, `p=0,2938`).

**Estado da frente Alkhazi (D16/D17):** execução inicial concluída (superada após correção de *self-leak* na Etapa 29 abaixo).

## Etapa 29 (reexecução corrigida pós-auditoria independente do Claude, `2026-12-19`)

**Feito.**
- Aplicadas as correções técnicas dos itens 1.1, 1.2 e 1.3 de `Gemini/Replicacao_Alkhazi_2020/Claude/avaliacao_replicacao_alkhazi_gemini.md` em `scripts/26_`, `27_` e `28_alkhazi_*_gem.py` (sincronizados por SHA-256 com `Gemini/Replicacao_Alkhazi_2020/`).
- Removida a cópia duplicada `Gemini/plano_replicacao_alkhazi_gem.md`; caminho canônico único fixado em `Gemini/Replicacao_Alkhazi_2020/planos/plano_replicacao_alkhazi_gem.md` (`PLAN.md` §4 e `DECISIONS.md` D16).
- Atualizados `PLAN.md` (§2.5 exceção do `TF-IDF` pré-validação intra-treino; §4 status concluído) e `DECISIONS.md` (D6 regra `bug_id != b` anti-*self-leak*; D18 adição do rank-biserial pareado).

**Resultados reexecutados (`outputs/26_` a `28_alkhazi_*_gem.txt`, todos com `0` PII).**
- (fato, `26_alkhazi_features_gem.txt`, `136,30 s`, `49,18 MB`) Excluídos `bug_id == b` em `dev_bug_history` e *commits* vinculados a `(project, b)` em `dev_commit_history` e `phi18` (`144` pares em `C(b)` afetados: `BIRT 6/0/1`, `Eclipse UI 51/2/5`, `JDT 40/0/1`, `SWT 35/0/3`). Portão 3 aprovado: `0` eventos futuros, `0` eventos do próprio `bug_id`, `0` divergências acima de `1e-10` e erro absoluto máximo `0.000e+00` tanto na amostra aleatória (`200` pares) quanto na auditoria exaustiva de *self-commit* (`144` pares); `144/144` pares recalculados globalmente.
- (fato, `27_alkhazi_rank_gem.txt`, `67,96 s`) Portões 4a e 4b aprovados (`0` `ConvergenceWarning` nos `8` modelos selecionados): `BIRT` (`L2R+ C=10.0, val_MRR=0,561622`; `L2R C=0.10, 0,539872`), `Eclipse UI` (`L2R+ C=0.01, 0,690589`; `L2R C=10.0, 0,687103`), `JDT` (`L2R+ C=1.0, 0,727939`; `L2R C=10.0, 0,721216`), `SWT` (`L2R+ C=0.10, 0,573096`; `L2R C=1.0, 0,582075`). Ablação diagnóstica *leave-one-family-out* na validação (`Δval_MRR`):
  - `BIRT`: `sem_phi9_phi13=-0,014952`, `sem_phi14=-0,010714`, `sem_phi18=-0,003865`, `sem_phi19_phi22=-0,021750`.
  - `Eclipse UI`: `sem_phi9_phi13=-0,026033`, `sem_phi14=-0,007415`, `sem_phi18=+0,004100`, `sem_phi19_phi22=-0,003486`.
  - `JDT`: `sem_phi9_phi13=-0,008857`, `sem_phi14=-0,067946`, `sem_phi18=-0,011876`, `sem_phi19_phi22=-0,006723`.
  - `SWT`: `sem_phi9_phi13=-0,026421`, `sem_phi14=-0,006876`, `sem_phi18=-0,001115`, `sem_phi19_phi22=+0,008979`.
- (fato, `28_alkhazi_eval_gem.txt`, `5,91 s`, `29,0 KB`) Portão 5 aprovado (`L2R+ > Random` em `top-1` nos quatro projetos por `39,94` a `45,42 p.p.`). Métricas de teste `L2R+`:
  - `BIRT`: `top-1=0,4144 [0,3769, 0,4520]`, `top-3=0,6967`, `MRR=0,5789 [0,5496, 0,6076]`, `Acc@5=0,7883`, `Acc@10=0,8769`.
  - `Eclipse UI`: `top-1=0,4255 [0,3928, 0,4583]`, `top-3=0,6501`, `MRR=0,5609 [0,5344, 0,5877]`, `Acc@5=0,7404`, `Acc@10=0,8149`.
  - `JDT`: `top-1=0,5085 [0,4746, 0,5435]`, `top-3=0,8720`, `MRR=0,6893 [0,6660, 0,7117]`, `Acc@5=0,9263`, `Acc@10=0,9408`.
  - `SWT`: `top-1=0,4679 [0,4268, 0,5107]`, `top-3=0,7482`, `MRR=0,6308 [0,6006, 0,6610]`, `Acc@5=0,8643`, `Acc@10=0,9554`.
- (fato, `28_alkhazi_eval_gem.txt`) Ablação interna `L2R+` vs `L2R` (família diagnóstica de `4` testes, Holm interno, *bootstrap* `10.000x`):
  - `BIRT`: `ΔMRR=+0,0369 [0,0243, 0,0501]`, `p_Holm=2,4985e-08`, `V/D/E=152/88/426 (64,0%)`, `rb_sem=0,4316`, `rb_com=0,1790`, `Cliff=0,0503`.
  - `Eclipse UI`: `ΔMRR=+0,0159 [0,0064, 0,0259]`, `p_Holm=3,5276e-04`, `V/D/E=154/113/619 (69,9%)`, `rb_sem=0,2716`, `rb_com=0,0893`, `Cliff=0,0211`.
  - `JDT`: `ΔMRR=+0,0083 [-0,0007, 0,0176]`, `p_Holm=2,6232e-01`, `V/D/E=53/48/727 (87,8%)`, `rb_sem=0,1710`, `rb_com=0,0132`, `Cliff=0,0131`.
  - `SWT`: `ΔMRR=+0,0055 [-0,0093, 0,0203]`, `p_Holm=2,6232e-01`, `V/D/E=112/79/369 (65,9%)`, `rb_sem=0,0994`, `rb_com=0,0891`, `Cliff=0,0087`.

**Estado da frente Alkhazi (D16/D17):** concluída, auditada e corrigida (pronta para integração na avaliação conjunta `E6.01`).
