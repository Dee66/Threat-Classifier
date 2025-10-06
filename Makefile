.PHONY: install lint format test package deploy teardown clean distclean coverage

install:
	poetry install

lint:
	poetry run nox -s lint

format:
	poetry run nox -s format

test:
	poetry run nox -s tests

package:
	poetry run nox -s package

deploy:
	poetry run nox -s deploy

teardown:
	@echo "Teardown automation will be implemented after infrastructure scaffolding."

coverage:
	poetry run pytest --cov=alert_triage_classifier --cov-report=term-missing

clean:
	rm -rf .pytest_cache .ruff_cache dist

