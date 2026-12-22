#!/usr/bin/env python3
"""registro_sessao: captura bruta e mecânica do que mudou no projeto, sem julgamento.

Substitui o antigo registro_sessao.sh (bash), que dependia de find/sed/date/python3 e
quebrava no Windows. Esta versão usa só a biblioteca padrão e o git, então roda igual
no Windows, no WSL e no Linux.

Chamado pelos hooks SessionStart e SessionEnd (ver .claude/settings.json).
Uso: registro_sessao.py inicio|fim        (JSON do hook em stdin, opcional)

Grava em registro/sessoes.log, append-only. Não interpreta nada: lista commits,
arquivos alterados e scripts/saídas tocadas. A curadoria em prosa é feita depois
pelo agente `registro-dissertacao`, que lê este log.

Nunca interrompe a sessão: qualquer erro é silenciado e a saída é sempre 0.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PASTAS = ("scripts", "outputs", "dissertacao", "registro", "sql", "data/interim")
IGNORA_NOMES = {".marcador", "sessoes.log"}
IGNORA_EXT = {".sqlite", ".sql"}


def git(raiz, *args):
    try:
        r = subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20)
        return r.stdout.strip("\n") if r.returncode == 0 else ""
    except Exception:
        return ""


def indenta(txt):
    return "\n".join("    " + l for l in txt.splitlines())


def lê_sid():
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return "?"
        return (json.load(sys.stdin).get("session_id") or "?")[:8]
    except Exception:
        return "?"


def principal():
    raiz = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parent.parent)
    os.chdir(raiz)
    fase = sys.argv[1] if len(sys.argv) > 1 else "fim"
    reg = raiz / "registro"
    log, marc = reg / "sessoes.log", reg / ".marcador"
    reg.mkdir(exist_ok=True)

    sid = lê_sid()
    agora = time.strftime("%Y-%m-%d %H:%M:%S")
    head_agora = git(raiz, "rev-parse", "--short", "HEAD") or "?"

    if fase == "inicio":
        marc.write_text(head_agora + "\n", encoding="utf-8", newline="\n")
        return

    head_ini = marc.read_text(encoding="utf-8").strip() if marc.exists() else ""
    head_ini = head_ini or head_agora
    commits = git(raiz, "log", "--oneline", f"{head_ini}..HEAD")
    estado = git(raiz, "status", "--porcelain")
    stat = git(raiz, "diff", "--stat", "HEAD").splitlines()
    diffstat = stat[-1].strip() if stat else ""

    tocados = []
    if marc.exists():
        ref = marc.stat().st_mtime
        for pasta in PASTAS:
            base = raiz / pasta
            if not base.is_dir():
                continue
            for p in base.rglob("*"):
                if (p.is_file() and p.name not in IGNORA_NOMES and p.suffix not in IGNORA_EXT
                        and p.stat().st_mtime > ref):
                    tocados.append(p.relative_to(raiz).as_posix())
        tocados.sort()

    linhas = [f"\n=== sessão {sid} | fim em {agora} | HEAD {head_ini} -> {head_agora}"]
    if commits:
        linhas.append("  commits novos:\n" + indenta(commits))
    if tocados:
        linhas.append("  arquivos tocados:\n" + indenta("\n".join(tocados)))
    if estado:
        linhas.append("  git status ao fim:\n" + indenta(estado))
    if diffstat:
        linhas.append("  diff vs HEAD: " + diffstat)
    if not (commits or tocados or estado):
        linhas.append("  (nada mudou)")
    with open(log, "a", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(linhas) + "\n")


if __name__ == "__main__":
    try:
        principal()
    except Exception:
        pass
    sys.exit(0)
