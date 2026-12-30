# PYTHON es la ruta completa del Python donde instalaste backend/requirements-dev.txt
PYTHON ?= python3
export PYTHON
COMPOSE ?= docker compose

.PHONY: dev parar instalar test ci

dev: ## Levanta la app simulada con Postgres en http://localhost:8000
	$(COMPOSE) up --build --wait
	@echo "Abre http://localhost:8000 (código de la demo: prueba; panel: demo)"

parar: ## La apaga y borra sus datos
	$(COMPOSE) down

instalar: ## Dependencias para correr las pruebas sin Docker
	$(PYTHON) -m pip install --require-hashes -r backend/requirements-dev.txt
	cd frontend && npm ci && npx playwright install chromium

test: ## Pruebas del servidor y de la interfaz
	cd backend && $(PYTHON) -m pytest -q
	cd frontend && npm test

ci: test ## Lo mismo que revisa GitHub Actions, menos Postgres y la imagen
	cd backend && $(PYTHON) -m ruff check .
	cd frontend && npm run build && npm run e2e
