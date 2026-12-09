# Data de edição: 2026-11-23
"""20_developers_fixed: recálculo de 08_developers sobre a população FIXED (D10). Sem nomes na saída.
Contagem de authors é PROVISÓRIA até o fechamento da D11 (resolução de identidades e contas genéricas).
"""
from common import *

o = Out("20_developers_fixed")
raw = load("bug_commit", cols="bug_id,report_time,assignee,author,status")
bc = raw[raw.status.str.upper().str.endswith(" FIXED")].copy()
bc["report_time"] = pd.to_datetime(bc.report_time)

raw_bugs = raw.drop_duplicates(["project", "bug_id"]).shape[0]
fix_bugs = bc.drop_duplicates(["project", "bug_id"]).shape[0]
o(f"Filtro FIXED (D10): {len(raw)} -> {len(bc)} linhas; {raw_bugs} -> {fix_bugs} bugs distintos.")
o("AVISO: contagem de authors distintos é BRUTA (provisória até o fechamento da D11).")

bug = bc.groupby(["project", "bug_id"]).agg(report_time=("report_time", "first"), assignee=("assignee", "first")).reset_index()
pairs = bc.drop_duplicates(["project", "bug_id", "author"]).merge(bug[["project", "bug_id"]], on=["project", "bug_id"])
rot = {
    "author (pares bug-author distintos, PROVISÓRIO pré-D11)": ("author", pairs),
    "assignee (1 por bug, referência exploratória)": ("assignee", bug),
}
o("Corte cronológico 80% de report_time por projeto (bugs distintos FIXED), usado para medir desenvolvedores tardios.")
for lab, (col, df) in rot.items():
    o(f"\n===== Rótulo: {lab} =====")
    rows = []
    for p, g in df.groupby("project"):
        cut = bug[bug.project == p].report_time.quantile(0.8)
        cnt = g[col].value_counts()
        first = g.groupby(col).report_time.min()
        tardios = first[first >= cut].index
        n_late = int(g[g.report_time >= cut][col].isin(tardios).sum())
        n_after = int((g.report_time >= cut).sum())
        rows.append(dict(
            projeto=p,
            devs=len(cnt),
            mediana_bugs=round(float(cnt.median()), 1),
            max_bugs=int(cnt.max()),
            devs_ate_5=int((cnt <= 5).sum()),
            devs_ate_10=int((cnt <= 10).sum()),
            top5_share=round(cnt.head(5).sum() / cnt.sum(), 3),
            top10_share=round(cnt.head(10).sum() / cnt.sum(), 3),
            devs_so_apos_corte=len(tardios),
            itens_pos_corte=n_after,
            itens_de_devs_nao_vistos=n_late,
            pct_nao_vistos=round(n_late / n_after, 3),
        ))
    o.table(pd.DataFrame(rows), index=False)
    o("Número de desenvolvedores com >= k itens:")
    ks = [1, 5, 10, 20, 50, 100]
    o.table(pd.DataFrame({p: [int((g[col].value_counts() >= k).sum()) for k in ks] for p, g in df.groupby("project")}, index=[f">={k}" for k in ks]))
    if col == "assignee":
        ng = df[~df[col].str.contains(GENERIC)]
        o("assignee excluindo contas genéricas (regex de 06): devs distintos por projeto:", ng.groupby("project")[col].nunique().to_dict(), "; bugs removidos:", (len(df) - len(ng)))
    else:
        n_auth_union = df[col].nunique()
        n_auth_sum = int(df.groupby("project")[col].nunique().sum())
        o(f"Soma de authors distintos por projeto (provisório): {n_auth_sum}; união de strings idênticas entre os 4 projetos: {n_auth_union}.")

o("\nResultados:")
o("(fato) Contagens de authors são provisórias até a conclusão da D11 (identidades heterogêneas podem inflar o número de authors distintos).")
o("(fato) Sobre a população FIXED, a contagem bruta de authors caiu em Eclipse UI (143 -> 138), JDT (55 -> 53) e SWT (42 -> 41), permanecendo 74 em BIRT.")
o.save()
