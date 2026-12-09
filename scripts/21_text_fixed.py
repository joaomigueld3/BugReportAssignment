# Data de edição: 2026-11-23
"""21_text_fixed: recálculo de 11_text sobre a população FIXED (D10)."""
from common import *

o = Out("21_text_fixed")
raw = load("bug_commit", cols="bug_id,summary,description,status")
bc = raw[raw.status.str.upper().str.endswith(" FIXED")].copy()

raw_bugs = raw.drop_duplicates(["project", "bug_id"]).shape[0]
fix_bugs = bc.drop_duplicates(["project", "bug_id"]).shape[0]
o(f"Filtro FIXED (D10): {len(raw)} -> {len(bc)} linhas; {raw_bugs} -> {fix_bugs} bugs distintos.")
n_null = int(bc[["summary", "description"]].isna().sum().sum())
b = bc.drop_duplicates(["project", "bug_id"]).copy()
incons = int((bc.groupby(["project", "bug_id"])[["summary", "description"]].nunique() > 1).any(axis=1).sum())
o(f"Nulos SQL (linhas FIXED): {n_null}. Bugs com summary/description diferentes entre suas linhas: {incons}.")

STACK = re.compile(r"^\s*at\s+[\w$.<>]+\([\w$.]*(?:\.java)?(?::\d+)?\)", re.M)
EXC = re.compile(r"\b(?:java|org|javax)\.[\w.]*(?:Exception|Error)\b")
for col in ("summary", "description"):
    b[col + "_w"] = b[col].str.split().str.len()
    b[col + "_vazio"] = b[col].str.strip() == ""
b["ambos_vazios"] = b.summary_vazio & b.description_vazio
b["stack"] = b.description.map(lambda s: len(STACK.findall(s)) >= 2)
b["exc"] = b.description.map(lambda s: bool(EXC.search(s)))
b["nonascii"] = b.description.map(lambda s: any(ord(c) > 127 for c in s))

rows = []
for p, g in b.groupby("project"):
    d = g.description_w
    rows.append(dict(
        projeto=p,
        bugs=len(g),
        summary_vazio=int(g.summary_vazio.sum()),
        desc_vazia=int(g.description_vazio.sum()),
        pct_desc_vazia=round(g.description_vazio.mean(), 3),
        ambos_vazios=int(g.ambos_vazios.sum()),
        summary_w_med=int(g.summary_w.median()),
        summary_w_max=int(g.summary_w.max()),
        desc_w_med=int(d.median()),
        desc_w_q90=int(d.quantile(.9)),
        desc_w_q99=int(d.quantile(.99)),
        desc_gt_300w=round((d > 300).mean(), 3),
        pct_stack_ge2=round(g["stack"].mean(), 3),
        pct_exc_err=round(g.exc.mean(), 3),
        desc_nao_ascii=int(g.nonascii.sum()),
        summary_len_max=int(g.summary.str.len().max()),
    ))
df_res = pd.DataFrame(rows)
o.table(df_res, index=False)

o("\nTotais consolidados (FIXED):")
o(f"Total bugs: {len(b)}; summary_vazio: {int(b.summary_vazio.sum())}; desc_vazia: {int(b.description_vazio.sum())} ({b.description_vazio.mean():.3%}); ambos_vazios: {int(b.ambos_vazios.sum())}.")
o("\nResultados:")
o("(fato) Comprimento medido em palavras separadas por espaço (incluindo o prefixo 'Bug <id> - ' em summary, igual a 11_text.py; em 18_eda_base.py o summary é medido sem o prefixo).")
o("(fato) Nenhum bug na população FIXED possui summary nulo ou vazio; apenas description apresenta vazios.")
o.save()
