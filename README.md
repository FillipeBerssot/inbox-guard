# Inbox Guard

## Problema

Recebo muitos e-mails comerciais nas minhas contas principais. No aplicativo Mail do iPhone, o botão de descadastro nem sempre funciona, e os links de descadastro no rodapé das mensagens também falham ou não interrompem os envios.

## Objetivo

O Inbox Guard é um projeto local-first em Python para revisar remetentes comerciais e executar descadastros selecionados manualmente pelo usuário, reduzindo e-mails indesejados sem agir automaticamente sobre mensagens importantes.

## Princípios

- O usuário escolhe quais remetentes ou listas devem ser descadastrados, bloqueados ou mantidos.
- O programa não descadastra, bloqueia ou apaga mensagens importantes por conta própria.
- Remetentes de notas fiscais, boletos, entregas, segurança da conta, estudos e vagas de emprego devem ser tratados com cuidado e podem ficar protegidos.
- SPF, DKIM e DMARC são sinais de autenticação, não prova absoluta de que uma mensagem é segura.
- Links de descadastro suspeitos não devem ser clicados automaticamente.

## Estado atual

O projeto está em desenvolvimento e estudo. Hoje ele possui um analisador offline que lê arquivos `.eml` fictícios em `tests/fixtures/`, extrai remetente, lista, mecanismos de descadastro e resultados de SPF, DKIM e DMARC, e gera alertas para autenticação falha, URL de descadastro HTTP e domínio de descadastro diferente do remetente.

Ainda não há conexão com contas reais de e-mail, painel de revisão ou execução real de descadastro.

## Tecnologias

- Python
- pytest
- Ruff

FastAPI e SQLite estão planejados para etapas futuras.

## Segurança

- Execução local, sem servidor externo.
- Execução como usuário comum, sem `root`.
- Sem armazenamento de senha de e-mail.
- Sem clique automático em links suspeitos.
- Segredos, banco local, logs e ambiente virtual fora do Git.

## Próximos passos:

Criar uma interface local de revisão usando dados fictícios.
Conectar uma conta real somente em modo de leitura de cabeçalhos.
Executar descadastro apenas para itens selecionados manualmente.
Verificar se remetentes descadastrados voltam a enviar mensagens.

## Como rodar os testes

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m ruff check src tests
python -m pytest -q
