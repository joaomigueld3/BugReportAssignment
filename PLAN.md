<!-- Editado por: Gemini | Data: 2026-12-19 19:31 -->

# PLAN.md: Protocolo Experimental e Especificação da Base (HybridBugRank)

Este arquivo consolida as decisões fechadas em `DECISIONS.md` (D1 a D18) para a fase de preparação da base experimental, modelagem, ablação, replicações parciais e avaliação estatística. Ele complementa `CLAUDE.md` após o encerramento da fase exploratória (scripts `01_` a `22_`).

---

## 1. Fonte de Dados, População e Rótulo

1. **Fonte primária (`D1`):** banco SQLite `data/interim/bugs.sqlite` restaurado de `SQL_BugDatabase_Dump.7z` e validado contra MySQL 8.0 (35 tabelas idênticas). Projetos incluídos: `BIRT`, `Eclipse UI`, `JDT` e `SWT`. AspectJ e Tomcat permanecem excluídos.
2. **População-base (`D10`):** tabela `bug_commit` filtrada por resolução `FIXED` (`UPPER(status) LIKE '% FIXED'`). Chave única de *bug report*: `(project, bug_id)`. Total esperado: **29.383 *bug reports*** (`BIRT`: 6.658; `Eclipse UI`: 8.854; `JDT`: 8.277; `SWT`: 5.594). Ficam excluídos os 1.398 *bug reports* abertos, com status vazio ou com resolução `WONTFIX`, `WORKSFORME`, `INVALID` ou `NOT_ECLIPSE`.
3. **Deduplicação de *commits*:** cada *bug report* pode ter múltiplos *commits* e eventuais linhas repetidas por `(project, bug_id, commit)`. A base `E3.01` audita conflitos de `author` e `commit_time` por `(project, bug_id, commit)` antes de deduplicar e reporta as contagens antes e depois de cada junção ou filtro.
4. **Rótulo e múltiplos positivos (`D2`, `D13`):** o *ground truth* é o `author` do *commit* vinculado ao *bug report*, após resolução de identidades (`D11`). Em *bug reports* com mais de um `author`, todos os `author` distintos daquele `(project, bug_id)` são rótulos positivos (`bug_authors`).
5. **Resolução de identidades (`D11`):** unificação híbrida revisada por projeto, registrada em `data/interim/d11_author_map.csv` após conferência humana explícita sobre `data/interim/d11_proposals.csv`. Todos os identificadores pessoais em saídas versionadas (`outputs/`) usam pseudônimos gerados via HMAC-SHA256 com `data/interim/pseudonym.key`.

---

## 2. Campos Derivados e Particionamento Temporal

1. **Prioridade e severidade (`D3`):** extraídas de `importance` via `^P([1-5]) (\w+)$`, separando `priority` (`P1` a `P5`) e `severity` (`blocker`, `critical`, `major`, `normal`, `minor`, `trivial`, `enhancement`). O tratamento específico de `enhancement` e dos pesos de níveis é parametrizado na etapa do Ramo B (`E3.05`).
2. **Proxy de tempo de correção (`D4`):** `days_to_first_commit = (first_commit_time - report_time) / 86400.0`, onde `first_commit_time` é o menor `commit_time` entre os *commits* do `(project, bug_id)`. Intervalos negativos e outliers permanecem auditados e declarados como limitação.
3. **Texto de entrada (`Branch A` e `TF-IDF`):** `summary_clean` obtido pela remoção do prefixo `^Bug \d+ [\u2013-] ` em `summary`, associado a `description` (string vazia quando ausente).
4. **Particionamento cronológico (`D6`, `E3.01`):** por projeto, ordenação determinística por `(report_time, bug_id)` crescente, particionada em **80% treino, 10% validação e 10% teste** (`int(n * 0.8)`, `int(n * 0.9) - int(n * 0.8)`, restante), gravada em `data/interim/e301_splits.csv` e `data/interim/e301_base.sqlite`. Nenhum experimento pode gerar partição própria.
5. **Corte temporal estrito (`D6`):** qualquer atributo, métrica de desenvolvedor, estatística ou vocabulário calculado para avaliar um *bug report* `b` utiliza exclusivamente eventos com `commit_time < report_time(b)` e exclui eventos do próprio `(project, bug_id)`. Exceção declarada (replicação parcial de Alkhazi et al., 2020): o vocabulário e o peso `IDF` da Eq. 1 (`25_alkhazi_history_gem.py`) são ajustados uma única vez por projeto sobre todos os documentos `Br` e `log` anteriores ao primeiro `report_time` da validação; assim, *bug reports* iniciais do próprio conjunto de treino enxergam frequências de termos posteriores dentro do treino, enquanto validação e teste permanecem isolados do ajuste.

---

## 3. Conjunto de Candidatos e Contrato Único de Avaliação

1. **Conjunto de candidatos `C(b)` (`D15`):** para qualquer *bug report* `b` de um projeto, `C(b)` é composto por todos os `canonical_author` daquele projeto na base `FIXED` (`bug_commits`) cujo primeiro *commit* (`min(commit_time)`) satisfaz `commit_time < report_time(b)`.
2. **Uniformidade entre sistemas:** `HybridBugRank`, as variantes de ablação, as replicações adaptadas de Alkhazi et al. (2020) e Saxena e Gupta (2024, DDRS), o classificador base de Zaidi et al. (2022) e as baselines triviais (`E3.09`) operam sobre exatamente a mesma base `e301_base.sqlite`, o mesmo `e301_splits.csv` e os mesmos candidatos `C(b)`.
3. **Contrato único de saída:** todo modelo gera suas predições no esquema padrão `(project, bug_id, candidate_pseudo, score)` em `data/interim/`.
4. **Módulo único de avaliação e estatística (`D18`, `E6.01`):**
   - **Métricas principais:** `top-1`, `top-3`, `MRR` e `Reciprocal Rank (RR)` por *bug report* (`Accuracy@5` e `Accuracy@10` como leitura auxiliar descritiva).
   - **Acerto multi-autor (`D13`):** acerto em `top-k` quando ao menos um positivo aparece entre os `k` primeiros; `RR` é o inverso da menor posição ocupada por um positivo.
   - **Positivo fora de `C(b)`:** permanece no teste com `RR = 0.0` e contagem reportada.
   - **Desempate:** ordem lexicográfica crescente de `candidate_pseudo`.
   - **Agregação de *seeds* (`D18`):** sistemas estocásticos (5 *seeds*) entram com a média do `RR` por *bug report* entre *seeds*; sistemas determinísticos entram com seu `RR` por *bug report*.
   - **Testes estatísticos (`D18`):** Wilcoxon pareado sobre o `RR` por *bug report*, Cliff's Delta, correção de Holm sobre a família completa declarada a priori, e *bootstrap* percentil de 95% (10.000 reamostragens, semente fixa `20261210`).

---

## 4. Mapa de Scripts da Fase Experimental

| Ordem | Script | Card / Decisão | Estado |
|---|---|---|---|
| `23` | `23_d11_identities_gem.py` | `D11`: geração e aplicação do mapa de identidades por projeto | Implementado (`--propose` e `--apply`) |
| `24` | `24_e301_build_base_gem.py` | `E3.01`: construção da base `e301_base.sqlite`, splits e candidatos `C(b)` | Implementado (validado em `--dry-run`; aguarda D11) |
| `25+` | `E3.09`, `E3.05`, `E6.01`, `E5/E6` | Baselines triviais, métricas Branch B, módulo estatístico e `HybridBugRank` | Pendente |
| `25`–`28` (Alkhazi) | Replicação parcial adaptada de Alkhazi et al. (2020) | `D17`: ver `Gemini/Replicacao_Alkhazi_2020/planos/plano_replicacao_alkhazi_gem.md` | Concluído (auditado e corrigido em `2026-12-19`) |
| DDRS | Replicação enxuta de Saxena & Gupta (2024) | `E4.01` / `D17`: Fase 1 via `E3.05` + Fase 2 TF-IDF | Planejado |

---

## 5. Regras de Reprodutibilidade e Privacidade

1. Semente fixa `20261210` em toda amostragem e treinamento.
2. Toda gravação em texto usa `encoding="utf-8"` e terminadores LF (`\n`).
3. Arquivos em `data/interim/` permanecem fora do controle de versão (`.gitignore`).
4. Arquivos em `outputs/` contêm exclusivamente contagens agregadas, estatísticas e identificadores pseudonimizados (`dev_<hash>`).
5. Escopo de dados: o dataset Jira e GitBugs continuam estritamente fora do escopo deste projeto.
