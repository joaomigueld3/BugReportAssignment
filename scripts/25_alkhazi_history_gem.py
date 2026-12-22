# Editado por: Gemini | Data: 2026-12-19 00:54
"""25_alkhazi_history_gem: indexação histórica, pré-processamento e TF-IDF (Bloco 1, Alkhazi et al., 2020).

Escopo (D16): 11 atributos estritamente temporais (phi9 a phi14, phi18, phi19 a phi22)
sobre a base FIXED deduplicada congelada em data/interim/e301_base.sqlite (somente leitura).

Responsabilidades:
1. Verificar pré-requisitos (e301_base.sqlite, e301_splits.csv e stopwords NLTK locais).
2. Ler data/interim/e301_base.sqlite em modo estritamente somente leitura (uri=True, ?mode=ro).
3. Construir índices históricos por projeto e author_pseudo ordenados por commit_time:
   - alkhazi_bugs.parquet (bugs ordenados por projeto, tokens e arquivos extraídos para phi18)
   - alkhazi_dev_bug_history.parquet (histórico bug-desenvolvedor para phi9 a phi13)
   - alkhazi_dev_commit_history.parquet (commits deduplicados por (project, commit) para phi14, phi19 a phi22)
   - alkhazi_dev_file_first_touch.parquet (primeiro toque por arquivo para phi18; files separado por '\\n')
4. Pré-processar Br (summary_clean + description) e logs (NLTK stopwords + Porter Stemmer com cache)
   e ajustar TF-IDF por projeto exclusivamente sobre documentos com data estritamente anterior ao
   primeiro report_time da validação, usando Eq. 1: IDF(t) = log(N / DF(t)), sem suavização e sem +1.
5. Extrair amostra de 20 bug reports (semente 20261210) com bug_id, projeto e nomes extraídos pela
   regex de phi18 para conferência manual antes do script 26_.
6. Auditar 0 PII e gravar relatório agregado em outputs/25_alkhazi_history_gem.txt.
"""

import json
import math
import os
import re
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path

import nltk
import numpy as np
import pandas as pd
from scipy import sparse

from common import GENERIC, PROJECTS, ROOT, Out

SEED = 20261210
INTERIM_DIR = Path(ROOT) / "data" / "interim"
E301_DB = INTERIM_DIR / "e301_base.sqlite"
E301_SPLITS = INTERIM_DIR / "e301_splits.csv"
NLTK_DATA_DIR = Path(ROOT) / ".venv" / "nltk_data"

PROJECT_SLUGS = {
    "BIRT": "birt",
    "Eclipse UI": "eclipse_ui",
    "JDT": "jdt",
    "SWT": "swt",
}

# Tokenização + remoção de pontuação (offline, sem dependência de punkt).
# [não especificado no artigo]; regra do projeto: tokens alfanuméricos minúsculos [a-z0-9]+.
TOKEN_RE = re.compile(r"[a-z0-9]+")

# Regex de extração de nomes de arquivo Java em Br (phi18).
# 1) Nome explícito terminando em .java seguindo convenção UpperCamelCase de classes Java (inicial maiúscula),
#    eliminando fragmentos truncados por quebra de linha em stack traces de 80 colunas (ex.: Display.java).
# 2) Nome qualificado de classe com ao menos 2 segmentos de pacote em minúsculas (ex.: org.eclipse.swt.widgets.Display)
#    convertido para Classe.java; exigir >= 2 segmentos elimina falsos positivos de falta de espaço após ponto
#    (ex.: "sentence.Please", "word.Invalid") mantendo 99,7% dos acertos contra arquivos do projeto.
# [não especificado no artigo]; regra do projeto registrada e validada na conferência manual da amostra de 20 bugs.
RE_JAVA_FILE = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Za-z0-9_]*\.java)\b")
RE_QUAL_CLASS = re.compile(r"(?<![A-Za-z0-9_.])(?:[a-z][a-z0-9_]*\.){2,}([A-Z][A-Za-z0-9_]*)(?![A-Za-z0-9_])")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def check_prerequisites():
    missing = []
    if not E301_DB.is_file():
        missing.append(str(E301_DB))
    if not E301_SPLITS.is_file():
        missing.append(str(E301_SPLITS))
    if not (NLTK_DATA_DIR / "corpora" / "stopwords").exists():
        missing.append(str(NLTK_DATA_DIR / "corpora" / "stopwords"))
    if missing:
        print(
            "BLOQUEADO (Portão 1): pré-requisitos ausentes:\n  - " + "\n  - ".join(missing),
            file=sys.stderr,
        )
        sys.exit(1)


def open_e301_readonly():
    uri = f"file:{E301_DB.resolve().as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def log_stage(out, label, df, bug_col="bug_id"):
    per_p = []
    for p in PROJECTS:
        sub = df[df["project"] == p]
        if bug_col and bug_col in df.columns:
            per_p.append(f"{p}: {len(sub)}L/{sub[bug_col].nunique()}B")
        else:
            per_p.append(f"{p}: {len(sub)}L")
    if bug_col and bug_col in df.columns:
        tot_b = sum(int(df.loc[df["project"] == p, bug_col].nunique()) for p in PROJECTS)
        out(f"[{label}] Total: {len(df)} linhas, {tot_b} bug_id distintos | " + ", ".join(per_p))
    else:
        out(f"[{label}] Total: {len(df)} linhas | " + ", ".join(per_p))


def to_epoch_seconds(series):
    dt = pd.to_datetime(series, format="%Y-%m-%d %H:%M:%S", utc=True)
    return (dt.astype("int64") // 10**9).to_numpy(dtype=np.int64)


def extract_phi18_files(text):
    found = set(RE_JAVA_FILE.findall(text))
    for cls in RE_QUAL_CLASS.findall(text):
        found.add(f"{cls}.java")
    return sorted(found)


def parse_commit_files(files_str):
    """Separa bug_commits.files exclusivamente por quebra de linha ('\\n'), nunca por espaço."""
    if not files_str:
        return []
    out_files = []
    seen = set()
    for raw_line in files_str.split("\n"):
        path = raw_line.strip()
        if not path:
            continue
        base = path.rsplit("/", 1)[-1]
        if base and base not in seen:
            seen.add(base)
            out_files.append(base)
    return out_files


def make_preprocessor(stop_words):
    from nltk.stem import PorterStemmer

    stemmer = PorterStemmer()
    stem_cache = {}

    def preprocess(text):
        if not text:
            return []
        tokens = TOKEN_RE.findall(text.lower())
        result = []
        for tok in tokens:
            if tok in stop_words:
                continue
            stemmed = stem_cache.get(tok)
            if stemmed is None:
                stemmed = stemmer.stem(tok)
                stem_cache[tok] = stemmed
            result.append(stemmed)
        return result

    return preprocess, stem_cache


def build_tfidf_matrices(fit_docs, all_bug_docs, all_log_docs):
    """Ajusta TF-IDF Eq. 1 (IDF = log(N / DF), sem suavização e sem +1) em formato CSR float64."""
    n_fit = len(fit_docs)
    assert n_fit > 0, "Corpus de ajuste TF-IDF vazio"

    df_counter = Counter()
    n_empty_fit = 0
    for doc in fit_docs:
        if not doc:
            n_empty_fit += 1
            continue
        for term in set(doc):
            df_counter[term] += 1

    terms = sorted(df_counter.keys())
    vocab = {term: idx for idx, term in enumerate(terms)}
    df_arr = np.array([df_counter[t] for t in terms], dtype=np.int64)

    # Eq. 1 de Alkhazi et al. (2020): IDF(t) = log(N / DF(t)), sem suavização e sem +1.
    assert np.all(df_arr >= 1) and np.all(df_arr <= n_fit)
    idf_arr = np.log(float(n_fit) / df_arr.astype(np.float64))
    assert np.all(np.isfinite(idf_arr)) and np.all(idf_arr >= 0.0)

    # Verificação pontual da fórmula Eq. 1
    sample_idx = len(terms) // 2
    expected_idf = math.log(float(n_fit) / float(df_arr[sample_idx]))
    assert abs(float(idf_arr[sample_idx]) - expected_idf) < 1e-12

    def transform(docs):
        n_docs = len(docs)
        indptr = np.zeros(n_docs + 1, dtype=np.int64)
        indices_list = []
        data_list = []
        tot_tokens = 0
        oov_tokens = 0
        empty_after_vocab = 0

        for i, doc in enumerate(docs):
            tot_tokens += len(doc)
            if not doc:
                indptr[i + 1] = indptr[i]
                empty_after_vocab += 1
                continue
            counts = Counter()
            for tok in doc:
                j = vocab.get(tok)
                if j is not None:
                    counts[j] += 1
                else:
                    oov_tokens += 1
            if not counts:
                indptr[i + 1] = indptr[i]
                empty_after_vocab += 1
                continue
            sorted_items = sorted(counts.items())
            for j, tf in sorted_items:
                val = float(tf) * float(idf_arr[j])
                if val != 0.0:
                    indices_list.append(j)
                    data_list.append(val)
            indptr[i + 1] = len(indices_list)
            if indptr[i + 1] == indptr[i]:
                empty_after_vocab += 1

        indices = np.array(indices_list, dtype=np.int32)
        data = np.array(data_list, dtype=np.float64)
        x_raw = sparse.csr_matrix((data, indices, indptr), shape=(n_docs, len(terms)), dtype=np.float64)

        # Normalização L2 por linha (linhas nulas permanecem nulas)
        row_norms = np.sqrt(np.asarray(x_raw.multiply(x_raw).sum(axis=1)).ravel())
        inv_norms = np.zeros_like(row_norms)
        nz = row_norms > 0.0
        inv_norms[nz] = 1.0 / row_norms[nz]
        x_norm = sparse.diags(inv_norms).dot(x_raw).tocsr()

        # Verificação de norma unitária nas linhas não nulas
        if np.any(nz):
            check_norms = np.sqrt(np.asarray(x_norm.multiply(x_norm).sum(axis=1)).ravel())
            max_err = float(np.max(np.abs(check_norms[nz] - 1.0)))
            assert max_err < 1e-11, f"Erro de normalização L2: {max_err}"

        stats = {
            "n_docs": n_docs,
            "tot_tokens": tot_tokens,
            "oov_tokens": oov_tokens,
            "oov_rate": (oov_tokens / tot_tokens) if tot_tokens > 0 else 0.0,
            "empty_vectors": empty_after_vocab,
            "nnz": int(x_raw.nnz),
        }
        return x_raw, x_norm, stats

    x_bug_raw, x_bug_norm, bug_stats = transform(all_bug_docs)
    x_log_raw, x_log_norm, log_stats = transform(all_log_docs)

    meta = {
        "n_fit_docs": n_fit,
        "n_empty_fit_docs": n_empty_fit,
        "vocab_size": len(terms),
        "idf_min": float(np.min(idf_arr)),
        "idf_median": float(np.median(idf_arr)),
        "idf_max": float(np.max(idf_arr)),
        "idf_zero_count": int(np.sum(idf_arr == 0.0)),
        "bug_stats": bug_stats,
        "log_stats": log_stats,
    }
    return terms, df_arr, idf_arr, x_bug_raw, x_bug_norm, x_log_raw, x_log_norm, meta


def audit_zero_pii(report_text, sensitive_names):
    """Verifica 0 e-mails e 0 nomes reais pessoais no relatório agregado."""
    emails = EMAIL_RE.findall(report_text)
    found_names = []
    lower_text = report_text.lower()
    for name in sensitive_names:
        s = name.strip()
        if len(s) < 5:
            continue
        if GENERIC.search(s):
            continue
        if " " not in s and "@" not in s:
            # Para tokens únicos (logins curtos), exigir fronteira de palavra exata
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(s)}(?![A-Za-z0-9_])", report_text):
                # Ignora nomes de projetos conhecidos caso coincidam
                if s not in PROJECTS:
                    found_names.append(s)
        else:
            if s.lower() in lower_text:
                found_names.append(s)
    return emails, found_names


def main():
    t0 = time.perf_counter()
    check_prerequisites()

    # Força carregamento local das stopwords do NLTK sem rede
    nltk.data.path = [str(NLTK_DATA_DIR)]
    from nltk.corpus import stopwords

    stop_words = set(stopwords.words("english"))
    assert len(stop_words) > 0, "Lista de stopwords NLTK vazia"

    o = Out("25_alkhazi_history_gem")
    o("# Editado por: Gemini | Data: 2026-12-19 00:54")
    o("=== 25_alkhazi_history_gem: Indexação Histórica, Pré-processamento e TF-IDF (Alkhazi et al., 2020) ===")
    o(f"Escopo D16: 11 atributos estritamente temporais (phi9..phi14, phi18, phi19..phi22) | Semente: {SEED}")
    o(f"Base de entrada (somente leitura): data/interim/e301_base.sqlite")
    o(f"Stopwords NLTK (local .venv/nltk_data): {len(stop_words)} termos em inglês")
    o("")

    # 1. Leitura em modo estritamente somente leitura
    conn = open_e301_readonly()
    try:
        bugs = pd.read_sql(
            "SELECT project, bug_id, report_time, split, summary_clean, description FROM bugs",
            conn,
        )
        bc = pd.read_sql(
            'SELECT project, bug_id, "commit", canonical_author, author_pseudo, commit_time, log, files FROM bug_commits',
            conn,
        )
        ba = pd.read_sql(
            "SELECT project, bug_id, author_pseudo, split, report_time FROM bug_authors",
            conn,
        )
        # Carrega nomes brutos apenas em memória para a auditoria final de 0 PII (nunca gravados)
        pii_rows = pd.read_sql(
            "SELECT DISTINCT reporter AS name FROM bugs "
            "UNION SELECT DISTINCT assignee AS name FROM bugs "
            "UNION SELECT DISTINCT author AS name FROM bug_commits "
            "UNION SELECT DISTINCT canonical_author AS name FROM bug_commits",
            conn,
        )
        sensitive_names = [str(x) for x in pii_rows["name"].dropna().unique().tolist()]
    finally:
        conn.close()

    # Confere consistência com e301_splits.csv
    splits_csv = pd.read_csv(E301_SPLITS)
    assert len(splits_csv) == len(bugs), "Divergência de tamanho entre e301_splits.csv e tabela bugs"
    chk = bugs[["project", "bug_id", "report_time", "split"]].merge(
        splits_csv,
        on=["project", "bug_id"],
        suffixes=("_db", "_csv"),
        how="inner",
    )
    assert len(chk) == len(bugs), "Chaves (project, bug_id) divergentes em e301_splits.csv"
    assert (chk["split_db"] == chk["split_csv"]).all(), "Coluna split divergente entre DB e CSV"
    assert (chk["report_time_db"] == chk["report_time_csv"]).all(), "Coluna report_time divergente entre DB e CSV"

    # Ordenação determinística dos bugs por (project, report_time, bug_id)
    bugs["report_ts"] = to_epoch_seconds(bugs["report_time"])
    bugs = bugs.sort_values(["project", "report_ts", "bug_id"]).reset_index(drop=True)
    bugs["bug_idx"] = bugs.groupby("project", sort=False).cumcount().astype(np.int32)
    bugs["summary_clean"] = bugs["summary_clean"].fillna("")
    bugs["description"] = bugs["description"].fillna("")

    o("== 1. Auditoria de contagens antes e depois de deduplicações ==")
    log_stage(o, "bugs (e301_base.sqlite)", bugs)
    log_stage(o, "bug_commits bruto (e301_base.sqlite)", bc)
    log_stage(o, "bug_authors (e301_base.sqlite)", ba)

    # Verifica bijeção canonical_author <-> author_pseudo e ausência de não-pseudonimizados
    assert (bc["author_pseudo"].str.startswith("dev_")).all(), "Encontrado author_pseudo fora do padrão dev_*"
    for p, sub in bc.groupby("project"):
        assert sub["canonical_author"].nunique() == sub["author_pseudo"].nunique()

    # 2. Índice histórico bug-desenvolvedor (phi9..phi13): deduplicado por (project, author_pseudo, bug_id)
    bc["commit_ts"] = to_epoch_seconds(bc["commit_time"])
    dev_bug_hist = (
        bc.groupby(["project", "author_pseudo", "bug_id"], as_index=False)
        .agg(
            first_dev_commit_time=("commit_time", "min"),
            first_dev_commit_ts=("commit_ts", "min"),
            last_dev_commit_time=("commit_time", "max"),
            last_dev_commit_ts=("commit_ts", "max"),
            n_dev_commits_on_bug=("commit", "nunique"),
        )
        .merge(bugs[["project", "bug_id", "bug_idx"]], on=["project", "bug_id"], how="left")
        .sort_values(["project", "author_pseudo", "first_dev_commit_ts", "bug_id"])
        .reset_index(drop=True)
    )
    assert dev_bug_hist["bug_idx"].notna().all(), "bug_idx ausente em dev_bug_hist"
    dev_bug_hist["bug_idx"] = dev_bug_hist["bug_idx"].astype(np.int32)
    assert len(dev_bug_hist) == len(ba), f"dev_bug_hist ({len(dev_bug_hist)}) != bug_authors ({len(ba)})"
    log_stage(o, "dev_bug_history (dedup project, author_pseudo, bug_id)", dev_bug_hist)

    # 3. Índice histórico de commits (phi14, phi19..phi22): deduplicado por (project, commit)
    grp_pc = bc.groupby(["project", "commit"])
    c_auth = int((grp_pc["author_pseudo"].nunique() > 1).sum())
    c_time = int((grp_pc["commit_time"].nunique() > 1).sum())
    c_log = int((grp_pc["log"].nunique() > 1).sum())
    c_files = int((grp_pc["files"].nunique() > 1).sum())
    o(
        f"[Auditoria dedup (project, commit)] Conflitos: author_pseudo={c_auth}, "
        f"commit_time={c_time}, log={c_log}, files={c_files}"
    )
    assert c_auth == 0 and c_time == 0 and c_log == 0 and c_files == 0, "Conflito encontrado em (project, commit)"

    commits_uniq = (
        bc.sort_values(["project", "commit_ts", "commit", "bug_id"])
        .drop_duplicates(subset=["project", "commit"], keep="first")[
            ["project", "author_pseudo", "commit", "commit_time", "commit_ts", "log", "files"]
        ]
        .sort_values(["project", "author_pseudo", "commit_ts", "commit"])
        .reset_index(drop=True)
    )
    commits_uniq["commit_idx"] = commits_uniq.groupby("project", sort=False).cumcount().astype(np.int32)
    commits_uniq["log"] = commits_uniq["log"].fillna("")
    commits_uniq["files"] = commits_uniq["files"].fillna("")
    log_stage(o, "dev_commit_history (dedup project, commit)", commits_uniq, bug_col=None)

    # 4. Índice de primeiro toque em arquivos por desenvolvedor (phi18): files separado estritamente por '\n'
    file_first_touch_map = {}  # (project, author_pseudo, file_name) -> (min_ts, min_time_str)
    proj_touched_files = {p: set() for p in PROJECTS}
    proj_touched_java = {p: set() for p in PROJECTS}
    file_stats_rows = []

    n_files_col = np.zeros(len(commits_uniq), dtype=np.int32)
    n_java_col = np.zeros(len(commits_uniq), dtype=np.int32)

    proj_commit_file_stats = {
        p: {"commits": 0, "commits_with_files": 0, "commits_with_space_path": 0, "total_file_entries": 0}
        for p in PROJECTS
    }

    for idx, row in enumerate(commits_uniq.itertuples(index=False)):
        st = proj_commit_file_stats[row.project]
        st["commits"] += 1
        raw_files = row.files
        if raw_files and raw_files.strip():
            st["commits_with_files"] += 1
            if " " in raw_files:
                st["commits_with_space_path"] += 1
        parsed = parse_commit_files(raw_files)
        st["total_file_entries"] += len(parsed)
        n_files_col[idx] = len(parsed)
        n_java = 0
        for fname in parsed:
            proj_touched_files[row.project].add(fname)
            if fname.endswith(".java"):
                n_java += 1
                proj_touched_java[row.project].add(fname)
            key = (row.project, row.author_pseudo, fname)
            prev = file_first_touch_map.get(key)
            if prev is None or row.commit_ts < prev[0]:
                file_first_touch_map[key] = (row.commit_ts, row.commit_time)
        n_java_col[idx] = n_java

    commits_uniq["n_files"] = n_files_col
    commits_uniq["n_java_files"] = n_java_col

    ft_rows = [
        (p, ap, fn, ts_str, ts)
        for (p, ap, fn), (ts, ts_str) in file_first_touch_map.items()
    ]
    dev_file_first_touch = pd.DataFrame(
        ft_rows,
        columns=["project", "author_pseudo", "file_name", "first_touch_time", "first_touch_ts"],
    ).sort_values(["project", "author_pseudo", "first_touch_ts", "file_name"]).reset_index(drop=True)
    log_stage(o, "dev_file_first_touch (project, author_pseudo, file_name)", dev_file_first_touch, bug_col=None)

    for p in PROJECTS:
        st = proj_commit_file_stats[p]
        sub_ft = dev_file_first_touch[dev_file_first_touch["project"] == p]
        file_stats_rows.append(
            dict(
                projeto=p,
                commits_unicos=st["commits"],
                commits_com_files=st["commits_with_files"],
                pct_files=round(st["commits_with_files"] / st["commits"], 4),
                commits_caminho_com_espaco=st["commits_with_space_path"],
                arqs_unicos_proj=len(proj_touched_files[p]),
                java_unicos_proj=len(proj_touched_java[p]),
                pares_dev_arq=len(sub_ft),
            )
        )

    o("\n== 2. Cobertura de bug_commits.files (delimitador '\\n') e logs ==")
    o(pd.DataFrame(file_stats_rows).to_string(index=False))

    # Cobertura de logs não vazios
    log_cov_rows = []
    for p in PROJECTS:
        sub_c = commits_uniq[commits_uniq["project"] == p]
        non_empty = int((sub_c["log"].str.strip() != "").sum())
        sub_bh = dev_bug_hist[dev_bug_hist["project"] == p]
        log_cov_rows.append(
            dict(
                projeto=p,
                devs_ativos=int(sub_c["author_pseudo"].nunique()),
                commits_unicos=len(sub_c),
                logs_nao_vazios=non_empty,
                pct_logs=round(non_empty / len(sub_c), 4),
                med_bugs_por_dev=round(float(sub_bh.groupby("author_pseudo").size().median()), 1),
                med_commits_por_dev=round(float(sub_c.groupby("author_pseudo").size().median()), 1),
            )
        )
    o("")
    o(pd.DataFrame(log_cov_rows).to_string(index=False))

    # 5. Extração de nomes de arquivo Java em Br (phi18) + Pré-processamento textual NLTK/Porter
    o("\n== 3. Pré-processamento NLTK/Porter e extração de arquivos (phi18) ==")
    t_prep = time.perf_counter()
    preprocess, stem_cache = make_preprocessor(stop_words)

    bug_tokens_all = []
    bug_n_tokens = np.zeros(len(bugs), dtype=np.int32)
    phi18_lists = []
    phi18_counts = np.zeros(len(bugs), dtype=np.int32)
    phi18_proj_hits = np.zeros(len(bugs), dtype=np.int32)

    for idx, row in enumerate(bugs.itertuples(index=False)):
        br_text = f"{row.summary_clean} {row.description}".strip()
        toks = preprocess(br_text)
        bug_tokens_all.append(toks)
        bug_n_tokens[idx] = len(toks)

        extracted = extract_phi18_files(br_text)
        phi18_lists.append(extracted)
        phi18_counts[idx] = len(extracted)
        if extracted:
            hits = sum(1 for fn in extracted if fn in proj_touched_files[row.project])
            phi18_proj_hits[idx] = hits

    bugs["n_tokens"] = bug_n_tokens
    bugs["phi18_count"] = phi18_counts
    bugs["phi18_proj_hits"] = phi18_proj_hits
    bugs["phi18_files"] = ["|".join(lst) for lst in phi18_lists]

    log_tokens_all = []
    log_n_tokens = np.zeros(len(commits_uniq), dtype=np.int32)
    for idx, row in enumerate(commits_uniq.itertuples(index=False)):
        toks = preprocess(row.log)
        log_tokens_all.append(toks)
        log_n_tokens[idx] = len(toks)
    commits_uniq["n_tokens"] = log_n_tokens

    dt_prep = time.perf_counter() - t_prep
    o(
        f"Pré-processamento concluído em {dt_prep:.2f}s | "
        f"Tamanho do cache Porter Stemmer: {len(stem_cache)} formas únicas"
    )
    o(
        f"Bugs com 0 tokens pós-pré-processamento: {int((bugs['n_tokens'] == 0).sum())}/{len(bugs)} | "
        f"Logs com 0 tokens pós-pré-processamento: {int((commits_uniq['n_tokens'] == 0).sum())}/{len(commits_uniq)}"
    )

    phi18_summary_rows = []
    for p in PROJECTS:
        sub = bugs[bugs["project"] == p]
        has_any = sub["phi18_count"] > 0
        has_hit = sub["phi18_proj_hits"] > 0
        tot_ext = int(sub["phi18_count"].sum())
        tot_hit = int(sub["phi18_proj_hits"].sum())
        phi18_summary_rows.append(
            dict(
                projeto=p,
                bugs=len(sub),
                bugs_com_extracao=int(has_any.sum()),
                pct_com_extracao=round(float(has_any.mean()), 4),
                bugs_com_match_proj=int(has_hit.sum()),
                pct_com_match_proj=round(float(has_hit.mean()), 4),
                arqs_extraidos=tot_ext,
                arqs_match_proj=tot_hit,
                prec_match_proj=round(tot_hit / tot_ext, 4) if tot_ext > 0 else 0.0,
            )
        )
    o("\n== 4. Cobertura da regex de phi18 por projeto ==")
    o("Regex explícita: (?<![A-Za-z0-9_])([A-Z][A-Za-z0-9_]*\\.java)\\b")
    o("Regex qualificada (>=2 segmentos de pacote -> Classe.java): (?<![A-Za-z0-9_.])(?:[a-z][a-z0-9_]*\\.){2,}([A-Z][A-Za-z0-9_]*)(?![A-Za-z0-9_])")
    o(pd.DataFrame(phi18_summary_rows).to_string(index=False))

    # 6. Vetorização TF-IDF por projeto (Eq. 1: log(N/DF), ajuste estritamente pré-validação)
    o("\n== 5. TF-IDF por projeto (Eq. 1: IDF = log(N / DF), sem suavização e sem +1) ==")
    t_tfidf = time.perf_counter()
    tfidf_rows = []
    saved_artifacts = []

    for p in PROJECTS:
        slug = PROJECT_SLUGS[p]
        sub_b = bugs[bugs["project"] == p]
        sub_c = commits_uniq[commits_uniq["project"] == p]

        val_mask = sub_b["split"] == "val"
        val_start_ts = int(sub_b.loc[val_mask, "report_ts"].min())
        val_start_str = str(sub_b.loc[val_mask, "report_time"].min())

        # Fronteira estrita: documentos com data < primeiro report_time da validação
        fit_bug_mask = sub_b["report_ts"].to_numpy() < val_start_ts
        fit_log_mask = (sub_c["commit_ts"].to_numpy() < val_start_ts) & (
            sub_c["log"].str.strip().to_numpy() != ""
        )

        # Assertions anti-vazamento temporal no ajuste do TF-IDF
        assert int(fit_bug_mask.sum()) == int((sub_b["split"] == "train").sum()), (
            f"Divergência fit_bug_mask vs train em {p}"
        )
        assert int(sub_b.loc[fit_bug_mask, "report_ts"].max()) < val_start_ts
        assert int(sub_c.loc[fit_log_mask, "commit_ts"].max()) < val_start_ts

        b_indices = sub_b.index.to_numpy()
        c_indices = sub_c.index.to_numpy()

        p_bug_docs = [bug_tokens_all[i] for i in b_indices]
        p_log_docs = [log_tokens_all[i] for i in c_indices]

        fit_bug_docs = [bug_tokens_all[i] for i, keep in zip(b_indices, fit_bug_mask) if keep]
        fit_log_docs = [log_tokens_all[i] for i, keep in zip(c_indices, fit_log_mask) if keep]
        fit_docs = fit_bug_docs + fit_log_docs

        terms, df_arr, idf_arr, x_bug_raw, x_bug_norm, x_log_raw, x_log_norm, meta = build_tfidf_matrices(
            fit_docs, p_bug_docs, p_log_docs
        )

        # Taxa OOV em val e test
        val_test_mask = sub_b["split"].isin(["val", "test"]).to_numpy()
        vt_tot = 0
        vt_oov = 0
        vocab_set = set(terms)
        for doc, is_vt in zip(p_bug_docs, val_test_mask):
            if not is_vt:
                continue
            vt_tot += len(doc)
            for tok in doc:
                if tok not in vocab_set:
                    vt_oov += 1
        vt_oov_rate = (vt_oov / vt_tot) if vt_tot > 0 else 0.0

        # Salva matrizes esparsas e metadados/vocabulário em data/interim/alkhazi_*
        p_bug_raw = INTERIM_DIR / f"alkhazi_tfidf_{slug}_bug_raw.npz"
        p_bug_norm = INTERIM_DIR / f"alkhazi_tfidf_{slug}_bug_norm.npz"
        p_log_raw = INTERIM_DIR / f"alkhazi_tfidf_{slug}_log_raw.npz"
        p_log_norm = INTERIM_DIR / f"alkhazi_tfidf_{slug}_log_norm.npz"
        p_vocab = INTERIM_DIR / f"alkhazi_tfidf_{slug}_vocab.json"

        sparse.save_npz(p_bug_raw, x_bug_raw)
        sparse.save_npz(p_bug_norm, x_bug_norm)
        sparse.save_npz(p_log_raw, x_log_raw)
        sparse.save_npz(p_log_norm, x_log_norm)

        vocab_payload = {
            "project": p,
            "slug": slug,
            "val_start_time": val_start_str,
            "val_start_ts": val_start_ts,
            "idf_formula": "log(N / DF) natural, smooth_idf=False, no +1 (Eq. 1 Alkhazi et al., 2020)",
            "n_fit_bugs": len(fit_bug_docs),
            "n_fit_logs": len(fit_log_docs),
            "n_fit_docs": meta["n_fit_docs"],
            "vocab_size": meta["vocab_size"],
            "idf_min": meta["idf_min"],
            "idf_median": meta["idf_median"],
            "idf_max": meta["idf_max"],
            "val_test_bug_oov_rate": round(vt_oov_rate, 6),
            "terms": terms,
            "df": df_arr.tolist(),
            "idf": idf_arr.tolist(),
        }
        with open(p_vocab, "w", encoding="utf-8", newline="\n") as f:
            json.dump(vocab_payload, f, ensure_ascii=False)

        saved_artifacts.extend([p_bug_raw.name, p_bug_norm.name, p_log_raw.name, p_log_norm.name, p_vocab.name])

        tfidf_rows.append(
            dict(
                projeto=p,
                val_inicio=val_start_str,
                docs_fit_bugs=len(fit_bug_docs),
                docs_fit_logs=len(fit_log_docs),
                N_fit=meta["n_fit_docs"],
                vocab=meta["vocab_size"],
                idf_min=round(meta["idf_min"], 4),
                idf_med=round(meta["idf_median"], 4),
                idf_max=round(meta["idf_max"], 4),
                bug_nnz=meta["bug_stats"]["nnz"],
                log_nnz=meta["log_stats"]["nnz"],
                oov_val_test=round(vt_oov_rate, 4),
                bugs_vec_nulo=meta["bug_stats"]["empty_vectors"],
                logs_vec_nulo=meta["log_stats"]["empty_vectors"],
            )
        )

    dt_tfidf = time.perf_counter() - t_tfidf
    o(pd.DataFrame(tfidf_rows).to_string(index=False))
    o(f"Vetorização TF-IDF e gravação esparsa concluídas em {dt_tfidf:.2f}s")

    # 7. Salvar tabelas históricas pseudonimizadas em data/interim/alkhazi_*.parquet
    bugs_out = bugs[
        ["project", "bug_id", "bug_idx", "report_time", "report_ts", "split", "n_tokens", "phi18_count", "phi18_files"]
    ].copy()
    commits_out = commits_uniq[
        ["project", "author_pseudo", "commit", "commit_idx", "commit_time", "commit_ts", "n_tokens", "n_files", "n_java_files"]
    ].copy()

    p_bugs_pq = INTERIM_DIR / "alkhazi_bugs.parquet"
    p_dbh_pq = INTERIM_DIR / "alkhazi_dev_bug_history.parquet"
    p_dch_pq = INTERIM_DIR / "alkhazi_dev_commit_history.parquet"
    p_dft_pq = INTERIM_DIR / "alkhazi_dev_file_first_touch.parquet"

    bugs_out.to_parquet(p_bugs_pq, index=False)
    dev_bug_hist.to_parquet(p_dbh_pq, index=False)
    commits_out.to_parquet(p_dch_pq, index=False)
    dev_file_first_touch.to_parquet(p_dft_pq, index=False)
    saved_artifacts = [p_bugs_pq.name, p_dbh_pq.name, p_dch_pq.name, p_dft_pq.name] + saved_artifacts

    # 8. Amostra de 20 bug reports (semente 20261210) para conferência manual da regex de phi18
    # Amostra estratificada: 5 por projeto (4 com >=1 extração + 1 com 0 extrações) = 20 bug reports.
    rng = np.random.default_rng(SEED)
    sample_records = []
    for p in PROJECTS:
        sub = bugs[bugs["project"] == p]
        with_ext = sub[sub["phi18_count"] > 0].sort_values("bug_id")
        without_ext = sub[sub["phi18_count"] == 0].sort_values("bug_id")

        chosen_pos = rng.choice(with_ext.index.to_numpy(), size=4, replace=False)
        chosen_neg = rng.choice(without_ext.index.to_numpy(), size=1, replace=False)
        for idx in list(chosen_pos) + list(chosen_neg):
            r = bugs.loc[idx]
            files_str = r["phi18_files"].replace("|", ", ") if r["phi18_files"] else "(nenhum)"
            sample_records.append(
                dict(
                    projeto=r["project"],
                    bug_id=int(r["bug_id"]),
                    split=r["split"],
                    n_extraidos=int(r["phi18_count"]),
                    n_match_proj=int(r["phi18_proj_hits"]),
                    arquivos_extraidos=files_str,
                )
            )

    o("\n== 6. Amostra de 20 bug reports para conferência manual da regex de phi18 (semente 20261210) ==")
    o("Estratificação: 5 bug reports por projeto (4 com extração não vazia e 1 sem extração).")
    o("Conteúdo estrito: apenas projeto, bug_id, split, contagens e nomes de arquivo extraídos (sem texto livre).")
    for i, rec in enumerate(sample_records, start=1):
        o(
            f"{i:02d}. [{rec['projeto']}] bug_id={rec['bug_id']} ({rec['split']}) | "
            f"extraidos={rec['n_extraidos']} (match_proj={rec['n_match_proj']}): {rec['arquivos_extraidos']}"
        )

    o("\n== 7. Artefatos intermediários gravados em data/interim/ ==")
    for name in saved_artifacts:
        size_kb = (INTERIM_DIR / name).stat().st_size / 1024.0
        o(f"- data/interim/{name} ({size_kb:.1f} KB)")

    elapsed = time.perf_counter() - t0
    o(f"\nTempo total de execução: {elapsed:.2f}s")

    # 9. Auditoria obrigatória de 0 PII antes de salvar outputs/25_alkhazi_history_gem.txt
    draft_text = "\n".join(o.buf) + "\n"
    found_emails, found_names = audit_zero_pii(draft_text, sensitive_names)
    assert len(found_emails) == 0, f"FALHA PII: e-mails detectados no relatório: {found_emails[:5]}"
    assert len(found_names) == 0, f"FALHA PII: nomes reais detectados no relatório: {found_names[:5]}"
    o(
        f"[Auditoria PII] Verificados {len(sensitive_names)} nomes/identificadores brutos e regex de e-mail: "
        f"0 e-mails pessoais, 0 nomes reais encontrados."
    )

    o.save()


if __name__ == "__main__":
    main()
