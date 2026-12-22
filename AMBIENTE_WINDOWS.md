# Ambiente no Windows

O projeto foi criado no WSL2 (ver `dissertacao/proveniencia.md`, que registra o ambiente original). Este arquivo descreve como rodar tudo nativamente no Windows, sem WSL. Os mesmos comandos continuam valendo no WSL/Linux trocando `.venv\Scripts\python` por `.venv/bin/python`.

## Preparar

Requisitos: Python 3.10+ e Git para Windows.

```powershell
.\setup.ps1
```

Cria `.venv`, instala `requirements.txt` e copia `SQL_BugDatabase_Dump.7z` para `data/raw/`. Se o PowerShell bloquear a execução: `powershell -ExecutionPolicy Bypass -File .\setup.ps1`.

## Rodar a exploração completa (01 a 22)

```powershell
.venv\Scripts\python scripts\run_all.py
```

Leva cerca de 3 a 4 minutos no Windows. Um script isolado: `.venv\Scripts\python scripts\03_counts.py`.

## Verificação contra MySQL (opcional, exige Docker Desktop)

`01b_verify_mysql.py` e `14_verify_mysql.py` não entram no `run_all.py`. Para restaurar o dump em MySQL 8.0.12 (PowerShell, na raiz do projeto):

```powershell
docker run -d --name bugdump-mysql -e MYSQL_ROOT_PASSWORD=local_only_pw -p 127.0.0.1:33306:3306 -v "${PWD}\data\interim:/dump:ro" mysql:8.0.12 --character-set-server=latin1
docker exec bugdump-mysql sh -c 'mysql -uroot -plocal_only_pw < /dump/SQL_BugDatabase_Dump.sql'
.venv\Scripts\python scripts\14_verify_mysql.py
```

## O que mudou em relação à versão WSL

| Antes | Agora | Por quê |
|---|---|---|
| `scripts/run_all.sh` | `scripts/run_all.py` | Usa o Python que o chamou (`sys.executable`); o `.sh` apontava para `.venv/bin/python`, que no Windows é `.venv\Scripts\python.exe`. |
| `scripts/registro_sessao.sh` | `scripts/registro_sessao.py` | O `.sh` dependia de `find`, `sed`, `date` e `python3` (no Windows, `python3` costuma ser um atalho da Microsoft Store) e dos fins de linha LF. Hooks em `.claude/settings.json` agora chamam `python`. |
| `open(...)` sem `encoding` | `encoding="utf-8"` explícito | No Windows o padrão é cp1252: acentos e símbolos das saídas quebrariam ou seriam gravados diferentes. `common.py` também força UTF-8 em stdout/stderr. |
| Gravação com CRLF implícito | `newline="\n"` | As saídas em `outputs/` e as amostras CSV ficam byte a byte iguais às versionadas. |
| (nenhum) | `.gitattributes` | Fixa LF no repositório; com `autocrlf=true` os `.sh` chegavam ao disco com CRLF e falhavam no bash. |
| (nenhum) | `requirements.txt` | Fixa `pandas<3`: o pandas 3.x imprime inteiros como `6658` onde as saídas versionadas têm `6658.0`. |
| `os.listdir` sem ordem em `16_make_samples.py` | `sorted(os.listdir(...))` | A ordem das linhas de `outputs/16_make_samples.txt` dependia do sistema de arquivos. |
| `os.chmod(chave, 0o600)` | só fora do Windows | No Windows só altera o bit somente-leitura. |

## Diferença que não se elimina

`outputs/01_restore.txt` registra a versão do SQLite embutida no Python (`3.45.1` no WSL, `3.45.3` no Python 3.13 para Windows). É só o rótulo; as contagens são idênticas.
