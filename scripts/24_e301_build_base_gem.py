# Editado por: Gemini | Data: 2026-12-15 10:08
"""24_e301_build_base_gem: construção da base experimental unificada, split e candidatos (E3.01).

- Requer data/interim/d11_author_map.csv (fechamento da D11) em execução definitiva.
- Modo --dry-run: valida todo o pipeline em memória usando identidades brutas provisórias,
  sem gravar e301_base.sqlite, e301_splits.csv nem outputs/24_e301_build_base_gem.txt.
- Modo padrão: grava data/interim/e301_base.sqlite (tabelas bugs, bug_commits, bug_authors, candidates),
  data/interim/e301_splits.csv e o relatório agregado sem PII em outputs/24_e301_build_base_gem.txt.
"""
import argparse
import hashlib
import hmac
import os
import re
import sqlite3
import sys

import numpy as np
import pandas as pd

from common import GENERIC, PROJECTS, ROOT, Out, load

INTERIM = os.path.join(ROOT, "data", "interim")
KEYF = os.path.join(INTERIM, "pseudonym.key")
MAP_CSV = os.path.join(INTERIM, "d11_author_map.csv")
OUT_DB = os.path.join(INTERIM, "e301_base.sqlite")
OUT_SPLITS = os.path.join(INTERIM, "e301_splits.csv")

EXPECTED_FIXED = {"BIRT": 6658, "Eclipse UI": 8854, "JDT": 8277, "SWT": 5594}
PREFIX_PAT = re.compile(r"^Bug \d+ [\u2013-] ")
IMP_PAT = re.compile(r"^P([1-5]) (\w+)$")


def load_key():
    if not os.path.exists(KEYF):
        print(f"ERRO: chave de pseudonimização não encontrada em {KEYF}.", file=sys.stderr)
        sys.exit(1)
    with open(KEYF, encoding="ascii") as f:
        return bytes.fromhex(f.read().strip())


def make_pseudonym(name, key):
    if not name or pd.isna(name):
        return ""
    s = str(name)
    if GENERIC.search(s):
        return s
    return "dev_" + hmac.new(key, s.encode("utf-8"), hashlib.sha256).hexdigest()[:8]


def log_counts(log_fn, stage, df):
    per_p = {p: (int((df.project == p).sum()), int(df[df.project == p].bug_id.nunique())) for p in PROJECTS}
    tot_r = len(df)
    tot_b = sum(v[1] for v in per_p.values())
    detail = ", ".join(f"{p}: {r}L/{b}B" for p, (r, b) in per_p.items())
    log_fn(f"[{stage}] Total: {tot_r} linhas, {tot_b} bug_id distintos | {detail}")


def main():
    parser = argparse.ArgumentParser(description="E3.01: constrói base experimental, split 80/10/10 e candidatos C(b).")
    parser.add_argument("--dry-run", action="store_true", help="Valida em memória com identidades brutas sem gravar artefatos.")
    args = parser.parse_args()

    if not args.dry_run and not os.path.exists(MAP_CSV):
        print(
            f"BLOQUEADO: {MAP_CSV} não encontrado. Conclua a revisão da D11 e execute "
            "`scripts/23_d11_identities_gem.py --apply` antes de rodar a E3.01 definitiva.",
            file=sys.stderr,
        )
        sys.exit(1)

    key = load_key()
    lines = []

    def log(msg=""):
        lines.append(str(msg))
        if args.dry_run:
            print(msg)

    if args.dry_run:
        log("=== MODO DRY-RUN (identidades brutas provisórias; nenhum arquivo será gravado) ===")
    else:
        log("=== E3.01 EXECUÇÃO DEFINITIVA (identidades D11 aplicadas) ===")

    # 1. Carregar bug_commit bruto
    cols = 'id, bug_id, summary, description, report_time, reporter, assignee, status, product, component, importance, "commit", author, commit_time, log, files'
    raw = load("bug_commit", cols=cols)
    log_counts(log, "1. Bruto bug_commit", raw)

    # 2. Filtrar FIXED (D10)
    bc = raw[raw.status.str.upper().str.endswith(" FIXED")].copy()
    log_counts(log, "2. Pós-filtro FIXED (D10)", bc)

    for p, exp_n in EXPECTED_FIXED.items():
        got = int(bc[bc.project == p].bug_id.nunique())
        assert got == exp_n, f"Divergência D10 em {p}: esperado {exp_n}, obtido {got}"
    assert sum(int(bc[bc.project == p].bug_id.nunique()) for p in PROJECTS) == 29383

    # 3. Aplicar mapeamento D11 (ou identidades brutas no dry-run)
    if args.dry_run:
        bc["canonical_author"] = bc["author"]
        bc["author_pseudo"] = bc["canonical_author"].map(lambda x: make_pseudonym(x, key))
    else:
        d11 = pd.read_csv(MAP_CSV, dtype=str)
        n_before = len(bc)
        bc = bc.merge(
            d11[["project", "raw_author", "canonical_author", "canonical_pseudo"]],
            left_on=["project", "author"],
            right_on=["project", "raw_author"],
            how="left",
        )
        assert len(bc) == n_before, "JOIN com d11_author_map alterou número de linhas"
        missing_map = int(bc["canonical_author"].isna().sum())
        assert missing_map == 0, f"Existem {missing_map} linhas sem mapeamento em d11_author_map.csv"
        bc = bc.drop(columns=["raw_author"]).rename(columns={"canonical_pseudo": "author_pseudo"})
    log_counts(log, "3. Pós-mapeamento D11", bc)

    # 4. Auditar e deduplicar (project, bug_id, commit)
    bc = bc.sort_values(["project", "bug_id", "id"]).reset_index(drop=True)
    grp_commit = bc.groupby(["project", "bug_id", "commit"])
    n_multi_auth_commit = int((grp_commit["canonical_author"].nunique() > 1).sum())
    n_multi_time_commit = int((grp_commit["commit_time"].nunique() > 1).sum())
    log(
        f"[Auditoria commit] Pares (project, bug_id, commit) com >1 canonical_author: {n_multi_auth_commit}; "
        f"com >1 commit_time: {n_multi_time_commit}"
    )
    if n_multi_auth_commit == 0:
        bug_commits = bc.drop_duplicates(subset=["project", "bug_id", "commit"], keep="first").copy()
    else:
        bug_commits = bc.drop_duplicates(subset=["project", "bug_id", "commit", "canonical_author"], keep="first").copy()
    log_counts(log, "4. Pós-deduplicação (project, bug_id, commit)", bug_commits)

    bug_commits["report_dt"] = pd.to_datetime(bug_commits["report_time"])
    bug_commits["commit_dt"] = pd.to_datetime(bug_commits["commit_time"])

    # 5. Construir tabela bugs (1 linha por (project, bug_id))
    # Verifica consistência de importance e report_time por (project, bug_id)
    imp_match = bug_commits["importance"].fillna("").str.extract(IMP_PAT)
    n_imp_fail = int(imp_match[0].isna().sum())
    assert n_imp_fail == 0, f"Falha no parsing de importance em {n_imp_fail} linhas"
    bug_commits["priority"] = "P" + imp_match[0]
    bug_commits["severity"] = imp_match[1]

    bugs = (
        bug_commits.groupby(["project", "bug_id"], as_index=False)
        .agg(
            report_time=("report_time", "first"),
            report_dt=("report_dt", "first"),
            first_commit_time=("commit_time", "min"),
            first_commit_dt=("commit_dt", "min"),
            last_commit_time=("commit_time", "max"),
            component=("component", "first"),
            product=("product", "first"),
            importance=("importance", "first"),
            priority=("priority", "first"),
            severity=("severity", "first"),
            summary=("summary", "first"),
            description=("description", "first"),
            reporter=("reporter", "first"),
            assignee=("assignee", "first"),
            status=("status", "first"),
            n_commits=("commit", "nunique"),
            n_authors=("canonical_author", "nunique"),
        )
    )
    assert len(bugs) == 29383, f"Esperado 29383 bugs, obtido {len(bugs)}"

    bugs["days_to_first_commit"] = (bugs["first_commit_dt"] - bugs["report_dt"]).dt.total_seconds() / 86400.0
    bugs["summary_clean"] = bugs["summary"].fillna("").str.replace(PREFIX_PAT, "", regex=True).str.strip()
    bugs["description"] = bugs["description"].fillna("")
    bugs["reporter_pseudo"] = bugs["reporter"].map(lambda x: make_pseudonym(x, key))
    bugs["assignee_is_generic"] = bugs["assignee"].fillna("").str.contains(GENERIC).astype(int)

    # Ordenação determinística e split 80/10/10 por projeto
    bugs = bugs.sort_values(["project", "report_dt", "bug_id"]).reset_index(drop=True)
    bugs["split"] = ""
    for p, g in bugs.groupby("project", sort=False):
        n = len(g)
        n_tr = int(n * 0.8)
        n_val = int(n * 0.9) - n_tr
        n_te = n - n_tr - n_val
        labels = ["train"] * n_tr + ["val"] * n_val + ["test"] * n_te
        bugs.loc[g.index, "split"] = labels

    # Assertions de split
    for p, g in bugs.groupby("project", sort=False):
        tr = g[g.split == "train"]
        va = g[g.split == "val"]
        te = g[g.split == "test"]
        assert set(tr.bug_id).isdisjoint(set(va.bug_id))
        assert set(tr.bug_id).isdisjoint(set(te.bug_id))
        assert set(va.bug_id).isdisjoint(set(te.bug_id))
        assert tr.report_dt.max() <= va.report_dt.min(), f"Violação temporal train->val em {p}"
        assert va.report_dt.max() <= te.report_dt.min(), f"Violação temporal val->test em {p}"

    # 6. Construir tabela bug_authors (positivos D13)
    bug_authors = (
        bug_commits.drop_duplicates(subset=["project", "bug_id", "canonical_author"])[
            ["project", "bug_id", "canonical_author", "author_pseudo"]
        ]
        .merge(bugs[["project", "bug_id", "split", "report_time"]], on=["project", "bug_id"], how="left")
        .sort_values(["project", "bug_id", "canonical_author"])
        .reset_index(drop=True)
    )
    assert int(bug_authors["split"].isna().sum()) == 0
    log_counts(log, "5. Tabela bug_authors (positivos D13)", bug_authors)

    # 7. Construir tabela candidates C(b) (D15: primeiro commit FIXED anterior a report_time(b))
    first_seen = (
        bug_commits.groupby(["project", "canonical_author", "author_pseudo"], as_index=False)
        .agg(first_commit_dt=("commit_dt", "min"), first_commit_time=("commit_time", "min"))
    )
    pos_set = set(zip(bug_authors["project"], bug_authors["bug_id"], bug_authors["canonical_author"]))

    cand_proj_frames = []
    audit_rows = []
    split_rows = []

    for p in PROJECTS:
        bp = bugs[bugs.project == p].reset_index(drop=True)
        fp = first_seen[first_seen.project == p].sort_values("first_commit_dt").reset_index(drop=True)
        fc_times = fp["first_commit_dt"].values
        c_auths = fp["canonical_author"].to_numpy()
        c_pseudos = fp["author_pseudo"].to_numpy()
        c_fc_str = fp["first_commit_time"].to_numpy()

        # Para cada bug em bp, número de candidatos com first_commit_dt < report_dt
        r_times = bp["report_dt"].values
        counts = np.searchsorted(fc_times, r_times, side="left")

        proj_bugs_arr = []
        proj_splits_arr = []
        proj_cands_arr = []
        proj_pseudos_arr = []
        proj_pos_arr = []
        proj_fc_arr = []
        proj_rt_arr = []

        has_pos_in_cand = np.zeros(len(bp), dtype=int)

        for idx, row in bp.iterrows():
            k = int(counts[idx])
            if k == 0:
                continue
            bid = int(row["bug_id"])
            sp = row["split"]
            rt_str = row["report_time"]
            ca = c_auths[:k]
            cp = c_pseudos[:k]
            cf = c_fc_str[:k]
            is_pos = np.array([1 if (p, bid, a) in pos_set else 0 for a in ca], dtype=np.int8)
            if is_pos.any():
                has_pos_in_cand[idx] = 1

            proj_bugs_arr.append(np.full(k, bid, dtype=np.int64))
            proj_splits_arr.append(np.full(k, sp, dtype=object))
            proj_cands_arr.append(ca)
            proj_pseudos_arr.append(cp)
            proj_pos_arr.append(is_pos)
            proj_fc_arr.append(cf)
            proj_rt_arr.append(np.full(k, rt_str, dtype=object))

        cdf = pd.DataFrame(
            {
                "project": p,
                "bug_id": np.concatenate(proj_bugs_arr),
                "split": np.concatenate(proj_splits_arr),
                "candidate_author": np.concatenate(proj_cands_arr),
                "candidate_pseudo": np.concatenate(proj_pseudos_arr),
                "is_positive": np.concatenate(proj_pos_arr),
                "candidate_first_commit_time": np.concatenate(proj_fc_arr),
                "bug_report_time": np.concatenate(proj_rt_arr),
            }
        )
        # Assertion anti-vazamento temporal em C(b)
        n_leak = int((pd.to_datetime(cdf["candidate_first_commit_time"]) >= pd.to_datetime(cdf["bug_report_time"])).sum())
        assert n_leak == 0, f"Vazamento temporal em C(b) de {p}: {n_leak} pares"

        cand_proj_frames.append(cdf.drop(columns=["candidate_first_commit_time", "bug_report_time"]))

        # Estatísticas de split e cold-start
        bp["cand_size"] = counts
        bp["has_pos_in_cand"] = has_pos_in_cand
        train_devs = set(bug_authors[(bug_authors.project == p) & (bug_authors.split == "train")]["canonical_author"])

        for sp in ("train", "val", "test"):
            sub = bp[bp.split == sp]
            sub_pos = bug_authors[(bug_authors.project == p) & (bug_authors.split == sp)]
            seen_in_train = sub_pos.assign(seen=sub_pos["canonical_author"].isin(train_devs)).groupby("bug_id")["seen"].any()
            n_no_train_pos = int((~seen_in_train).sum())
            n_no_cand_pos = int((sub["has_pos_in_cand"] == 0).sum())
            split_rows.append(
                dict(
                    projeto=p,
                    split=sp,
                    bugs=len(sub),
                    inicio_report=sub.report_dt.min().strftime("%Y-%m-%d %H:%M:%S"),
                    fim_report=sub.report_dt.max().strftime("%Y-%m-%d %H:%M:%S"),
                    cand_min=int(sub.cand_size.min()),
                    cand_med=round(float(sub.cand_size.median()), 1),
                    cand_med_aritm=round(float(sub.cand_size.mean()), 1),
                    cand_max=int(sub.cand_size.max()),
                    sem_pos_em_C=n_no_cand_pos,
                    pct_sem_pos_em_C=round(n_no_cand_pos / len(sub), 4),
                    sem_pos_no_treino=n_no_train_pos,
                    pct_sem_pos_no_treino=round(n_no_train_pos / len(sub), 4),
                )
            )

        audit_rows.append(
            dict(
                projeto=p,
                total_pares_candidatos=len(cdf),
                total_positivos_em_C=int(cdf["is_positive"].sum()),
                vazamentos_temporais=n_leak,
            )
        )

    candidates = pd.concat(cand_proj_frames, ignore_index=True)

    log("\n== Auditoria de splits e candidatos C(b) (D15, base FIXED) ==")
    log(pd.DataFrame(split_rows).to_string(index=False))
    log("\n== Auditoria anti-vazamento em C(b) ==")
    log(pd.DataFrame(audit_rows).to_string(index=False))

    if args.dry_run:
        log("\n[DRY-RUN] Todas as verificações e assertions passaram com sucesso.")
        return

    # Persistência definitiva (apenas quando não --dry-run)
    bugs_out = bugs.drop(columns=["report_dt", "first_commit_dt"])
    commits_out = bug_commits.drop(columns=["report_dt", "commit_dt", "priority", "severity"])
    splits_out = bugs[["project", "bug_id", "report_time", "split"]].copy()

    os.makedirs(INTERIM, exist_ok=True)
    splits_out.to_csv(OUT_SPLITS, index=False, encoding="utf-8", lineterminator="\n")

    tmp_db = OUT_DB + ".tmp"
    if os.path.exists(tmp_db):
        os.remove(tmp_db)
    con_out = sqlite3.connect(tmp_db)
    try:
        bugs_out.to_sql("bugs", con_out, if_exists="replace", index=False)
        commits_out.to_sql("bug_commits", con_out, if_exists="replace", index=False)
        bug_authors.to_sql("bug_authors", con_out, if_exists="replace", index=False)
        candidates.to_sql("candidates", con_out, if_exists="replace", index=False)
        cur = con_out.cursor()
        cur.execute("CREATE INDEX idx_bugs_pk ON bugs (project, bug_id)")
        cur.execute("CREATE INDEX idx_bugs_split ON bugs (project, split, report_time)")
        cur.execute("CREATE INDEX idx_commits_bug ON bug_commits (project, bug_id)")
        cur.execute("CREATE INDEX idx_commits_author_time ON bug_commits (project, canonical_author, commit_time)")
        cur.execute("CREATE INDEX idx_authors_bug ON bug_authors (project, bug_id)")
        cur.execute("CREATE INDEX idx_cands_bug ON candidates (project, bug_id)")
        con_out.commit()
    finally:
        con_out.close()

    if os.path.exists(OUT_DB):
        os.remove(OUT_DB)
    os.replace(tmp_db, OUT_DB)

    # Salvar relatório agregado sem PII
    o = Out("24_e301_build_base_gem")
    for line in lines:
        o(line)
    o(f"\nArtefatos gravados:")
    o(f"- data/interim/e301_base.sqlite (bugs={len(bugs_out)}, bug_commits={len(commits_out)}, bug_authors={len(bug_authors)}, candidates={len(candidates)})")
    o(f"- data/interim/e301_splits.csv ({len(splits_out)} linhas)")
    o.save()


if __name__ == "__main__":
    main()
