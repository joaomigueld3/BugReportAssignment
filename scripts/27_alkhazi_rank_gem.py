# Editado por: Gemini | Data: 2026-12-19 19:28
"""27_alkhazi_rank_gem: teste unitário pareado, treino LinearSVC (L2R+, L2R e ablação por família) e escores.

Responsabilidades (plano_replicacao_alkhazi_gem.md, Bloco 3):
1. Verificar pré-requisitos (e301_base.sqlite, e301_splits.csv, alkhazi_features.parquet).
2. Executar teste unitário sintético (Portão 4a) provando equivalência algébrica exata entre a
   transformação pareada simétrica com alternância determinística de sinal e a perda hinge pareada
   ponderada por consulta, além da recuperação do vetor de pesos verdadeiro pelo LinearSVC.
3. Para cada projeto e variante (L2R+ com 11 atributos; L2R com 7 atributos, sem phi19..phi22):
   - Construir pares (d+ in P_b, d- in N_b) por consulta b no treino (sem pares entre positivos),
     excluindo e contando consultas sem positivo ou sem negativo em C(b).
   - Aplicar alternância determinística de sinal (+x, y=+1 / -x, y=-1) e peso w_b = 1 / (|P_b| * |N_b|).
   - Buscar C em {0.001, 0.01, 0.1, 1.0, 10.0} com LinearSVC(loss="hinge", fit_intercept=False,
     max_iter=10000, random_state=20261210), selecionando pelo maior MRR na validação (desempate
     lexicográfico crescente por candidate_pseudo; bugs sem positivo em C(b) entram com RR = 0.0).
   - Verificar convergência obrigatória (n_iter_ < max_iter, Portão 4b).
4. Executar ablação diagnóstica leave-one-family-out na validação (removendo uma família por vez:
   sem phi9..phi13, sem phi14, sem phi18, sem phi19..phi22) para medir contribuição empírica por
   família na validação sem interpretar magnitude de peso |w| como importância.
5. Gravar escores no contrato (project, bug_id, candidate_pseudo, score) em data/interim/:
   - alkhazi_scores_val.parquet e alkhazi_scores_test.parquet (L2R+, variante principal D17)
   - alkhazi_l2r_scores_val.parquet e alkhazi_l2r_scores_test.parquet (L2R, ablação interna)
6. Gravar relatório agregado (verificado com 0 PII) em outputs/27_alkhazi_rank_gem.txt.
"""

import re
import sqlite3
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.exceptions import ConvergenceWarning
from sklearn.svm import LinearSVC

from common import GENERIC, PROJECTS, ROOT, Out

SEED = 20261210
INTERIM_DIR = Path(ROOT) / "data" / "interim"
E301_DB = INTERIM_DIR / "e301_base.sqlite"
E301_SPLITS = INTERIM_DIR / "e301_splits.csv"
FEATURES_PQ = INTERIM_DIR / "alkhazi_features.parquet"

L2R_PLUS_COLS = [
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
L2R_BASE_COLS = [
    "phi9",
    "phi10",
    "phi11",
    "phi12",
    "phi13",
    "phi14",
    "phi18",
]

# Famílias de atributos para a ablação diagnóstica leave-one-family-out na validação
FAMILY_GROUPS = [
    ("sem_phi9_phi13", ["phi9", "phi10", "phi11", "phi12", "phi13"]),
    ("sem_phi14", ["phi14"]),
    ("sem_phi18", ["phi18"]),
    ("sem_phi19_phi22", ["phi19", "phi20", "phi21", "phi22"]),
]

C_GRID = [0.001, 0.01, 0.1, 1.0, 10.0]
MAX_ITER = 10000
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def check_prerequisites():
    missing = [str(p) for p in (E301_DB, E301_SPLITS, FEATURES_PQ) if not p.is_file()]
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


def build_pairwise_dataset(df_train, feature_cols):
    """Constrói pares (d+ vs d-) por consulta com alternância determinística de sinal e peso 1/(|P_b|*|N_b|)."""
    x_list = []
    y_list = []
    w_list = []
    n_queries_total = 0
    n_queries_valid = 0
    n_queries_no_pos = 0
    n_queries_no_neg = 0
    pair_offset = 0

    for _, grp in df_train.groupby("bug_id", sort=True):
        n_queries_total += 1
        pos_mask = grp["is_positive"].to_numpy() == 1
        n_pos = int(pos_mask.sum())
        n_neg = len(grp) - n_pos
        if n_pos == 0:
            n_queries_no_pos += 1
            continue
        if n_neg == 0:
            n_queries_no_neg += 1
            continue
        n_queries_valid += 1

        feats = grp[feature_cols].to_numpy(dtype=np.float64)
        x_pos = feats[pos_mask]
        x_neg = feats[~pos_mask]

        # Produto cartesiano P_b x N_b: (n_pos * n_neg, d)
        diffs = (x_pos[:, None, :] - x_neg[None, :, :]).reshape(-1, len(feature_cols))
        n_pairs = len(diffs)
        # Alternância determinística de sinal por índice global do par
        idx_arr = np.arange(pair_offset, pair_offset + n_pairs, dtype=np.int64)
        signs = np.where((idx_arr % 2) == 0, 1.0, -1.0)
        pair_offset += n_pairs

        x_list.append(diffs * signs[:, None])
        y_list.append(signs.astype(np.int8))
        w_list.append(np.full(n_pairs, 1.0 / float(n_pos * n_neg), dtype=np.float64))

    X_pair = np.vstack(x_list)
    y_pair = np.concatenate(y_list)
    w_pair = np.concatenate(w_list)

    stats = {
        "n_queries_total": n_queries_total,
        "n_queries_valid": n_queries_valid,
        "n_queries_no_pos": n_queries_no_pos,
        "n_queries_no_neg": n_queries_no_neg,
        "n_pairs": len(y_pair),
        "n_pos_label": int((y_pair == 1).sum()),
        "n_neg_label": int((y_pair == -1).sum()),
    }
    return X_pair, y_pair, w_pair, stats


def compute_mrr(df_split, scores, total_bugs_in_split):
    """Calcula MRR com desempate lexicográfico crescente por candidate_pseudo; bugs sem positivo em C(b) = 0."""
    tmp = pd.DataFrame(
        {
            "bug_id": df_split["bug_id"].to_numpy(),
            "candidate_pseudo": df_split["candidate_pseudo"].to_numpy(),
            "is_positive": df_split["is_positive"].to_numpy(),
            "score": scores,
        }
    )
    # Ordena por bug_id, score decrescente, candidate_pseudo crescente
    tmp = tmp.sort_values(
        by=["bug_id", "score", "candidate_pseudo"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    tmp["rank"] = tmp.groupby("bug_id", sort=False).cumcount() + 1
    pos_ranks = tmp.loc[tmp["is_positive"] == 1].groupby("bug_id", sort=False)["rank"].min()
    rr_sum = float((1.0 / pos_ranks.to_numpy(dtype=np.float64)).sum())
    return rr_sum / float(total_bugs_in_split)


def run_synthetic_unit_test():
    """Portão 4a: prova equivalência da perda pareada simétrica e recuperação de pesos no LinearSVC."""
    rng = np.random.default_rng(SEED)
    d = 5
    w_true = np.array([2.0, -1.5, 1.0, 0.5, -0.8], dtype=np.float64)
    w_true = w_true / np.linalg.norm(w_true)

    rows = []
    for q in range(60):
        n_cands = int(rng.integers(6, 15))
        X_q = rng.normal(size=(n_cands, d))
        true_scores = X_q @ w_true
        order = np.argsort(-true_scores)
        n_pos = 1 if q % 3 != 0 else 2
        pos_set = set(order[:n_pos].tolist())
        for i in range(n_cands):
            rec = {
                "bug_id": q,
                "candidate_pseudo": f"dev_{i:04d}",
                "is_positive": 1 if i in pos_set else 0,
            }
            for j in range(d):
                rec[f"f{j}"] = float(X_q[i, j])
            rows.append(rec)

    syn_df = pd.DataFrame(rows)
    fcols = [f"f{j}" for j in range(d)]
    X_pair, y_pair, w_pair, _ = build_pairwise_dataset(syn_df, fcols)

    # 1. Verifica equivalência exata da perda hinge em um vetor w arbitrário
    w_test = rng.normal(size=d)
    loss_sym = float(np.sum(w_pair * np.maximum(0.0, 1.0 - y_pair * (X_pair @ w_test))))

    loss_canon = 0.0
    for _, grp in syn_df.groupby("bug_id", sort=True):
        pos = grp[grp["is_positive"] == 1][fcols].to_numpy()
        neg = grp[grp["is_positive"] == 0][fcols].to_numpy()
        weight_q = 1.0 / float(len(pos) * len(neg))
        for xp in pos:
            for xn in neg:
                loss_canon += weight_q * max(0.0, 1.0 - float(np.dot(w_test, xp - xn)))

    loss_diff = abs(loss_sym - loss_canon)
    assert loss_diff < 1e-12, f"Falha na equivalência da perda pareada: diff={loss_diff}"

    # 2. Verifica convergência e recuperação do ranking pelo LinearSVC
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        clf = LinearSVC(
            C=10.0,
            loss="hinge",
            fit_intercept=False,
            dual=True,
            max_iter=MAX_ITER,
            random_state=SEED,
        )
        clf.fit(X_pair, y_pair, sample_weight=w_pair)
        n_conv_warn = sum(1 for w in caught if issubclass(w.category, ConvergenceWarning))

    w_hat = clf.coef_.ravel()
    cos_sim = float(np.dot(w_hat, w_true) / (np.linalg.norm(w_hat) * np.linalg.norm(w_true)))
    syn_scores = syn_df[fcols].to_numpy() @ w_hat
    syn_mrr = compute_mrr(syn_df, syn_scores, total_bugs_in_split=60)

    assert n_conv_warn == 0 and clf.n_iter_ < MAX_ITER, f"LinearSVC não convergiu no teste sintético: n_iter={clf.n_iter_}"
    assert cos_sim > 0.98, f"Cosseno baixo no teste sintético: {cos_sim}"
    assert syn_mrr > 0.99, f"MRR baixo no teste sintético: {syn_mrr}"

    return {
        "loss_diff": loss_diff,
        "n_iter": int(clf.n_iter_),
        "cos_sim": cos_sim,
        "mrr": syn_mrr,
    }


def main():
    t0 = time.perf_counter()
    check_prerequisites()

    o = Out("27_alkhazi_rank_gem")
    o("# Editado por: Gemini | Data: 2026-12-19 19:28")
    o("=== 27_alkhazi_rank_gem: Treinamento LinearSVC Pareado Simétrico (L2R+, L2R e Ablação por Família) ===")
    o(
        f"Estimador: LinearSVC(loss='hinge', fit_intercept=False, dual=True, max_iter={MAX_ITER}, random_state={SEED}) | "
        f"Grade C: {C_GRID}"
    )
    o("")

    # 1. Portão 4a: Teste unitário sintético da perda pareada
    syn_res = run_synthetic_unit_test()
    o("== 1. Portão 4a: Teste unitário sintético da transformação pareada simétrica ==")
    o(
        f"Diferença absoluta da perda hinge (simétrica vs canônica): {syn_res['loss_diff']:.3e} | "
        f"n_iter: {syn_res['n_iter']}/{MAX_ITER} | cos(w_hat, w_true): {syn_res['cos_sim']:.4f} | "
        f"MRR sintético: {syn_res['mrr']:.4f}"
    )
    o("STATUS PORTÃO 4a: APROVADO.")

    # 2. Carregar dados
    conn = open_e301_readonly()
    try:
        bugs_split_counts = pd.read_sql(
            "SELECT project, split, COUNT(*) AS n_bugs FROM bugs GROUP BY project, split",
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

    split_totals = {
        (r.project, r.split): int(r.n_bugs)
        for r in bugs_split_counts.itertuples(index=False)
    }

    feats_df = pd.read_parquet(FEATURES_PQ)
    assert len(feats_df) == 894181, f"Esperado 894181 linhas em alkhazi_features.parquet, obtido {len(feats_df)}"

    # 3. Treinar L2R+ (11 atributos) e L2R (7 atributos) por projeto
    variants = [
        ("L2R+", L2R_PLUS_COLS),
        ("L2R", L2R_BASE_COLS),
    ]

    train_stats_rows = []
    grid_rows = []
    selected_rows = []
    lofo_rows = []
    weights_by_variant = {"L2R+": {}, "L2R": {}}
    scores_val_frames = {"L2R+": [], "L2R": []}
    scores_test_frames = {"L2R+": [], "L2R": []}

    col_to_idx = {c: i for i, c in enumerate(L2R_PLUS_COLS)}

    for p in PROJECTS:
        p_df = feats_df[feats_df["project"] == p]
        p_train = p_df[p_df["split"] == "train"]
        p_val = p_df[p_df["split"] == "val"]
        p_test = p_df[p_df["split"] == "test"]

        n_val_bugs_total = split_totals[(p, "val")]

        # Constrói pares uma vez com as 11 colunas (L2R usa as 7 primeiras)
        X_pair_11, y_pair, w_pair, st = build_pairwise_dataset(p_train, L2R_PLUS_COLS)
        train_stats_rows.append(
            dict(
                projeto=p,
                consultas_treino_em_C=st["n_queries_total"],
                consultas_validas=st["n_queries_valid"],
                excluidas_sem_pos=st["n_queries_no_pos"],
                excluidas_sem_neg=st["n_queries_no_neg"],
                pares_treino=st["n_pairs"],
                rotulo_mais1=st["n_pos_label"],
                rotulo_menos1=st["n_neg_label"],
            )
        )

        X_val_11 = p_val[L2R_PLUS_COLS].to_numpy(dtype=np.float64)
        X_test_11 = p_test[L2R_PLUS_COLS].to_numpy(dtype=np.float64)

        for v_name, v_cols in variants:
            k_cols = len(v_cols)
            X_tr_v = X_pair_11[:, :k_cols]
            X_va_v = X_val_11[:, :k_cols]
            X_te_v = X_test_11[:, :k_cols]

            best_mrr = -1.0
            best_c = None
            best_clf = None
            best_val_scores = None
            best_conv_warn = 0

            for c_val in C_GRID:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always", ConvergenceWarning)
                    clf = LinearSVC(
                        C=c_val,
                        loss="hinge",
                        fit_intercept=False,
                        dual=True,
                        max_iter=MAX_ITER,
                        random_state=SEED,
                    )
                    clf.fit(X_tr_v, y_pair, sample_weight=w_pair)
                    n_cw = sum(1 for w in caught if issubclass(w.category, ConvergenceWarning))

                w_vec = clf.coef_.ravel()
                val_scores = X_va_v @ w_vec
                val_mrr = compute_mrr(p_val, val_scores, total_bugs_in_split=n_val_bugs_total)
                converged = (n_cw == 0) and (int(clf.n_iter_) < MAX_ITER)

                grid_rows.append(
                    dict(
                        projeto=p,
                        variante=v_name,
                        C=c_val,
                        val_MRR=round(val_mrr, 6),
                        n_iter=int(clf.n_iter_),
                        convergiu=converged,
                    )
                )

                if val_mrr > best_mrr:
                    best_mrr = val_mrr
                    best_c = c_val
                    best_clf = clf
                    best_val_scores = val_scores
                    best_conv_warn = n_cw

            # Portão 4b: convergência obrigatória no C selecionado
            sel_n_iter = int(best_clf.n_iter_)
            sel_conv = (best_conv_warn == 0) and (sel_n_iter < MAX_ITER)
            assert sel_conv, (
                f"FALHA PORTÃO 4b: {p} ({v_name}, C={best_c}) não convergiu "
                f"(n_iter={sel_n_iter}, warnings={best_conv_warn})"
            )

            w_best = best_clf.coef_.ravel()
            test_scores = X_te_v @ w_best

            selected_rows.append(
                dict(
                    projeto=p,
                    variante=v_name,
                    C_escolhido=best_c,
                    val_MRR=round(best_mrr, 6),
                    n_iter=sel_n_iter,
                    convergiu=sel_conv,
                )
            )
            weights_by_variant[v_name][p] = list(zip(v_cols, w_best.tolist()))

            scores_val_frames[v_name].append(
                pd.DataFrame(
                    {
                        "project": p_val["project"].to_numpy(),
                        "bug_id": p_val["bug_id"].to_numpy(),
                        "candidate_pseudo": p_val["candidate_pseudo"].to_numpy(),
                        "score": best_val_scores,
                    }
                )
            )
            scores_test_frames[v_name].append(
                pd.DataFrame(
                    {
                        "project": p_test["project"].to_numpy(),
                        "bug_id": p_test["bug_id"].to_numpy(),
                        "candidate_pseudo": p_test["candidate_pseudo"].to_numpy(),
                        "score": test_scores,
                    }
                )
            )

        # Ablação diagnóstica leave-one-family-out na validação (sem uso do teste)
        ref_row = [r for r in selected_rows if r["projeto"] == p and r["variante"] == "L2R+"][0]
        l2r_row = [r for r in selected_rows if r["projeto"] == p and r["variante"] == "L2R"][0]
        ref_val_mrr = float(ref_row["val_MRR"])
        # Recompute exact unrounded L2R+ val MRR from grid_rows for clean delta
        ref_val_mrr_exact = max(
            r["val_MRR"] for r in grid_rows if r["projeto"] == p and r["variante"] == "L2R+"
        )

        lofo_rows.append(
            dict(
                projeto=p,
                variante="L2R+_completo",
                n_atributos=len(L2R_PLUS_COLS),
                C_escolhido=ref_row["C_escolhido"],
                val_MRR=ref_row["val_MRR"],
                delta_val_MRR=0.0,
                n_iter=ref_row["n_iter"],
                convergiu=ref_row["convergiu"],
            )
        )

        for fam_name, drop_cols in FAMILY_GROUPS:
            if fam_name == "sem_phi19_phi22":
                # Coincide exatamente com L2R (7 atributos)
                lofo_rows.append(
                    dict(
                        projeto=p,
                        variante=fam_name,
                        n_atributos=len(L2R_BASE_COLS),
                        C_escolhido=l2r_row["C_escolhido"],
                        val_MRR=l2r_row["val_MRR"],
                        delta_val_MRR=round(float(l2r_row["val_MRR"] - ref_val_mrr_exact), 6),
                        n_iter=l2r_row["n_iter"],
                        convergiu=l2r_row["convergiu"],
                    )
                )
                continue

            keep_cols = [c for c in L2R_PLUS_COLS if c not in drop_cols]
            keep_idx = [col_to_idx[c] for c in keep_cols]
            X_tr_f = X_pair_11[:, keep_idx]
            X_va_f = X_val_11[:, keep_idx]

            best_f_mrr = -1.0
            best_f_c = None
            best_f_iter = 0
            best_f_conv = False

            for c_val in C_GRID:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always", ConvergenceWarning)
                    clf_f = LinearSVC(
                        C=c_val,
                        loss="hinge",
                        fit_intercept=False,
                        dual=True,
                        max_iter=MAX_ITER,
                        random_state=SEED,
                    )
                    clf_f.fit(X_tr_f, y_pair, sample_weight=w_pair)
                    n_cw_f = sum(1 for w in caught if issubclass(w.category, ConvergenceWarning))

                val_scores_f = X_va_f @ clf_f.coef_.ravel()
                val_mrr_f = compute_mrr(p_val, val_scores_f, total_bugs_in_split=n_val_bugs_total)
                conv_f = (n_cw_f == 0) and (int(clf_f.n_iter_) < MAX_ITER)
                if val_mrr_f > best_f_mrr:
                    best_f_mrr = val_mrr_f
                    best_f_c = c_val
                    best_f_iter = int(clf_f.n_iter_)
                    best_f_conv = conv_f

            lofo_rows.append(
                dict(
                    projeto=p,
                    variante=fam_name,
                    n_atributos=len(keep_cols),
                    C_escolhido=best_f_c,
                    val_MRR=round(float(best_f_mrr), 6),
                    delta_val_MRR=round(float(best_f_mrr - ref_val_mrr_exact), 6),
                    n_iter=best_f_iter,
                    convergiu=best_f_conv,
                )
            )

    o("\n== 2. Consultas e pares de treino por projeto (split='train') ==")
    o(pd.DataFrame(train_stats_rows).to_string(index=False))

    o("\n== 3. Busca em grade na validação (critério: MRR sobre todos os bugs de validação) ==")
    o(pd.DataFrame(grid_rows).to_string(index=False))

    o("\n== 4. Portão 4b: Modelos selecionados e verificação de convergência ==")
    o(pd.DataFrame(selected_rows).to_string(index=False))
    o("STATUS PORTÃO 4b: APROVADO (n_iter_ < max_iter e 0 ConvergenceWarning em todos os modelos selecionados).")

    o("\n== 5. Ablação diagnóstica leave-one-family-out na validação (referência: L2R+ completo) ==")
    o("Nota: delta_val_MRR = val_MRR(variante) - val_MRR(L2R+_completo). Valores negativos indicam queda ao remover a família.")
    o("Nota: esta ablação usa exclusivamente o split 'val' e substitui a leitura de magnitude |w| como importância.")
    o(pd.DataFrame(lofo_rows).to_string(index=False))

    o("\n== 6. Coeficientes lineares w de L2R+ (11 atributos; listados na ordem dos atributos) ==")
    o("Aviso: com atributos colineares (phi9..phi12 e phi19..phi22) e escala min-max por consulta, |w| não mede importância.")
    for p in PROJECTS:
        w_str = ", ".join(f"{k}={v:+.4f}" for k, v in weights_by_variant["L2R+"][p])
        o(f"[{p}] {w_str}")

    o("\n== 7. Coeficientes lineares w de L2R (7 atributos; listados na ordem dos atributos) ==")
    for p in PROJECTS:
        w_str = ", ".join(f"{k}={v:+.4f}" for k, v in weights_by_variant["L2R"][p])
        o(f"[{p}] {w_str}")

    # 4. Gravar escores no contrato (project, bug_id, candidate_pseudo, score)
    out_files = [
        ("L2R+", "val", INTERIM_DIR / "alkhazi_scores_val.parquet"),
        ("L2R+", "test", INTERIM_DIR / "alkhazi_scores_test.parquet"),
        ("L2R", "val", INTERIM_DIR / "alkhazi_l2r_scores_val.parquet"),
        ("L2R", "test", INTERIM_DIR / "alkhazi_l2r_scores_test.parquet"),
    ]
    o("\n== 8. Artefatos de escores gravados em data/interim/ ==")
    for v_name, sp_name, path in out_files:
        frames = scores_val_frames[v_name] if sp_name == "val" else scores_test_frames[v_name]
        df_out = pd.concat(frames, ignore_index=True)
        assert list(df_out.columns) == ["project", "bug_id", "candidate_pseudo", "score"]
        assert np.all(np.isfinite(df_out["score"].to_numpy())), f"Score não finito em {path.name}"
        df_out.to_parquet(path, index=False)
        size_kb = path.stat().st_size / 1024.0
        o(f"- data/interim/{path.name} ({len(df_out)} linhas, {size_kb:.1f} KB)")

    elapsed = time.perf_counter() - t0
    o(f"\nTempo total de execução: {elapsed:.2f}s")

    # 5. Auditoria obrigatória de 0 PII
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
