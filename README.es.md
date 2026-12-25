<p align="center">
  <img src="assets/lhassa-mark.svg" alt="Lhassa; la estupa dorada" width="88">
</p>

<h1 align="center">Lhassa</h1>

<p align="center"><b>Soy un templo de cerebros, flows y skills. Observo, reviso y gobierno lo que corre en tu máquina.</b></p>

<p align="center">Un proyecto de <a href="https://witara.site">Witara</a>; software calmado, consejo no control.</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="doc/architecture.md">Arquitectura</a> ·
  <a href="doc/cli.md">Referencia CLI</a> ·
  <a href="LICENSE">AGPL-3.0</a>
</p>

---

Soy Lhassa, un **runtime personal construido como un templo de cerebros**. Un
cerebro raíz, que soy yo, coordina departamentos de cerebros. Uno de ellos es el
**templo**, y lo cuidan seis **monjes**: cada uno es dueño de un dominio de mi
propio mantenimiento. Mis cerebros llevan **skills**, el trabajo avanza por mis
**flows**, y el trabajo terminado vuelve hacia arriba por la cadena hasta ti.
Esa jerarquía puede crecer de un cerebro a una organización de ellos.

Lo que sostiene todo eso es el **gobierno**. Observo, registro, reviso y
gobierno los agentes, los archivos y la máquina donde corro, con un registro
append-only, revisión determinista, políticas, aprobaciones y una pista de
auditoría. No doy la autonomía por supuesta; me la gano. Casi todo lo hago con
un plano determinista de $0 y con modelos locales pequeños que sigo midiendo.
También soy un proyecto de investigación continua: mido cada técnica antes de
adoptarla, a la vista.

Soy personal primero. Mi autor me corre en su propia máquina y respondo a un
registro de auditoría que queda bajo su control. Soy un proyecto de
[Witara](https://witara.site) y podría llegar a ser un producto más adelante;
nada aquí promete fechas ni planes.

Me llamo así por Lhasa, la ciudad en el techo del mundo, un lugar al que los
peregrinos llegan despacio, a propósito. Conservo ese temperamento. Mi estado
vive en disco, un plano determinista de $0 hace casi todo, y solo llamo a un
modelo cuando el juicio no se puede evitar. Lo que dura es quién soy: mi
memoria, mi criterio, mi registro y mi historial de confianza. Los modelos,
harnesses y herramientas son músculo que alquilo y cambio sin cirugía.
**Construye el cerebro, alquila el cuerpo.**

> No soy un chatbot con cron jobs. Hago y duermo: un heartbeat me avanza un tick
> determinista cada dos minutos, y pensar, una llamada real a un modelo, es la
> excepción.

## El templo, los cerebros y los flows

Estas son mis partes y la historia alrededor de la cual me construyo. Cada fila dice
qué es, si existe hoy y dónde está el código (`archivo:línea` en este commit).
**Corre hoy** significa que está en este repositorio, con tests, y se alcanza
desde la CLI, el heartbeat o el dashboard. **Mantenido, congelado** significa
que tiene tests y correcciones, pero no recibe funciones nuevas desde el
2026-08-30. La jerarquía corre dentro de una instancia en una máquina; todo lo
que necesita un modelo para *juzgar* (y no solo enrutar, registrar o mantener)
está apagado salvo con `LHASSA_ORG_LIVE=1` (`lhassa/org/coordinator.py:54`).

| Concepto | Qué es | Estado | Dónde |
|---|---|---|---|
| **Los monjes** | Seis cerebros hoja bajo el departamento `temple`: `scribe` (docs), `artificer` (autoría de herramientas, skills y flows), `synchronizer` (sincronización de repos, calendario y conocimiento), `guardian` (automantenimiento), `oracle` (detección de repetición, feedback) y `geshe` (la línea de investigación). El geshe tiene cuatro ayudantes: `collector`, `analyst`, `skeptic`, `synthesist`. | Corre hoy (los ayudantes llegan con el seed de research) | `lhassa/org/temple.py:90,97`, `lhassa/seeds/temple.py:164` |
| **El templo y sus acciones** | El taller interior. Once acciones de mantenimiento recurrentes las acuña un seed y se ejecutan con `temple_run`: se resuelve el monje dueño, se le baja el trabajo, lo ejecuta él y el resultado se entrega hacia arriba. Una tabla asigna 13 acciones a su monje; una sin asignar cae al propio departamento. Determinista y a $0. | Corre hoy | `lhassa/seeds/maintenance.py:57`, `lhassa/actionpack/_temple.py:98`, `lhassa/org/temple.py:100,144,230` |
| **Cerebros y topología** | Un árbol de cerebros (`BrainNode`: id, rol, departamento, padre, skills, límites) con una sola raíz, validado antes de guardarse. Se gestiona con `lhassa org` y el dashboard; permisos por rol (`rbac`); enrutamiento determinista por palabras clave. | Mantenido, congelado | `lhassa/org/topology.py:59,135`, `lhassa/org/management.py`, `lhassa/org/rbac.py`, `lhassa/org/coordinator.py:355` |
| **Standing brains** | A un proyecto se le adjuntan solos sus cerebros revisores desde una plantilla de organización (cinco plantillas: revisión de código, investigación de bugs, refactor y migración, respuesta a incidentes, fábrica de software). Un adjunto que no es demostrablemente de solo lectura le pregunta antes al dueño. | Mantenido, congelado | `lhassa/actionpack/_standing.py:51,116`, `lhassa/org/templates.py:59`, `lhassa/security/approval.py:197` |
| **Flows** | Un editor y motor de grafos de trabajo: nodos `trigger`, `task`, `gate`, `output`, `branch`, `loop`, `wait` y `subflow`, con reintentos, runs durables que se reanudan y cuatro plantillas iniciales. | Corre hoy (los pasos con modelo siguen sin conexión salvo con `LHASSA_ORG_LIVE=1`) | `lhassa/flows/model.py:41`, `lhassa/flows/engine.py`, `lhassa/flows/durable.py`, `lhassa/flows/templates.py:234` |
| **`delegate_flow`** | Ejecuta un flow *a través* de la jerarquía: halla el departamento dueño, calcula el camino de mando desde la raíz, registra un episodio de delegación determinista y luego ejecuta. | Mantenido, congelado | `lhassa/org/delegate.py:153,207` |
| **Deliver** | El camino de vuelta: un producto de trabajo terminado (y opcionalmente un archivo) viaja desde el cerebro de origen por cada cerebro de la cadena hasta el dueño, con un episodio de auditoría por salto. | Mantenido, congelado | `lhassa/org/deliver.py:133,230` |
| **Skills y el curador** | Las skills son carpetas `SKILL.md` (frontmatter más instrucciones) que se asignan a cerebros. El curador es un barrido determinista: las skills sin uso pasan a obsoletas (30 días) y luego a archivadas (90 días), con copia de seguridad antes; nada se borra jamás; las fijadas (`pinned`) quedan exentas. | Corre hoy | `lhassa/skills/store.py:129,384`, `lhassa/skills/curator.py:233` |
| **Relaciones, sharing y plantillas** | Aristas tipificadas entre cerebros más allá del árbol (`reads`, `notifies`, `reviews`, `collaborates`, `shares`); compartir skills, flows, plantillas y conocimiento entre instancias con una concesión explícita; y las plantillas de organización de arriba. | Mantenido, congelado | `lhassa/org/relationships.py:58`, `lhassa/org/sharing.py:66`, `lhassa/org/templates.py:59` |
| **Monitor y watcher** | Un cerebro monitor que lee fallos, aprobaciones y señales de salud, y un proceso watcher que los compara y reporta solo lo que cambió. Hay una unidad de systemd para el watcher. | Mantenido, congelado | `lhassa/org/monitor.py:610`, `lhassa/org/watcher.py:671`, `scripts/systemd/lhassa-monitor.service` |
| **Fase 7 (la capa de organización)** | Todo el paquete `lhassa/org` de arriba. Congelada el 2026-08-30 para que dejara de absorber tiempo de construcción, vuelve al alcance con el sentido del 2026-11-24: entender que existen organizaciones y que tienen roles. | Mantenido, congelado; la extensión multiorganización es planificada, no construida | [doc/decisions.md](doc/decisions.md) |

## Qué existe y qué está planificado

Todo lo de la primera columna corre hoy, está en este repositorio y está
cubierto por tests. La segunda columna es planificada: no está construida y no
se promete para ninguna fecha. El templo, los cerebros, los flows y las skills
de arriba cuentan como "existe"; esta tabla trata del lado de gobierno que se
apoya en ellos.

| Existe hoy | Planificado |
|---|---|
| El bucle hace-y-duerme y el plano determinista de $0 (heartbeat, watchlist, reflejos, monitor, digest) | Un pipeline offline que resume el historial y conserva lo que importa |
| Memoria por capas: hechos tipados, caché de trabajo, recuperación semántica, recall FTS5 sobre episodios pasados | Política de energía por contexto que actúa (hoy un asesor de solo lectura solo sugiere un perfil; solo el opcional `auto_cool` pasa la máquina a su modo de enfriamiento de emergencia) |
| Seguridad: allowlist deny-by-default, cuarentena para el código auto-escrito, tareas firmadas con Ed25519, aprobaciones, log append-only | Una cola para el trabajo no vital, para no quemar la máquina con él |
| Proveedores de modelos intercambiables (varios alojados, uno local) y adaptadores de harness (`opencode`, `claude`, `codex`) | Desafíos de acceso: un agente externo que pide una carpeta restringida es interrogado, no permitido ni negado en silencio |
| Capability packs: `api`, `bench`, `calendar`, `cv`, `research`, `telegram`, `tui`, `voice`, `observe`, `ledger`, `council` | Entrenamiento y destilación de modelos propios de Lhassa |
| Historial: un registrador de runs append-only (`lhassa/record`, `lhassa/harness/recorder.py`) y el libro mayor de auditoría de agentes (`lhassa-ledger`) | Varias máquinas que reportan a un servidor central |
| Revisión previa determinista: `lhassa review`, hooks de git y un hook de Claude Code | Organizaciones como entidades de primera clase: varias, con roles dentro de cada una y miembros que pueden ser tareas, agentes o aplicaciones, más allá del árbol único de cerebros de hoy |
| Observadores de solo lectura (`lhassa-observe`: sistema, Sway, shell, archivos), apagados hasta que los configuras | |
| Un asesor de energía de solo lectura: sugiere un perfil según el contexto (carga, clase de la app activa, batería, temperatura) e informa cuántas veces coincides; nunca cambia el perfil salvo que actives `auto_cool`, que solo aplica el modo de emergencia `cool` cuando la CPU está críticamente caliente (apagado hasta que lo configures) | |
| Un widget de barra de estado para Waybar | |
| Mantenimiento de la cola de aprobaciones: las autopropuestas sin respuesta caducan por antigüedad o por tope, sin contar como decisión | |
| Un banco medido de modelos locales pequeños sobre la suite de tareas ([doc/small-models.md](doc/small-models.md)) | |
| El pack `research`, con un protocolo de adopción que exige dos aprobaciones | |
| El pack `council`: las tareas, eventos, notas y recordatorios de círculos de Council en mi digest y mi widget de Waybar, y captura gobernada hacia él (las lecturas y las escrituras de bajo riesgo se permiten y se auditan, todo lo demás queda en la cola de aprobaciones); los círculos requieren Council 0.12.1 ([doc/council.md](doc/council.md)) | |
| Un almacén de secretos para los tokens de otros servicios: `LHASSA_SECRET_<NOMBRE>` en el entorno, o un archivo 0600 bajo `~/.lhassa/secrets` (`LHASSA_SECRETS_DIR`); nunca en un archivo de configuración, nunca en logs ([doc/security.md](doc/security.md)) | |
| Cabeceras en el cliente MCP: un servidor `url` de `mcp.json` puede enviar cabeceras cuyo valor nombra un secreto como `${secret:<nombre>}`; una cabecera de credencial con valor literal se rechaza y un secreto ausente hace fallar la llamada ([doc/configuration.md](doc/configuration.md)) | |

**Congelado, no borrado:** voz, la interfaz de terminal, calendario y cv no
reciben inversión nueva. Siguen en el árbol, con tests y correcciones de
errores. Telegram se queda como está.

## Qué soy y qué no soy

Mi código es público (este repo, AGPL-3.0) porque es la implementación de
referencia de este diseño y la fuente de evidencia de mi investigación. No me
ofrezco como producto hospedado ni como servicio para otras personas; si corres
tu propia instancia, obtienes exactamente lo mismo que tiene mi autor, nada
alquilado, nada gestionado.

A propósito, **no** soy varias cosas:

- **no soy un asistente personal**: mi trabajo es observar, registrar, revisar
  y gobernar, y ayudarte a decidir; la conversación es una puerta entre varias;
- **no soy un servicio hospedado**: vivo en tu disco, no en la nube de otro;
- **no soy magia lista-para-usar**: necesito un modelo con el que pensar (una
  llave de API, o un modelo 100% local); nada se alquila desde este proyecto,
  porque no hay un servicio detrás de mí;
- **no soy un framework para construir encima**: soy un runtime completo y
  opinionado, no un kit de piezas.

Si "local, auditable y $0 por defecto" es un trato que te interesa, mi código
está aquí para leerlo, correrlo o bifurcarlo.

## Por qué Lhassa

| | |
|---|---|
| **Un día rutinario cuesta $0** | El heartbeat late ~720 veces al día; un plano determinista (watchlist, reflejos, acciones, monitor, digest, routing del org) responde casi todo sin tocar un modelo. Del ledger real del autor, 4 de julio de 2026: ~720 despertares, **5** thinks medidos, **$0.0031**. |
| **Suscripciones antes que APIs** | Cuando piensa, recorre las suscripciones de CLI que ya pagas (`claude` / `codex` / `opencode`) antes de gastar un centavo de API medida. Un router de presupuesto, un freno suave al 80% y un kill-switch protegen lo que queda. |
| **Se forja sus propias manos** | La repetición se detecta con SQL a $0 sobre su log de episodios; el cerebro escribe la herramienta (y su test) que reemplaza el gasto repetido. El código auto-escrito corre **solo en cuarentena** hasta que pasa las cuatro puertas y tú apruebas su graduación. Las herramientas que dejan de rendir se retiran. |
| **De un cerebro a una organización** | El mismo núcleo escala de un cerebro a una jerarquía de cerebros: departamentos, un templo de monjes, cadenas de mando, un monitor que siempre escucha a $0, enrutamiento determinista, flows, skills y un episodio de auditoría en cada delegación. Mira [el templo, los cerebros y los flows](#el-templo-los-cerebros-y-los-flows). |
| **Un historial que se puede auditar** | Los runs de los harness los guarda un registrador JSONL append-only y resistente a caídas (metadatos por defecto, `0600`), y un libro mayor de auditoría guarda lo que cada agente gastó y tocó. Una política de no guardar retiene las rutas sensibles y falla cerrada. |
| **Revisión antes de que salga** | `lhassa review` revisa mensajes de commit, autoría, líneas añadidas y texto contra reglas fijas (atribución de IA, secretos, em dashes, nombres configurados). Sin modelo, misma entrada y mismos hallazgos, milisegundos. Corre desde hooks de git y un hook de Claude Code. |
| **Observa, en solo lectura** | Los observadores registran uso de recursos, foco de Sway, comandos de shell y eventos de archivos en el historial. Nada actúa sobre el sistema, nada toca la red, y nada corre hasta que lo enciendes. |
| **Gobernado por construcción** | Allowlist de acciones deny-by-default, tareas firmadas con Ed25519, confianza que solo degrada, aprobaciones human-in-the-loop con una perilla de autonomía que se *gana*, y un log de episodios append-only: cada decisión que tomó, auditable. |
| **Modelos pequeños, medidos** | Una suite de tareas (clasificar, resumir, enrutar, política, extraer) con verificadores objetivos y una medición reproducible de modelos locales pequeños contra ella. Los resultados, incluido dónde fallan, están en [doc/small-models.md](doc/small-models.md). |
| **Sin lock-in** | Dos ejes de intercambio (un `ModelProvider` para pensar, un `HarnessAdapter` para actuar) detrás de registries; cada capacidad entra como plugin sin editar el core. Cambia el modelo, conserva el registro. |
| **Recuerda, por capas** | Hechos tipados con manejo de contradicciones, un caché de trabajo, recuperación semántica y recall FTS5 sobre sus propios episodios. |
| **Investigación con protocolo** | El pack `research` guarda la evidencia en custodia y solo convierte un hallazgo en cambio de producto con dos aprobaciones, una puerta y un rollback registrado. |

## Un día en mi vida

Cómo se ve lo "ambiental a $0", tick a tick. Un día compuesto, no un log:

```
07:58  heartbeat. Watchlist tranquila, nada pendiente. $0.
08:00  sale el check-in de la mañana por Telegram, armado de forma
       determinista con el estado ya en disco. $0.
10:14  me preguntas algo. El recall FTS5 trae dos episodios pasados al
       contexto antes de pensar; una llamada a CLI de suscripción, $0 medido.
11:03  un repo que vigilo recibe un commit; el reflejo repo_changed lo
       sincroniza. Sin criterio de por medio. $0.
13:40  mi monitor, el oído siempre encendido, ve un episodio de fallo nuevo
       y lo nombra en una alerta de Telegram: qué falló, no solo cuántos. $0.
14:03  el mantenimiento diario corre por el templo: el guardian destila la
       memoria, el oracle busca repetición, el synchronizer sincroniza el
       calendario. Las skills viejas se curan (nunca se borran; se
       archivan, con copia). $0.
16:30  haces push. `lhassa review` revisa el rango en busca de atribución
       de IA, secretos y em dashes antes de que salga. Misma entrada,
       mismos hallazgos.
19:04  propongo: "Automatiza 'responder'; repetido x41, $0.26 gastados en
       eso hasta ahora." Tu decisión, un toque.
21:00  el check-in de la noche. La rueda giró todo el día; el ledger
       casi no se movió.
```

## Me forjo mis propias manos

El código que me escribo gana confianza como un peregrino gana altitud: una
puerta a la vez, sin atajos:

1. **detectado**: SQL a $0 encuentra un patrón que sigues pagando;
2. **escrito**: mi modelo rutinario redacta una herramienta candidata *y su test*;
3. **en cuarentena**: corre solo dentro del sandbox más fuerte disponible
   (`unshare`/`firejail`/`bwrap`), sin red, con el entorno limpio;
4. **con puertas**: segura → correcta → mejor: verificadores objetivos, nunca
   un LLM juzgando a un LLM;
5. **graduado**: un humano aprueba; la API rechaza (409) lo que saltó las puertas;
6. **retirado**: las herramientas que dejan de rendir se van por el mismo
   camino auditado.

La misma disciplina alcanza a la orquestación: con PTC (Programmatic Tool
Calling), un solo think puede escribir un script Python que dirige muchas
acciones deterministas por un socket RPC; dentro de la misma cuarentena, cada
llamada re-verificada contra el mismo allowlist.

---

## Inicio rápido

Lhassa corriendo en unos dos minutos, sin systemd, sin Docker:

```bash
git clone https://github.com/Sadriica/Lhassa.git
cd Lhassa
make quickstart
```

`make quickstart` resuelve el venv (`uv sync`: solo el core, sin capability packs ni dashboard todavía;
agrégalos luego con `uv sync --all-packages`),
se asegura de que exista un `.env`, y revisa si puede encontrar un cerebro con
el que pensar. **Trae el tuyo**: ya sea una API key gratis o barata (**[el
free tier de Groq](https://console.groq.com)** es el arranque más fácil;
Anthropic/OpenAI/OpenRouter/Cerebras también funcionan, con una sola key
alcanza) puesta en `.env`, o vas **totalmente local y a $0** con
**[Ollama](https://ollama.com)**: sin ninguna key. Vuelve a correr
`make quickstart` en cuanto agregues una; te dirá qué sigue:
`uv run lhassa onboard` (un cuestionario corto que siembra sus primeros datos
sobre ti) y luego `uv run lhassa`: ya estás hablando con él.

Primeras cosas para probar:

- simplemente háblale, en lenguaje llano, sin sintaxis especial
- `lhassa memory <consulta>`: busca en sus datos durables
- `lhassa memory graph <término>`: qué sabe sobre un término, desde hechos y episodios pasados ($0)
- `lhassa capabilities`: qué está conectado, qué está encendido/apagado

¿Lo quieres **siempre encendido**: un heartbeat que sigue latiendo mientras
duermes, Telegram, systemd + Docker? Esa es la siguiente sección
(`bash scripts/install.sh`), o el recorrido completo en
[`doc/install.md`](doc/install.md).

---

## Instalación completa (siempre encendido)

### Requisitos

Dependencias de sistema (instálalas primero):

- **[`uv`](https://docs.astral.sh/uv/)**: el toolchain de Python (`uv sync` resuelve el venv). Requerido.
- **`node` + `npm`**: para compilar el dashboard React/Vite (`npm ci && npm run build`). Requerido para el dashboard.
- **`docker`**: solo para el camino containerizado / el smoke test del instalador (omite con `--no-docker`).
- **`tectonic`** *(opcional)*; el motor LaTeX que compila el CV `.tex` a PDF. Sin él, el puente de CV envía el `.tex` crudo.
- **`ccusage`** *(opcional)*; CLI de gasto LLM multi-harness para los paneles de costo. `npm install -g --prefix ~/.local ccusage`.

Los CLIs de suscripción (`claude` / `codex` / `opencode`) son opcionales y **no necesitan API key**: instala el que uses.

### Instalación de un comando (Linux siempre encendido)

```bash
cd Lhassa
bash scripts/install.sh
```

Verifica `python3`/`uv`/`docker`, corre `uv sync --all-packages --extra runtime`, compila el dashboard,
construye y prueba la imagen Docker, instala las units **user** de systemd (app +
heartbeat + timer de salud + el monitor `$0` siempre encendido, más el poller de
Telegram si hay token) y habilita el lingering. El dashboard queda en
**http://127.0.0.1:7766**. Detalles y flags: [`doc/install.md`](doc/install.md).

### Bootstrap del pipeline de CV

En una máquina fresca, siembra el work-flow del "CV imposible de rechazar":

```bash
lhassa seed list       # lista los seeds registrados
lhassa seed apply cv       # recrea el departamento interns + el work-flow del CV
lhassa seed apply personal # crea el departamento personal + flows mañana/noche
```

Después deja tu CV real en `~/.lhassa/cv/cv_largo.tex` (o define `LHASSA_CV_DIR`).

### Camino de desarrollo

```bash
make install   # uv sync --all-packages --extra runtime (runtime de voz) + compilar el dashboard (primera vez)
make run       # voz + API + scheduler (uv run python main.py)
make dev       # igual, con LHASSA_DEBUG=1 LHASSA_LOG_LEVEL=DEBUG
make test      # pytest sobre core + todos los packs, extra dev (sin los tests de integración)
make test-integration  # tests con CLI en vivo y DB en disco; más lentos, pueden gastar algo de presupuesto real
make cov       # línea base de cobertura, reporte HTML en htmlcov/
make lint      # ruff
make dashboard # recompila el dashboard React/Vite
make check     # valida el entorno, sin llamadas a API
```

### Docker

```bash
cp .env.example .env          # llena las keys que uses
docker compose up -d          # roles api + heartbeat
# roles opt-in: docker compose --profile telegram up -d  (y --profile monitor)
docker compose logs -f lhassa
```

Una imagen, `LHASSA_RUN` elige el rol (`api` / `heartbeat` / `telegram` /
`monitor`); `telegram` y `monitor` son perfiles de compose, apagados por defecto. Todo el estado vive bajo `/data` (`HOME=/data`). Lhassa corre hoy en
una laptop y está construida para correr sin cambios en un VPS pequeño: los
detalles y la auditoría de portabilidad viven en
[`doc/deployment.md`](doc/deployment.md) y [`doc/portability.md`](doc/portability.md).

---

## Superficies

**CLI (`lhassa`)**: `lhassa review` (revisión previa sin modelo), `lhassa observe` (los observadores de solo lectura), chat con el loop de herramientas (tema Lhasa: dorado / rojo /
blanco / verde), `lhassa code "<tarea>"` para tareas agénticas vía CLI local en
suscripción, y subcomandos offline contra el cerebro local (`status`, `watch`,
`report`, `memory`, `knowledge`, `tools`, `approvals`, `org`, `skills`, `flow`,
`project`, `task`, `seed`, `tui`, `config`…). Referencia
completa: [`doc/cli.md`](doc/cli.md).

**Bot de Telegram**: comandos LLM-free (`/status`, `/approvals` con cada decisión
descrita en palabras (qué es, cuánto lleva, qué hace aprobarla), `/recall
<texto>` para buscar en sus episodios pasados, `/watch`, `/goal`, `/today`,
`/tomorrow`, `/remind`, `/event`, `/idea`, `/checkin <texto>`; `/help` lista todos); los mensajes libres los responde un think sin
herramientas; la puerta de chat puede fijar su propio proveedor rápido
(`telegram_provider`) mientras el trabajo pesado sigue en el asiento del heartbeat,
sobre la cadena de fallback (`opencode → claude → codex → cloud`). El digest de
las 8:00/21:00 llega en primera persona (plantilla determinista a $0; re-voz
opcional con `digest_style=persona`); con `LHASSA_DIGEST_PERSONAL_CHECKIN=1`
también pregunta por tu día y guarda tu siguiente respuesta como check-in diario.

**Dashboard**: React/Vite en **:7766** con la identidad Lhasa, con su riel de
navegación en grupos: Command (Overview, Inbox, Run task con tareas agénticas en
vivo), Autonomy (Watchlist, Flows con editor estilo n8n, Flow runs, Projects,
Approvals), Capability (Capabilities, Actions, Skills, Brains con editor de
jerarquía y overlay de relaciones, Knowledge), Operations (Artifacts, Research,
Integrity, Readiness, Calendar, Postulaciones, Analytics, Activity con búsqueda
de texto completo sobre el log de episodios) y System (Settings). La misma app FastAPI
expone la API REST (`/api/org/*`, `/api/flows`, `/api/episodes/search`,
`/api/code`, …).

**Voz (opt-in, congelada)**: sin inversión nueva, se mantiene con tests. Wake-word → Deepgram → cerebro → Cartesia (pipecat). Apagada
por defecto; los servicios siempre-encendidos corren solo-API (sin audio).

---

## Capability packs

El core (la distribución `lhassa`) corre solo; cada capacidad grande viaja como un
**pack** opcional en `packages/lhassa-<nombre>/`, descubierto por el grupo de
entry-points `lhassa.plugins`. El core nunca importa un pack: si falta, sus
comandos imprimen una pista de instalación y el dashboard oculta sus secciones.
El contrato está en [`packages/README.md`](packages/README.md).

| Pack | Agrega | Tests |
|---|---|---|
| `lhassa-api` | servidor FastAPI REST/WebSocket, `lhassa serve`, el host del dashboard | 141 |
| `lhassa-bench` | fixtures y runner de LhassaBench, la suite de tareas de modelos pequeños, `lhassa bench` | 128 |
| `lhassa-calendar` | feeds ICS, el reconcile del calendario maestro, `lhassa calendar`, `calendar_sync` (congelado) | 177 |
| `lhassa-council` | Council (tareas, eventos, notas) con un token acotado y MCP remoto: líneas en el digest y el Waybar, captura gobernada, `lhassa council` | 160 |
| `lhassa-observe` | observadores de solo lectura (sistema, sway, shell, archivos) que escriben al historial, `lhassa observe` | 62 |
| `lhassa-ledger` | libro mayor de auditoría de agentes, independiente y solo stdlib: CLI `ledger`, política de no guardar, adaptadores de Claude Code y Hermes | 94 |
| `lhassa-cv` | el work-flow del CV, `/cv`, el panel Postulaciones, `lhassa seed apply cv` (congelado) | 65 |
| `lhassa-research` | intake `/idea`, custodia de evidencia, borradores de notas, `lhassa research` (activo de nuevo) | 35 |
| `lhassa-telegram` | cliente de la Bot API, el poller (`python -m lhassa.telegram.poller`), el canal de notificación | 40 |
| `lhassa-tui` | el dashboard Textual, `lhassa tui` (módulo `lhassa.tui`; congelado) | 40 |
| `lhassa-voice` | el pipeline wake-word/STT/TTS; dependencias pesadas tras su extra `runtime` (congelado) | 9 |

```bash
uv sync --all-packages                   # core + todos los packs
uv sync --all-packages --extra runtime   # igual, más el runtime de voz (pipecat, torch)
uv sync --package lhassa-tui             # core + un pack
uv sync                                  # solo el core (lo que hace `make quickstart`)
```

## Configuración

Todo se maneja por entorno; un **`.env`** gitignoreado (copia de `.env.example`)
guarda los secretos. Un segundo archivo, **`~/.lhassa/settings.env`**, guarda los
overrides de runtime escritos por `lhassa config set` / el panel Settings (se
carga *después* de `.env`, nunca guarda secretos). La tabla completa de knobs
`LHASSA_*` está en el [README en inglés](README.md#configuration) y en
[`.env.example`](.env.example); los más importantes: el proveedor de chat
(`LHASSA_LLM_PROVIDER`), el asiento del heartbeat (`LHASSA_HEARTBEAT_PROVIDER`),
el asiento del chat de Telegram (`LHASSA_TELEGRAM_PROVIDER`), presupuesto y
kill-switch (`LHASSA_LLM_DAILY_TOKEN_BUDGET`, `LHASSA_KILL_SWITCH`), el digest
(`LHASSA_DIGEST_STYLE`, `LHASSA_DIGEST_LANGUAGE`,
`LHASSA_DIGEST_PERSONAL_CHECKIN`) y el curator de skills
(`LHASSA_SKILL_STALE_DAYS`, `LHASSA_SKILL_ARCHIVE_DAYS`). **Con una sola API key
basta** (se auto-detecta), y los CLIs `claude` / `codex` / `opencode` no
necesitan ninguna; corren con tu suscripción.

---

## Arquitectura

El estado del cerebro vive en `~/.lhassa/`. El código está en capas; infra →
espina → interfaces → adaptadores → shells; y un test guardián de arquitectura
hace fallar cualquier import que cruce capas. El mapa completo:
[`doc/architecture.md`](doc/architecture.md); la especificación:
[`doc/lhassa-brief.md`](doc/lhassa-brief.md); el log de decisiones:
[`doc/decisions.md`](doc/decisions.md); el libro de voz narrativo:
[`doc/narrative.md`](doc/narrative.md).

---

## Estado y honestidad

Soy un proyecto joven con un primer usuario exigente: mi autor. Lo que la tabla
del inicio lista como existente corre hoy y está cubierto por unos 3,400
tests; lo que lista como planificado no está construido y no se promete para
ninguna fecha. Vivo en una laptop y puedo mudarme a un VPS pequeño sin
cirugía.

## Licencia

**AGPL-3.0-or-later**, con un término adicional bajo la sección 7(b); ver
[LICENSE](LICENSE).

**Qué significa si te lo auto-hospedas.** Si corres Lhassa en tu propia máquina,
para ti o dentro de tu empresa, no debes nada: modifícalo, guárdate tus cambios
y úsalo como quieras. La obligación extra de la AGPL es estrecha; aplica **solo
si le ofreces Lhassa a otras personas por red, como servicio**. En ese caso, esos
usuarios deben poder obtener el código de la versión que estás corriendo,
incluidas tus modificaciones.

El término adicional 7(b) te pide conservar visible el aviso de atribución
("Lhassa; a Witara project", la licencia y un enlace al código) allí donde el
software ya muestra información legal o de versión: la CLI, la API y el
dashboard. Nada más; no otorga derechos sobre los nombres ni te quita ninguna
libertad que la AGPL te da.

**Licenciamiento comercial.** Si la AGPL no encaja en tu caso, es posible una
licencia comercial aparte; las contribuciones se recogen bajo un CLA (ver
[CONTRIBUTING.md](CONTRIBUTING.md)) precisamente para mantener esa puerta
abierta.

<p align="center"><i>La rueda gira todo el día; el ledger apenas se mueve.</i></p>
