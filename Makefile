.PHONY: help install dev-install precommit test lint format docker-up docker-down docker-ps docker-logs migrate migrate-create clean infra-start

help:
	@echo "Safety-Proxy Makefile"
	@echo ""
	@echo "Available targets:"
	@echo "  install       - Install production dependencies"
	@echo "  dev-install   - Install development dependencies"
	@echo "  precommit     - Install pre-commit hooks"
	@echo "  test          - Run tests"
	@echo "  lint          - Run linters"
	@echo "  format        - Format code"
	@echo "  infra-start   - Start all infrastructure (recommended)"
	@echo "  docker-up     - Start infrastructure services"
	@echo "  docker-down   - Stop infrastructure services"
	@echo "  docker-ps     - Show infrastructure status"
	@echo "  docker-logs   - Show infrastructure logs"
	@echo "  migrate       - Run database migrations"
	@echo "  migrate-create - Create new migration"
	@echo "  exploit       - Run exploit suite"
	@echo "  load-test     - Run load tests"
	@echo "  chaos-test    - Run chaos tests"
	@echo "  clean         - Clean up generated files"

install:
	pip install -r requirements.txt

dev-install:
	pip install -r requirements-dev.txt

precommit:
	pre-commit install
	@echo "✅ Pre-commit hooks installed"

test:
	pytest -v --cov=. --cov-report=term-missing

lint:
	ruff check .
	mypy --ignore-missing-imports .

format:
	black .
	ruff check --fix .

infra-start:
	@echo "🚀 Starting infrastructure with health checks and migrations..."
	./scripts/start-infra.sh

docker-up:
	docker compose -f infra/docker-compose.yml up -d
	@echo "✅ Infrastructure services started"
	@echo "   - Postgres: localhost:5432"
	@echo "   - Redis: localhost:6379"
	@echo "   - Grafana: http://localhost:3000"
	@echo "   - Tempo: http://localhost:3200"

docker-down:
	docker compose -f infra/docker-compose.yml down

docker-ps:
	docker compose -f infra/docker-compose.yml ps

docker-logs:
	docker compose -f infra/docker-compose.yml logs -f

migrate:
	@echo "Running database migrations..."
	alembic upgrade head
	@echo "✅ Migrations complete"

migrate-create:
	@read -p "Enter migration description: " desc; \
	alembic revision --autogenerate -m "$$desc"
	@echo "✅ Migration created"

exploit:
	python exploit/run.py --mode all --output artifacts/exploit-report.json

load-test:
	locust -f exploit/load_test.py --host=http://127.0.0.1:8000 --users 50 --spawn-rate 10 --run-time 5m --headless

chaos-test:
	python exploit/chaos_test.py

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache .mypy_cache .ruff_cache
	rm -rf htmlcov .coverage
