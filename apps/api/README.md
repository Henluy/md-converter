# md-converter — API

FastAPI backend (Phase 1, MVP).

## Démarrage

```bash
cd apps/api
uv sync          # installe deps dans .venv
uv run uvicorn app.main:app --reload --port 8000
```

Vérifier : http://localhost:8000/health

## Tests

```bash
uv run pytest
uv run ruff check .
uv run mypy app
```

Sans base, les 35 tests d'intégration sont ignorés. Pour les lancer, utiliser une base **dédiée** : ces tests vident la table `jobs`, ne jamais viser la base de dev.

```bash
createdb md_converter_test
DATABASE_URL=postgresql://$USER@localhost:5432/md_converter_test pnpm --filter @md/web db:migrate
DATABASE_URL=postgresql://$USER@localhost:5432/md_converter_test uv run pytest
```

Si `uv run pytest` affiche une autre version que celle de `uv.lock` (ex. après un déplacement du dossier), recréer le venv : `rm -rf .venv && uv sync`.
