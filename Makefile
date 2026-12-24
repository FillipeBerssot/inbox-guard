PYTHON := .venv/bin/python

.DEFAULT_GOAL := help

.PHONY: help install lint format test check demo analyze connect-google connect-microsoft gmail real

help:
	@printf '%s\n' \
		'Comandos do Inbox Guard:' \
		'  make install  			Instala o projeto e as dependências de desenvolvimento' \
		'  make lint     			Verifica o código com Ruff' \
		'  make format   			Formata e corrige imports com Ruff' \
		'  make test     			Executa os testes' \
		'  make check    			Executa lint e testes' \
		'  make demo     			Inicia o painel de demonstração local' \
		'  make analyze 			FILE=caminho/email.eml'\
		'  make connect-google  	Conecta a conta Google usando o cofre do sistema' \
		'  make connect-microsoft  	Conecta a conta Microsoft usando o cofre do sistema' \
		'  make gmail           	Inicia o painel com metadados reais do Gmail'\
		'  make real            	Inicia o painel com Gmail e Outlook/Hotmail'

install:
	$(PYTHON) -m pip install -e ".[dev]"

lint:
	$(PYTHON) -m ruff check src tests

format:
	$(PYTHON) -m ruff format src tests
	$(PYTHON) -m ruff check --fix src tests

test:
	$(PYTHON) -m pytest

check: lint test

demo:
	$(PYTHON) -m inbox_guard.interface.server

analyze:
	@test -n "$(FILE)" || (echo 'Uso: make analyze FILE=caminho/email.eml'; exit 2)
	$(PYTHON) -m inbox_guard "$(FILE)"

connect-google:
	$(PYTHON) -m inbox_guard.interface.google_setup

gmail:
	$(PYTHON) -m inbox_guard.interface.server --gmail

connect-microsoft:
	$(PYTHON) -m inbox_guard.interface.microsoft_setup

real:
	$(PYTHON) -m inbox_guard.interface.server --real
