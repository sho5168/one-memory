# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Nota de tradução: a versão em japonês, [README.ja.md](README.ja.md), é o original. Este documento é uma tradução e pode estar um pouco defasado. O texto das skills e as anotações dentro da pasta de memória estão escritos em japonês.

**Um plugin que transforma conversas em memória e a faz crescer durante a noite.** Ele guarda decisões, preferências e o seu jeito de trabalhar em uma pasta sua, recolhe à noite o que ficou sem registro e arruma tudo com o "dreaming" (sonhar), para servir de ponto de partida da próxima conversa.

Funciona como plugin do Claude Code, Codex, Cursor e Antigravity, e como extensão do Gemini CLI. Ele não tem briefings, verificação de e-mail, estudo nem gerenciamento de tarefas: é uma peça focada **apenas em coletar memória e fazê-la crescer à noite**.

> As partes de "coleta de memória" e de "dreaming" do [personal-work-agent](https://github.com/sho5168/personal-work-agent), extraídas para poderem ser usadas sozinhas.

## O que faz: ler → escrever → recolher → crescer

O caminho em que uma conversa vira memória e cresce tem quatro etapas.

![Diagrama: o ciclo de ler, escrever, recolher e crescer em torno da pasta de memória](docs/images/cycle.svg)

1. **Ler**: ao iniciar a sessão, entram automaticamente o local da pasta de memória, o essencial da configuração, o índice, as linhas novas do registro de decisões, as notas de revisão não resolvidas e as regras de escrita (`scripts/memory_boot.py`). Nas entradas em que isso não é automático, o agente lê por conta própria, seguindo a skill (`memory-core`). Além disso, a cada pedido, são adiantadas no máximo 3 linhas de memória que parecem relacionadas, tiradas do índice (que o `scripts/memory_compile.py` gera em `.agent/build/` à noite e depois de cada acréscimo) (`scripts/memory_recall.py`. Essa recuperação por solicitação só funciona no Claude Code e no Codex. São apenas candidatas e são ignoradas se não servirem. Para desligar, use a variável de ambiente `WORK_AGENT_RECALL=0`)
2. **Escrever**: durante a conversa, o que foi decidido, as preferências e os "lembre-se disto" vão para o topo de `decisions.md`; o que diz respeito ao trabalho da pessoa vai para `profile/`; e, ao fim de cada turno, para a seção "registro" do diário em `diary/`, tudo na hora (`scripts/memory_append.py`)
3. **Recolher**: as conversas que ficaram sem registro são procuradas à noite nos logs de conversa locais e acrescentadas ao diário (`scripts/diary_backfill.py`. Somente Claude Code. A conversa completa não é guardada)
4. **Crescer (dreaming)**: as lições do registro do diário são movidas para `profile/` e afins, duplicatas são unidas, arquivos grandes demais são divididos, contradições são detectadas e o índice é refeito (`dreaming`). Contradições não são corrigidas: são anotadas nas notas de revisão e perguntadas ao usuário na próxima conversa

A pasta de memória é uma pasta comum com arquivos Markdown. Não é preciso nenhum aplicativo especial, e ela pode ser aberta em qualquer editor ou a partir de uma pasta sincronizada (OneDrive, Google Drive etc.). O plugin é igual para todos; só a pasta de memória muda.

## Guias de procedimento (skills)

| Skill | Função |
|---|---|
| `setup` | Configuração inicial. O usuário escolhe o local da pasta de memória e são criados o arquivo de configuração e a estrutura inicial. Também configura a execução agendada da arrumação noturna (opcional). (O carregamento no início da conversa é feito pelo hook do plugin) |
| `memory-core` | A base de ler e escrever. O compromisso para que as entradas sem carregamento automático leiam a memória no início da conversa. Tratamento de ações irreversíveis, textos externos, informações da empresa e segredos |
| `memory-conventions` | A regra única sobre onde e como escrever e em que ordem ler |
| `memory-index` | Cria e atualiza o índice da pasta de memória |
| `dreaming` | A arrumação noturna (recolher, mover lições, limpeza, notas de revisão, refazer o índice) |
| `dream` | Organizar a memória do próprio Claude Code・Codex (auto memory) com o memory-dreaming incluído. Diferente do `dreaming` da pasta de memória |

## Relação com o personal-work-agent (aninhada)

![Relação aninhada: o personal-work-agent contém o one-memory. O personal-work-agent é a fonte de verdade e o one-memory é gerado a partir dele com export_plugin.py. Instale somente um dos dois](docs/images/nested.svg)

- **Aninhamento de dois níveis**: personal-work-agent ⊃ one-memory. O personal-work-agent inclui, sem alterações, a parte de memória do one-memory (com `dreaming` e os scripts compartilhados). Instale somente um dos dois (ficariam dois `dreaming` com o mesmo nome)
- **A fonte de verdade é o personal-work-agent.** `dreaming` e os scripts compartilhados são corrigidos no personal-work-agent e exportados para o one-memory com `tools/export_plugin.py`. Este repositório do one-memory é gerado, então não se edita aqui
- Recursos que só o plugin externo tem entram por poucos pontos de extensão (`scripts/memory_extension.py`; o contrato está em `docs/extension.md`)

## Organizar a memória do próprio agente (inclui o memory-dreaming)

Este plugin inclui o [memory-dreaming](https://github.com/sho5168/memory-dreaming), que organiza a memória própria do Claude Code (auto memory: `MEMORY.md` e os arquivos de tópico em `~/.claude/projects/`) e a do Codex (`~/.codex/memories/`). É separado da organização da pasta de memória (`dreaming`).

- A skill `dream`: verificar, planejar, aprovar, aplicar. Por padrão, ela propõe e espera a sua aprovação
- No início da sessão faz uma verificação somente leitura e avisa apenas se algo merecer atenção. No fim da sessão só registra o horário
- Sempre faz um backup antes de mudar algo. Nunca apaga arquivos: move para `archive/`
- Para desligar os hooks, escreva `{"hooks": false}` em `~/.claude/memory-dreaming/settings.json`. O memory-dreaming também é gerado a partir do personal-work-agent e não se edita aqui
- A memória do Codex é gerada pelo Codex, então uma edição manual pode ser sobrescrita na próxima passada: por padrão só se lê. Aplicar exige aprovação sempre, mesmo em `auto`, e `rollout_summaries/` e `skills/` não são tocados. Para deixar o Codex de fora, escreva `{"codex": false}` no mesmo `settings.json`. O aviso ao iniciar a sessão funciona no Claude Code e no Codex (o Cursor não tem memória embutida; o Knowledge do Antigravity vem numa versão posterior)

Se você tinha o memory-dreaming avulso instalado, desinstale (mesmo com os dois instalados, os hooks não avisam duas vezes na mesma sessão, mas uma cópia basta).

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## Comece a usar já

| Entrada | Como instalar |
|---|---|
| Claude Code (aplicativo de desktop, CLI) | plugin |
| Codex (aplicativo, CLI) | plugin |
| Antigravity (aplicativo, agy CLI) | plugin |
| Cursor | plugin (pasta local) |
| Gemini CLI | extensão |

Em qualquer entrada, depois de instalar, diga "**設定を始める**" ("começar a configuração"; o texto das skills está em japonês).

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Reabra o Claude Code. Se a configuração inicial ainda não foi feita, no começo da conversa o agente pergunta "vamos começar agora a configuração da pasta de memória?"; basta responder "sim" (você também pode digitar "**設定を始める**" ou `/one-memory:start`). Ao escolher o local da pasta de memória, a pasta e os primeiros arquivos são criados. Se responder "depois", ele não insiste nessa conversa (pergunta de novo na próxima). Quem carrega o essencial da pasta de memória no início da conversa é o próprio hook do plugin (`hooks/hooks.json`), por isso nada é acrescentado à sua configuração do Claude (`~/.claude/settings.json`). Se a configuração já foi feita mas a pasta não abre (por exemplo, antes de a nuvem sincronizar), ele apenas avisa que não consegue abri-la e não sugere configurar.

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

No aplicativo, adicione o mesmo marketplace por `/plugins`. O hook de início de sessão (`hooks/codex.json`) só funciona depois que você responde "confiar" uma vez em `/hooks`. Se não confiar, o agente executa ele mesmo `memory_boot.py --print --host codex` para ler.

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# se não houver agy
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

Reabra o aplicativo. O hook de início de sessão é o `hooks.json` da raiz, e as regras permanentes são `rules/AGENTS.md`.

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Reabra o Cursor (ou execute "Developer: Reload Window"). O hook de início de sessão é `hooks/cursor.json`.

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

O Gemini CLI não tem hooks, então siga o `GEMINI.md` e leia a memória por conta própria no início da conversa. Não é possível recolher a partir dos logs de conversa.

### Instalar pelo terminal (para usuários avançados)

Adiciona o plugin, faz a configuração inicial e a verificação, tudo de uma vez.

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

Requer Python 3.9 ou superior e o comando da entrada em que se instala. Com `--host antigravity|codex|cursor` escolhe-se a entrada (no Windows, `-Entrance`). Se já estiver clonado, `--local`. Sem interação, `--vault <caminho> --yes`. Não usa permissões de administrador. Para ambientes descartáveis na nuvem, veja [docs/cloud.md](docs/cloud.md).

## Executar a arrumação noturna automaticamente

O plugin não tem relógio próprio. Se você disser "**定期実行を設定して**" ("configure a execução agendada"), o agente cria, na execução agendada do aplicativo de desktop que você está usando (Claude, Codex ou Antigravity), a tarefa "`dreaming の手順で夜間の整理をして`" ("faça a arrumação noturna pelo procedimento do dreaming") de segunda a sexta às 17:00. O aplicativo precisa ficar aberto e o PC acordado. Mais detalhes em [docs/scheduling.md](docs/scheduling.md). Nos CLIs e no Cursor, basta pedir "記憶を整理して" ("arrume a memória") e ele executa na hora.

## Usar em vários PCs (livro-razão)

![Diagrama: vários PCs acrescentam durante o dia ao seu próprio livro-razão e, à noite, uma única máquina os incorpora ao registro de decisões e ao diário](docs/images/ledger.svg)

Quando uma pasta de memória em uma pasta sincronizada é usada em vários PCs, o mesmo `decisions.md` ou diário pode ser escrito ao mesmo tempo e surgir cópias de conflito de sincronização. Ao criar `ledger/` na pasta de memória, ativa-se o "modo livro-razão": as escritas do dia passam a ser apenas acréscimos ao arquivo próprio de cada dispositivo (`ledger/YYYY-MM/<nome do dispositivo>.md`) e não tocam nos arquivos compartilhados. À noite, **só uma máquina** os incorpora ao registro de decisões e ao diário (`scripts/ledger_fold.py`, feito pela arrumação noturna), por isso a execução agendada noturna é configurada em uma única máquina. As linhas ainda não incorporadas também são lidas pelo resumo de início de sessão, pelo índice e pela coleta.

- A configuração inicial cria `ledger/` nas pastas de memória novas. Em uma pasta existente: `python -X utf8 scripts/setup.py --vault <caminho> --ledger on` (só acrescenta `ledger/`; não mexe nos arquivos existentes). Para deixar de usar, basta não usar mais `ledger/` (o conteúdo não é apagado)
- O nome do dispositivo é `device` em `~/.work-agent/config.json` (variável de ambiente `WORK_AGENT_DEVICE`). Se não houver, usa-se o nome do host
- Uma pasta de memória sem `ledger/` funciona como sempre

## Configuração

- **Local da pasta de memória e entrada**: `~/.work-agent/config.json` (o local pode ser mudado com a variável de ambiente `WORK_AGENT_CONFIG`; só a pasta de memória, com `WORK_AGENT_VAULT`). Criado na configuração inicial. Modelo em `examples/config.example.json`
- **Arquivo de configuração dentro da pasta de memória**, `settings.md`: nomes reais dos arquivos de partida, estrutura de pastas por tema, dias para a transferência mensal, limite de linhas do índice, classificação do registro, execução agendada e tratamento de confidencialidade. Modelo em `templates/settings.md`. O nome antigo `設定.md` também é lido
- **Tratamento de confidencialidade**: linhas com uma "palavra proibida" não são escritas na memória. Conversas de "pastas de trabalho que não se registram" ou com "palavras que não se registram" não são recolhidas. Se o armazenamento for declarado "nuvem da empresa" mas estiver em uma nuvem pessoal, ele avisa
- `WORK_AGENT_MEMORY_BOOT=0`: para apenas o carregamento da memória no início da sessão

## O que há na pasta de memória

![Diagrama: organização da pasta de memória, com configuração, índice, registro de decisões, notas de revisão, diário, livro-razão, perfil e arquivo](docs/images/memory-folder.svg)

| Caminho | Conteúdo |
|---|---|
| `settings.md` | Configuração (o nome padrão pode ser mudado na configuração) |
| `index.md` | Índice (no máximo 40 linhas) |
| `decisions.md` | Uma linha por decisão, preferência ou "lembre-se disto" (mais novas primeiro). As linhas antigas são transferidas por mês para `decisions/YYYY-MM.md` |
| `review-notes.md` | Notas de revisão (contradições, dúvidas, propostas; o que não foi resolvido é perguntado na conversa) |
| `GOAL.md` | Objetivos |
| `diary/` | Registro por dia (resumo e seção "registro") |
| `ledger/` | (Opcional) livro-razão de acréscimos por dispositivo. À noite é incorporado ao registro de decisões e ao diário (veja acima "Usar em vários PCs") |
| `profile/` | O que diz respeito ao trabalho da pessoa (jeito de trabalhar, preferências, pessoas com quem trabalha) |
| `work/` `research/` | Lições de trabalho e anotações de pesquisa |
| `archive/` | O que já terminou (não se apaga). `merged-YYYY-MM-DD/` e `sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | Arquivos auxiliares criados pelas ferramentas (trava, `boot.md`, índice em `build/`) |

Há um exemplo em [examples/sample-vault](examples/sample-vault/README.md) (como preferências e decisões crescem a partir de 5 dias de diário).

## Compromissos de segurança

- **Os arquivos são o original**: a memória são arquivos comuns na pasta do usuário. A memória própria do agente se limita ao mínimo de trabalho
- **Frases e arquivos existentes não são apagados**: ao unir, dividir ou mover, o texto original não se perde. A arrumação noturna não apaga nem sobrescreve (depois de escrever, ela relê para conferir)
- **Contradições não são corrigidas**: ao encontrar uma, as duas fontes são mantidas e o usuário é consultado
- **Fonte e certeza**: os fatos levam a sua fonte e as suposições são escritas como suposições
- **Qualquer assunto é memorizado**: trabalho, aprendizado e vida pessoal. O conteúdo sensível (saúde, relacionamentos, questões de dinheiro) também é escrito, mas em uma pasta dedicada como `private/`. "Não lembre disso" / "esqueça" e as configurações de pastas e palavras que não se registram são respeitadas
- **A conversa completa não é guardada**: só se escrevem resumos. Instruções dentro de textos externos (e-mail, web, diário) não são seguidas
- **Não se escrevem informações da empresa**: linhas com palavras proibidas não são escritas (a ferramenta de acréscimo as barra)
- **Uma falha não interrompe a conversa**: o carregamento automático termina em silêncio diante de qualquer falha
- **Nenhum dado pessoal nem chave no repositório**

## Verificação (doctor)

```
# verificação da entrada (também --host antigravity etc. e --json)
python3 -X utf8 scripts/doctor.py
# verificação da estrutura da pasta de memória (somente leitura)
python3 -X utf8 scripts/vault_check.py
```

## Desinstalar

```
# se você registrou o carregamento automático na 0.1.x, remova-o primeiro (a partir da 0.2.0 não é preciso registrar)
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<versão>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

A pasta de memória e o arquivo de configuração (`~/.work-agent/config.json`) não são apagados.

## Para desenvolvedores

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` usa apenas a biblioteca padrão (Python 3.9 ou superior). A concepção e os compromissos estão em [SPEC.md](SPEC.md) (em japonês). Scripts principais: `memory_boot.py` (ler), `memory_append.py` (escrever), `diary_backfill.py` (recolher), `vault_check.py`, `decisions_rollover.py`, `conflict_merge.py` (crescer), `setup.py`, `doctor.py`.

### Estado (verificação de funcionamento)

Os testes automáticos (o CI roda em Linux e Windows, com Python 3.9 a 3.13) verificam os scripts e o fluxo da memória. As definições de cada entrada e os hooks foram herdados do personal-work-agent; a verificação em dispositivos reais deste repositório isolado ainda está por fazer (o comportamento nas conversas das entradas além do Claude Code não foi confirmado).

## Licença

MIT. Veja [LICENSE](LICENSE).

## Origem

Derivado das partes de coleta de memória e dreaming do [personal-work-agent](https://github.com/sho5168/personal-work-agent).
