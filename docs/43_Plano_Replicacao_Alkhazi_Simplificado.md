Autor: Claude (Opus 5.5). Criado em 2026-12-10 12:42 (UTC-3). Modificado em 2026-12-10 12:58 (UTC-3): seção 6, instruções para o executor.

Atualização 13:00: o escopo de atributos foi decidido na D16 com 15 atributos (φ5 a φ14, φ18, φ19 a φ22), e não os 11 da seção 2. As etapas 2 e 3 incluem φ5 a φ8 com normalização de caminhos (cerca de 3 a 5 h a mais de CC). Ver também D15, D17 e D18 no `DECISIONS.md`.

# 43. Plano simplificado de replicação de Alkhazi et al. (2020)

Versão enxuta do `42_Plano_Replicacao_Alkhazi_2020.md`, que continua como referência para ambiguidades (seção 2.2) e desvios (seção 3). Páginas são do preprint (pp. 1 a 17).

## 1. Estado do repositório em 10/12 (lido em `Mestrado/BugReportAssignment`)

- (fato) Exploração encerrada: scripts 01 a 22, saídas em `outputs/`, D1 a D14 em `DECISIONS.md` (D9 e D11 alteradas em 23/11, não commitadas).
- (fato) O ambiente agora roda nativo no Windows (`AMBIENTE_WINDOWS.md`, `setup.ps1`, `run_all.py`), e `data/interim/bugs.sqlite` existe na pasta (gerado hoje). As mudanças de hoje não estão commitadas.
- (fato) Não há nenhum código de modelagem: nada de split, candidatos, métricas do Ramo B ou atributos do Alkhazi. O pré-requisito E3.01 segue aberto.
- (fato, medição rápida feita hoje no `bugs.sqlite`) Casamento exato entre caminhos de `api_descriptions__*_files` e `bug_commit.files`: 5.270 de 9.361 arquivos em BIRT, 5.900 de 8.086 em JDT, 210 de 3.017 em SWT (prefixo de caminho diferente; por nome de arquivo, 1.783 de 2.116). Em UI a contagem está subestimada porque os caminhos têm espaço ("Eclipse UI/"). (inferência) φ5 a φ8 são viáveis com normalização de caminho, mas custam trabalho extra.

## 2. Escopo mínimo

| Item | Decisão proposta |
|---|---|
| Atributos | φ9 a φ14 (similaridade com bugs anteriores do desenvolvedor, frequência, recência), φ18 (arquivos citados já tocados) e φ19 a φ22 (similaridade com mensagens de commit anteriores). 11 de 22 |
| Corpus de commits | `log` de `bug_commit` nos quatro projetos, igual para todos (sem `appcommits`) |
| Fora | φ1 a φ4 e φ15 a φ17 (exigem código-fonte e *bug localizer*); φ5 a φ8 (normalização de caminhos; entram só se sobrar tempo); OR |
| Ranker | SVM Rank linear (Eq. 4, p. 8) implementado como transformação pareada + `LinearSVC` (scikit-learn), sem intercepto; C escolhido na validação |
| Variantes | L2R+ (11 atributos), L2R (sem φ19 a φ22) e Random. São as mesmas colunas com subconjuntos, custo quase nulo |
| Nome no texto | "replicação parcial de Alkhazi et al. (2020)", com os 11 atributos listados |

## 3. Regras de comparação justa (as mesmas do HybridBugRank e do DDRS)

1. População FIXED (D10), identidades da D11, rótulo `author` com todos os authors positivos (D2, D13).
2. Split por projeto, 80/10/10 por `report_time` (D6), com os mesmos `bug_id` gravados pela E3.01.
3. Candidatos pela regra da E2.04, os mesmos para todos os sistemas.
4. Corte temporal: todo atributo do par (b, d) usa só eventos com `commit_time` < `report_time(b)`. "Último ano" de φ13 = 365 dias antes de `report_time(b)`. TF-IDF e min-max ajustados só no treino.
5. Avaliação única: top-1, top-3, MRR e RR por bug para o Wilcoxon com Holm (E2.11).

## 4. Etapas

| # | Script / tarefa | Saída | Você | CC |
|---|---|---|---|---|
| 0 | Pré-requisitos: E3.01 (split e candidatos), D11 executada, E2.04 | já no backlog | | |
| 1 | Registrar em `DECISIONS.md`: escopo da seção 2 (D15) e fechar a D7 | entrada D15 | 0,5 a 1 h | |
| 2 | `23_alkhazi_history.py`: índice por desenvolvedor e projeto (bugs corrigidos, arquivos tocados, logs), ordenado por `commit_time` | `outputs/23_alkhazi_history.txt` (contagens) | | 1 a 2 h |
| 3 | `24_alkhazi_features.py`: φ9 a φ14, φ18, φ19 a φ22 com corte temporal, mais teste de não vazamento numa amostra fixa | parquet em `data/interim/`; resumo em `outputs/24_` | 1 h | 3 a 4 h |
| 4 | `25_alkhazi_rank.py`: treino, grade de C na validação, escores de teste para L2R+, L2R e Random | tabela (projeto, `bug_id`, candidato, escore) | 0,5 h | 1 a 2 h |
| 5 | Avaliação pelo módulo comum; sanidade: L2R+ acima de Random em top-1 nos 4 projetos | `outputs/26_alkhazi_eval.txt` | 0,5 h | 0,5 h |
| 6 | Parágrafo da 3.6 e ameaças (atributos omitidos, corpus de commits reduzido, população diferente da de Alkhazi) | texto | 2 h | |

Total estimado, sem medição: 4,5 a 5,5 h suas e 6 a 9 h de Claude Code, contra 8,5 a 12 h e 12 a 20 h no plano completo. As etapas 2 e 3 podem começar antes da E3.01 terminar, porque o índice de histórico não depende do split; as etapas 4 e 5 não.

## 5. O que este plano deixa de fora, e o custo de deixar

| Cortado | Consequência |
|---|---|
| Checagem R0 com os modelos liberados | sem âncora no número publicado; fica como opcional de 1 a 2 h |
| Correlação com as colunas do artefato | definição dos atributos sem conferência externa |
| Sensibilidade com treino de um fold | o protocolo inconsistente do artigo (p. 11) fica só declarado |

Ponto que não muda: a replicação compara sistemas e não responde à QP2. A cabeça linear global sobre `[CLS ‖ m]` (E6.02) continua sendo a comparação que isola o gate.


---

## 6. Instruções para o executor (Claude Code)

Leia esta seção inteira antes do primeiro comando. Ela prevalece sobre as seções 2 e 4 onde houver diferença, porque incorpora as decisões D15 a D18 de 10/12. O `CLAUDE.md` do repositório continua valendo, em especial as seções 1 e 7.

### 6.1 Contexto e limites

1. Objetivo: replicação parcial de Alkhazi et al. (2020) com 15 atributos (D16), servindo de sistema de comparação na subquestão da D17. Leia antes: `DECISIONS.md` (D2, D6, D10, D11, D13, D15 a D18) e o PDF `Alkhazi 2020 ASC.pdf`, §4 (pp. 6 a 8 do preprint) e §6.1 (p. 11).
2. Ambiente: Windows nativo, `.venv\Scripts\python`, base em `data/interim/bugs.sqlite` (ver `AMBIENTE_WINDOWS.md`). Dependências novas (`scikit-learn`, `nltk`, `pyarrow`) só com autorização do pesquisador; registre em `requirements.txt`. Os recursos do NLTK (`stopwords`) exigem download: peça autorização antes. Sem nenhuma outra chamada de rede. Não baixe o binário `svm_rank` nem clone repositórios.
3. Não invente definição. Onde o artigo é omisso, use a regra desta seção e marque no código e no `NOTES.md` como "[não especificado no artigo]; regra do projeto".
4. Cada arquivo criado ou alterado leva no cabeçalho autor, data e hora com minutos (regra do projeto).
5. `outputs/` só recebe agregados. Desenvolvedores aparecem só pseudonimizados (`data/interim/pseudonym.key`, como em `16_make_samples.py`). Atributos e escores por par ficam em `data/interim/`, fora do git.
6. Semente fixa 20261210 em toda amostragem e no `LinearSVC`.
7. Antes e depois de todo JOIN ou deduplicação, imprima linhas e `bug_id` distintos (`CLAUDE.md`, §7.4).

### 6.2 Pré-requisitos e condição de parada

- Os scripts 23 e 24 podem rodar já. Use a população FIXED da D10 e as strings de author brutas, e grave um aviso na saída: "identidades provisórias até a execução da D11".
- Os scripts 25 e 26 exigem o arquivo de split da E3.01 (atribuição treino, validação, teste por (projeto, `bug_id`)) e o mapeamento de identidades da D11. Se algum não existir, pare, não crie um split próprio e reporte ao pesquisador.

### 6.3 Regras comuns aos atributos

- Par avaliado: (b, d), com b um bug da base FIXED e d um candidato pela D15: author com algum commit com `commit_time` < `report_time(b)` no mesmo projeto.
- Corte temporal (D6): todo evento usado para (b, d) tem `commit_time` < `report_time(b)`. Vale para bugs de treino, validação e teste.
- "Último ano": intervalo [`report_time(b)` − 365 dias, `report_time(b)`).
- Texto do bug, Br: `summary` sem o prefixo `Bug <id> - ` concatenado com `description` (vazia vira texto vazio).
- Pré-processamento (p. 3): tokenização, remoção de pontuação, minúsculas, stop words do NLTK (inglês), Porter Stemmer do NLTK.
- TF-IDF: um vetorizador por projeto, ajustado sobre todos os documentos (Br, mensagens de commit, documentos de API) com data anterior ao primeiro `report_time` da validação; os documentos de API não têm data e entram todos. IDF pela Eq. 1 (p. 3), log(N/DF), implementado à mão ou com `smooth_idf=False` e subtração do +1; registre qual. O mesmo vetorizador serve treino, validação e teste.
- Cosseno (Eq. 2, p. 3). Corpus vazio para (b, d): o atributo vale 0.
- Escala: min-max ajustado nos pares de treino, aplicado a todos os 15 atributos; valores de validação e teste fora do intervalo são truncados em [0, 1].

### 6.4 Definição operacional dos 15 atributos

| φ | Corpus de d, anterior a `report_time(b)` | Cálculo |
|---|---|---|
| φ5 a φ7 | um documento de API por arquivo tocado por d no último ano: concatenação das `description` de `api_descriptions__<proj>` cujos `id` aparecem em `index_id` de `api_descriptions__<proj>_files` para aquele `file_name` | máximo, média e soma do cosseno entre Br e cada documento |
| φ8 | os mesmos documentos fundidos em um | cosseno |
| φ9 a φ11 | bugs FIXED em que d é author de um commit vinculado | máximo, média e soma do cosseno entre Br e cada Br' |
| φ12 | esses bugs fundidos | cosseno |
| φ13 | bugs de φ9 com commit de d no último ano | contagem |
| φ14 | último `commit_time` de d em bug FIXED | (meses inteiros entre as datas, arredondado para baixo, + 1)⁻¹; 0 sem histórico |
| φ18 | arquivos tocados por d (`files` dos seus commits) | número de nomes de arquivo citados em Br que estão nesse conjunto |
| φ19 a φ21 | mensagens (`log`) não vazias dos commits de d em `bug_commit`, deduplicadas por hash de commit | máximo, média e soma do cosseno |
| φ22 | essas mensagens fundidas | cosseno |

Detalhes que precisam de verificação antes do uso:
1. Casamento de caminhos para φ5 a φ8. `files` pode trazer caminhos com espaço ("Eclipse UI/..."): separe por quebra de linha ou pelo delimitador real, inspecionado em amostra, nunca por espaço. Normalize os dois lados (barra, caixa, prefixo do projeto) e, na falta de casamento exato, case por nome de arquivo só quando o nome for único no projeto. Reporte em `outputs/23_` a fração de arquivos tocados que casam, por projeto e por regra. Se ficar abaixo de 50% em algum projeto, pare e reporte antes de calcular φ5 a φ8.
2. Nomes de arquivo em Br para φ18: regex para `Nome.java` e para nomes qualificados `pkg.Classe` (convertidos para `Classe.java`); compare por nome de arquivo. Mostre 20 bugs de amostra (só `bug_id` e os nomes extraídos) para validação do pesquisador.
3. O `log` de `bug_commit` se repete entre linhas do mesmo commit: deduplique pelo hash `commit`.

### 6.5 Scripts

| Script | Faz | Saída versionada |
|---|---|---|
| `23_alkhazi_history.py` | índices por projeto e desenvolvedor, ordenados por `commit_time`: bugs FIXED, arquivos tocados, logs, documentos de API por arquivo; casamento de caminhos (6.4, item 1) | `outputs/23_alkhazi_history.txt`: contagens por projeto, frações de casamento, tamanho médio dos corpora |
| `24_alkhazi_features.py` | os 15 atributos para todos os pares (b, d) da população, com o vetorizador de 6.3; grava `data/interim/alkhazi_features.parquet` | `outputs/24_alkhazi_features.txt`: pares por projeto, fração de zeros por atributo, média e quantis antes da escala, resultado dos testes de 6.6 |
| `25_alkhazi_rank.py` | transformação pareada no treino (D15: uma consulta por bug, cada positivo contra cada negativo da consulta, sem pares entre positivos; bugs de treino sem positivo entre os candidatos ficam fora do treino e são contados); `LinearSVC(loss="hinge", fit_intercept=False)` com C em {0,001; 0,01; 0,1; 1; 10}, escolhido pelo MRR da validação; variantes L2R+ (15), L2R (sem φ19 a φ22) e Random; grava escores de validação e teste em `data/interim/` | `outputs/25_alkhazi_rank.txt`: pares de treino por projeto, C escolhido, pesos de L2R+ por projeto (ordem e valor) |
| `26_alkhazi_eval.py` | top-1, top-3, MRR, Accuracy@5 e @10 no teste; RR por bug em `data/interim/` para o pipeline estatístico; desempate pela ordem do pseudônimo do candidato; bug de teste sem positivo entre os candidatos conta RR = 0 | `outputs/26_alkhazi_eval.txt` |

Se o número de pares de treino estourar a memória, amostre negativos por consulta com semente fixa, registre a taxa e marque como desvio.

### 6.6 Testes obrigatórios (gravados em `outputs/24_` e `25_`)

1. Não vazamento: para 200 pares sorteados, recalcule cada atributo a partir de uma cópia do histórico truncada em `report_time(b)` e confira igualdade; conte também eventos com `commit_time` ≥ `report_time(b)` presentes nos corpora usados (tem de ser 0).
2. Positivo fora dos candidatos: conte os bugs de teste em que nenhum author é candidato.
3. Sanidade: L2R+ acima de Random em top-1 nos quatro projetos. Se falhar, pare e reporte antes de qualquer outra análise.

### 6.7 Registro

Ao fim de cada script, acrescente uma etapa no `NOTES.md` (o que foi feito, consultas, resultados, itens não confirmados, efeito no desenho) e, para qualquer escolha não prevista aqui, abra uma entrada em `DECISIONS.md` como aberta e pare. Não compare números com a Figura 4 do artigo além de reportar Accuracy@5 e @10 lado a lado.
