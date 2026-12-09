# Data de edição: 2026-11-23
"""19_period_fixed: recálculo de 07_period sobre a população FIXED (D10), com auditoria antes/depois do filtro."""
from common import *

o = Out("19_period_fixed")
raw = load("bug_commit", cols="bug_id,report_time,commit_time,status")
bc = raw[raw.status.str.upper().str.endswith(" FIXED")].copy()

o("== Auditoria do filtro FIXED (D10) ==")
aud = pd.DataFrame({
    "linhas_brutas": raw.groupby("project").size(),
    "bugs_brutos": raw.groupby("project").bug_id.nunique(),
    "linhas_fixed": bc.groupby("project").size(),
    "bugs_fixed": bc.groupby("project").bug_id.nunique(),
})
aud["linhas_removidas"] = aud.linhas_brutas - aud.linhas_fixed
aud["bugs_removidos"] = aud.bugs_brutos - aud.bugs_fixed
aud["pct_bugs_retidos"] = (aud.bugs_fixed / aud.bugs_brutos).round(4)
tot = aud[["linhas_brutas", "bugs_brutos", "linhas_fixed", "bugs_fixed", "linhas_removidas", "bugs_removidos"]].sum()
tot["pct_bugs_retidos"] = round(tot.bugs_fixed / tot.bugs_brutos, 4)
aud.loc["TOTAL"] = tot
o.table(aud)

bc["report_time"] = pd.to_datetime(bc.report_time)
bc["commit_time"] = pd.to_datetime(bc.commit_time)

o("\n== Min/max na população FIXED (linhas bug-commit) ==")
o.table(bc.groupby("project").agg(
    report_min=("report_time", "min"),
    report_max=("report_time", "max"),
    commit_min=("commit_time", "min"),
    commit_max=("commit_time", "max"),
))

b = bc.groupby(["project", "bug_id"]).agg(
    report_time=("report_time", "first"),
    first_commit=("commit_time", "min"),
    last_commit=("commit_time", "max"),
).reset_index()

o("\n== Bugs por ano de report_time (bugs distintos, FIXED) ==")
by_rep = b.groupby([b.report_time.dt.year.rename("ano"), "project"]).size().unstack(fill_value=0)
by_rep["TOTAL"] = by_rep.sum(axis=1)
o.table(by_rep)

o("\n== Bugs por ano do último commit (bugs distintos, FIXED) ==")
by_com = b.groupby([b.last_commit.dt.year.rename("ano"), "project"]).size().unstack(fill_value=0)
by_com["TOTAL"] = by_com.sum(axis=1)
o.table(by_com)

o("\n== Quantis de report_time (bugs distintos, FIXED) ==")
o.table(b.groupby("project").report_time.quantile([.1, .5, .8, .9]).unstack())

o("\nResultados:")
o(f"(fato) População FIXED (D10): {len(b)} bugs distintos ({len(bc)} linhas), após remoção de {int(aud.loc['TOTAL', 'bugs_removidos'])} bugs não-FIXED de {int(aud.loc['TOTAL', 'bugs_brutos'])} brutos.")
o(f"(fato) Maior commit_time na população FIXED: {bc.commit_time.max()}; menor report_time: {bc.report_time.min()}.")
o("(fato) Datas são DATETIME sem fuso. (não confirmado) Fuso de origem de report_time vs commit_time.")
o.save()
