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

- analisador offline de arquivos `.eml` e de cabeçalhos vindos de APIs;
- extração de remetente, lista, mecanismos de descadastro e resultados de SPF, DKIM e DMARC;
- alertas para autenticação falha, URL de descadastro HTTP e domínio de descadastro diferente do remetente;
- relatório em português com mascaramento de tokens das URLs de descadastro;
- CLI offline para analisar um arquivo `.eml`;
- classificação em marketing, transacional/desconhecido e suspeito;
- agrupamento por conta, remetente e `List-ID`, sem agrupar apenas pelo domínio;
- fila de revisão ordenada, com pendentes suspeitos primeiro;
- decisões locais persistidas em SQLite: manter, marcar para descadastrar, marcar para bloquear ou ignorar por enquanto;
- conexão com o Gmail por OAuth oficial, pedindo somente o escopo `gmail.metadata`;
- conexão com Outlook/Hotmail por OAuth oficial da Microsoft, pedindo somente `offline_access` e a permissão delegada `Mail.ReadBasic` da Microsoft Graph;
- sincronização de metadados de até 200 mensagens dos últimos 30 dias por conta, sem ler o corpo das mensagens;
- painel local de demonstração, painel somente com Gmail e painel combinado com Gmail e Outlook/Hotmail, acessível somente em `127.0.0.1`;
- identificação visível da conta em cada grupo, sem misturar decisões ou execuções entre Gmail e Outlook/Hotmail;
- resumo dos métodos de descadastro e plano seguro por conta, remetente e lista;
- execução one-click somente para itens selecionados manualmente e confirmados em uma lista final;
- registro local do último resultado de cada execução, sem guardar URL nem token de descadastro;
- monitoramento de retorno após descadastro aceito, com tolerância de 7 dias antes de sinalizar que o remetente voltou;
- 139 testes automatizados.

O fluxo one-click já foi validado com uma conta real: o pedido selecionado manualmente foi aceito pelo endpoint da empresa. Isso não garante que a empresa respeitará o descadastro; por isso, o painel monitora a mensagem mais recente do mesmo remetente/lista e sinaliza retorno somente depois da tolerância de 7 dias, sem bloquear nem descadastrar de novo automaticamente.

A sincronização combinada também já foi validada com Gmail e Outlook/Hotmail reais: as duas contas foram sincronizadas e exibidas no mesmo painel, com decisões separadas por conta.

Ainda não há bloqueio real nem fluxo assistido para descadastro manual pela web ou por e-mail. O monitoramento depende das mensagens encontradas na sincronização atual, de até 200 mensagens dos últimos 30 dias por conta.

## Tecnologias

- Python
- FastAPI
- Jinja2
- Uvicorn
- SQLite
- pytest
- Ruff
- Make
- keyring

## Estrutura

```text
src/inbox_guard/
├── domain/        # análise, classificação, agrupamento, fila, plano e monitoramento
├── storage/       # decisões, credenciais e resultados locais
├── integrations/  # Gmail, Outlook/Hotmail, OAuth e executor one-click
├── interface/     # CLI, relatório, painel web, servidor e comandos de conexão
└── demo/          # dados fictícios para demonstração

tests/
├── domain/
├── storage/
├── integrations/
├── interface/
└── fixtures/      # e-mails fictícios usados nos testes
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
- OAuth oficial do Google com PKCE, `state` e retorno somente em `127.0.0.1`.
- Acesso ao Gmail limitado ao escopo `gmail.metadata`; o corpo das mensagens não é lido.
- OAuth oficial da Microsoft com PKCE e `state`, usando cliente público/nativo, sem client secret.
- Acesso ao Outlook/Hotmail limitado a `offline_access` e `Mail.ReadBasic`; o corpo das mensagens não é lido.
- O retorno OAuth da Microsoft usa `localhost`, mas o receptor local escuta somente em `127.0.0.1`.
- Credenciais do Google e da Microsoft ficam em itens separados do cofre do sistema, fora do Git e do SQLite.
- A paginação do Outlook só segue links HTTPS da Microsoft Graph para os caminhos exatos da caixa de entrada.
- A execução one-click usa somente HTTPS, não envia cookies nem login, não segue redirecionamentos e rejeita endereços locais ou privados.
- Domínio externo de descadastro só pode ser usado automaticamente quando há DMARC aprovado; alertas graves continuam bloqueando a execução.
- Nenhum descadastro é executado sem seleção manual e confirmação final da lista.
- Um pedido aceito não é repetido automaticamente.

## Próximos passos

1. Revisar os remetentes reais e executar somente os descadastros one-click selecionados manualmente.
2. Observar se remetentes com pedido aceito voltam a enviar mensagens.
3. Criar fluxo assistido para descadastro manual pela web ou por e-mail.
4. Projetar bloqueio estreito por conta, remetente e lista, com confirmação reforçada.
5. Adicionar sincronização incremental e histórico de execuções.
6. Permitir desconectar/revogar as contas Google e Microsoft pelo próprio programa.
7. Melhorar a experiência do painel sem enfraquecer as proteções locais.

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

Para conectar o Gmail, primeiro crie um projeto no Google Cloud, ative a Gmail API e crie um cliente OAuth do tipo **Desktop app**. Depois execute:

```bash
make connect-google
```

O programa pede o Client ID e o Client secret no terminal, abre o navegador para autorização e salva as credenciais no cofre do sistema. Não coloque o Client secret em arquivo do projeto nem no Git.

Para conectar o Outlook/Hotmail, registre um aplicativo no Microsoft Entra ID como cliente público/nativo para aplicativos móveis e de área de trabalho, com suporte a contas pessoais da Microsoft, redirecionamento `http://localhost/oauth/callback`, fluxos de cliente público ativados e somente a permissão delegada `Mail.ReadBasic` da Microsoft Graph. Não crie client secret nem conceda consentimento de administrador. Depois execute:

```bash
make connect-microsoft
```

O programa pede somente o Client ID no terminal, abre o navegador para autorização e salva as credenciais no cofre do sistema.

Com as contas conectadas, inicie o painel combinado com metadados reais do Gmail e do Outlook/Hotmail:

```bash
make real
```

Para abrir somente o Gmail, use:

```bash
make gmail
```

Depois acesse `http://127.0.0.1:8765`. Marcar um remetente apenas salva a decisão localmente. O descadastro one-click só é executado depois de revisar a lista “Prontos para executar” e clicar em “Confirmar e executar”. No modo de demonstração, a execução fica desativada.