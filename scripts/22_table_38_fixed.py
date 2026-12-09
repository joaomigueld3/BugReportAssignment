# Data de edição: 2026-11-23
"""22_table_38_fixed: tabela descritiva consolidada por projeto para a Seção 3.8 (população FIXED, D10).
Combina auditoria de filtros, período, authors (provisório pré-D11), bugs por author e texto vazio.
"""
from common import *

o = Out("22_table_38_fixed")
raw = load("bug_commit", cols="bug_id,summary,description,report_time,commit_time,status,author")
bc = raw[raw.status.str.upper().str.endswith(" FIXED")].copy()
bc["report_time"] = pd.to_datetime(bc.report_time)
bc["commit_time"] = pd.to_datetime(bc.commit_time)

K = ["project", "bug_id"]
bug = bc.groupby(K).agg(
    report_time=("report_time", "first"),
    first_commit=("commit_time", "min"),
    last_commit=("commit_time", "max"),
    summary=("summary", "first"),
    description=("description", "first"),
    n_rows=("author", "size"),
    n_auth=("author", "nunique"),
).reset_index()
bug["desc_vazia"] = bug.description.str.strip() == ""
bug["summary_vazio"] = bug.summary.str.strip() == ""
pairs = bc.drop_duplicates(K + ["author"])[K + ["author"]]

o("== 1. Contagens antes e depois de cada filtro (bug_commit -> FIXED -> pares bug-author) ==")
f_rows = []
for p in PROJECTS:
    r_p = raw[raw.project == p]
    b_p = bc[bc.project == p]
    u_p = bug[bug.project == p]
    pr_p = pairs[pairs.project == p]
    f_rows.append(dict(
        projeto=p,
        linhas_brutas=len(r_p),
        bugs_brutos=r_p.bug_id.nunique(),
        linhas_fixed=len(b_p),
        bugs_fixed=len(u_p),
        removidos_nao_fixed=r_p.bug_id.nunique() - len(u_p),
        pares_bug_author=len(pr_p),
        bugs_2mais_authors=int((u_p.n_auth > 1).sum()),
    ))
df_f = pd.DataFrame(f_rows)
tot_f = {k: int(df_f[k].sum()) for k in df_f.columns if k != "projeto"}
tot_f["projeto"] = "TOTAL"
df_f = pd.concat([df_f, pd.DataFrame([tot_f])], ignore_index=True)
o.table(df_f, index=False)

o("\n== 2. Tabela descritiva consolidada para a Seção 3.8 (população FIXED, D10) ==")
o("NOTA: `authors_bruto_pre_D11` e estatísticas derivadas por author são PROVISÓRIAS até o fechamento da D11.")
rows = []
for p in PROJECTS:
    u_p = bug[bug.project == p]
    pr_p = pairs[pairs.project == p]
    cnt = pr_p.author.value_counts()
    rmin = u_p.report_time.min().strftime("%Y-%m-%d")
    rmax = u_p.report_time.max().strftime("%Y-%m-%d")
    rows.append(dict(
        projeto=p,
        bugs_fixed=len(u_p),
        authors_bruto_pre_D11=len(cnt),
        bugs_por_author_med=round(float(cnt.median()), 1),
        bugs_por_author_max=int(cnt.max()),
        periodo_report=f"{rmin} a {rmax}",
        ultimo_commit=u_p.last_commit.max().strftime("%Y-%m-%d"),
        summary_vazio=int(u_p.summary_vazio.sum()),
        desc_vazia_n=int(u_p.desc_vazia.sum()),
        desc_vazia_pct=f"{u_p.desc_vazia.mean() * 100:.1f}%",
    ))
all_cnt = pairs.groupby(["project", "author"]).size()
rmin_all = bug.report_time.min().strftime("%Y-%m-%d")
rmax_all = bug.report_time.max().strftime("%Y-%m-%d")
auth_sum = int(pairs.groupby("project").author.nunique().sum())
auth_uni = int(pairs.author.nunique())
rows.append(dict(
    projeto="TOTAL / CONSOLIDADO",
    bugs_fixed=len(bug),
    authors_bruto_pre_D11=f"{auth_sum} (soma) / {auth_uni} (únicos)",
    bugs_por_author_med=round(float(all_cnt.median()), 1),
    bugs_por_author_max=int(all_cnt.max()),
    periodo_report=f"{rmin_all} a {rmax_all}",
    ultimo_commit=bug.last_commit.max().strftime("%Y-%m-%d"),
    summary_vazio=int(bug.summary_vazio.sum()),
    desc_vazia_n=int(bug.desc_vazia.sum()),
    desc_vazia_pct=f"{bug.desc_vazia.mean() * 100:.1f}%",
))
o.table(pd.DataFrame(rows), index=False)

o("\n== 3. Bugs distintos por ano de report_time (população FIXED) ==")
by_yr = bug.groupby([bug.report_time.dt.year.rename("ano"), "project"]).size().unstack(fill_value=0)
by_yr["TOTAL"] = by_yr.sum(axis=1)
o.table(by_yr)

o("\nRastreabilidade: gerado por scripts/22_table_38_fixed.py a partir de data/interim/bugs.sqlite (validado contra MySQL 8.0 em 01b_verify_mysql.py).")
o("Consistente com scripts/18_eda_base.py, 19_period_fixed.py, 20_developers_fixed.py e 21_text_fixed.py.")
o.save()
