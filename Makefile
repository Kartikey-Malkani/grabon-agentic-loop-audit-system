install:
	python -m venv .venv && .venv\Scripts\pip install --upgrade pip && .venv\Scripts\pip install -r requirements.txt

install-dev:
	python -m venv .venv && .venv\Scripts\pip install --upgrade pip && .venv\Scripts\pip install -r requirements-dev.txt -r requirements.txt

run:
	python run.py batch

eval:
	python run.py eval

dashboard:
	python run.py dashboard

lint:
	.venv\Scripts\ruff .
	.venv\Scripts\black .

clean:
	rm -rf .venv __pycache__ build dist
	rmdir /s /q .venv || true
