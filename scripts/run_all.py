#!/usr/bin/env python3
"""run_all: reexecuta toda a exploração do zero (restaura o SQLite e roda 02..22).

Substitui o antigo run_all.sh. Funciona no Windows, no WSL e no Linux: usa o mesmo
interpretador que o executou (sys.executable), portanto basta chamar com o Python do
.venv:

    .venv\\Scripts\\python scripts\\run_all.py        (Windows)
    .venv/bin/python scripts/run_all.py               (WSL/Linux)

Fora daqui: 01b_verify_mysql.py e 14_verify_mysql.py, que exigem um contêiner MySQL ativo.
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

AQUI = Path(__file__).resolve().parent
env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")


def rodar(script):
    t0 = time.time()
    print(f"== {script}", flush=True)
    r = subprocess.run([sys.executable, "-X", "utf8", script],
                       cwd=AQUI, env=env, stdout=subprocess.DEVNULL)
    if r.returncode:
        sys.exit(f"falhou: {script} (código {r.returncode})")
    print(f"   ok ({time.time() - t0:.1f} s)", flush=True)


rodar("01_restore.py")
for s in sorted(p.name for p in AQUI.glob("*.py")):
    # 02..22, exceto verificações MySQL, o próprio 01 e módulos auxiliares
    if re.match(r"(0[2-9]|1[0-9]|2[0-2])_", s) and "verify_mysql" not in s:
        rodar(s)
