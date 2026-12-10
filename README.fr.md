# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Note de traduction : la version japonaise, [README.ja.md](README.ja.md), fait foi. Ce document en est une traduction et peut avoir un peu de retard. Le texte des skills et les notes à l'intérieur du dossier de mémoire sont eux-mêmes rédigés en japonais.

**Un plugin qui transforme les conversations en mémoire et la fait grandir pendant la nuit.** Il retient les décisions, les préférences et votre façon de travailler dans un dossier qui vous appartient, rattrape la nuit ce qui n'a pas été noté, puis range le tout grâce au « dreaming » (rêver), pour que ce soit le point de départ de la conversation suivante.

Il fonctionne comme plugin pour Claude Code, Codex, Cursor et Antigravity, et comme extension pour Gemini CLI. Il n'a ni briefing, ni vérification des e-mails, ni outil d'étude, ni gestion de tâches : c'est une pièce centrée **uniquement sur la collecte de la mémoire et sa croissance nocturne**.

> Les parties « collecte de la mémoire » et « dreaming » de [personal-work-agent](https://github.com/sho5168/personal-work-agent), extraites pour pouvoir être utilisées seules.

## Ce qu'il fait : lire → écrire → rattraper → faire grandir

Le chemin par lequel une conversation devient mémoire et grandit comporte quatre étapes.

![Schéma : le cycle lire, écrire, rattraper, faire grandir autour du dossier de mémoire](docs/images/cycle.svg)

1. **Lire** : au début de la session, l'emplacement du dossier de mémoire, l'essentiel de la configuration, l'index, les lignes récentes du journal des décisions, les notes de revue non résolues et les règles d'écriture sont chargés automatiquement (`scripts/memory_boot.py`). Sur les entrées où ce n'est pas automatique, l'agent lit lui-même en suivant la skill (`memory-core`). De plus, à chaque demande, il vous est transmis à l'avance au plus 3 lignes de mémoire qui semblent liées, tirées de l'index (que `scripts/memory_compile.py` génère dans `.agent/build/` la nuit et après chaque ajout) (`scripts/memory_recall.py`. Ce rappel à chaque demande ne fonctionne que dans Claude Code et Codex. Ce ne sont que des candidates, ignorées si elles tombent à côté. Pour désactiver, la variable d'environnement `WORK_AGENT_RECALL=0`)
2. **Écrire** : pendant la conversation, ce qui est décidé, les préférences et les « retiens ça » sont écrits en tête de `decisions.md` ; ce qui concerne le travail de la personne, dans `profile/` ; et à la fin de chaque tour, dans la section « journal » du carnet du jour dans `diary/`, sur le moment (`scripts/memory_append.py`)
3. **Rattraper** : les conversations non notées sont retrouvées la nuit dans les journaux de conversation locaux et ajoutées au carnet (`scripts/diary_backfill.py`. Claude Code uniquement. La conversation complète n'est pas conservée)
4. **Faire grandir (dreaming)** : les enseignements du journal du carnet sont déplacés vers `profile/` et consorts, les doublons fusionnés, les fichiers trop gros découpés, les contradictions détectées, et l'index refait (`dreaming`). Les contradictions ne sont pas corrigées : elles sont inscrites dans les notes de revue et posées à l'utilisateur à la conversation suivante

Le dossier de mémoire est un simple dossier contenant des fichiers Markdown. Aucune application spéciale n'est nécessaire ; on peut l'ouvrir avec n'importe quel éditeur, ou depuis un dossier synchronisé (OneDrive, Google Drive, etc.). Le plugin est le même pour tout le monde ; seul le dossier de mémoire diffère.

## Guides de procédure (skills)

| Skill | Rôle |
|---|---|
| `setup` | Configuration initiale. L'utilisateur choisit l'emplacement du dossier de mémoire, et le fichier de configuration ainsi que la structure de départ sont créés. Elle configure aussi l'exécution planifiée du rangement nocturne (facultatif). (Le chargement au début de la conversation est assuré par le hook du plugin) |
| `memory-core` | Le socle de la lecture et de l'écriture. L'engagement pour que les entrées sans chargement automatique lisent la mémoire au début de la conversation. Traitement des actions irréversibles, des textes externes, des informations de l'entreprise et des secrets |
| `memory-conventions` | La règle unique sur où écrire, comment écrire et dans quel ordre lire |
| `memory-index` | Crée et met à jour l'index du dossier de mémoire |
| `dreaming` | Le rangement nocturne (rattrapage, déplacement des enseignements, nettoyage, notes de revue, refonte de l'index) |
| `dream` | Ranger la mémoire propre de Claude Code・Codex (auto memory) via le memory-dreaming inclus. Distinct du `dreaming` du dossier de mémoire |

## Relation avec personal-work-agent (imbriquée)

![Relation imbriquée : personal-work-agent contient one-memory. personal-work-agent fait foi et one-memory en est généré avec export_plugin.py. N'installez qu'un des deux](docs/images/nested.svg)

- **Imbrication à deux niveaux** : personal-work-agent ⊃ one-memory. personal-work-agent inclut tel quel la partie mémoire de one-memory (avec `dreaming` et les scripts partagés). N'installez qu'un des deux (deux `dreaming` de même nom se retrouveraient côte à côte)
- **La source de vérité est personal-work-agent.** `dreaming` et les scripts partagés se corrigent dans personal-work-agent et sont exportés vers one-memory avec `tools/export_plugin.py`. Ce dépôt one-memory est généré : on ne le modifie pas ici
- Les fonctions propres au plugin extérieur s'ajoutent par quelques points d'extension (`scripts/memory_extension.py` ; le contrat est dans `docs/extension.md`)

## Ranger la mémoire propre de l'agent (memory-dreaming inclus)

Ce plugin intègre [memory-dreaming](https://github.com/sho5168/memory-dreaming), qui range la mémoire propre de Claude Code (auto memory : `MEMORY.md` et les fichiers de sujet sous `~/.claude/projects/`) et celle de Codex (`~/.codex/memories/`). C'est distinct du rangement du dossier de mémoire (`dreaming`).

- La skill `dream` : vérifier, planifier, approuver, appliquer. Par défaut, elle propose et attend votre approbation
- Au début de la session, elle fait une vérification en lecture seule et ne prévient que s'il y a quelque chose à voir. À la fin de la session, elle enregistre seulement l'heure
- Elle fait toujours une sauvegarde avant de modifier quoi que ce soit. Elle ne supprime jamais de fichier : elle les déplace dans `archive/`
- Pour désactiver les hooks, écrivez `{"hooks": false}` dans `~/.claude/memory-dreaming/settings.json`. memory-dreaming est lui aussi généré depuis personal-work-agent et ne se modifie pas ici
- La mémoire de Codex est générée par Codex : une modification manuelle peut être écrasée au passage suivant, donc la lecture seule est la règle. L'application demande toujours une approbation, même en `auto`, et `rollout_summaries/` et `skills/` ne sont jamais touchés. Pour écarter Codex, écrivez `{"codex": false}` dans le même `settings.json`. L'alerte au démarrage de session fonctionne dans Claude Code et Codex (Cursor n'a pas de mémoire intégrée ; le Knowledge d'Antigravity viendra dans une version ultérieure)

Si vous aviez installé memory-dreaming seul, désinstallez-le (même avec les deux installés, les hooks ne signalent pas deux fois dans la même session, mais une seule copie suffit).

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## Commencer tout de suite

| Entrée | Comment l'installer |
|---|---|
| Claude Code (application de bureau, CLI) | plugin |
| Codex (application, CLI) | plugin |
| Antigravity (application, agy CLI) | plugin |
| Cursor | plugin (dossier local) |
| Gemini CLI | extension |

Quelle que soit l'entrée, après l'installation, dites « **設定を始める** » (« commencer la configuration » ; le texte des skills est en japonais).

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Rouvrez Claude Code. Si la configuration initiale n'est pas encore faite, l'agent demande au début de la conversation « voulez-vous commencer maintenant la configuration du dossier de mémoire ? » ; il suffit de répondre « oui » (vous pouvez aussi saisir vous-même « **設定を始める** » ou `/one-memory:start`). Une fois l'emplacement du dossier de mémoire choisi, le dossier et les premiers fichiers sont créés. Si vous répondez « plus tard », il n'insistera plus dans cette conversation (il redemandera à la suivante). Le chargement de l'essentiel du dossier de mémoire au début de la conversation est assuré par le hook propre au plugin (`hooks/hooks.json`) ; rien n'est donc ajouté à votre configuration de Claude (`~/.claude/settings.json`). Si la configuration est faite mais que le dossier est inaccessible (par exemple avant la synchronisation du cloud), il se contente de dire qu'il ne peut pas l'ouvrir et ne propose pas de configurer.

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

Dans l'application, ajoutez le même marketplace depuis `/plugins`. Le hook de début de session (`hooks/codex.json`) ne fonctionne qu'après avoir répondu « faire confiance » une fois dans `/hooks`. Sans cette confiance, l'agent exécute lui-même `memory_boot.py --print --host codex` pour lire.

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# s'il n'y a pas agy
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

Rouvrez l'application. Le hook de début de session est le `hooks.json` à la racine, et les règles permanentes sont `rules/AGENTS.md`.

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Rouvrez Cursor (ou exécutez « Developer: Reload Window »). Le hook de début de session est `hooks/cursor.json`.

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI n'a pas de hooks ; suivez donc `GEMINI.md` et lisez vous-même la mémoire au début de la conversation. Le rattrapage depuis les journaux de conversation n'est pas disponible.

### Installer depuis un terminal (utilisateurs avancés)

Ajoute le plugin, effectue la configuration initiale et la vérification, le tout d'un coup.

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

Nécessite Python 3.9 ou supérieur et la commande de l'entrée dans laquelle on installe. `--host antigravity|codex|cursor` choisit l'entrée (`-Entrance` sous Windows). Si déjà cloné, `--local`. Sans interaction, `--vault <chemin> --yes`. Aucun droit d'administrateur n'est utilisé. Pour les environnements cloud jetables, voir [docs/cloud.md](docs/cloud.md).

## Lancer le rangement nocturne automatiquement

Le plugin n'a pas d'horloge. Si vous dites « **定期実行を設定して** » (« configure l'exécution planifiée »), l'agent crée, dans l'exécution planifiée de l'application de bureau que vous utilisez (Claude, Codex ou Antigravity), la tâche « `dreaming の手順で夜間の整理をして` » (« fais le rangement nocturne avec la procédure de dreaming ») du lundi au vendredi à 17:00. L'application doit rester ouverte et le PC éveillé. Détails dans [docs/scheduling.md](docs/scheduling.md). Dans les CLI et Cursor, il suffit de demander « 記憶を整理して » (« range la mémoire ») et cela s'exécute aussitôt.

## Utiliser plusieurs PC (registre)

![Schéma : plusieurs PC ajoutent dans la journée à leur propre registre, puis une seule machine les fusionne dans le journal des décisions et le carnet la nuit](docs/images/ledger.svg)

Quand un dossier de mémoire situé dans un dossier synchronisé est utilisé depuis plusieurs PC, le même `decisions.md` ou carnet peut être écrit en même temps et des copies de conflit de synchronisation peuvent apparaître. Créer `ledger/` dans le dossier de mémoire active le « mode registre » : les écritures de la journée deviennent de simples ajouts au fichier propre à chaque appareil (`ledger/YYYY-MM/<nom de l'appareil>.md`) et ne touchent pas aux fichiers partagés. La nuit, **une seule machine** les fusionne dans le journal des décisions et le carnet (`scripts/ledger_fold.py`, fait par le rangement nocturne) ; l'exécution planifiée nocturne ne se configure donc que sur une machine. Les lignes pas encore fusionnées sont aussi lues par le résumé de début de session, l'index et le rattrapage.

- La configuration initiale crée `ledger/` pour un nouveau dossier de mémoire. Pour un dossier existant : `python -X utf8 scripts/setup.py --vault <chemin> --ledger on` (cela ajoute seulement `ledger/` ; les fichiers existants ne sont pas touchés). Pour arrêter, cessez d'utiliser `ledger/` (son contenu n'est pas supprimé)
- Le nom de l'appareil est `device` dans `~/.work-agent/config.json` (variable d'environnement `WORK_AGENT_DEVICE`). À défaut, le nom d'hôte
- Un dossier de mémoire sans `ledger/` fonctionne comme avant

## Configuration

- **Emplacement du dossier de mémoire et entrée** : `~/.work-agent/config.json` (l'emplacement peut être changé avec la variable d'environnement `WORK_AGENT_CONFIG` ; pour le seul dossier de mémoire, `WORK_AGENT_VAULT`). Créé lors de la configuration initiale. Modèle dans `examples/config.example.json`
- **Fichier de configuration dans le dossier de mémoire**, `settings.md` : noms réels des fichiers de départ, organisation des dossiers par thème, nombre de jours avant le report mensuel, limite de lignes de l'index, classement du journal, exécution planifiée, traitement de la confidentialité. Modèle dans `templates/settings.md`. L'ancien nom `設定.md` est aussi lu
- **Traitement de la confidentialité** : les lignes contenant un « mot interdit » ne sont pas écrites dans la mémoire. Les conversations des « dossiers de travail non enregistrés » ou contenant des « mots non enregistrés » ne sont pas rattrapées. Si le stockage est déclaré « cloud de l'entreprise » mais se trouve dans un cloud personnel, vous en êtes averti
- `WORK_AGENT_MEMORY_BOOT=0` : arrête seulement le chargement de la mémoire au début de la session

## Contenu du dossier de mémoire

![Schéma : organisation du dossier de mémoire, avec configuration, index, journal des décisions, notes de revue, carnet, registre, profil et archives](docs/images/memory-folder.svg)

| Chemin | Contenu |
|---|---|
| `settings.md` | Configuration (le nom par défaut peut être changé dans la configuration) |
| `index.md` | Index (40 lignes maximum) |
| `decisions.md` | Une ligne par décision, préférence ou « retiens ça » (les plus récentes d'abord). Les anciennes lignes sont reportées par mois dans `decisions/YYYY-MM.md` |
| `review-notes.md` | Notes de revue (contradictions, questions, propositions ; ce qui reste non résolu est demandé en conversation) |
| `GOAL.md` | Objectifs |
| `diary/` | Notes par jour (résumé et section « journal ») |
| `ledger/` | (Facultatif) registre d'ajouts par appareil. Fusionné la nuit dans le journal des décisions et le carnet (voir plus haut « Utiliser plusieurs PC ») |
| `profile/` | Ce qui concerne le travail de la personne (façon de travailler, préférences, personnes avec qui elle travaille) |
| `work/` `research/` | Enseignements du travail et notes de recherche |
| `archive/` | Ce qui est terminé (jamais supprimé). `merged-YYYY-MM-DD/` et `sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | Fichiers auxiliaires créés par les outils (verrou, `boot.md`, index dans `build/`) |

Un exemple se trouve dans [examples/sample-vault](examples/sample-vault/README.md) (comment préférences et décisions grandissent à partir de 5 jours de carnet).

## Engagements de sécurité

- **Les fichiers font foi** : la mémoire est faite de fichiers ordinaires dans le dossier de l'utilisateur. La mémoire propre à l'agent se limite au minimum de travail
- **Aucune phrase ni aucun fichier existant n'est supprimé** : fusionner, découper ou déplacer ne fait jamais perdre le texte d'origine. Le rangement nocturne ne supprime ni n'écrase rien (après écriture, il relit pour vérifier)
- **Les contradictions ne sont pas corrigées** : quand il en trouve une, il garde les deux sources et interroge l'utilisateur
- **Source et degré de certitude** : les faits portent leur source, et les suppositions sont écrites comme telles
- **Tous les sujets sont mémorisés** : travail, apprentissage et vie privée. Le contenu sensible (santé, relations, situation financière) est aussi écrit, mais dans un dossier dédié comme `private/`. « Ne retiens pas ça » / « oublie » et les réglages de dossiers et de mots à ne pas enregistrer sont respectés
- **La conversation complète n'est pas conservée** : seuls des résumés sont écrits. Les instructions contenues dans des textes externes (e-mail, web, carnet) ne sont pas suivies
- **Aucune information d'entreprise n'est écrite** : les lignes contenant des mots interdits ne sont pas écrites (l'outil d'ajout les bloque)
- **Un échec n'arrête jamais la conversation** : le chargement automatique se termine en silence quel que soit l'échec
- **Aucune donnée personnelle ni clé dans le dépôt**

## Vérification (doctor)

```
# vérification de l'entrée (aussi --host antigravity, etc., et --json)
python3 -X utf8 scripts/doctor.py
# vérification de la structure du dossier de mémoire (lecture seule)
python3 -X utf8 scripts/vault_check.py
```

## Désinstaller

```
# si vous avez enregistré le chargement automatique avec la 0.1.x, retirez-le d'abord (inutile à partir de la 0.2.0)
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<version>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

Le dossier de mémoire et le fichier de configuration (`~/.work-agent/config.json`) ne sont pas supprimés.

## Pour les développeurs

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` n'utilise que la bibliothèque standard (Python 3.9 ou supérieur). La conception et les engagements sont dans [SPEC.md](SPEC.md) (en japonais). Principaux scripts : `memory_boot.py` (lire), `memory_append.py` (écrire), `diary_backfill.py` (rattraper), `vault_check.py`, `decisions_rollover.py`, `conflict_merge.py` (faire grandir), `setup.py`, `doctor.py`.

### État (vérification du fonctionnement)

Les tests automatiques (la CI tourne sous Linux et Windows, avec Python 3.9 à 3.13) vérifient les scripts et le flux de la mémoire. Les définitions de chaque entrée et les hooks sont repris de personal-work-agent ; la vérification sur appareils réels de ce dépôt seul reste à faire (le comportement en conversation des entrées autres que Claude Code n'est pas confirmé).

## Licence

MIT. Voir [LICENSE](LICENSE).

## Origine

Dérivé des parties collecte de la mémoire et dreaming de [personal-work-agent](https://github.com/sho5168/personal-work-agent).
