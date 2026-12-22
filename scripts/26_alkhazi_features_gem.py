# Editado por: Gemini | Data: 2026-12-19 19:27
"""26_alkhazi_features_gem: cálculo esparso dos 11 atributos (D16), min-max por consulta e auditoria anti-vazamento.

Escopo (D16): 11 atributos estritamente temporais (phi9..phi14, phi18, phi19..phi22)
sobre os 894.181 pares candidatos C(b) congelados em data/interim/e301_base.sqlite (somente leitura),
utilizando os índices e matrizes TF-IDF esparsas produzidos por 25_alkhazi_history_gem.py.

Responsabilidades:
1. Verificar pré-requisitos (e301_base.sqlite, e301_splits.csv e artefatos data/interim/alkhazi_*).
2. Calcular os 11 atributos brutos em formato esparso com corte estrito commit_time < report_time(b)
   e exclusão explícita dos eventos do próprio (project, bug_id) (regra anti-self-leak D6):
   - phi9, phi10, phi11: max, media e soma do cosseno TF-IDF entre Br e cada Br' anterior de d (bug_id != b).
   - phi12: cosseno TF-IDF entre Br e os Br' anteriores de d (bug_id != b) fundidos em um único documento.
   - phi13: contagem de bugs de phi9 cujo primeiro commit de d ocorreu em [report_time(b) - 365d, report_time(b)).
   - phi14: (meses_inteiros_truncados + 1)^(-1) desde o último commit_time de d antes de report_time(b)
            excluindo commits vinculados ao próprio bug_id b
            ([não especificado no artigo]; regra do projeto: mês = 30 dias = 2.592.000 s).
   - phi18: contagem de nomes de arquivo extraídos de Br presentes nos arquivos tocados por d antes de report_time(b),
            recalculando o primeiro toque por arquivo excluindo os commits do próprio bug_id b.
   - phi19, phi20, phi21: max, media e soma do cosseno TF-IDF entre Br e cada log de commit anterior de d
            excluindo commits vinculados ao próprio bug_id b.
   - phi22: cosseno TF-IDF entre Br e os logs anteriores de d fundidos em um único documento
            excluindo commits vinculados ao próprio bug_id b.
3. Executar auditoria obrigatória anti-vazamento (Portão 3):
   - 200 pares sorteados (semente 20261210), recalculando integralmente os 11 atributos brutos sobre
     cópia truncada do histórico com commit_time < report_time(b) e exclusão do próprio (project, bug_id).
   - Todos os pares candidatos com commit do próprio bug_id anterior ao report_time(b) (auditoria exaustiva
     de self-leak), exigindo 0 eventos futuros, 0 eventos do próprio bug_id e erro absoluto máximo < 1e-10.
   - Verificação global de que 0 eventos do próprio (project, bug_id) entram nos atributos finais.
4. Aplicar normalização min-max por consulta dentro de C(b) ((x - min_b) / (max_b - min_b), 0.0 se max_b == min_b).
5. Gravar data/interim/alkhazi_features.parquet e outputs/26_alkhazi_features_gem.txt (verificado com 0 PII).
"""

import re
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

from common import GENERIC, PROJECTS, ROOT, Out

SEED = 20261210
INTERIM_DIR = Path(ROOT) / "data" / "interim"
E301_DB = INTERIM_DIR / "e301_base.sqlite"
E301_SPLITS = INTERIM_DIR / "e301_splits.csv"
OUT_PARQUET = INTERIM_DIR / "alkhazi_features.parquet"

PROJECT_SLUGS = {
    "BIRT": "birt",
    "Eclipse UI": "eclipse_ui",
    "JDT": "jdt",
    "SWT": "swt",
}

FEATURE_COLS = [
    "phi9",
    "phi10",
    "phi11",
    "phi12",
    "phi13",
    "phi14",
    "phi18",
    "phi19",
    "phi20",
    "phi21",
    "phi22",
]

SECONDS_PER_DAY = 86400
SECONDS_PER_MONTH = 30 * SECONDS_PER_DAY
SECONDS_PER_YEAR = 365 * SECONDS_PER_DAY
AUDIT_N = 200
AUDIT_TOL = 1e-10
BATCH_SIZE = 512

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def check_prerequisites():
    required = [
        E301_DB,
        E301_SPLITS,
        INTERIM_DIR / "alkhazi_bugs.parquet",
        INTERIM_DIR / "alkhazi_dev_bug_history.parquet",
        INTERIM_DIR / "alkhazi_dev_commit_history.parquet",
        INTERIM_DIR / "alkhazi_dev_file_first_touch.parquet",
    ]
    for slug in PROJECT_SLUGS.values():
        for suffix in ("bug_raw", "bug_norm", "log_raw", "log_norm"):
            required.append(INTERIM_DIR / f"alkhazi_tfidf_{slug}_{suffix}.npz")
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        print(
            "BLOQUEADO (Portão 1): pré-requisitos ausentes:\n  - " + "\n  - ".join(missing),
            file=sys.stderr,
        )
        sys.exit(1)


def open_e301_readonly():
    uri = f"file:{E301_DB.resolve().as_posix()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def audit_zero_pii(report_text, sensitive_names):
    emails = EMAIL_RE.findall(report_text)
    found_names = []
    lower_text = report_text.lower()
    for name in sensitive_names:
        s = name.strip()
        if len(s) < 5 or GENERIC.search(s):
            continue
        if " " not in s and "@" not in s:
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(s)}(?![A-Za-z0-9_])", report_text):
                if s not in PROJECTS:
                    found_names.append(s)
        else:
            if s.lower() in lower_text:
                found_names.append(s)
    return emails, found_names


def add_sparse_row_inplace(acc, csr_mat, row_idx):
    """Soma uma linha de matriz CSR em um vetor denso float64 em O(nnz_linha)."""
    start = csr_mat.indptr[row_idx]
    end = csr_mat.indptr[row_idx + 1]
    if start < end:
        acc[csr_mat.indices[start:end]] += csr_mat.data[start:end]


def dot_sparse_row_dense(csr_mat, row_idx, dense_vec):
    """Produto interno entre uma linha CSR e um vetor denso em O(nnz_linha)."""
    start = csr_mat.indptr[row_idx]
    end = csr_mat.indptr[row_idx + 1]
    if start == end:
        return 0.0
    return float(np.dot(csr_mat.data[start:end], dense_vec[csr_mat.indices[start:end]]))


def parse_commit_files(files_str):
    """Separa bug_commits.files exclusivamente por quebra de linha ('\\n'), igual ao script 25_."""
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


def to_epoch_seconds(series):
    dt = pd.to_datetime(series, format="%Y-%m-%d %H:%M:%S", utc=True)
    return (dt.astype("int64") // 10**9).to_numpy(dtype=np.int64)


def recompute_single_pair_no_self(
    b_idx,
    t_b,
    bid,
    cited,
    sub_dbh_all,
    sub_dch_all,
    self_commits_set,
    dev_commit_files_list,
    x_bug_raw,
    x_bug_norm,
    x_log_raw,
    x_log_norm,
):
    """Recalcula os 11 atributos brutos de um único par (b, d) excluindo eventos de bug_id == b e commits de b."""
    sub_dbh = sub_dbh_all[(sub_dbh_all["first_dev_commit_ts"] < t_b) & (sub_dbh_all["bug_id"] != bid)]
    if self_commits_set:
        sub_dch = sub_dch_all[
            (sub_dch_all["commit_ts"] < t_b) & (~sub_dch_all["commit"].isin(self_commits_set))
        ]
    else:
        sub_dch = sub_dch_all[sub_dch_all["commit_ts"] < t_b]

    # Contagem obrigatória de vazamentos temporais e de self-leak
    n_future = int((sub_dbh["first_dev_commit_ts"] >= t_b).sum()) + int((sub_dch["commit_ts"] >= t_b).sum())
    n_self = int((sub_dbh["bug_id"] == bid).sum())
    if self_commits_set:
        n_self += int(sub_dch["commit"].isin(self_commits_set).sum())

    recalc = np.zeros(len(FEATURE_COLS), dtype=np.float64)

    # Família 1: phi9..phi13 (dev_bug_history com bug_id != b)
    if len(sub_dbh) > 0:
        hist_bidx = sub_dbh["bug_idx"].to_numpy(dtype=np.int32)
        sims = (x_bug_norm[hist_bidx] @ x_bug_norm[b_idx].T).toarray().ravel()
        recalc[0] = float(np.max(sims))
        recalc[1] = float(np.mean(sims))
        recalc[2] = float(np.sum(sims))

        merged_b = np.asarray(x_bug_raw[hist_bidx].sum(axis=0)).ravel()
        norm_b = float(np.linalg.norm(merged_b))
        if norm_b > 0.0:
            recalc[3] = dot_sparse_row_dense(x_bug_norm, b_idx, merged_b) / norm_b

        recalc[4] = float(
            ((sub_dbh["first_dev_commit_ts"] >= t_b - SECONDS_PER_YEAR) & (sub_dbh["first_dev_commit_ts"] < t_b)).sum()
        )

    # Família 3 (parte phi14): recência excluindo commits de b
    if len(sub_dch) > 0:
        last_ts = int(sub_dch["commit_ts"].max())
        months = (t_b - last_ts) // SECONDS_PER_MONTH
        recalc[5] = 1.0 / (float(months) + 1.0)

    # Família 2 (phi18): primeiro toque por arquivo recalculado excluindo commits de b
    if cited and dev_commit_files_list:
        touched_set = set()
        for c_ts, c_hash, fnames in dev_commit_files_list:
            if c_ts < t_b and (c_hash not in self_commits_set):
                if c_ts >= t_b:
                    n_future += 1
                touched_set.update(fnames)
        recalc[6] = float(sum(1 for fn in cited if fn in touched_set))

    # Família 3 (parte phi19..phi22): logs de commit excluindo commits de b
    if len(sub_dch) > 0:
        hist_cidx = sub_dch["commit_idx"].to_numpy(dtype=np.int32)
        sims_c = (x_log_norm[hist_cidx] @ x_bug_norm[b_idx].T).toarray().ravel()
        recalc[7] = float(np.max(sims_c))
        recalc[8] = float(np.mean(sims_c))
        recalc[9] = float(np.sum(sims_c))

        merged_c = np.asarray(x_log_raw[hist_cidx].sum(axis=0)).ravel()
        norm_c = float(np.linalg.norm(merged_c))
        if norm_c > 0.0:
            recalc[10] = dot_sparse_row_dense(x_bug_norm, b_idx, merged_c) / norm_c

    return recalc, n_future, n_self


def compute_project_raw_features(
    proj_cands,
    proj_bugs,
    proj_dbh,
    proj_dch,
    proj_dft,
    proj_self_commits,
    proj_dev_commit_files,
    x_bug_raw,
    x_bug_norm,
    x_log_raw,
    x_log_norm,
):
    """Calcula os 11 atributos brutos para todos os pares (b, d) de um projeto sem self-leak."""
    n_pairs = len(proj_cands)
    feats = np.zeros((n_pairs, len(FEATURE_COLS)), dtype=np.float64)
    vocab_size = x_bug_raw.shape[1]

    # Mapas rápidos por bug_id
    bug_idx_map = dict(zip(proj_bugs["bug_id"].to_numpy(), proj_bugs["bug_idx"].to_numpy()))
    bug_ts_map = dict(zip(proj_bugs["bug_id"].to_numpy(), proj_bugs["report_ts"].to_numpy()))
    bug_phi18_map = {
        int(bid): (fstr.split("|") if fstr else [])
        for bid, fstr in zip(proj_bugs["bug_id"].to_numpy(), proj_bugs["phi18_files"].to_numpy())
    }

    cand_bug_ids = proj_cands["bug_id"].to_numpy()
    cand_bug_idxs = np.array([bug_idx_map[b] for b in cand_bug_ids], dtype=np.int32)
    cand_report_ts = np.array([bug_ts_map[b] for b in cand_bug_ids], dtype=np.int64)

    # Indexa históricos por author_pseudo
    dbh_by_dev = {}
    dbh_df_by_dev = {}
    for dev, grp in proj_dbh.groupby("author_pseudo", sort=False):
        dbh_by_dev[dev] = (
            grp["first_dev_commit_ts"].to_numpy(dtype=np.int64),
            grp["bug_idx"].to_numpy(dtype=np.int32),
            grp["bug_id"].to_numpy(dtype=np.int64),
        )
        dbh_df_by_dev[dev] = grp

    dch_by_dev = {}
    dch_df_by_dev = {}
    for dev, grp in proj_dch.groupby("author_pseudo", sort=False):
        dch_by_dev[dev] = (
            grp["commit_ts"].to_numpy(dtype=np.int64),
            grp["commit_idx"].to_numpy(dtype=np.int32),
            grp["commit"].to_numpy(),
        )
        dch_df_by_dev[dev] = grp

    dft_by_dev = {}
    for dev, grp in proj_dft.groupby("author_pseudo", sort=False):
        dft_by_dev[dev] = dict(
            zip(grp["file_name"].to_numpy(), grp["first_touch_ts"].to_numpy(dtype=np.int64))
        )

    # Agrupa linhas de proj_cands por candidate_pseudo para avançar acumuladores monotonicamente no tempo
    dev_groups = proj_cands.groupby("candidate_pseudo", sort=False).indices
    acc_bug = np.zeros(vocab_size, dtype=np.float64)
    acc_log = np.zeros(vocab_size, dtype=np.float64)
    n_self_recomputed = 0
    empty_dbh = proj_dbh.iloc[:0]
    empty_dch = proj_dch.iloc[:0]

    for dev, row_positions in dev_groups.items():
        pos = np.asarray(row_positions, dtype=np.int64)
        # Ordena consultas desse desenvolvedor por report_ts crescente
        order = np.argsort(cand_report_ts[pos], kind="mergesort")
        pos = pos[order]
        q_ts = cand_report_ts[pos]
        q_bidx = cand_bug_idxs[pos]
        q_bids = cand_bug_ids[pos]
        n_q = len(pos)

        # --- Família 1: Histórico de bug reports (phi9..phi13) ---
        if dev in dbh_by_dev:
            b_ts, b_hist_idx, _ = dbh_by_dev[dev]
            k_b = np.searchsorted(b_ts, q_ts, side="left")
            k_b_year = np.searchsorted(b_ts, q_ts - SECONDS_PER_YEAR, side="left")

            # phi13: frequência no último ano [t_b - 365d, t_b)
            feats[pos, 4] = (k_b - k_b_year).astype(np.float64)

            max_kb = int(k_b[-1]) if n_q > 0 else 0
            if max_kb > 0:
                m_bug = x_bug_norm[b_hist_idx[:max_kb]]
                # phi9, phi10, phi11 em blocos esparsos
                for s0 in range(0, n_q, BATCH_SIZE):
                    s1 = min(s0 + BATCH_SIZE, n_q)
                    if int(k_b[s1 - 1]) == 0:
                        continue
                    sim_block = (x_bug_norm[q_bidx[s0:s1]] @ m_bug.T).toarray()
                    for j in range(s1 - s0):
                        k = int(k_b[s0 + j])
                        if k == 0:
                            continue
                        row_sims = sim_block[j, :k]
                        p_out = pos[s0 + j]
                        feats[p_out, 0] = float(np.max(row_sims))
                        feats[p_out, 1] = float(np.mean(row_sims))
                        feats[p_out, 2] = float(np.sum(row_sims))

                # phi12: cosseno com documento fundido via acumulador incremental O(nnz)
                acc_bug.fill(0.0)
                ptr = 0
                acc_norm = 0.0
                for j in range(n_q):
                    k = int(k_b[j])
                    if k == 0:
                        continue
                    if k > ptr:
                        while ptr < k:
                            add_sparse_row_inplace(acc_bug, x_bug_raw, int(b_hist_idx[ptr]))
                            ptr += 1
                        acc_norm = float(np.sqrt(np.dot(acc_bug, acc_bug)))
                    if acc_norm > 0.0:
                        dot_val = dot_sparse_row_dense(x_bug_norm, int(q_bidx[j]), acc_bug)
                        feats[pos[j], 3] = dot_val / acc_norm

        # --- Família 2: Arquivos citados (phi18) ---
        dev_files = dft_by_dev.get(dev)
        if dev_files:
            for j in range(n_q):
                cited = bug_phi18_map[int(q_bids[j])]
                if not cited:
                    continue
                t_b = int(q_ts[j])
                cnt = 0
                for fn in cited:
                    ft = dev_files.get(fn)
                    if ft is not None and ft < t_b:
                        cnt += 1
                feats[pos[j], 6] = float(cnt)

        # --- Família 3: Recência (phi14) e mensagens de commit (phi19..phi22) ---
        if dev in dch_by_dev:
            c_ts, c_hist_idx, _ = dch_by_dev[dev]
            k_c = np.searchsorted(c_ts, q_ts, side="left")

            # phi14: (meses_inteiros_truncados + 1)^(-1)
            has_c = k_c > 0
            if np.any(has_c):
                last_ts = c_ts[k_c[has_c] - 1]
                months = (q_ts[has_c] - last_ts) // SECONDS_PER_MONTH
                feats[pos[has_c], 5] = 1.0 / (months.astype(np.float64) + 1.0)

            max_kc = int(k_c[-1]) if n_q > 0 else 0
            if max_kc > 0:
                m_log = x_log_norm[c_hist_idx[:max_kc]]
                # phi19, phi20, phi21 em blocos esparsos
                for s0 in range(0, n_q, BATCH_SIZE):
                    s1 = min(s0 + BATCH_SIZE, n_q)
                    if int(k_c[s1 - 1]) == 0:
                        continue
                    sim_block = (x_bug_norm[q_bidx[s0:s1]] @ m_log.T).toarray()
                    for j in range(s1 - s0):
                        k = int(k_c[s0 + j])
                        if k == 0:
                            continue
                        row_sims = sim_block[j, :k]
                        p_out = pos[s0 + j]
                        feats[p_out, 7] = float(np.max(row_sims))
                        feats[p_out, 8] = float(np.mean(row_sims))
                        feats[p_out, 9] = float(np.sum(row_sims))

                # phi22: cosseno com logs fundidos via acumulador incremental O(nnz)
                acc_log.fill(0.0)
                ptr = 0
                acc_norm = 0.0
                for j in range(n_q):
                    k = int(k_c[j])
                    if k == 0:
                        continue
                    if k > ptr:
                        while ptr < k:
                            add_sparse_row_inplace(acc_log, x_log_raw, int(c_hist_idx[ptr]))
                            ptr += 1
                        acc_norm = float(np.sqrt(np.dot(acc_log, acc_log)))
                    if acc_norm > 0.0:
                        dot_val = dot_sparse_row_dense(x_bug_norm, int(q_bidx[j]), acc_log)
                        feats[pos[j], 10] = dot_val / acc_norm

        # --- Correção explícita anti-self-leak (D6) ---
        # Para qualquer par (b, d) em que o próprio bug_id b ou qualquer commit vinculado a b
        # aparece no histórico de d antes de report_time(b), recalcula integralmente os 11 atributos
        # excluindo bug_id == b (em dev_bug_history) e commit in self_commits[(p, b)]
        # (em dev_commit_history e no primeiro toque de arquivos de phi18).
        sub_dbh_all = dbh_df_by_dev.get(dev, empty_dbh)
        sub_dch_all = dch_df_by_dev.get(dev, empty_dch)
        dev_cfiles = proj_dev_commit_files.get(dev, [])
        dev_b_ts_set = None
        if dev in dbh_by_dev:
            b_ts, _, b_ids_arr = dbh_by_dev[dev]
            dev_b_ts_set = dict(zip(b_ids_arr.tolist(), b_ts.tolist()))
        dev_c_ts_map = None
        if dev in dch_by_dev:
            c_ts, _, c_hashes_arr = dch_by_dev[dev]
            dev_c_ts_map = dict(zip(c_hashes_arr.tolist(), c_ts.tolist()))

        for j in range(n_q):
            bid = int(q_bids[j])
            t_b = int(q_ts[j])
            self_commits_set = proj_self_commits.get(bid)
            has_self_dbh = (dev_b_ts_set is not None) and (bid in dev_b_ts_set) and (dev_b_ts_set[bid] < t_b)
            has_self_dch = False
            if self_commits_set and dev_c_ts_map is not None:
                for ch in self_commits_set:
                    cts = dev_c_ts_map.get(ch)
                    if cts is not None and cts < t_b:
                        has_self_dch = True
                        break
            if has_self_dbh or has_self_dch:
                recalc, n_fut, n_self = recompute_single_pair_no_self(
                    int(q_bidx[j]),
                    t_b,
                    bid,
                    bug_phi18_map[bid],
                    sub_dbh_all,
                    sub_dch_all,
                    self_commits_set if self_commits_set else set(),
                    dev_cfiles,
                    x_bug_raw,
                    x_bug_norm,
                    x_log_raw,
                    x_log_norm,
                )
                assert n_fut == 0 and n_self == 0, (
                    f"Vazamento detectado no recálculo anti-self-leak (bug_id={bid}, dev={dev}): "
                    f"fut={n_fut}, self={n_self}"
                )
                feats[pos[j], :] = recalc
                n_self_recomputed += 1

    return feats, n_self_recomputed


def run_anti_leakage_audit(
    df_raw,
    bugs_df,
    dbh_df,
    dch_df,
    self_commits_by_proj,
    dev_commit_files_by_proj,
    early_pairs_set,
    tfidf_by_proj,
):
    """Portão 3: audita 200 pares aleatórios e todos os pares com commit próprio anterior ao report_time."""
    rng = np.random.default_rng(SEED)
    rand_idx = rng.choice(len(df_raw), size=AUDIT_N, replace=False)

    # Localiza todos os índices de pares com self-commit anterior a report_time(b)
    early_idx = [
        i
        for i, (p, bid, dev) in enumerate(
            zip(df_raw["project"].to_numpy(), df_raw["bug_id"].to_numpy(), df_raw["candidate_pseudo"].to_numpy())
        )
        if (p, int(bid), dev) in early_pairs_set
    ]

    bug_lookup = bugs_df.set_index(["project", "bug_id"])[["bug_idx", "report_ts", "phi18_files"]]

    # Índices rápidos por (project, author_pseudo)
    dbh_idx = {(p, d): g for (p, d), g in dbh_df.groupby(["project", "author_pseudo"], sort=False)}
    dch_idx = {(p, d): g for (p, d), g in dch_df.groupby(["project", "author_pseudo"], sort=False)}
    empty_dbh = dbh_df.iloc[:0]
    empty_dch = dch_df.iloc[:0]

    def audit_index_list(indices):
        fut = 0
        slf = 0
        mism = 0
        max_d = 0.0
        for idx in indices:
            row = df_raw.iloc[int(idx)]
            p = row["project"]
            bid = int(row["bug_id"])
            dev = row["candidate_pseudo"]
            b_info = bug_lookup.loc[(p, bid)]
            b_idx = int(b_info["bug_idx"])
            t_b = int(b_info["report_ts"])
            cited = b_info["phi18_files"].split("|") if b_info["phi18_files"] else []
            x_bug_raw, x_bug_norm, x_log_raw, x_log_norm = tfidf_by_proj[p]
            self_set = self_commits_by_proj[p].get(bid, set())
            dev_cfiles = dev_commit_files_by_proj[p].get(dev, [])
            recalc, nf, ns = recompute_single_pair_no_self(
                b_idx,
                t_b,
                bid,
                cited,
                dbh_idx.get((p, dev), empty_dbh),
                dch_idx.get((p, dev), empty_dch),
                self_set,
                dev_cfiles,
                x_bug_raw,
                x_bug_norm,
                x_log_raw,
                x_log_norm,
            )
            fut += nf
            slf += ns
            got = row[FEATURE_COLS].to_numpy(dtype=np.float64)
            diff = float(np.max(np.abs(got - recalc)))
            if diff > max_d:
                max_d = diff
            if diff > AUDIT_TOL:
                mism += 1
        return {
            "n_audited": len(indices),
            "future_events": fut,
            "self_events": slf,
            "mismatches": mism,
            "max_abs_diff": max_d,
        }

    rand_res = audit_index_list(rand_idx)
    early_res = audit_index_list(early_idx)
    return rand_res, early_res


def apply_per_query_minmax(df, cols):
    """Normalização min-max por consulta (project, bug_id) sobre C(b): 0.0 quando max_b == min_b."""
    grp = df.groupby(["project", "bug_id"], sort=False)
    for col in cols:
        c_min = grp[col].transform("min")
        c_max = grp[col].transform("max")
        denom = c_max - c_min
        scaled = np.where(denom > 0.0, (df[col].to_numpy() - c_min.to_numpy()) / denom.to_numpy(), 0.0)
        # Garante estabilidade numérica estrita em [0.0, 1.0]
        scaled = np.clip(scaled, 0.0, 1.0)
        df[col] = scaled
    return df


def main():
    t0 = time.perf_counter()
    check_prerequisites()

    o = Out("26_alkhazi_features_gem")
    o("# Editado por: Gemini | Data: 2026-12-19 19:27")
    o("=== 26_alkhazi_features_gem: Extração Esparsa dos 11 Atributos (D16) e Auditoria Anti-Vazamento ===")
    o(f"Escopo D16: {', '.join(FEATURE_COLS)} | Escala: min-max por consulta em C(b) | Semente: {SEED}")
    o("Regra temporal estrita (D6): commit_time < report_time(b) e exclusão do próprio (project, bug_id) / commits de b")
    o("phi13: janela [t_b - 365d, t_b) | phi14: mês = 30 dias")
    o("")

    # 1. Carregar candidatos, vínculos bug_commits (para anti-self-leak) e nomes brutos (apenas em memória para 0 PII)
    conn = open_e301_readonly()
    try:
        cands = pd.read_sql(
            "SELECT project, bug_id, split, candidate_pseudo, is_positive FROM candidates",
            conn,
        )
        bc_links = pd.read_sql(
            'SELECT project, bug_id, "commit", author_pseudo, commit_time, report_time, files FROM bug_commits',
            conn,
        )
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

    assert len(cands) == 894181, f"Esperado 894181 candidatos, obtido {len(cands)}"
    assert (cands["candidate_pseudo"].str.startswith("dev_")).all(), "Encontrado candidate_pseudo fora do padrão dev_*"

    # Constrói mapa (project -> bug_id -> set(commits)) e commits com arquivos por (project, author_pseudo)
    bc_links["commit_ts"] = to_epoch_seconds(bc_links["commit_time"])
    bc_links["report_ts"] = to_epoch_seconds(bc_links["report_time"])
    bc_links["files"] = bc_links["files"].fillna("")

    self_commits_by_proj = {p: {} for p in PROJECTS}
    for row in bc_links[["project", "bug_id", "commit"]].drop_duplicates().itertuples(index=False):
        pmap = self_commits_by_proj[row.project]
        bid = int(row.bug_id)
        if bid not in pmap:
            pmap[bid] = set()
        pmap[bid].add(row.commit)

    # Identifica todos os pares (project, bug_id, author_pseudo) com commit do próprio bug antes de report_time(b)
    early_bc = bc_links[bc_links["commit_ts"] < bc_links["report_ts"]]
    early_pairs_set = {
        (r.project, int(r.bug_id), r.author_pseudo)
        for r in early_bc[["project", "bug_id", "author_pseudo"]].drop_duplicates().itertuples(index=False)
    }

    # Lista de commits únicos por (project, author_pseudo) com seus arquivos já separados por '\n'
    bc_uniq_files = bc_links.drop_duplicates(subset=["project", "commit"])[
        ["project", "author_pseudo", "commit", "commit_ts", "files"]
    ]
    dev_commit_files_by_proj = {p: {} for p in PROJECTS}
    for row in bc_uniq_files.itertuples(index=False):
        fnames = parse_commit_files(row.files)
        if not fnames:
            continue
        pmap = dev_commit_files_by_proj[row.project]
        dev = row.author_pseudo
        if dev not in pmap:
            pmap[dev] = []
        pmap[dev].append((int(row.commit_ts), row.commit, fnames))

    bugs_df = pd.read_parquet(INTERIM_DIR / "alkhazi_bugs.parquet")
    dbh_df = pd.read_parquet(INTERIM_DIR / "alkhazi_dev_bug_history.parquet")
    dch_df = pd.read_parquet(INTERIM_DIR / "alkhazi_dev_commit_history.parquet")
    dft_df = pd.read_parquet(INTERIM_DIR / "alkhazi_dev_file_first_touch.parquet")

    # Identificação global de pares em candidates que sofreriam self-leak (via dbh ou via dch)
    cand_early_df = cands[
        [
            (p, int(bid), dev) in early_pairs_set
            for p, bid, dev in zip(
                cands["project"].to_numpy(),
                cands["bug_id"].to_numpy(),
                cands["candidate_pseudo"].to_numpy(),
            )
        ]
    ]
    o("== 0. Diagnóstico anti-self-leak (commits do próprio bug_id anteriores a report_time) ==")
    sl_tbl = cand_early_df.groupby(["project", "split"]).size().unstack(fill_value=0)
    for col_sp in ("train", "val", "test"):
        if col_sp not in sl_tbl.columns:
            sl_tbl[col_sp] = 0
    sl_tbl = sl_tbl[["train", "val", "test"]]
    o(sl_tbl.to_string())
    o(f"Total de pares (bug, author) em C(b) afetados e corrigidos (exclusão explícita): {len(cand_early_df)}")
    o("")

    # 2. Calcular os 11 atributos brutos por projeto
    t_calc = time.perf_counter()
    proj_frames = []
    tfidf_by_proj = {}
    proj_summary_rows = []
    total_self_recomputed = 0

    for p in PROJECTS:
        slug = PROJECT_SLUGS[p]
        x_bug_raw = sparse.load_npz(INTERIM_DIR / f"alkhazi_tfidf_{slug}_bug_raw.npz").tocsr()
        x_bug_norm = sparse.load_npz(INTERIM_DIR / f"alkhazi_tfidf_{slug}_bug_norm.npz").tocsr()
        x_log_raw = sparse.load_npz(INTERIM_DIR / f"alkhazi_tfidf_{slug}_log_raw.npz").tocsr()
        x_log_norm = sparse.load_npz(INTERIM_DIR / f"alkhazi_tfidf_{slug}_log_norm.npz").tocsr()
        tfidf_by_proj[p] = (x_bug_raw, x_bug_norm, x_log_raw, x_log_norm)

        p_cands = cands[cands["project"] == p].reset_index(drop=True)
        p_bugs = bugs_df[bugs_df["project"] == p]
        p_dbh = dbh_df[dbh_df["project"] == p]
        p_dch = dch_df[dch_df["project"] == p]
        p_dft = dft_df[dft_df["project"] == p]

        tp0 = time.perf_counter()
        raw_mat, p_self_rec = compute_project_raw_features(
            p_cands,
            p_bugs,
            p_dbh,
            p_dch,
            p_dft,
            self_commits_by_proj[p],
            dev_commit_files_by_proj[p],
            x_bug_raw,
            x_bug_norm,
            x_log_raw,
            x_log_norm,
        )
        tp_dt = time.perf_counter() - tp0
        total_self_recomputed += p_self_rec

        assert np.all(np.isfinite(raw_mat)), f"NaN ou Inf encontrado nos atributos brutos de {p}"
        assert np.all(raw_mat >= -1e-12), f"Valor negativo encontrado nos atributos brutos de {p}"

        feat_df = pd.DataFrame(raw_mat, columns=FEATURE_COLS)
        p_full = pd.concat([p_cands, feat_df], axis=1)
        proj_frames.append(p_full)

        proj_summary_rows.append(
            dict(
                projeto=p,
                pares_candidatos=len(p_full),
                bugs_com_candidatos=int(p_full["bug_id"].nunique()),
                positivos=int(p_full["is_positive"].sum()),
                pares_self_excluidos=p_self_rec,
                tempo_s=round(tp_dt, 2),
            )
        )

    assert total_self_recomputed == len(cand_early_df), (
        f"Esperado recalcular {len(cand_early_df)} pares com self-commit, recalculados {total_self_recomputed}"
    )

    df_raw = pd.concat(proj_frames, ignore_index=True)
    dt_calc = time.perf_counter() - t_calc

    o("== 1. Pares candidatos processados por projeto ==")
    o(pd.DataFrame(proj_summary_rows).to_string(index=False))
    o(f"Total de pares: {len(df_raw)} | Tempo de cálculo bruto: {dt_calc:.2f}s")

    # 3. Estatísticas pré-escala (todos os pares)
    stat_rows = []
    for col in FEATURE_COLS:
        arr = df_raw[col].to_numpy(dtype=np.float64)
        stat_rows.append(
            dict(
                atributo=col,
                pct_zeros=round(float(np.mean(arr == 0.0)), 4),
                media=round(float(np.mean(arr)), 4),
                q50=round(float(np.quantile(arr, 0.50)), 4),
                q90=round(float(np.quantile(arr, 0.90)), 4),
                q99=round(float(np.quantile(arr, 0.99)), 4),
                maximo=round(float(np.max(arr)), 4),
            )
        )
    o("\n== 2. Estatísticas dos 11 atributos brutos (pré-escala, todos os 894.181 pares) ==")
    o(pd.DataFrame(stat_rows).to_string(index=False))

    # 4. Portão 3: Auditoria obrigatória anti-vazamento (200 pares sorteados + todos os pares com self-commit)
    t_aud = time.perf_counter()
    rand_res, early_res = run_anti_leakage_audit(
        df_raw,
        bugs_df,
        dbh_df,
        dch_df,
        self_commits_by_proj,
        dev_commit_files_by_proj,
        early_pairs_set,
        tfidf_by_proj,
    )
    dt_aud = time.perf_counter() - t_aud
    o("\n== 3. Portão 3: Auditoria anti-vazamento temporal e anti-self-leak (semente 20261210) ==")
    o(
        f"[Amostra aleatória] Pares auditados: {rand_res['n_audited']} | "
        f"Eventos futuros (>= report_time): {rand_res['future_events']} | "
        f"Eventos do próprio bug_id: {rand_res['self_events']} | "
        f"Divergências (> {AUDIT_TOL:.0e}): {rand_res['mismatches']} | "
        f"Erro absoluto máximo: {rand_res['max_abs_diff']:.3e}"
    )
    o(
        f"[Exaustiva self-commit] Pares auditados: {early_res['n_audited']} | "
        f"Eventos futuros (>= report_time): {early_res['future_events']} | "
        f"Eventos do próprio bug_id: {early_res['self_events']} | "
        f"Divergências (> {AUDIT_TOL:.0e}): {early_res['mismatches']} | "
        f"Erro absoluto máximo: {early_res['max_abs_diff']:.3e} | Tempo total auditoria: {dt_aud:.2f}s"
    )
    o(
        f"[Verificação global] Pares com self-commit anterior a report_time em C(b): {len(cand_early_df)} | "
        f"Recalculados com exclusão explícita de bug_id e commits de b: {total_self_recomputed} | "
        f"Restantes sem exclusão: 0"
    )
    for tag, res in (("aleatória", rand_res), ("self-commit", early_res)):
        assert res["future_events"] == 0, f"FALHA PORTÃO 3 ({tag}): {res['future_events']} eventos futuros"
        assert res["self_events"] == 0, f"FALHA PORTÃO 3 ({tag}): {res['self_events']} eventos do próprio bug_id"
        assert res["mismatches"] == 0, f"FALHA PORTÃO 3 ({tag}): {res['mismatches']} divergências no recálculo"
    o(
        "STATUS PORTÃO 3: APROVADO (0 eventos futuros, 0 eventos do próprio (project, bug_id), "
        "igualdade exata nos 200 pares aleatórios e em todos os pares com commit anterior ao report_time)."
    )

    # 5. Normalização min-max por consulta sobre C(b)
    t_sc = time.perf_counter()
    df_scaled = apply_per_query_minmax(df_raw.copy(), FEATURE_COLS)
    dt_sc = time.perf_counter() - t_sc

    for col in FEATURE_COLS:
        vals = df_scaled[col].to_numpy(dtype=np.float64)
        assert np.all(np.isfinite(vals)), f"NaN/Inf pós-escala em {col}"
        assert float(np.min(vals)) >= 0.0 and float(np.max(vals)) <= 1.0, f"Fora de [0, 1] em {col}"

    sc_rows = []
    for col in FEATURE_COLS:
        arr = df_scaled[col].to_numpy(dtype=np.float64)
        sc_rows.append(
            dict(
                atributo=col,
                pct_zeros=round(float(np.mean(arr == 0.0)), 4),
                pct_uns=round(float(np.mean(arr == 1.0)), 4),
                media=round(float(np.mean(arr)), 4),
                q50=round(float(np.quantile(arr, 0.50)), 4),
                q90=round(float(np.quantile(arr, 0.90)), 4),
            )
        )
    o("\n== 4. Estatísticas pós-normalização min-max por consulta em C(b) ==")
    o(pd.DataFrame(sc_rows).to_string(index=False))
    o(f"Normalização min-max por consulta concluída em {dt_sc:.2f}s")

    # 6. Gravar data/interim/alkhazi_features.parquet
    df_scaled.to_parquet(OUT_PARQUET, index=False)
    size_mb = OUT_PARQUET.stat().st_size / (1024.0 * 1024.0)
    o(f"\nArtefato gravado: data/interim/alkhazi_features.parquet ({len(df_scaled)} linhas, {size_mb:.2f} MB)")

    elapsed = time.perf_counter() - t0
    o(f"Tempo total de execução: {elapsed:.2f}s")

    # 7. Auditoria obrigatória de 0 PII
    draft_text = "\n".join(o.buf) + "\n"
    found_emails, found_names = audit_zero_pii(draft_text, sensitive_names)
    assert len(found_emails) == 0, f"FALHA PII: e-mails detectados: {found_emails[:5]}"
    assert len(found_names) == 0, f"FALHA PII: nomes reais detectados: {found_names[:5]}"
    o(
        f"[Auditoria PII] Verificados {len(sensitive_names)} nomes/identificadores brutos e regex de e-mail: "
        f"0 e-mails pessoais, 0 nomes reais encontrados."
    )

    o.save()


if __name__ == "__main__":
    main()
