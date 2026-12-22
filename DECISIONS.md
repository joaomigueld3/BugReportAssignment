<!-- Editado por: Gemini | Data: 2026-12-19 20:09 -->

# DECISIONS

Última modificação: Gemini, 2026-12-19 20:09 (UTC-3). Alterações (2026-12-19): pesquisador confirmou explicitamente a D16 definitiva com 11 atributos; D6 explicita exclusão do próprio `(project, bug_id)` contra *self-leak*; D16 atualiza caminho canônico de `plano_replicacao_alkhazi_gem.md`; D18 adiciona rank-biserial pareado como tamanho de efeito complementar ao Cliff's Delta. Anteriores: Gemini (2026-12-15 10:30); Claude (Opus 5.5, 2026-12-10 12:52).

Formato: data, título, status, evidência, alternativas, decisão, responsável. As entradas D1 a D12 foram abertas em 2026-10-06; D13 em 2026-10-14. Decisões metodológicas pertencem ao pesquisador. A evidência remete a `outputs/` (gerado por `scripts/`).

## D1. SGBD e ambiente de restauração
- Status: fechada (2026-10-14).
- Evidência: `02_schema`: dump `mysqldump 10.13 / MySQL 8.0.12`, MyISAM/InnoDB, 7 bancos. `14_verify_mysql`: restauração real em `mysql:8.0.12` (Docker) sem erros; 35 de 35 tabelas com mesma contagem e mesmo hash de conteúdo que o SQLite construído pelo parser próprio (`01_restore.py`).
- Alternativas consideradas: MySQL/MariaDB em Docker; MariaDB via apt (exigia sudo); parser próprio para SQLite.
- Decisão: MySQL 8.0.46 real em Docker (container `bugtriage-mysql`, imagem `mysql:8.0`, sem porta publicada) como restauração de referência; o SQLite continua como base de análise, validado contra o MySQL. Evidência: `01b_verify_mysql`: 35 de 35 tabelas com contagens e hashes MD5 de linha idênticos (colunas float/double, 2 por `bug_and_files`, não comparadas); 0 linhas divergentes. Diferença de versão: dump de 8.0.12, servidor 8.0.46.
- Responsável: pesquisador (autorizou o Docker); execução: Claude Code.

## D2. Rótulo do desenvolvedor: `author` ou `assignee`
- Status: fechada (2026-10-14), sujeita à D11.
- Evidência: `06_label`. `assignee == author` por linha: 32,2% (BIRT), 61,8% (UI), 65,6% (JDT), 81,1% (SWT). Entre bugs com assignee não genérico, assignee é um dos authors em 34,1%, 71,6%, 77,0%, 88,0%. Assignees genéricos em 3,1% a 13,4% dos bugs. Formatos de identificador heterogêneos. `author` tem 42 a 143 valores distintos por projeto; `assignee`, 109 a 180.
- Corroboração (D8): no fold 1 de `ExtractedFeatures`, o positivo é `author` do dump em 100% das 1.196 queries com positivo (só Eclipse UI) e igual ao `assignee` em 68,8%; os 142 candidatos são quase o conjunto de authors de UI no dump (139 de 143). Alternativas: author (premissa de Alkhazi, quem commitou corrigiu); assignee excluindo contas genéricas; author com resolução de identidades; restringir a bugs em que os dois concordam.
- Decisão: `author` do commit. Bugs com mais de um author: todos os authors são positivos (ver D13).
- Responsável: pesquisador.

## D3. Separação de `importance` em prioridade e severidade
- Status: parcialmente decidida (2026-10-14).
- Evidência: `05_importance`: 30.781 de 30.781 bugs seguem `P<1-5> <severidade>`, sem nulos nem exceções; valor constante por bug. P3 em 81% a 93% e "normal" em 69% a 73% dos bugs.
- Alternativas: parsing direto em dois campos; tratar "enhancement" como severidade ou excluir; decidir como mapear níveis categóricos em pesos que somam 1.
- Decisão: aprovado o parsing de `importance` em dois campos (prioridade P1 a P5 e severidade). Tratamento de "enhancement" e pesos dos níveis adiados para a modelagem do Ramo B.
- Responsável: pesquisador.

## D4. Proxy de tempo de correção
- Status: fechada (2026-10-14).
- Evidência: `02_schema` (sem data de resolução ou atribuição); `09_interval`: mediana por bug de 4,7 a 9,2 dias, cauda até 4.138 dias, 0,1% a 0,7% de bugs com intervalo negativo, 405 a 1.218 bugs com intervalo < 1 hora.
- Alternativas: `commit_time - report_time` do primeiro commit; do último commit; truncamento ou winsorização de outliers; descarte de negativos.
- Decisão: `commit_time` do primeiro commit menos `report_time`, em dias. Tratamento de negativos e de outliers (descarte, truncamento) ainda não definido; declarar como limitação.
- Responsável: pesquisador.

## D5. Viés de workload por ausência de bugs não corrigidos
- Status: aberta (2026-10-14): adiada até o pesquisador enviar o trecho de limitações de Rastogi et al. (2013), Yadav et al. (2019), Saxena & Gupta (2024) e/ou Alkhazi (2020). Opções explicadas: declarar limitação, declarar com sensibilidade interna, complementar via Bugzilla (exige exceção à regra de rede). Nenhuma foi confirmada como embasada na literatura.
- Evidência: `04_status`: nenhuma linha sem commit; 574 bugs distintos com resolução não FIXED e 545 abertos, todos com commit. Bugs sem commit não existem no dump (população ausente não mensurável aqui).
- Alternativas: declarar a limitação; complementar via API do Bugzilla (fora do escopo e da regra de rede desta fase); restringir a análise a bugs FIXED.
- Decisão: pendente.
- Responsável: pesquisador.

## D6. Timestamp de ordenação do split e regra de corte do Ramo B
- Status: fechada (2026-10-14), a regra de corte será implementada na fase de modelagem.
- Evidência: `07_period`: dados até 2014-01-17. `10_leakage`: com ordenação por `report_time`, 85% a 100% dos bugs de teste têm bugs de treino cuja correção é posterior ao seu `report_time` (média de 6 a 41 bugs, 0,2% a 0,6% do treino). `09_interval` mostra commits antes do report em 0,1% a 0,7% dos bugs.
- Alternativas: ordenar por `report_time` e restringir as métricas do Ramo B a bugs com `commit_time` anterior ao `report_time` do bug avaliado; ordenar por `commit_time`.
- Decisão: ordenar por `report_time`; cada métrica do Ramo B, do DDRS e da replicação de Alkhazi usa só bugs e commits com `commit_time` anterior ao `report_time` do bug avaliado `b` e exclui explicitamente eventos e commits vinculados ao próprio `(project, bug_id)` (`bug_id != b`), impedindo *self-leak* nos 0,1% a 0,7% de bugs com commit anterior ao report.
- Responsável: pesquisador.

## D7. Viabilidade das features de commit (φ19 a φ22)
- Status: fechada (2026-12-10), ver D16. Definição em Alkhazi et al. (2020), §4.3, p. 8 do preprint: máximo, média e soma do cosseno entre o bug report e cada mensagem de commit não vazia anterior do desenvolvedor, e cosseno com as mensagens fundidas. Viáveis com corpus reduzido: `appcommits` só existe para Eclipse UI (28.621 commits, igual à Tabela 2, p. 11); nos demais projetos o corpus é o `log` dos commits de `bug_commit`.
- Histórico: aberta em 2026-10-14 aguardando o trecho do artigo.
- Evidência: `12_commit_log`: `log` preenchido em 100% das linhas e dos bugs; `files` em 99,9% a 100%.
- Pendente: conferir no artigo de Alkhazi (2020) o que cada feature exige. Nada implementado.
- Evidência adicional (`13_features_sanity`): os CSV liberados têm 18 features (14 na abordagem anterior); φ19 a φ22 não aparecem nos arquivos (inferência).
- Responsável: pesquisador.

## D8. Teste de sanidade com `ExtractedFeatures.zip` e `SVMrank_Models.zip`
- Status: aberta por escolha do pesquisador (2026-10-14); inspeção concluída em 2026-10-13, sem ação pendente do Claude Code.
- Evidência: `13_features_sanity`. Só Eclipse UI: 890 bugs, todos em `bug_commit` (9,4% dos 9.424), 622 em `bug_and_files`. No fold 1 o positivo é `author` do dump em 1.196 de 1.196 queries com positivo; nos folds 2 e 3 só em 12,0% e 13,2%, com a mesma sequência de `bug_id`. Os arquivos não definem o split. Modelos só para os folds 2 e 3, kernel linear.
- Alternativas: (a) não fazer o teste (adotada nesta fase, pela condição do CLAUDE.md não satisfeita); (b) usar apenas o fold 1 como corroboração do rótulo `author`; (c) pedir aos autores o código de geração.
- Decisão: (a), com (b) registrado como evidência para D2. Comparação numérica com resultados publicados está fora de escopo.
- Responsável: pesquisador (confirmar).

## D9. Origem da diferença de contagem Alkhazi (22.416) vs DevRanker (21.098)
- Status: fechada (2026-11-23); tentativa de reconstrução executada em 2026-10-14.
- Evidência: `03_counts`: `bug_and_files` tem 21.098 bugs, igual ao DevRanker nos quatro projetos (Kardoost et al., 2022, Tabela II, p. 5); `bug_commit` tem 30.781. `14_alkhazi_filter`: 608 configurações (status, produto principal, rótulo author ou assignee, limiar de bugs por desenvolvedor, modo algum ou todos) não reproduzem nenhum projeto do Alkhazi; menor erro absoluto somado de 1.837 bugs (total 24.253, só 69 desenvolvedores); as configurações com cerca de 252 desenvolvedores têm erro mínimo de 5.010. `04_status`: o Alkhazi declara ter extraído principalmente bugs VERIFIED FIXED (Alkhazi et al., 2020, p. 12), mas o dump tem 836 VERIFIED FIXED em BIRT contra 4.952 bugs declarados para o projeto (Tabela 2, p. 11), e 9.799 no total contra 22.416.
- Alternativas: testar outras hipóteses (VERIFIED FIXED isolado, limiar de 'ativo' por período, identidades unificadas); contatar os autores; registrar como não explicada.
- Decisão: diferença não explicada. O critério que gerou os 22.416 bugs não é reproduzível com o material publicado, e a descrição do filtro no artigo é inconsistente com as contagens do próprio artigo sobre este dump. A população deste trabalho não depende da diferença (D10).
- Responsável: pesquisador.

## Entradas novas surgidas dos dados

## D10. População-base e chave do bug
- Status: fechada (2026-10-14); justificativa registrada em 2026-11-23.
- Evidência: `03_counts`, `04_status`. Fluxo: 30.781 bugs distintos em `bug_commit`; excluídos 545 abertos (NEW, ASSIGNED, REOPENED), 279 com status vazio e 574 com resolução WONTFIX, WORKSFORME, INVALID ou NOT_ECLIPSE; restam 29.383 (BIRT 6.658, UI 8.854, JDT 8.277, SWT 5.594). `02_schema`: `bug_and_files` não tem `author`, `assignee`, `importance`, `component`, `product`, `reporter`, `commit_time` nem `log`. `04_status`: `bug_and_files` contém 20.934 `fixed` e 164 `wontfix`, logo não é subconjunto da população FIXED. `bug_id` se repete entre bancos (74 entre UI e JDT). `18_eda_base`: a base tem 38.925 linhas bug-commit e 30.572 pares bug-author.
- Alternativas: base `bug_and_files` unida a `bug_commit` por (projeto, `bug_id`), com população igual à do DevRanker, critério de geração desconhecido e cerca de 8 mil bugs a menos; FIXED com análise de sensibilidade na interseção.
- Decisão: base `bug_commit`, chave (projeto, `bug_id`), filtrada por resolução FIXED. Justificativa: (1) sem `author` e `importance` não há rótulo (D2) nem Branch B; (2) o DDRS aplica o mesmo filtro de status, CLOSED, VERIFIED e RESOLVED FIXED (Saxena e Gupta, 2024, Algoritmo 1, p. 515; §4, p. 516); (3) o Alkhazi descarta bugs INVALID e duplicados (Alkhazi et al., 2020, pp. 11 e 12). A população não coincide com a de nenhum trabalho publicado; a comparação numérica com resultados publicados está fora do escopo. `bug_and_files` não é a base.
- Responsável: pesquisador.

## D11. Resolução de identidades e contas genéricas
- Status: fechada e executada (2026-12-15).
- Evidência: `06_label`; `18_eda_base`; `outputs/23_d11_identities_gem.txt`; `outputs/23_d11_identities_applied_gem.txt`. Na base FIXED (`29.383` bugs), havia `306` strings brutas de `author` por projeto (`BIRT 74`, `Eclipse UI 138`, `JDT 53`, `SWT 41`). O script `scripts/23_d11_identities_gem.py --propose` gerou `28` pares candidatos (`BIRT 18`, `Eclipse UI 4`, `JDT 1`, `SWT 5`). Após conferência manual do pesquisador em `2026-12-15`, foram aprovadas `15` fusões (`BIRT 7`, `Eclipse UI 4`, `JDT 1`, `SWT 3`) e rejeitados `13` pares (`BIRT 11`, `SWT 2`), resultando em `291` `canonical_author` na soma por projeto (`BIRT 67`, `Eclipse UI 134`, `JDT 52`, `SWT 38`).
- Alternativas: mapeamento manual integral; só heurística, sem revisão; sem unificação; método híbrido revisado.
- Decisão: método híbrido revisado executado via `scripts/23_d11_identities_gem.py --apply`, com mapeamento completo gravado em `data/interim/d11_author_map.csv` (fora de `outputs/`, sem PII na saída versionada) e incorporado à base definitiva `data/interim/e301_base.sqlite` (`E3.01`). Unificação por projeto; o total de desenvolvedores reportado na Seção 3.8 é a soma por projeto (`291`). Contas genéricas: exclusão do workload condicionada à E2.05, com a regex validada por amostra.
- Não confirmado: se o dump traz e-mails associáveis aos authors (`0` linhas FIXED com e-mail em `author`, `110` em `assignee`).
- Responsável: pesquisador (método e aprovação dos pares); execução: Gemini (`23_d11_identities_gem.py`).

## D12. Bugs com status aberto ou vazio em `bug_commit`
- Status: aberta, com instrução do pesquisador: investigar `log` antes de decidir. Nota: com o filtro FIXED da D10, esses 824 bugs já ficam fora; a investigação só importa se a D10 mudar.
- Evidência: `04_status`: 545 abertos (NEW, ASSIGNED, REOPENED) e 279 vazios, todos com commit vinculado; origem do vínculo não confirmada (falta inspecionar `log`).
- Alternativas: excluir; manter; investigar `log` antes.
- Responsável: pesquisador.

## D13. Rótulo de bugs com mais de um author
- Status: fechada (2026-10-14).
- Evidência: `06_label`: bugs com 2 ou mais authors: 259 (BIRT), 379 (UI), 240 (JDT), 262 (SWT).
- Alternativas: todos positivos; author do primeiro commit; author do último commit.
- Decisão: todos os authors do bug são positivos (acerto no top-k se algum estiver no ranking). Implicação a tratar na modelagem: o treino do Ramo A precisa de um critério para pares positivos múltiplos.
- Responsável: pesquisador.

## D14. Publicação de dados no GitHub
- Status: fechada (2026-10-23); aberta em 2026-10-16. (fato, `git branch -vv`) O `origin` (`joaomigueld3/BugReportAssignment`) já tem `master` e `exploracao-dataset` com os commits `341a3f2` e `40627f3` (CLAUDE.md, NOTES, DECISIONS, `dissertacao/`, `registro/`, `.claude/`, scripts e saídas agregadas, sem nomes de pessoas); só `74e47ee` está local. O histórico herdado do upstream inclui `SQL_BugDatabase_Dump.7z`, `ExtractedFeatures.zip` e `SVMrank_Models.zip`, que contêm os dados completos, com nomes. `data/samples/` não está versionado. (não confirmado) se o repositório é público ou privado.
- Evidência: `15_pii_scan` (nomes de usuários que reportaram bugs, nomes em texto livre, 8 e-mails em logs) e `16_make_samples` (amostras pseudonimizadas de cerca de 1,2 MB, 0 nomes reais pela busca exata). Reidentificação continua possível por `bug_id` e hash de commit.
- Alternativas: (a) versionar só scripts, saídas agregadas e amostras pseudonimizadas, com instruções e SHA-256 para obter o dump do upstream (recomendada); (b) versionar também dados completos pseudonimizados (reidentificáveis, licença do dataset não verificada); (c) não publicar dados.
- Respostas do pesquisador (2026-10-23): o repositório original (upstream) é público; aceita que `dissertacao/`, `NOTES.md` e `registro/` fiquem expostos; considera a licença aberta por o dataset ser fonte de artigo científico.
- Ressalva do Claude Code: (fato) o upstream não tem arquivo de licença; (inferência) a publicação em artigo não concede licença por si, então a redistribuição segue "não confirmada". O risco prático parece baixo, pois o conteúdo já é público no upstream; mitigação proposta: aviso de atribuição à fonte no README. Visibilidade do `origin` (o fork) continua não confirmada.
- Decisão (2026-10-23): manter o que já está publicado e versionar as amostras **pseudonimizadas** (`data/samples/`, `reporter` incluído, também pseudonimizado) e o visualizador offline. Cru foi considerado e descartado: é defensável, pois o fork público já carrega os dados completos no histórico, mas um CSV em texto seria pesquisável e o `.7z` não. A coluna `reporter` foi mantida por fidelidade ao esquema, mesmo sendo usuários comuns (não medido se ajuda a prever o desenvolvedor). Verificação antes do commit: 0 nomes completos reais e 0 e-mails pessoais nos 4 CSV e no HTML (busca exata). Limite: nomes parciais e de terceiros em texto livre não são detectados, e `bug_id` e hash de commit permitem reidentificar.
- Status final: fechada (2026-10-23). Pendente fora do repositório: o aviso de fonte está no README; o `push` ao `origin` é do pesquisador.
- Responsável: pesquisador.

## D15. Candidatos por bug e perda com mais de um author (card E2.04)
- Status: parcialmente decidida (2026-12-10): candidatos e treino da replicação do Alkhazi decididos; perda do HybridBugRank pendente.
- Evidência: medição preliminar no `bugs.sqlite` (consulta ad hoc nesta sessão, ainda sem script versionado; strings de author brutas, antes da D11; primeiro commit de cada author em qualquer linha de `bug_commit`). Tamanho médio do conjunto de candidatos nos 10% finais por `report_time` da base FIXED: BIRT 58,7 (mín. 58, máx. 73), UI 82,7 (59 a 143), JDT 26,9 (21 a 54), SWT 30,4 (22 a 42); nos 80% iniciais: 45,8, 30,5, 16,9, 15,0. Precedente: no artefato de Alkhazi, 142 candidatos fixos por consulta em Eclipse UI (`13_features_sanity`).
- Alternativas: (a) todos os authors com algum commit anterior ao `report_time` do bug; (b) authors do treino, fixos; (c) (a) restrito a ativos em 365 dias.
- Decisão (candidatos): (a). Vale para HybridBugRank, DDRS replicado e Alkhazi replicado. A medição definitiva sai na E3.01, com script, após a execução da D11.
- Decisão (treino da replicação do Alkhazi, 2026-12-10): uma consulta por bug, com todos os authors positivos (D13); restrições pareadas de cada positivo contra cada negativo da mesma consulta, sem pares entre positivos. Alternativas descartadas: uma consulta por par bug-author, como no artefato (183 de 890 bugs em mais de uma consulta, `13_features_sanity`), que duplica o peso do bug e põe um author como negativo do outro; só o author do primeiro commit, que diverge da D13.
- Pendente: perda do HybridBugRank com mais de um author positivo (listwise com soma dos positivos ou pareada com negativos amostrados).
- Responsável: pesquisador.

## D16. Escopo dos atributos da replicação de Alkhazi et al. (2020)
- Status: fechada e confirmada pelo pesquisador (revisada em 2026-12-15; confirmada em 2026-12-19; substitui decisão anterior de 2026-12-10).
- Evidência: Alkhazi et al. (2020), §4, pp. 6 a 8 do preprint, e Tabela 1, p. 9: 22 atributos. `02_schema`: o dump não traz texto de código-fonte nem timestamps para `api_descriptions__<proj>`. As tabelas de API representam um retrato estático do repositório, introduzindo vazamento temporal estrutural quando associadas a bug reports antigos, além de baixa cobertura exata de caminhos em SWT (210 de 3.017) e caminhos com espaço em Eclipse UI. Especificação completa em `Gemini/Replicacao_Alkhazi_2020/planos/plano_replicacao_alkhazi_gem.md` (caminho canônico único).
- Alternativas: (a) 11 atributos estritamente temporais (φ9 a φ14, φ18, φ19 a φ22); (b) 15 atributos, (a) mais φ5 a φ8 de API; (c) 22 atributos, com clonagem dos repositórios e reimplementação do bug localizer de Ye et al.
- Decisão: (a). Adotar os **11 atributos estritamente temporais** (φ9 a φ14, φ18, φ19 a φ22), mantendo φ1 a φ4, φ5 a φ8 e φ15 a φ17 fora da replicação parcial. A escolha assegura corte temporal estrito sem tabela estática, simplifica a implementação e cobre as três categorias originais do artigo (histórico de bugs/atividade, localização via φ18 e mensagens de commit via φ19 a φ22). Nome no texto: replicação parcial adaptada de Alkhazi et al. (2020), com os 11 atributos declarados.
- Responsável: pesquisador (decisão definitiva confirmada explicitamente em 2026-12-19).

## D17. Papel das replicações nas questões de pesquisa
- Status: fechada (2026-12-10).
- Evidência: as replicações de Alkhazi et al. (2020) e Saxena e Gupta (2024) diferem do HybridBugRank na representação (TF-IDF e atributos artesanais contra BERT) e na fusão ao mesmo tempo, logo uma diferença de desempenho contra elas não é atribuível ao gate. A cabeça linear global sobre `[CLS ‖ m]` (card E6.02) mantém os sinais e muda só a fusão. Decisão do orientador e do pesquisador (2026-12-09) de replicar os dois trabalhos.
- Alternativas: (a) subquestão própria de comparação entre sistemas; (b) usar os replicados como baselines da QP1 e da QP2; (c) reportar os replicados só de forma descritiva, sem teste.
- Decisão: (a). Nova subquestão: HybridBugRank contra as replicações parciais de Alkhazi et al. (2020) e Saxena e Gupta (2024), sob o mesmo split, candidatos (D15) e métricas. A QP2 continua com a cabeça linear global da E6.02. As comparações da subquestão entram na família corrigida por Holm. Enunciado final a fechar com o orientador (card E2.21).
- Responsável: pesquisador.

## D18. Protocolo estatístico: agregação das seeds e intervalos de confiança (card E2.11)
- Status: fechada (2026-12-10).
- Evidência: protocolo já adotado (rank recíproco por bug como unidade pareada, Wilcoxon, Cliff's Delta, Holm); 5 seeds por condição na Etapa 1 da ablação. Empilhar pares (bug, seed) repete o mesmo bug cinco vezes e viola a independência das observações pareadas.
- Alternativas: (a) média do RR por bug entre seeds, um Wilcoxon por comparação; (b) um Wilcoxon por seed; (c) empilhar pares (bug, seed).
- Decisão (seeds): (a). Sistemas determinísticos (replicações com semente fixa) entram com um RR por bug. A variação entre seeds é reportada de forma descritiva. A família do Holm conta uma comparação por par de sistemas e projeto.
- Decisão (tamanho de efeito e intervalos, atualizada em 2026-12-19): adotar o **rank-biserial pareado** (reportando tanto a versão sem empates, equivalente a `zero_method="wilcox"`, quanto a versão com empates por ranqueamento de Pratt, além da contagem de vitórias, derrotas e empates e da medida de sinal `(V-D)/(V+D)`) como medida de tamanho de efeito pareada complementar ao Cliff's Delta, uma vez que o Cliff's Delta trata as amostras como independentes e atenua ganhos em cenários de alta taxa de empates. Manter bootstrap percentil de 95%, 10.000 reamostragens dos bugs de teste com semente fixa, por projeto, para top-1, top-3 e MRR de cada sistema e para a diferença entre cada par comparado. Alternativa descartada: não reportar intervalos e reescrever o OE3 do Google Doc.
- Responsável: pesquisador.


## (D19 e D20 ainda não estão 100% confirmadas, pois implicão em mudanças nas QPS e OEs)
Autor: Claude (Opus 5.5). Criado em 2026-12-19 21:05 (UTC-3). Proposta para colar no `DECISIONS.md` após aprovação do pesquisador;

## D19. Escopo da replicação parcial do DDRS (Saxena e Gupta, 2024) e baseline heurística
- Status: proposta (2026-12-19), aguardando o pesquisador.
- Evidência: Saxena e Gupta (2024): sete atributos com Assignee e Status (pp. 513 e 516); TF-IDF sobre "textual features" não nomeadas (p. 514); fusão entre probabilidade do classificador e Dev_score sem fórmula (Algoritmo 1, p. 516); α1 a α4 em [0, 1] com soma 1 e ordem decrescente (Eq. 5, p. 514). D2: `assignee` coincide com `author` em 32,2% a 81,1% das linhas. `24_e301_build_base_gem`: positivo do teste ausente do treino em 4,5% (BIRT), 18,9% (UI), 3,5% (JDT) e 12,0% (SWT) dos bugs. D17: replicações diferem do HybridBugRank em representação e fusão ao mesmo tempo. Plano: `44_Plano_Replicacao_DDRS.md`.
- Alternativas: (R1) usar a replicação também como baseline de fusão heurística da QP2 do Google Doc, ou separar as duas; (R2) variante da Eq. 5 na família do Holm: fiel, corrigida, ambas ou escolhida pela validação.
- Decisão proposta: (R1) separar. A replicação (TF-IDF de `summary_clean` + `description` e one-hot de `component`, `priority`, `severity`, com Random Forest; Dev_score pelas Eqs. 1 a 5; fusão β · P + (1 − β) · Dev com α e β escolhidos na validação) responde à subquestão da D17. A baseline heurística da QP2 usa os mesmos h_A e h_B do HybridBugRank com pesos fixados a priori, sem ajuste por rótulos, e é chamada "fusão de peso fixo inspirada no DDRS". (R2) variante corrigida (tempo e workload entram como 1 − x) na família do Holm, definida antes do teste; variante fiel reportada de forma descritiva e fora da QP3. Assignee e Status ficam fora da entrada do classificador.
- Responsável: pesquisador.

## D20. Regras das quatro métricas do Branch B (card E2.05); fecha D3, D4 e D5
- Status: proposta (2026-12-19), aguardando o pesquisador.
- Evidência: `05_importance` (prioridade e severidade separáveis em 100% dos bugs); `e301_base.sqlite`, consulta ad hoc de 19/12: `enhancement` em 8,0% (BIRT), 7,8% (UI), 9,8% (JDT), 3,9% (SWT) dos bugs FIXED; 144 bugs com commit anterior ao `report_time` (7, 58, 41, 38). Intervalo `days_to_first_commit` no treino, sem negativos (consulta ad hoc de 19/12): mediana 4,5 (BIRT), 7,8 (UI), 6,4 (JDT), 9,1 (SWT) dias; p75 18,3, 67,9, 46,2, 66,4; p99 625,7, 1.601,9, 1.914,8, 1.685,1. `04_status`: nenhum bug sem commit no dump; 574 não FIXED e 545 abertos, todos com commit. `02_schema`: sem histórico de atribuição. D6: métricas só com `commit_time` < `report_time(b)`.
- Alternativas e decisão proposta, por regra:
  1. Workload. (a) bugs com `assignee` = d abertos em t: usa o valor final do campo, posterior a t; (b) bugs com author = d abertos em t: usa `commit_time` ≥ t e viola a D6; (c) carga concluída em janela recente: Σ (p_i + s_i) sobre bugs corrigidos por d com `commit_time` em [t − w, t). Proposta: (c), com w por projeto igual ao p75 de `days_to_first_commit` no treino (18, 68, 46 e 66 dias), regra derivada dos dados e sem ajuste por rótulo. Declarar como desvio da Eq. 4 do DDRS: mede carga recente concluída, e a fila aberta não é observável no dump.
  2. `enhancement`: (a) nível mais baixo de severidade; (b) fora do Severity Score; (c) fora da população. Proposta: (a). A (c) altera a D10 e obriga a refazer E3.01 e a replicação de Alkhazi.
  3. Pesos dos níveis: (a) lineares decrescentes normalizados; (b) iguais. Proposta: (a), P1 a P5 = 5 a 1 sobre 15 e severidades blocker a enhancement = 7 a 1 sobre 28, conforme a descrição do DDRS de peso maior para bug mais urgente (p. 513). [não confirmado] se Rastogi et al. (2013) dão valores; se derem, substituem estes.
  4. Tempo de correção: (a) descartar negativos e média winsorizada no p99; (b) descartar negativos e mediana; (c) truncar negativos em zero e média. Proposta: (a), com o limiar do p99 calculado só no treino. Mantém a média da Eq. 3.
  5. Janela das demais métricas: (a) todo o histórico anterior a `report_time(b)`; (b) janela como hiperparâmetro. Proposta: (a).
  6. Viés de workload (D5): (a) declarar limitação; (b) declarar com sensibilidade interna; (c) complementar pela API do Bugzilla. Proposta: (a), com os números do `04_status`. A (c) viola a regra de rede e sai do escopo.
- Consequência para o texto: OE4 e QP3 passam a nomear a operacionalização de carga de trabalho; o contraste com a literatura que impôs pesos positivos vale por completo para tempo de correção e só parcialmente para workload, porque o construto difere da Eq. 4.
- Responsável: pesquisador.
