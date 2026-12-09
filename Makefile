COMPOSE = docker compose

.PHONY: up down reset logs seed demo test test-local

up:            ## start Registry, local chain and the app
	$(COMPOSE) up -d --build

down:          ## stop (keeps chain and registry data)
	$(COMPOSE) down

reset:         ## stop and wipe chain, registry and app data (they must stay in sync)
	$(COMPOSE) down -v

logs:
	$(COMPOSE) logs -f app registry-api

seed:          ## create demo data for both domains
	$(COMPOSE) exec app python scripts/seed_demo.py

demo:          ## run the pass / suspension / backdated / wrong-scope / tampered scenarios
	$(COMPOSE) exec app python scripts/demo_scenarios.py

test:          ## unit tests inside the app container
	$(COMPOSE) run --rm --no-deps app python -m pytest -q tests

test-local:    ## unit tests on the host (needs Python 3.11+; Node optional for the JS parity test)
	cd backend && python -m pip install -e ".[dev]" && cd .. && python -m pytest -q tests
