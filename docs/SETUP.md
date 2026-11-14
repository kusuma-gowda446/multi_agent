# Development setup

One set of steps that gives everyone the same working environment. Follow them in order. If a step fails, check section 8 before asking for help, and if you find a fix that is not listed, add it here in a pull request.

> Use **synthetic data only** on your laptop. Real patient data never leaves the hospital's controlled environment ([03](03-privacy-security.md)).

---

## 1. What you need

| Tool | Why | Check it works |
|------|-----|----------------|
| **Linux or macOS**, or Windows with **WSL2** (Ubuntu) | All commands below are for a Linux-style shell | `uname -a` |
| **Git** | Version control | `git --version` |
| **Python 3.12** | The project language. Everyone uses the same minor version. | `python3.12 --version` |
| **Docker** with Docker Compose | Runs PostgreSQL and the HAPI FHIR server | `docker --version` and `docker compose version` |
| A GitHub account, added to the repository | Collaboration ([COLLABORATION](COLLABORATION.md)) | You can open the repository page |
| A code editor (e.g. VS Code) with the Python extension | Editing and debugging | |

On Windows, install everything **inside WSL2**, and keep the repository in the WSL file system (e.g. `~/code/medagents`), not under `/mnt/c/`. It is much faster.

---

## 2. Get the code

```bash
mkdir -p ~/code && cd ~/code
git clone <repository URL from GitHub>
cd medagents
git config user.name "<your name>"
git config user.email "<the email on your GitHub account>"
```

---

## 3. Python environment

Create a virtual environment inside the project, so the project's packages do not mix with the rest of your computer:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python --version            # must say 3.12.x
pip install --upgrade pip
pip install -r requirements-dev.txt
```

- Run `source .venv/bin/activate` **every time** you open a new terminal for this project. Your prompt then starts with `(.venv)`.
- `requirements-dev.txt` pins exact versions. Never `pip install` a new package without adding it there in a pull request ([CODING-STANDARDS](CODING-STANDARDS.md) section 9).

---

## 4. Settings file

Copy the example settings file and fill in local values:

```bash
cp .env.example .env
```

`.env.example` (committed) lists every setting with a safe example value:

```
DATABASE_URL=postgresql://medagents:medagents@localhost:5432/medagents
FHIR_BASE_URL=http://localhost:8080/fhir
KB_PATH=kb/
LOG_LEVEL=INFO
```

`.env` (never committed, it is in `.gitignore`) holds your real local values. Passwords for shared or hospital systems never go in either file. They go in the secrets manager ([03](03-privacy-security.md) section 5).

---

## 5. Start the services

Create `docker-compose.yml` in the repository root (Kusuma adds it in Phase 0):

```yaml
services:
  postgres:
    image: postgres:17
    environment:
      POSTGRES_USER: medagents
      POSTGRES_PASSWORD: medagents      # local only, never a real password
      POSTGRES_DB: medagents
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data

  hapi:
    image: hapiproject/hapi:latest      # replace with a fixed version tag from Docker Hub once it works
    ports:
      - "8080:8080"

volumes:
  pgdata:
```

Then:

```bash
docker compose up -d          # start both in the background
docker compose ps             # both should show "running"
```

Check them:
- **PostgreSQL:** `docker compose exec postgres psql -U medagents -c "select 1;"` prints `1`.
- **HAPI FHIR:** open `http://localhost:8080/fhir/metadata` in a browser. It shows the server's CapabilityStatement. The HAPI server can take a minute or two to start the first time.

Stop them with `docker compose down`. Your PostgreSQL data is kept in the `pgdata` volume. The HAPI data may be lost when its container is removed, which is fine for practice with Synthea patients: just load them again.

---

## 6. Run the checks

These are the same checks CI runs ([COLLABORATION](COLLABORATION.md) section 2.4):

```bash
ruff check .
ruff format --check .
pytest
```

Run them before every push. `ruff format .` (without `--check`) fixes formatting for you.

---

## 7. Load practice data

| Data | How | Owner of the script |
|------|-----|---------------------|
| Synthea patients into HAPI | Script from Poojitha's Phase 0 task | Poojitha |
| DDXPlus sample into the case graph | Script from Poojitha's Phase 1 task | Poojitha |
| Golden worked example | Already in `eval/golden/worked-example.json` | Kusuma |

Keep downloaded datasets in `data/` (ignored by Git). Never commit them.

---

## 8. Common problems

| Problem | Likely cause | Fix |
|---------|--------------|-----|
| `python3.12: command not found` | Python 3.12 not installed | Install it with your system's package manager or from python.org, then recreate `.venv` |
| `ModuleNotFoundError` when running tests | Virtual environment not active, or packages not installed | `source .venv/bin/activate`, then `pip install -r requirements-dev.txt` |
| `permission denied` when running `docker` on Linux | Your user is not in the `docker` group | Follow Docker's "post-installation steps for Linux", then log out and back in |
| `port is already allocated` | Something else uses 5432 or 8080 | Stop the other program, or change the left-hand port in `docker-compose.yml` and in `.env` |
| `connection refused` to PostgreSQL | Container not running yet | `docker compose ps`, then `docker compose logs postgres` |
| HAPI page does not load | Still starting | Wait, then check `docker compose logs hapi` |
| Tests pass locally but fail in CI | Different package versions, or a file not committed | Check `requirements-dev.txt` is pinned and `git status` is clean |
| Very slow on Windows | Repository under `/mnt/c/` | Move it into the WSL file system |

---

## 9. Your first day checklist

- [ ] `git clone` works and you made a test branch
- [ ] `.venv` is active and `python --version` says 3.12
- [ ] `docker compose ps` shows PostgreSQL and HAPI running
- [ ] `ruff check .` and `pytest` pass
- [ ] You opened and merged one small pull request (for example, adding your name to a team list) following [COLLABORATION](COLLABORATION.md) section 4
