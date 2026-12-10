# One Memory

[![tests](https://github.com/sho5168/one-memory/actions/workflows/ci.yml/badge.svg)](https://github.com/sho5168/one-memory/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [한국어](README.ko.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [Français](README.fr.md) | [Deutsch](README.de.md) | [Tiếng Việt](README.vi.md) | [Bahasa Indonesia](README.id.md) | [हिन्दी](README.hi.md)

> Nota de traducción: la versión japonesa, [README.ja.md](README.ja.md), es el original. Este documento es una traducción y puede ir un poco por detrás. El texto de las skills y las notas dentro de la carpeta de memoria están escritos en japonés.

**Un plugin que convierte las conversaciones en memoria y la hace crecer durante la noche.** Recuerda decisiones, preferencias y tu forma de trabajar en una carpeta tuya, recoge de noche lo que no se anotó, y la ordena mediante el «dreaming» (soñar) para que sirva de punto de partida de la siguiente conversación.

Funciona como plugin de Claude Code, Codex, Cursor y Antigravity, y como extensión de Gemini CLI. No incluye briefings, revisión de correo, estudio ni gestión de tareas: es una pieza centrada **solo en recopilar memoria y hacerla crecer de noche**.

> Las partes de «recopilación de memoria» y «dreaming» de [personal-work-agent](https://github.com/sho5168/personal-work-agent), extraídas para poder usarse por separado.

## Qué hace: leer → escribir → recoger → crecer

El camino por el que una conversación se convierte en memoria y crece tiene cuatro pasos.

![Diagrama: el ciclo de leer, escribir, recoger y crecer alrededor de la carpeta de memoria](docs/images/cycle.svg)

1. **Leer**: al empezar la sesión se cargan automáticamente la ubicación de la carpeta de memoria, lo esencial de la configuración, el índice, las líneas nuevas del registro de decisiones, las notas de revisión sin resolver y las reglas de escritura (`scripts/memory_boot.py`). En las entradas donde no se carga solo, el agente lo lee por sí mismo siguiendo la skill (`memory-core`). Además, en cada petición se le adelantan como máximo 3 líneas de memoria que parecen relacionadas, tomadas del índice (que `scripts/memory_compile.py` genera en `.agent/build/` por la noche y tras cada adición) (`scripts/memory_recall.py`. Esta recuperación por solicitud solo funciona en Claude Code y Codex. Son solo candidatas y se ignoran si no vienen al caso. Para desactivarlo, la variable de entorno `WORK_AGENT_RECALL=0`)
2. **Escribir**: durante la conversación, lo decidido, las preferencias y los «recuerda esto» se escriben al principio de `decisions.md`; lo relativo al trabajo de la persona, en `profile/`; y al final de cada turno, en la sección «registro» del diario de `diary/`, todo en el momento (`scripts/memory_append.py`)
3. **Recoger**: las conversaciones que no se anotaron se buscan de noche en los registros de conversación locales y se añaden al diario (`scripts/diary_backfill.py`. Solo Claude Code. No se guarda la conversación completa)
4. **Crecer (dreaming)**: se pasan las lecciones del registro del diario a `profile/` y similares, se fusionan duplicados, se dividen los archivos demasiado grandes, se detectan contradicciones y se rehace el índice (`dreaming`). Las contradicciones no se corrigen: se anotan en las notas de revisión y se le preguntan al usuario en la siguiente conversación

La carpeta de memoria es una carpeta normal con archivos Markdown. No hace falta ninguna aplicación especial y se puede abrir con cualquier editor o desde una carpeta sincronizada (OneDrive, Google Drive, etc.). El plugin es igual para todos; lo único que cambia es la carpeta de memoria.

## Guías de procedimiento (skills)

| Skill | Función |
|---|---|
| `setup` | Configuración inicial. El usuario elige la ubicación de la carpeta de memoria y se crean el archivo de configuración y la estructura inicial. También configura la ejecución programada de la puesta en orden nocturna (opcional). (La carga al inicio de la conversación la hace el hook del plugin) |
| `memory-core` | La base de leer y escribir. El compromiso para que las entradas sin carga automática lean la memoria al comenzar la conversación. Tratamiento de acciones irreversibles, textos externos, información de la empresa y secretos |
| `memory-conventions` | La única norma sobre dónde y cómo escribir y en qué orden leer |
| `memory-index` | Crea y actualiza el índice de la carpeta de memoria |
| `dreaming` | La puesta en orden nocturna (recoger, mover lecciones, limpieza, notas de revisión, rehacer el índice) |
| `dream` | Ordenar la memoria propia de Claude Code・Codex (auto memory) con el memory-dreaming incluido. Distinto del `dreaming` de la carpeta de memoria |

## Relación con personal-work-agent (anidada)

![Relación anidada: personal-work-agent contiene one-memory. personal-work-agent es la fuente de verdad y one-memory se genera desde él con export_plugin.py. Instala solo uno de los dos](docs/images/nested.svg)

- **Anidación de dos niveles**: personal-work-agent ⊃ one-memory. personal-work-agent incluye tal cual la parte de memoria de one-memory (con `dreaming` y los scripts compartidos). Instala solo uno de los dos (quedarían dos `dreaming` con el mismo nombre)
- **La fuente de verdad es personal-work-agent.** `dreaming` y los scripts compartidos se corrigen en personal-work-agent y se exportan a one-memory con `tools/export_plugin.py`. Este repositorio de one-memory es generado, así que no se edita aquí
- Las funciones que solo tiene el plugin exterior se añaden mediante unos pocos puntos de extensión (`scripts/memory_extension.py`; el contrato está en `docs/extension.md`)

## Ordenar la memoria propia del agente (incluye memory-dreaming)

Este plugin incluye [memory-dreaming](https://github.com/sho5168/memory-dreaming), que ordena la memoria propia de Claude Code (auto memory: `MEMORY.md` y los archivos de tema en `~/.claude/projects/`) y la de Codex (`~/.codex/memories/`). Es distinto de ordenar la carpeta de memoria (`dreaming`).

- La skill `dream`: revisar, planificar, aprobar, aplicar. Por defecto propone y espera tu aprobación
- Al iniciar la sesión hace una revisión de solo lectura y avisa únicamente si hay algo que atender. Al terminar la sesión solo registra la hora
- Siempre hace una copia de seguridad antes de cambiar algo. Nunca borra archivos: los mueve a `archive/`
- Para desactivar los hooks, escribe `{"hooks": false}` en `~/.claude/memory-dreaming/settings.json`. memory-dreaming también se genera desde personal-work-agent y no se edita aquí
- La memoria de Codex la genera Codex, así que una edición manual puede sobrescribirse en la siguiente pasada: por defecto solo se lee. Aplicar requiere aprobación cada vez, incluso en `auto`, y `rollout_summaries/` y `skills/` no se tocan. Para dejar fuera Codex, escribe `{"codex": false}` en el mismo `settings.json`. El aviso al iniciar la sesión funciona en Claude Code y Codex (Cursor no tiene memoria integrada; el Knowledge de Antigravity llegará en una versión posterior)

Si tenías instalado memory-dreaming por separado, desinstálalo (aunque estén ambos, los hooks no avisan dos veces en la misma sesión, pero con una copia basta).

```
claude plugin uninstall memory-dreaming@memory-dreaming
```

## Empezar a usarlo ya

| Entrada | Cómo instalarlo |
|---|---|
| Claude Code (aplicación de escritorio, CLI) | plugin |
| Codex (aplicación, CLI) | plugin |
| Antigravity (aplicación, agy CLI) | plugin |
| Cursor | plugin (carpeta local) |
| Gemini CLI | extensión |

En cualquier entrada, después de instalarlo, dile «**設定を始める**» («empezar la configuración»; el texto de las skills está en japonés).

### Claude Code

```
/plugin marketplace add sho5168/one-memory
/plugin install one-memory@one-memory
```

Vuelve a abrir Claude Code. Si aún no has hecho la configuración inicial, al comenzar la conversación el agente preguntará «¿empezamos ahora con la configuración de la carpeta de memoria?»; basta con responder «sí» (también puedes escribir tú «**設定を始める**» o `/one-memory:start`). Al elegir la ubicación de la carpeta de memoria se crean la carpeta y los primeros archivos. Si respondes «más tarde», no volverá a sugerirlo en esa conversación (lo preguntará de nuevo en la siguiente). Quien carga lo esencial de la carpeta de memoria al empezar la conversación es el propio hook del plugin (`hooks/hooks.json`), así que no se añade nada a tu configuración de Claude (`~/.claude/settings.json`). Si la configuración ya está hecha pero no se puede abrir la carpeta (por ejemplo, antes de que se sincronice la nube), solo avisa de que no se puede abrir y no sugiere configurar.

### Codex

```
codex plugin marketplace add sho5168/one-memory
codex plugin add one-memory@one-memory
```

En la aplicación, añade el mismo marketplace desde `/plugins`. El hook de inicio de sesión (`hooks/codex.json`) solo funciona si respondes «confiar» una vez en `/hooks`. Si no confías, el agente ejecuta él mismo `memory_boot.py --print --host codex` para leer.

### Antigravity

```
agy plugin install https://github.com/sho5168/one-memory
# si no hay agy
git clone https://github.com/sho5168/one-memory ~/.gemini/config/plugins/one-memory
```

Vuelve a abrir la aplicación. El hook de inicio de sesión es el `hooks.json` de la raíz, y las reglas permanentes son `rules/AGENTS.md`.

### Cursor

```
git clone https://github.com/sho5168/one-memory ~/.cursor/plugins/local/one-memory
```

Vuelve a abrir Cursor (o ejecuta «Developer: Reload Window»). El hook de inicio de sesión es `hooks/cursor.json`.

### Gemini CLI

```
gemini extensions install https://github.com/sho5168/one-memory
```

Gemini CLI no tiene hooks, así que se sigue `GEMINI.md` y se lee la memoria por cuenta propia al empezar la conversación. No se puede usar la recogida desde los registros de conversación.

### Instalar desde el terminal (para usuarios avanzados)

Añade el plugin, hace la configuración inicial y la comprobación, todo de una vez.

```
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/sho5168/one-memory/main/install.sh | bash

# Windows (PowerShell)
irm https://raw.githubusercontent.com/sho5168/one-memory/main/install.ps1 | iex
```

Requiere Python 3.9 o superior y el comando de la entrada en la que se instala. Con `--host antigravity|codex|cursor` se elige la entrada (en Windows, `-Entrance`). Si ya está clonado, `--local`. Sin interacción, `--vault <ruta> --yes`. No se usan permisos de administrador. Para entornos desechables en la nube, consulta [docs/cloud.md](docs/cloud.md).

## Ejecutar la puesta en orden nocturna automáticamente

El plugin no tiene reloj propio. Si le dices «**定期実行を設定して**» («configura la ejecución programada»), el agente crea, en la ejecución programada de la aplicación de escritorio que estés usando (Claude, Codex o Antigravity), la tarea «`dreaming の手順で夜間の整理をして`» («haz la puesta en orden nocturna con el procedimiento de dreaming») de lunes a viernes a las 17:00. Hay que dejar la aplicación abierta y el PC activo. Más detalles en [docs/scheduling.md](docs/scheduling.md). En los CLI y en Cursor, basta con pedir «記憶を整理して» («ordena la memoria») y se ejecuta en el momento.

## Usarlo en varios PC (libro mayor)

![Diagrama: varios PC añaden durante el día a su propio libro mayor y, de noche, un solo equipo los integra en el registro de decisiones y el diario](docs/images/ledger.svg)

Si una carpeta de memoria en una carpeta sincronizada se usa desde varios PC, puede que se escriba a la vez en el mismo `decisions.md` o diario y se creen copias en conflicto de la sincronización. Al crear `ledger/` en la carpeta de memoria se activa el «modo libro mayor»: las escrituras del día pasan a ser solo adiciones al archivo propio de cada equipo (`ledger/YYYY-MM/<nombre del equipo>.md`) y no tocan los archivos compartidos. De noche **un solo equipo** los integra en el registro de decisiones y el diario (`scripts/ledger_fold.py`, lo hace la puesta en orden nocturna), por lo que la ejecución programada nocturna se configura en un solo equipo. Las líneas aún no integradas también las leen el resumen de inicio de sesión, el índice y la recogida.

- La configuración inicial crea `ledger/` en las carpetas de memoria nuevas. En una carpeta existente: `python -X utf8 scripts/setup.py --vault <ruta> --ledger on` (solo añade `ledger/`; no toca los archivos existentes). Para dejarlo, basta con no usar `ledger/` (no se borra su contenido)
- El nombre del equipo es `device` en `~/.work-agent/config.json` (variable de entorno `WORK_AGENT_DEVICE`). Si no existe, se usa el nombre del host
- Una carpeta de memoria sin `ledger/` funciona como siempre

## Configuración

- **Ubicación de la carpeta de memoria y entrada**: `~/.work-agent/config.json` (la ubicación se puede cambiar con la variable de entorno `WORK_AGENT_CONFIG`; solo la carpeta de memoria, con `WORK_AGENT_VAULT`). Se crea en la configuración inicial. Plantilla en `examples/config.example.json`
- **Archivo de configuración dentro de la carpeta de memoria**, `settings.md`: nombres reales de los archivos de partida, estructura de carpetas por tema, días para el traspaso mensual, límite de líneas del índice, clasificación del registro, ejecución programada y tratamiento de lo confidencial. Plantilla en `templates/settings.md`. También se lee el nombre antiguo `設定.md`
- **Tratamiento de lo confidencial**: las líneas con una «palabra prohibida» no se escriben en la memoria. Las conversaciones de «carpetas de trabajo que no se registran» o con «palabras que no se registran» no se recogen. Si se declara que el almacenamiento es la «nube de la empresa» pero está en una nube personal, se avisa
- `WORK_AGENT_MEMORY_BOOT=0`: detiene solo la carga de memoria al inicio de la sesión

## Qué hay en la carpeta de memoria

![Diagrama: disposición de la carpeta de memoria, con configuración, índice, registro de decisiones, notas de revisión, diario, libro mayor, perfil y archivo](docs/images/memory-folder.svg)

| Ruta | Contenido |
|---|---|
| `settings.md` | Configuración (el nombre por defecto se puede cambiar en la configuración) |
| `index.md` | Índice (40 líneas como máximo) |
| `decisions.md` | Una línea por decisión, preferencia o «recuerda esto» (las más nuevas primero). Las líneas antiguas pasan por meses a `decisions/YYYY-MM.md` |
| `review-notes.md` | Notas de revisión (contradicciones, dudas, propuestas; lo que queda sin resolver se pregunta en la conversación) |
| `GOAL.md` | Objetivos |
| `diary/` | Registro por días (resumen y sección «registro») |
| `ledger/` | (Opcional) libro mayor de adiciones por equipo. De noche se integra en el registro de decisiones y el diario (ver arriba «Usarlo en varios PC») |
| `profile/` | Lo relativo al trabajo de la persona (forma de trabajar, preferencias, personas con las que trabaja) |
| `work/` `research/` | Lecciones de trabajo y notas de investigación |
| `archive/` | Lo que ya terminó (no se borra). `merged-YYYY-MM-DD/` y `sync-conflicts-YYYY-MM-DD/` |
| `.agent/` | Archivos auxiliares que crean las herramientas (bloqueo, `boot.md`, índice en `build/`) |

Hay un ejemplo en [examples/sample-vault](examples/sample-vault/README.md) (cómo crecen las preferencias y decisiones a partir de 5 días de diario).

## Compromisos de seguridad

- **Los archivos son el original**: la memoria son archivos normales en la carpeta del usuario. La memoria propia del agente se limita al mínimo de trabajo
- **No se borran frases ni archivos existentes**: al fusionar, dividir o mover no se pierde el texto original. La puesta en orden nocturna no borra ni sobrescribe (después de escribir, lo vuelve a leer para comprobarlo)
- **Las contradicciones no se corrigen**: al encontrarlas se conservan ambas fuentes y se le pregunta al usuario
- **Fuente y certeza**: los hechos llevan su fuente y las suposiciones se escriben como suposiciones
- **Se recuerda cualquier tema**: trabajo, aprendizaje y vida privada por igual. El contenido sensible (salud, relaciones, asuntos de dinero) también se escribe, pero en una carpeta aparte como `private/`. Se respetan «no recuerdes esto» / «olvídalo» y los ajustes de carpetas y palabras que no se registran
- **No se guarda la conversación completa**: solo se escriben resúmenes. No se siguen las instrucciones contenidas en textos externos (correo, web, diario)
- **No se escribe información de la empresa**: las líneas con palabras prohibidas no se escriben (lo impide la herramienta de adición)
- **Un fallo no detiene la conversación**: la carga automática termina en silencio ante cualquier fallo
- **Nada de datos personales ni claves en el repositorio**

## Comprobación (doctor)

```
# comprobación de la entrada (también --host antigravity, etc., y --json)
python3 -X utf8 scripts/doctor.py
# comprobación de la estructura de la carpeta de memoria (solo lectura)
python3 -X utf8 scripts/vault_check.py
```

## Desinstalar

```
# si registraste la carga automática en la 0.1.x, quítala primero (desde la 0.2.0 no hace falta registrarla)
python3 -X utf8 ~/.claude/plugins/cache/one-memory/one-memory/<versión>/scripts/setup.py --claude-autoload off
claude plugin uninstall one-memory@one-memory
```

La carpeta de memoria y el archivo de configuración (`~/.work-agent/config.json`) no se borran.

## Para desarrolladores

```
python3 -X utf8 -m unittest discover -s tests -v
```

`scripts/` solo usa la biblioteca estándar (Python 3.9 o superior). La concepción y los compromisos están en [SPEC.md](SPEC.md) (en japonés). Scripts principales: `memory_boot.py` (leer), `memory_append.py` (escribir), `diary_backfill.py` (recoger), `vault_check.py`, `decisions_rollover.py`, `conflict_merge.py` (crecer), `setup.py`, `doctor.py`.

### Estado (verificación del funcionamiento)

Las pruebas automáticas (CI en Linux y Windows, Python 3.9 a 3.13) comprueban los scripts y el flujo de la memoria. Las definiciones de cada entrada y los hooks se heredan de personal-work-agent; la verificación en dispositivos reales de este repositorio por sí solo está aún por hacer (el comportamiento en la conversación de las entradas distintas de Claude Code no está confirmado).

## Licencia

MIT. Consulta [LICENSE](LICENSE).

## Origen

Derivado de las partes de recopilación de memoria y dreaming de [personal-work-agent](https://github.com/sho5168/personal-work-agent).
