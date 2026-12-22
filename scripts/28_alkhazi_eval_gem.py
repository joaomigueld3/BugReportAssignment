# Editado por: Gemini | Data: 2026-12-19 19:29
"""28_alkhazi_eval_gem: avaliação no conjunto de teste (L2R+, L2R, Random), Portão 5 e exportação de RR.

Responsabilidades (plano_replicacao_alkhazi_gem.md, Bloco 4):
1. Verificar pré-requisitos (e301_base.sqlite, e301_splits.csv, alkhazi_scores_test.parquet,
   alkhazi_l2r_scores_test.parquet).
2. Avaliar L2R+, L2R e Random (semente fixa 20261210) sobre todos os bug reports de teste de cada
   projeto seguindo o protocolo comum (D13, D15, D18):
   - Desempate: ordem lexicográfica crescente de candidate_pseudo.
   - Acerto multi-autor (D13): hit@k se ao menos um positivo está em 1..k; RR = 1 / menor_rank_positivo.
   - Bugs de teste sem positivo em C(b): permanecem no teste com RR = 0.0 e contagem reportada.
   - Métricas principais: top-1, top-3, MRR e RR individual; auxiliares descritivas: Accuracy@5 e @10.
   - Intervalos de confiança bootstrap percentil de 95% (10.000 reamostragens, semente 20261210) para L2R+
     e para a diferença delta_MRR = MRR(L2R+) - MRR(L2R).
   - Ablação interna L2R+ vs L2R (família diagnóstica separada da família principal D17):
     Wilcoxon pareado sobre RR, ajuste de Holm sobre os 4 p-valores da família diagnóstica,
     contagem de vitórias/derrotas/empates, Cliff's Delta, medida de sinal (V-D)/(V+D),
     rank-biserial pareado sem empates (Wilcox) e com empates (Pratt).
3. Portão 5 (sanidade obrigatória): L2R+ > Random em top-1 nos quatro projetos.
4. Gravar data/interim/alkhazi_rr_test.parquet e outputs/28_alkhazi_eval_gem.txt (0 PII).
"""

import re
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata, wilcoxon

from common import GENERIC, PROJECTS, ROOT, Out

SEED = 20261210
N_BOOT = 10000
INTERIM_DIR = Path(ROOT) / "data" / "interim"
E301_DB = INTERIM_DIR / "e301_base.sqlite"
E301_SPLITS = INTERIM_DIR / "e301_splits.csv"
SCORES_L2R_PLUS = INTERIM_DIR / "alkhazi_scores_test.parquet"
SCORES_L2R = INTERIM_DIR / "alkhazi_l2r_scores_test.parquet"
OUT_RR_PQ = INTERIM_DIR / "alkhazi_rr_test.parquet"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def check_prerequisites():
    missing = [
        str(p)
        for p in (E301_DB, E301_SPLITS, SCORES_L2R_PLUS, SCORES_L2R)
        if not p.is_file()
    ]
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
                if s not in PROJECTS and s not in {"Random"}:
                    found_names.append(s)
        else:
            if s.lower() in lower_text:
                found_names.append(s)
    return emails, found_names


def evaluate_project_system(test_bugs_p, cands_p, scores_p):
    """Retorna vetor de RR e flags hit@1,3,5,10 alinhados a test_bugs_p['bug_id']."""
    merged = cands_p.merge(
        scores_p[["bug_id", "candidate_pseudo", "score"]],
        on=["bug_id", "candidate_pseudo"],
        how="left",
    )
    assert merged["score"].notna().all(), "Escores ausentes após merge com candidates"

    merged = merged.sort_values(
        by=["bug_id", "score", "candidate_pseudo"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    merged["rank"] = merged.groupby("bug_id", sort=False).cumcount() + 1

    pos_min_rank = (
        merged.loc[merged["is_positive"] == 1]
        .groupby("bug_id", sort=False)["rank"]
        .min()
        .to_dict()
    )

    bug_ids = test_bugs_p["bug_id"].to_numpy()
    n = len(bug_ids)
    rr = np.zeros(n, dtype=np.float64)
    hit1 = np.zeros(n, dtype=np.float64)
    hit3 = np.zeros(n, dtype=np.float64)
    hit5 = np.zeros(n, dtype=np.float64)
    hit10 = np.zeros(n, dtype=np.float64)

    for i, bid in enumerate(bug_ids):
        r = pos_min_rank.get(int(bid))
        if r is not None:
            rr[i] = 1.0 / float(r)
            if r <= 1:
                hit1[i] = 1.0
            if r <= 3:
                hit3[i] = 1.0
            if r <= 5:
                hit5[i] = 1.0
            if r <= 10:
                hit10[i] = 1.0

    return rr, hit1, hit3, hit5, hit10


def bootstrap_ci_95(values, rng):
    n = len(values)
    # Processa em blocos para manter uso de RAM mínimo
    means = np.empty(N_BOOT, dtype=np.float64)
    block = 1000
    for s0 in range(0, N_BOOT, block):
        s1 = min(s0 + block, N_BOOT)
        idx = rng.integers(0, n, size=(s1 - s0, n))
        means[s0:s1] = values[idx].mean(axis=1)
    lo, hi = np.quantile(means, [0.025, 0.975])
    return float(lo), float(hi)


def cliffs_delta(x, y):
    """Calcula Cliff's Delta exato entre dois vetores 1D."""
    diff = x[:, None] - y[None, :]
    gt = float(np.sum(diff > 0.0))
    lt = float(np.sum(diff < 0.0))
    return (gt - lt) / float(len(x) * len(y))


def paired_effect_sizes(x, y):
    """Calcula vitórias, derrotas, empates, sinal (V-D)/(V+D) e rank-biserial pareado (sem e com empates)."""
    d = x - y
    wins = int(np.sum(d > 0.0))
    losses = int(np.sum(d < 0.0))
    ties = int(np.sum(d == 0.0))
    n = len(d)
    pct_ties = (100.0 * ties / n) if n > 0 else 0.0

    # Medida de sinal sobre pares não empatados
    if (wins + losses) > 0:
        sign_r = float((wins - losses) / (wins + losses))
    else:
        sign_r = 0.0

    # Rank-biserial pareado sem empates (pares d != 0, equivalente ao zero_method='wilcox')
    nz = d[d != 0.0]
    if len(nz) > 0:
        r_nz = rankdata(np.abs(nz))
        wp_nz = float(np.sum(r_nz[nz > 0.0]))
        wm_nz = float(np.sum(r_nz[nz < 0.0]))
        rb_no_ties = (wp_nz - wm_nz) / (wp_nz + wm_nz)
    else:
        rb_no_ties = 0.0

    # Rank-biserial pareado com empates (ranqueamento de Pratt sobre todos os n pares)
    if n > 0:
        r_all = rankdata(np.abs(d))
        wp_all = float(np.sum(r_all[d > 0.0]))
        wm_all = float(np.sum(r_all[d < 0.0]))
        rb_with_ties = (wp_all - wm_all) / float(np.sum(r_all))
    else:
        rb_with_ties = 0.0

    return {
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "pct_ties": pct_ties,
        "sign_r": sign_r,
        "rb_no_ties": rb_no_ties,
        "rb_with_ties": rb_with_ties,
    }


def holm_bonferroni(p_values):
    """Ajuste step-down de Holm-Bonferroni garantindo monotonicidade e teto em 1.0."""
    m = len(p_values)
    order = np.argsort(p_values)
    adj_sorted = np.empty(m, dtype=np.float64)
    running_max = 0.0
    for rank_i, idx in enumerate(order):
        val = (m - rank_i) * float(p_values[idx])
        if val > running_max:
            running_max = val
        adj_sorted[rank_i] = min(1.0, running_max)
    adj = np.empty(m, dtype=np.float64)
    for rank_i, idx in enumerate(order):
        adj[idx] = adj_sorted[rank_i]
    return adj


def main():
    t0 = time.perf_counter()
    check_prerequisites()

    o = Out("28_alkhazi_eval_gem")
    o("# Editado por: Gemini | Data: 2026-12-19 19:29")
    o("=== 28_alkhazi_eval_gem: Avaliação no Teste (L2R+, L2R, Random) e Portão 5 ===")
    o(f"Protocolo comum D13/D15/D18 | Desempate: candidate_pseudo asc | Semente: {SEED} | Bootstrap: {N_BOOT}x")
    o("")

    conn = open_e301_readonly()
    try:
        test_bugs = pd.read_sql(
            "SELECT project, bug_id, report_time FROM bugs WHERE split = 'test' ORDER BY project, report_time, bug_id",
            conn,
        )
        test_cands = pd.read_sql(
            "SELECT project, bug_id, candidate_pseudo, is_positive FROM candidates WHERE split = 'test' "
            "ORDER BY project, bug_id, candidate_pseudo",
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

    sc_plus = pd.read_parquet(SCORES_L2R_PLUS)
    sc_base = pd.read_parquet(SCORES_L2R)

    # Gera escores Random determinísticos com semente fixa 20261210
    rng_rand = np.random.default_rng(SEED)
    sc_rand = test_cands[["project", "bug_id", "candidate_pseudo"]].copy()
    sc_rand["score"] = rng_rand.random(len(sc_rand))

    rng_boot = np.random.default_rng(SEED)
    metrics_rows = []
    boot_rows = []
    ablation_rows = []
    raw_p_vals = []
    rr_frames = []
    sanity_passed_all = True

    for p in PROJECTS:
        tb_p = test_bugs[test_bugs["project"] == p].reset_index(drop=True)
        tc_p = test_cands[test_cands["project"] == p].reset_index(drop=True)

        pos_bugs = set(tc_p.loc[tc_p["is_positive"] == 1, "bug_id"].unique().tolist())
        has_pos = np.array([1 if int(b) in pos_bugs else 0 for b in tb_p["bug_id"].to_numpy()], dtype=np.int8)
        n_no_pos = int((has_pos == 0).sum())

        rr_p, h1_p, h3_p, h5_p, h10_p = evaluate_project_system(tb_p, tc_p, sc_plus[sc_plus["project"] == p])
        rr_b, h1_b, h3_b, h5_b, h10_b = evaluate_project_system(tb_p, tc_p, sc_base[sc_base["project"] == p])
        rr_r, h1_r, h3_r, h5_r, h10_r = evaluate_project_system(tb_p, tc_p, sc_rand[sc_rand["project"] == p])

        for sys_name, rr, h1, h3, h5, h10 in [
            ("L2R+", rr_p, h1_p, h3_p, h5_p, h10_p),
            ("L2R", rr_b, h1_b, h3_b, h5_b, h10_b),
            ("Random", rr_r, h1_r, h3_r, h5_r, h10_r),
        ]:
            metrics_rows.append(
                dict(
                    projeto=p,
                    sistema=sys_name,
                    bugs_teste=len(tb_p),
                    sem_pos_em_C=n_no_pos,
                    top1=round(float(h1.mean()), 4),
                    top3=round(float(h3.mean()), 4),
                    MRR=round(float(rr.mean()), 4),
                    Acc5_aux=round(float(h5.mean()), 4),
                    Acc10_aux=round(float(h10.mean()), 4),
                )
            )

        # Portão 5: L2R+ > Random em top-1
        if not (float(h1_p.mean()) > float(h1_r.mean())):
            sanity_passed_all = False

        # Bootstrap IC 95% para L2R+
        t1_lo, t1_hi = bootstrap_ci_95(h1_p, rng_boot)
        t3_lo, t3_hi = bootstrap_ci_95(h3_p, rng_boot)
        mrr_lo, mrr_hi = bootstrap_ci_95(rr_p, rng_boot)
        boot_rows.append(
            dict(
                projeto=p,
                top1=round(float(h1_p.mean()), 4),
                top1_ic95=f"[{t1_lo:.4f}, {t1_hi:.4f}]",
                top3=round(float(h3_p.mean()), 4),
                top3_ic95=f"[{t3_lo:.4f}, {t3_hi:.4f}]",
                MRR=round(float(rr_p.mean()), 4),
                MRR_ic95=f"[{mrr_lo:.4f}, {mrr_hi:.4f}]",
            )
        )

        # Ablação interna L2R+ vs L2R (família diagnóstica de 4 testes, separada da família principal D17)
        diff_rr = rr_p - rr_b
        if np.any(diff_rr != 0.0):
            stat_w, p_val = wilcoxon(rr_p, rr_b, zero_method="wilcox", alternative="two-sided")
        else:
            stat_w, p_val = 0.0, 1.0
        raw_p_vals.append(float(p_val))
        cd = cliffs_delta(rr_p, rr_b)
        eff = paired_effect_sizes(rr_p, rr_b)
        dmrr_lo, dmrr_hi = bootstrap_ci_95(diff_rr, rng_boot)
        ablation_rows.append(
            dict(
                projeto=p,
                delta_MRR=round(float(diff_rr.mean()), 4),
                delta_MRR_ic95=f"[{dmrr_lo:.4f}, {dmrr_hi:.4f}]",
                delta_top1=round(float(h1_p.mean() - h1_b.mean()), 4),
                wilcoxon_p=float(p_val),
                holm_p=0.0,
                vitorias=eff["wins"],
                derrotas=eff["losses"],
                empates=f"{eff['ties']} ({eff['pct_ties']:.1f}%)",
                sinal_VD=round(eff["sign_r"], 4),
                rb_sem_empates=round(eff["rb_no_ties"], 4),
                rb_com_empates=round(eff["rb_with_ties"], 4),
                cliffs_delta=round(float(cd), 4),
            )
        )

        rr_frames.append(
            pd.DataFrame(
                {
                    "project": p,
                    "bug_id": tb_p["bug_id"].to_numpy(),
                    "has_pos_in_cand": has_pos,
                    "rr_l2r_plus": rr_p,
                    "rr_l2r": rr_b,
                    "rr_random": rr_r,
                }
            )
        )

    # Aplica ajuste de Holm sobre os 4 p-valores da ablação interna (família diagnóstica separada de D17)
    holm_adj = holm_bonferroni(raw_p_vals)
    for row, p_raw, p_h in zip(ablation_rows, raw_p_vals, holm_adj):
        row["wilcoxon_p"] = f"{p_raw:.4e}"
        row["holm_p"] = f"{float(p_h):.4e}"

    o("== 1. Métricas no conjunto de teste por projeto (L2R+ vs L2R vs Random) ==")
    o("Nota: Acc5_aux e Acc10_aux são leituras auxiliares descritivas (sem equivalência de população com Alkhazi 2020).")
    o("Nota: Random aqui é um baseline local de um único sorteio (semente 20261210), provisório até a conclusão da E3.09.")
    o(pd.DataFrame(metrics_rows).to_string(index=False))

    o("\n== 2. Intervalos de confiança bootstrap 95% para L2R+ (10.000 reamostragens, semente 20261210) ==")
    o(pd.DataFrame(boot_rows).to_string(index=False))

    o("\n== 3. Ablação interna L2R+ (11 atributos) vs L2R (7 atributos, sem phi19..phi22) no teste ==")
    o("Família diagnóstica de 4 testes (Holm sobre os 4 projetos), separada da família principal D17.")
    o("rb_sem_empates: rank-biserial pareado sobre diferenças não nulas (zero_method='wilcox').")
    o("rb_com_empates: rank-biserial pareado com ranqueamento de Pratt sobre todos os n pares.")
    o("sinal_VD: (vitorias - derrotas) / (vitorias + derrotas). IC 95% de delta_MRR: bootstrap 10.000x (semente 20261210).")
    ablation_df = pd.DataFrame(ablation_rows)
    o(ablation_df[
        ["projeto", "delta_MRR", "delta_MRR_ic95", "delta_top1", "wilcoxon_p", "holm_p"]
    ].to_string(index=False))
    o("")
    o(ablation_df[
        ["projeto", "vitorias", "derrotas", "empates", "sinal_VD", "rb_sem_empates", "rb_com_empates", "cliffs_delta"]
    ].to_string(index=False))

    o("\n== 4. Portão 5: Teste de sanidade (L2R+ > Random em top-1 nos 4 projetos) ==")
    assert sanity_passed_all, "FALHA PORTÃO 5: L2R+ não superou Random em top-1 em algum projeto"
    o("STATUS PORTÃO 5: APROVADO (L2R+ superou Random em top-1 nos quatro projetos).")

    rr_df = pd.concat(rr_frames, ignore_index=True)
    rr_df.to_parquet(OUT_RR_PQ, index=False)
    size_kb = OUT_RR_PQ.stat().st_size / 1024.0
    o(f"\nArtefato gravado: data/interim/alkhazi_rr_test.parquet ({len(rr_df)} linhas, {size_kb:.1f} KB)")

    elapsed = time.perf_counter() - t0
    o(f"Tempo total de execução: {elapsed:.2f}s")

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
