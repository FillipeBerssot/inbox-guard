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

O projeto está em desenvolvimento e estudo. Hoje ele já possui:

- analisador offline de arquivos `.eml`, com extração de remetente, lista, mecanismos de descadastro e resultados de SPF, DKIM e DMARC;
- alertas para autenticação falha, URL de descadastro HTTP e domínio de descadastro diferente do remetente;
- relatório em português com mascaramento de tokens das URLs de descadastro;
- CLI offline para analisar um arquivo `.eml`;
- classificação em marketing, transacional/desconhecido e suspeito;
- agrupamento por conta, remetente e `List-ID`, sem agrupar apenas pelo domínio;
- fila de revisão ordenada, com pendentes suspeitos primeiro;
- decisões locais persistidas em SQLite: manter, marcar para descadastrar, marcar para bloquear ou ignorar por enquanto;
- painel local de revisão com dados fictícios, acessível somente em `127.0.0.1`;
- comandos curtos com `Makefile` para instalar, verificar, testar e abrir a demonstração.

Ainda não há conexão com contas reais de e-mail nem execução real de descadastro ou bloqueio. Nesta etapa, os botões do painel apenas registram a decisão localmente.

## Tecnologias

- Python
- FastAPI
- Jinja2
- Uvicorn
- SQLite
- pytest
- Ruff
- Make

## Estrutura

```text
src/inbox_guard/
├── domain/     # análise, classificação, agrupamento e fila
├── storage/    # persistência local das decisões
├── interface/  # CLI, relatório, painel web e servidor local
└── demo/       # dados fictícios para demonstração

tests/
├── domain/
├── storage/
├── interface/
└── fixtures/   # e-mails fictícios usados nos testes
```

## Segurança

- Execução local, sem servidor externo.
- Painel somente em `127.0.0.1`, sem exposição para a rede local ou internet.
- Execução como usuário comum, sem `root`.
- Sem armazenamento de senha de e-mail.
- Sem clique automático em links suspeitos.
- Tokens de descadastro não são exibidos no painel e são mascarados no relatório.
- Formulários do painel usam token CSRF.
- O painel rejeita `Host` diferente de `127.0.0.1` e `localhost`.
- Banco local e pasta de dados com permissões restritivas.
- Segredos, banco local, logs e ambiente virtual fora do Git.

## Próximos passos

1. Reutilizar o analisador com cabeçalhos vindos de APIs de e-mail.
2. Conectar o Gmail somente em modo de leitura de cabeçalhos, usando OAuth oficial e permissões mínimas.
3. Mostrar remetentes reais na fila de revisão, ainda sem executar ações.
4. Executar descadastro apenas para itens selecionados manualmente.
5. Verificar se remetentes descadastrados voltam a enviar mensagens.
6. Adicionar Hotmail/Outlook depois que o fluxo do Gmail estiver seguro e testado.

## Como rodar

Crie e ative o ambiente virtual:

```bash
python3 -m venv .venv
source .venv/bin/activate
make install
```

Verifique lint e testes:

```bash
make check
```

Abra o painel de demonstração com dados fictícios:

```bash
make demo
```

Depois acesse `http://127.0.0.1:8765` no navegador.

Analise um arquivo `.eml` offline:

```bash
make analyze FILE=tests/fixtures/suspicious_marketing.eml
```