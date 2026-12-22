# Editado por: Gemini | Data: 2026-12-15 10:02
"""23_d11_identities_gem: geração (--propose) e aplicação (--apply) da resolução de identidades (D11).

- Opera por projeto sobre a população FIXED (D10) da tabela bug_commit em data/interim/bugs.sqlite.
- Modo --propose: identifica pares candidatos de fusão (R1 igualdade normalizada, R2 substring,
  R3 inicial+sobrenome / truncamento CVS / mesmo sobrenome e inicial, R_fuzzy similaridade >= 0.78,
  R4 mesmo assignee dominante não genérico com fan_in == 2, share >= 0.75 e ao menos um login
  de token único) e grava data/interim/d11_proposals.csv para conferência manual pelo pesquisador.
- Modo --apply: exige que todas as linhas de d11_proposals.csv tenham `approved` em {0, 1},
  aplica fechamento transitivo (Union-Find) nos pares aprovados e grava data/interim/d11_author_map.csv.
- Privacidade: nenhum nome real ou e-mail aparece em outputs/; apenas pseudônimos HMAC-SHA256 e agregados.
"""
import argparse
import difflib
import hashlib
import hmac
import os
import re
import secrets
import sys
import unicodedata

from common import GENERIC, PROJECTS, ROOT, Out, load

INTERIM = os.path.join(ROOT, "data", "interim")
KEYF = os.path.join(INTERIM, "pseudonym.key")
PROPOSALS_CSV = os.path.join(INTERIM, "d11_proposals.csv")
MAP_CSV = os.path.join(INTERIM, "d11_author_map.csv")
EMAIL_PAT = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def load_or_create_key():
    os.makedirs(INTERIM, exist_ok=True)
    if not os.path.exists(KEYF):
        with open(KEYF, "w", encoding="ascii", newline="\n") as f:
            f.write(secrets.token_hex(32))
        if os.name != "nt":
            os.chmod(KEYF, 0o600)
    with open(KEYF, encoding="ascii") as f:
        return bytes.fromhex(f.read().strip())


def make_pseudonym(name, key):
    if not name:
        return ""
    if GENERIC.search(name):
        return name
    return "dev_" + hmac.new(key, name.encode("utf-8"), hashlib.sha256).hexdigest()[:8]


def norm_str(s):
    s = str(s).strip().lower()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = s.split("@")[0]
    return re.sub(r"[^a-z0-9]", "", s)


def tokenize(s):
    s = str(s).strip().lower()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = s.split("@")[0]
    return [t for t in re.split(r"[^a-z0-9]+", s) if t]


def pick_canonical(names, n_bugs_map):
    """Escolhe nome canônico determinístico: nome completo com espaço > mais bugs > lexicográfico."""
    return sorted(
        names,
        key=lambda n: (0 if (" " in n.strip() and "@" not in n) else 1, -n_bugs_map.get(n, 0), n.lower(), n),
    )[0]


def check_r3_init_surname(tok_a, norm_b):
    if len(tok_a) < 2 or len(norm_b) < 4:
        return False
    first, last = tok_a[0], tok_a[-1]
    init_last = first[0] + last
    last_init = last + first[0]
    two_init_last = first[:2] + last
    if norm_b in (init_last, last_init, two_init_last):
        return True
    if len(norm_b) >= 6 and init_last.startswith(norm_b):
        return True
    if len(last) >= 4 and last in norm_b and norm_b.startswith(first[0]):
        return True
    return False


def check_r3_same_surname_init(tok_a, tok_b):
    return (
        len(tok_a) >= 2
        and len(tok_b) >= 2
        and tok_a[-1] == tok_b[-1]
        and len(tok_a[-1]) >= 4
        and tok_a[0][0] == tok_b[0][0]
    )


def load_fixed_base(o):
    raw = load("bug_commit", cols='bug_id, "commit", author, assignee, status')
    for p in PROJECTS:
        rp = raw[raw.project == p]
        o(f"[bruto] {p}: {len(rp)} linhas, {rp.bug_id.nunique()} bug_id distintos")

    bc = raw[raw.status.str.upper().str.endswith(" FIXED")].copy()
    for p in PROJECTS:
        bp = bc[bc.project == p]
        o(f"[FIXED] {p}: {len(bp)} linhas, {bp.bug_id.nunique()} bug_id distintos, {bp.author.nunique()} authors brutos")
    return bc


def verify_no_pii_in_text(text, names_to_check):
    hits = [n for n in names_to_check if len(n) >= 4 and " " in n and n in text]
    return hits


def run_propose():
    import pandas as pd

    o = Out("23_d11_identities_gem")
    key = load_or_create_key()
    bc = load_fixed_base(o)

    email_authors = int(bc["author"].fillna("").str.contains(EMAIL_PAT).sum())
    email_assignees = int(bc["assignee"].fillna("").str.contains(EMAIL_PAT).sum())
    o(f"\n[fato] Linhas FIXED com padrão de e-mail em author: {email_authors}; em assignee: {email_assignees}")

    proposals = []
    pair_id = 1
    all_raw_names = set()

    for p in PROJECTS:
        df = bc[bc.project == p]
        auths = sorted(df["author"].dropna().unique())
        all_raw_names.update(auths)
        n_bugs_map = df.groupby("author")["bug_id"].nunique().to_dict()

        df_ng = df[~df["assignee"].fillna("").str.contains(GENERIC)]
        all_raw_names.update(df_ng["assignee"].dropna().unique())

        top_ass_all = {}
        top_ass_dom = {}
        for a, g in df_ng.groupby("author"):
            vc = g.drop_duplicates("bug_id")["assignee"].value_counts()
            if len(vc) > 0:
                share = float(vc.iloc[0]) / float(vc.sum())
                top_ass_all[a] = (vc.index[0], share, int(vc.iloc[0]), int(vc.sum()))
                if share >= 0.75:
                    top_ass_dom[a] = (vc.index[0], share, int(vc.iloc[0]), int(vc.sum()))

        # Fan-in entre authors com assignee dominante >= 0.75
        fan_in = {}
        for _, (ass_name, _, _, _) in top_ass_dom.items():
            fan_in[ass_name] = fan_in.get(ass_name, 0) + 1

        proj_pairs = []
        for i, a in enumerate(auths):
            na, ta = norm_str(a), tokenize(a)
            for b in auths[i + 1 :]:
                nb, tb = norm_str(b), tokenize(b)
                reasons = []
                if na == nb:
                    reasons.append("R1_norm_eq")
                elif len(na) >= 4 and len(nb) >= 4 and (na in nb or nb in na):
                    reasons.append("R2_substr")

                if (
                    check_r3_init_surname(ta, nb)
                    or check_r3_init_surname(tb, na)
                    or check_r3_same_surname_init(ta, tb)
                ):
                    reasons.append("R3_init_surname")

                if not reasons:
                    ratio = difflib.SequenceMatcher(None, na, nb).ratio()
                    if ratio >= 0.78:
                        reasons.append(f"R_fuzzy({ratio:.2f})")

                ass_a = top_ass_all.get(a, ("", 0.0, 0, 0))
                ass_b = top_ass_all.get(b, ("", 0.0, 0, 0))
                same_top = 1 if (ass_a[0] and ass_a[0] == ass_b[0]) else 0

                shared_ass_note = ""
                if (
                    a in top_ass_dom
                    and b in top_ass_dom
                    and top_ass_dom[a][0] == top_ass_dom[b][0]
                    and fan_in.get(top_ass_dom[a][0], 0) == 2
                    and (" " not in a.strip() or " " not in b.strip())
                ):
                    reasons.append("R4_top_assignee")
                    shared_ass_note = f"fan_in=2;share_a={top_ass_dom[a][1]:.2f};share_b={top_ass_dom[b][1]:.2f}"
                elif same_top:
                    shared_ass_note = f"same_top;share_a={ass_a[1]:.2f};share_b={ass_b[1]:.2f}"

                if reasons:
                    canon = pick_canonical([a, b], n_bugs_map)
                    has_lex = any(r.startswith(("R1_", "R2_", "R3_")) for r in reasons)
                    sug_dec = "APPROVE_CANDIDATE" if has_lex else "CHECK_CAREFULLY"
                    proj_pairs.append(
                        dict(
                            pair_id=pair_id,
                            project=p,
                            author_a=a,
                            pseudo_a=make_pseudonym(a, key),
                            n_bugs_a=int(n_bugs_map.get(a, 0)),
                            author_b=b,
                            pseudo_b=make_pseudonym(b, key),
                            n_bugs_b=int(n_bugs_map.get(b, 0)),
                            top_assignee_a=ass_a[0],
                            top_assignee_b=ass_b[0],
                            same_top_assignee=same_top,
                            rules=";".join(reasons),
                            shared_assignee_info=shared_ass_note,
                            canonical_suggested=canon,
                            suggested_decision=sug_dec,
                            approved="",
                        )
                    )
                    pair_id += 1

        proposals.extend(proj_pairs)
        o(f"\nProjeto {p}: {len(auths)} authors brutos -> {len(proj_pairs)} pares candidatos propostos.")
        if proj_pairs:
            sdf = pd.DataFrame(proj_pairs)[
                ["pair_id", "pseudo_a", "n_bugs_a", "pseudo_b", "n_bugs_b", "same_top_assignee", "rules", "suggested_decision"]
            ]
            o.table(sdf, index=False)

    os.makedirs(INTERIM, exist_ok=True)
    prop_df = pd.DataFrame(proposals)
    prop_df.to_csv(PROPOSALS_CSV, index=False, encoding="utf-8", lineterminator="\n")
    o(f"\nTotal de pares candidatos gravados em data/interim/d11_proposals.csv: {len(prop_df)}")
    o("Ação pendente: pesquisador deve conferir e preencher coluna `approved` (0 ou 1) e executar --apply.")

    txt_check = "\n".join(o.buf)
    hits = verify_no_pii_in_text(txt_check, all_raw_names)
    assert len(hits) == 0, f"Vazamento de PII detectado em outputs: {hits}"
    o(f"[PII check] Nomes reais completos encontrados na saída versionada: {len(hits)}")
    o.save()


def run_apply():
    import pandas as pd

    if not os.path.exists(PROPOSALS_CSV):
        print(f"ERRO: {PROPOSALS_CSV} não encontrado. Execute --propose primeiro.", file=sys.stderr)
        sys.exit(1)

    prop_df = pd.read_csv(PROPOSALS_CSV, dtype=str, keep_default_na=False)
    invalid = prop_df[~prop_df["approved"].str.strip().isin(["0", "1"])]
    if len(invalid) > 0:
        print(
            f"ERRO: {len(invalid)} linhas em {PROPOSALS_CSV} não possuem `approved` preenchido com 0 ou 1.",
            file=sys.stderr,
        )
        sys.exit(1)

    o = Out("23_d11_identities_applied_gem")
    key = load_or_create_key()
    bc = load_fixed_base(o)

    map_rows = []
    all_raw_names = set()
    summary_rows = []

    for p in PROJECTS:
        df = bc[bc.project == p]
        auths = sorted(df["author"].dropna().unique())
        all_raw_names.update(auths)
        n_bugs_map = df.groupby("author")["bug_id"].nunique().to_dict()

        parent = {a: a for a in auths}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(x, y):
            rx, ry = find(x), find(y)
            if rx != ry:
                parent[ry] = rx

        p_props = prop_df[(prop_df["project"] == p) & (prop_df["approved"].str.strip() == "1")]
        for _, row in p_props.iterrows():
            a, b = row["author_a"], row["author_b"]
            if a in parent and b in parent:
                union(a, b)

        groups = {}
        for a in auths:
            groups.setdefault(find(a), []).append(a)

        merged_groups = [g for g in groups.values() if len(g) > 1]
        for _, members in groups.items():
            canon = pick_canonical(members, n_bugs_map)
            was_merged = 1 if len(members) > 1 else 0
            for m in members:
                map_rows.append(
                    dict(
                        project=p,
                        raw_author=m,
                        canonical_author=canon,
                        canonical_pseudo=make_pseudonym(canon, key),
                        was_merged=was_merged,
                        n_bugs_raw=int(n_bugs_map.get(m, 0)),
                    )
                )

        summary_rows.append(
            dict(
                projeto=p,
                authors_antes=len(auths),
                authors_depois=len(groups),
                grupos_fundidos=len(merged_groups),
                perfis_absorvidos=len(auths) - len(groups),
            )
        )
        o(f"\nProjeto {p}: {len(auths)} -> {len(groups)} authors canônicos ({len(merged_groups)} grupos fundidos).")
        for g in merged_groups:
            canon = pick_canonical(g, n_bugs_map)
            ps = [make_pseudonym(x, key) for x in g]
            o(f"  Grupo fundido -> {make_pseudonym(canon, key)}: {ps}")

    map_df = pd.DataFrame(map_rows).sort_values(["project", "canonical_author", "raw_author"])
    map_df.to_csv(MAP_CSV, index=False, encoding="utf-8", lineterminator="\n")

    sdf = pd.DataFrame(summary_rows)
    tot = {
        "projeto": "TOTAL (soma)",
        "authors_antes": int(sdf["authors_antes"].sum()),
        "authors_depois": int(sdf["authors_depois"].sum()),
        "grupos_fundidos": int(sdf["grupos_fundidos"].sum()),
        "perfis_absorvidos": int(sdf["perfis_absorvidos"].sum()),
    }
    sdf = pd.concat([sdf, pd.DataFrame([tot])], ignore_index=True)
    o("\n== Resumo D11 aplicada ==")
    o.table(sdf, index=False)

    txt_check = "\n".join(o.buf)
    hits = verify_no_pii_in_text(txt_check, all_raw_names)
    assert len(hits) == 0, f"Vazamento de PII detectado em outputs: {hits}"
    o(f"\n[PII check] Nomes reais completos encontrados na saída versionada: {len(hits)}")
    o(f"Mapa definitivo gravado em data/interim/d11_author_map.csv ({len(map_df)} linhas).")
    o.save()


def main():
    parser = argparse.ArgumentParser(description="D11: resolução híbrida de identidades por projeto.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--propose", action="store_true", help="Gera d11_proposals.csv para revisão manual.")
    group.add_argument("--apply", action="store_true", help="Aplica d11_proposals.csv aprovado em d11_author_map.csv.")
    args = parser.parse_args()
    if args.apply:
        run_apply()
    else:
        run_propose()


if __name__ == "__main__":
    main()
