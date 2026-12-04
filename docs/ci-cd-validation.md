# Validación y evidencia de la solución

## Qué está demostrado

Esta guía reúne los resultados que sostienen el estado de Tero. Distingue
aplicación real en AWS, validaciones
de imágenes y pruebas locales del código de automatización. Los resultados
corresponden a sus versiones y contexto; no son una garantía sobre una release
futura ni sobre checks remotos todavía no ejecutados.

| Objetivo | Evidencia disponible | Alcance pendiente |
| --- | --- | --- |
| Imágenes optimizadas y publicadas | Seis imágenes de aplicación por digest; la release publicada alimentó el despliegue manual. | Reescanear futuras releases con la base de CVEs vigente. |
| Tres ambientes ECS | Recursos y aplicación creados y actualizados mediante CI/CD en Dev, Test y Prod. | Disponibilidad continua, alta disponibilidad y escalado independiente. |
| Funcionamiento de Tero | Ocho contenedores saludables, cinco rutas HTTP y compra completa por ambiente. | Recorrido visual de navegador y E2E de gestión de Admin en la nube. |
| Conservación de datos | La misma orden se recuperó después de apagar/encender cada EC2. | Backup/restauración, pérdida de volumen y prueba independiente de Redis. |
| Cierre operativo | Los tres jobs completaron el apagado de sus EC2 tras validar la release. | Comprobar otra vez al renovar Academy, que puede reiniciarlos. |
| CD hacia ECS | CI, publicación y promoción Dev → Test → aprobación → Prod aprobadas en Actions. Rollback manual Test :3 → :2 → :3 verificado en revisión, salud y restauración. | Compra/smoke durante el rollback, plan posterior sin drift y recuperación de backups. |

La arquitectura y sus decisiones están en [AWS Academy](aws-academy.md) y
[ECS](ecs.md); los gates y la operación del pipeline están en [CI/CD](ci-cd.md).

## Protección de la rama principal

El 03/12/2026 se verificó por API el ruleset
[`Main-protection`](https://github.com/PablodeMelo1/Tero/rules/28688612), activo
sobre `refs/heads/main`, y GitHub devolvió `protected=true` para esa rama.
Exige PR, resolución de conversaciones, **Required CI gate** de GitHub Actions
(`integration_id=15368`) y rama actualizada. No tiene actores con bypass y
bloquea borrado, force push y creación de la referencia. Esta última restricción
no impide trabajar con la rama existente ni crear ramas de trabajo con otro nombre.

La [evidencia JSON](evidence/main-protection-validation-2026-12-03.json) conserva
las respuestas relevantes y la identidad del check. El check ya existe y aprobó
en el commit `6029368`; ese resultado es anterior al ruleset. La validación
comprueba su configuración y alcance, sin intentar un push directo ni un merge
rechazado. La próxima PR servirá para observar el control en su uso normal.

Las aprobaciones requeridas quedaron en **0 de forma provisional** por trabajo
individual. La exigencia docente de revisión ajena continúa abierta; este
resultado no acredita colaboración ni una excepción concedida. El asistente
solo consultó la configuración; el usuario creó el ruleset desde GitHub.

## Seguridad de la configuración local

`docker-compose.yml` recibe `DB_PASSWORD`, `ADMIN_USERNAME`, `ADMIN_PASSWORD` y
`ADMIN_JWT_SECRET` mediante interpolación obligatoria `${VARIABLE:?mensaje}`.
No conserva contraseñas ni secreto JWT predeterminados. La contraseña de DB se
comparte por inyección con PostgreSQL, Catalog, Carts, Orders y Admin; el panel
recibe su contraseña y clave de firma por separado. `.env.example` y los tres
ejemplos de `deploy/` dejan los secretos vacíos, por lo que copiar una plantilla
sin completarla no permite arrancar con una credencial compartida.

Las variables pueden provenir de `.env` privado o del entorno, como explica
[Docker Compose](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/).
El archivo `.env` está excluido de Git, no se copia a las imágenes y debe tener
permisos restringidos. Esta configuración inyecta valores en el entorno de los
contenedores; no impide que el administrador de Docker los inspeccione. En
AWS se conserva el mecanismo de Parameter Store, sin rotación ni cambio de
infraestructura por esta corrección local.

PostgreSQL y Redis se alcanzan por nombre desde la red Compose, sin `ports` del
host. Los únicos puertos publicados son UI 8080 y Admin 8081, ligados a
`127.0.0.1`. Se conserva `db-data` y el SQL de inicialización se monta en solo
lectura. Una contraseña distinta en `.env` no modifica el usuario guardado en
una DB inicializada: conservar el valor correspondiente al volumen o efectuar
una rotación coordinada, sin borrar datos como parte de esta corrección.

Admin también exige `DB_PASSWORD`, `ADMIN_PASSWORD` y `ADMIN_JWT_SECRET` al cargar
la aplicación. Rechaza ausencia, cadena vacía o solo espacios antes de escuchar
HTTP, e informa el nombre de la variable faltante sin imprimir los valores.
Las pruebas de autenticación reciben credenciales aleatorias propias.

| Comprobación local del 02/12/2026 | Resultado y alcance |
| --- | --- |
| `tests/test_local_compose.py` | Cuatro pruebas aprobadas con el parser real de Docker Compose 5.8.1, sin daemon. Cubren variables obligatorias, plantilla vacía, inyección y puertos limitados a loopback. |
| Compilación Admin | `npm run build` aprobado. |
| Configuración y observabilidad Admin | `node --test test/config.test.cjs test/observability.test.cjs` aprobado. Se verifica rechazo de cada secreto ausente/vacío/en blanco y carga con valores externos, sin conectar a DB ni abrir HTTP. |
| Suite Python de automatización | 141 pruebas ejecutadas: 140 aprobadas y una con `PermissionError` al abrir un socket en `test_deploy.py`. Las operaciones AWS de esas pruebas son simuladas. |
| Suite completa Admin | `npm test` no completa autenticación: `listen EPERM` al intentar abrir `127.0.0.1` en el sandbox. Las pruebas se conservan para CI, sin omitirlas ni cambiar sus aserciones. |
| Integración de contenedores | No ejecutada en el sandbox por falta de acceso al daemon. El arranque y las pruebas posteriores desde la terminal del usuario se documentan debajo; no se atribuyen al parser. |

La [comprobación local del 03/12](evidence/local-compose-validation-2026-12-03.json)
confirma de nuevo las cuatro pruebas del parser y un modelo válido de ocho
servicios usando un `.env` privado, ignorado por Git y con permisos `0600`.
Los únicos puertos publicados son UI/Admin en loopback. El proyecto
`tero-local-validacion` utiliza su propio volumen para probar el arranque sin
reutilizar la DB de otro proyecto Compose. El
[README](../README.md#comprobar-el-arranque-local-seguro) contiene arranque,
smoke, compra y detención de ese proyecto.

El cliente Docker 29.10.1 y Compose 5.8.1 están disponibles, pero el entorno del
asistente recibe `permission denied` al conectar a `/var/run/docker.sock`.
El usuario ejecutó el arranque y compartió la salida: seis imágenes construidas,
red y volumen propios creados, ocho contenedores en ejecución, siete con estado
`healthy` y Redis en ejecución sin healthcheck de contenedor. `ps` confirma
UI/Admin en `127.0.0.1:8080/8081` y DB/Redis sin puertos del host publicados.
Esta evidencia proviene de su terminal; el asistente tampoco puede abrir sockets
HTTP locales. El usuario también ejecutó los scripts: smoke aprobó UI, Admin y
las rutas de los cuatro backends; E2E aprobó catálogo → carrito → checkout →
orden persistida. El usuario confirmó también login en Admin, listado de
productos, consulta de la orden recién creada y cierre de sesión. Esta
comprobación manual completa el recorrido local previsto; no acredita todo el
CRUD de Admin ni su E2E en AWS. El usuario confirmó después la detención con
`compose down` sin `-v`; no aportó otra salida de `ps` ni se hizo una consulta
directa desde el asistente. Se solicitó conservar el volumen, sin comprobar una
nueva lectura de sus datos tras reiniciar. El `.env` no se incorpora a la
evidencia ni al repositorio.

La PR [#31](https://github.com/PablodeMelo1/Tero/pull/31), commit `cb45d0a`,
agregó comprobación remota en la
[ejecución 47018466094](https://github.com/PablodeMelo1/Tero/actions/runs/47018466094):
**9 pruebas Admin**, **141 pruebas Python de automatización** y **4 pruebas
Cart** aprobadas, además de las suites UI/Checkout/Catalog/Orders. También
aprobaron SonarCloud y la política de calidad, SAST, secretos, dependencias,
Checkov y Terraform. Las restricciones locales de sockets no se reprodujeron
en esas suites del runner.

El escaneo de imágenes bloqueó UI, Admin, Checkout y Cart por
`CVE-2026-140044` en `busybox`, `busybox-binsh` y `ssl_client`: instalados
`1.37.0-r30`, corregidos en `1.37.0-r31`. Son tres registros del mismo CVE por
imagen, no tres vulnerabilidades distintas. Catalog y Orders aprobaron su
escaneo. El gate final falló e integración, publicación y despliegues quedaron
omitidos; esa ejecución no acredita una compra E2E de esta corrección.

Los cuatro Dockerfiles Alpine exigen `busybox`, `busybox-binsh` y `ssl_client`
con mínimo `1.37.0-r31`, conservando los mínimos de OpenSSL y Kerberos y la
política de bloqueo HIGH/CRITICAL. La corrección `89ccf0f` aprobó la
[ejecución de PR 47019866850](https://github.com/PablodeMelo1/Tero/actions/runs/47019866850),
incluidos seis builds/escaneos, integración y compra E2E.

La PR #31 se integró como `60293687289c4f2a0607a909af00feb72df5d0d8`. La
[promoción 47021649681, intento 2](https://github.com/PablodeMelo1/Tero/actions/runs/47021649681/attempts/2)
terminó success con 23 jobs aprobados, luego de renovar las credenciales
temporales de Academy. Prod recibió aprobación de `PablodeMelo1`.

| Ambiente | ECS | Evidencia de aplicación | Cierre |
| --- | --- | --- | --- |
| Dev | `tero-dev:4` | 8 contenedores RUNNING/HEALTHY, rollout COMPLETED y smoke aprobado | EC2 stopped |
| Test | `tero-test:4` | Mismos controles, compra E2E y gate ZAP aprobados | EC2 stopped |
| Prod | `tero-prod:4` | 8 contenedores RUNNING/HEALTHY, rollout COMPLETED y smoke aprobado | EC2 stopped |

Se verificaron los ZIP originales de release y de cada ambiente: SHA-256 contra
GitHub, CRC y contenido de `deployment.json`, `ecs-service.json`, `shutdown.json`,
smoke y seis reportes Trivy por ambiente. Los 18 escaneos coinciden con los
digests promovidos y contienen cero HIGH/CRITICAL. ZAP registra cero tipos de
alerta alta; mantiene cuatro medios/dos bajos en UI y tres medios/dos bajos en
Admin. La compra de Test completó catálogo, carrito, checkout y orden persistida.
Los planes cambiaron solo servicio y definición de tarea ECS. La salud y el
apagado corresponden al momento del job, sin una nueva prueba de alarmas.

El [snapshot de la release](evidence/release-validation-2026-12-03.json) conserva
commit, aprobación, metadatos/hashes de artefactos y reportes de los tres ambientes.
Los originales quedan archivados fuera del repositorio, en
`evidencias/despliegue/2026-12-03/` del workspace del obligatorio. GitHub conserva
los artefactos `release`, `deployment-dev`, `deployment-test` y `deployment-prod`
en la ejecución enlazada. No se comprobó rotación de credenciales históricas;
el Compose de desarrollo pasó el parser y el usuario confirmó su arranque
local, smoke, compra E2E y login/consulta/logout manuales de Admin. El usuario
también confirmó la detención de esta instancia.
La aprobación de Prod tampoco equivale a revisión ajena de la PR.

## Release y recursos comprobados

La release común del despliegue manual es
`adfd525eb1d814667f527568d9f251f09a4407f5`, publicada en Docker Hub bajo
`pablodmelo/tero-SERVICIO` y fijada mediante seis digests. Como referencia de
publicación se conserva el [run 45422385561](https://github.com/PablodeMelo1/Tero/actions/runs/45422385561)
y su [artefacto release](https://github.com/PablodeMelo1/Tero/actions/runs/45422385561/artifacts/14936605793).
El despliegue SSH de aquel flujo no valida el CD ECS nuevo; los ambientes se
aplicaron y comprobaron manualmente mediante Terraform y Session Manager.

Las consultas del estado S3 confirmaron cifrado AES256 y versionado de Dev.
La preparación del bucket también confirmó bloqueo de acceso público y
configuración de cifrado y versionado. Los outputs identificaron las tres redes,
EC2 y EBS independientes, registrados en la [tabla de infraestructura](aws-academy.md#identidad-de-los-tres-ambientes).

Las revisiones iniciales fueron `tero-dev:1`, `tero-test:1` y `tero-prod:1`. Las
salidas de ECS compartidas mostraron sus ocho contenedores `RUNNING` y `HEALTHY`.
Session Manager permitió acceder a los hosts. Se recibió evidencia explícita de
`/srv/tero` montado en XFS en Dev y Test; la salida equivalente de Prod no fue
compartida, aunque sus pruebas de aplicación y conservación de orden pasaron.
El CD también verificó filesystem XFS y serial del volumen esperado mediante
Run Command en los tres ambientes. Sus jobs aprobaron; los logs detallados del
montaje se conservan en los artefactos de despliegue enlazados más abajo.

## Pruebas funcionales

### Disponibilidad básica y contratos HTTP

Las comprobaciones manuales en cada EC2 devolvieron HTTP 200 para:

| Acceso | Qué demuestra |
| --- | --- |
| UI `/health`, puerto 8080 | El proceso de UI responde. |
| UI `/api/catalog/products` | Se alcanza Catalog por la ruta utilizada por la tienda. |
| UI `/api/carts/ci-smoke/items` | Se alcanza Carts por el proxy de UI. |
| UI `/api/orders` | Se alcanza Orders y su consulta de órdenes. |
| Admin `/health`, puerto 8081 | El proceso de Admin responde. |

El script reutilizable `scripts/smoke.py` agrega verificación de respuestas JSON
y del 404 esperado para un checkout inexistente. La tabla manual de cinco
respuestas no se presenta como ejecución de todas esas aserciones adicionales.
La ruta de checkout sí participa en la prueba de compra completa.

### Compra completa por API

`scripts/e2e.py` representa un cliente ficticio con identificador único. Consulta
un producto, agrega dos unidades al carrito, verifica su contenido, actualiza el
checkout, comprueba subtotal y envío de 15 y confirma la compra. Luego consulta
las órdenes y exige el producto y la cantidad esperados. El carrito temporal se
elimina y la orden se conserva como evidencia sintética.

El recorrido atraviesa UI, Catalog, Carts, Checkout y Orders, con las persistencias
configuradas de PostgreSQL y Redis. Las variantes inline utilizadas en AWS
agregaron la impresión del ID de orden; sus mensajes de éxito e IDs fueron
compartidos para los tres ambientes. No se reemplazó la compra por respuestas
simuladas en esas comprobaciones AWS.

La prueba valida HTTP y contenido de datos. No automatiza botones, formularios,
JavaScript del navegador ni el flujo completo del panel de administración. Las
unitarias de Admin tienen otro alcance y no demuestran por sí solas ese E2E en
el entorno cloud.

### Conservación de la misma orden

| Ambiente | Orden sintética recuperada después de apagar/encender |
| --- | --- |
| Dev | `15e29434-7af3-4ef1-ae78-baef3d080d15` |
| Test | `05215eee-7035-4084-b839-929b4c080da6` |
| Prod | `183448b2-1ad2-466b-ba0d-1707836c3596` |

La consulta posterior recuperó cada ID con cantidad dos, sin crear otra compra.
Esto sostiene que PostgreSQL conservó esa orden y la aplicación volvió a
permitir su lectura en ese ciclo. No demuestra un backup, una restauración de
esquema, protección frente a pérdida del EBS ni persistencia independiente de una
sesión de checkout de Redis. No se midió el tiempo de recuperación ni la capacidad
bajo carga.

## Calidad y seguridad de las imágenes

La validación local de contenedores disponible en
`.cache/container-validation.OszCBO/` conserva `success.json`, siete reportes
Trivy, logs de build, Checkov e integración y un snapshot de entradas. Esa carpeta
está ignorada por Git. Los reportes corresponden al 21/11/2026 y Trivy 0.76.1;
sus resultados no se convierten en un escaneo nuevo por reorganizar esta
documentación.

| Resultado registrado | Evidencia |
| --- | --- |
| Seis imágenes construidas | Logs de build y `success.json` con `images=6`. |
| Cero HIGH/CRITICAL en imágenes | `ui.json`, `admin.json`, `catalog.json`, `cart.json`, `checkout.json` y `orders.json`. |
| Cero HIGH/CRITICAL en dependencias | `dependencies.json`, incluidos los locks Python. |
| Checkov de Dockerfiles aprobado | Log del análisis y `checkov=passed`. |
| Integración y compra aprobadas | `integration.log` y `integration=passed`. |
| Correspondencia con las fuentes | Los 118 hashes de `inputs.json` coinciden con sus archivos al consolidar esta guía. |

Se revisaron los siete JSON y el snapshot existentes: mantienen cero
hallazgos HIGH/CRITICAL y sin diferencias en esas 118 entradas. Ese snapshot no
incluye toda la infraestructura ni el nuevo CD; no prueba que los nuevos checks
Terraform/Checkov de esta rama estén aprobados. Tampoco sustituye un escaneo con
una base de CVEs actualizada ni la ejecución remota sobre el siguiente commit.

Los cambios que explican el resultado son:

| Área | Solución vigente | Motivo |
| --- | --- | --- |
| Go | Builder/toolchain 1.26.11; binarios estáticos y runtime distroless nonroot. | Actualizar biblioteca estándar y reducir paquetes de ejecución. |
| Servicios Node | Alpine y ejecución directa de Node; gestores de paquetes fuera del runtime final. | Reducir herramientas y paquetes innecesarios en producción. |
| Cart | FastAPI 0.137.2, Starlette 1.3.1, Instrumentator 8.1.0; Alpine con mínimo corregido de Kerberos. | Corregir dependencias y paquetes reportados por los escaneos. |
| Dependencias transitivas | Locks regenerados y verificaciones antes de copiar cambios. | Evitar aplicar una actualización incompleta o que conserva hallazgos bloqueantes. |
| Trivy | Opciones separadas para filesystem/image, locks Python explícitos y JSON convertido a tabla. | Analizar dependencias instaladas y conservar visibles los hallazgos y errores. |

La política sigue bloqueando HIGH/CRITICAL, incluidos los hallazgos sin parche.
Las excepciones Checkov son acotadas al diseño descrito en AWS/ECS y no son
excepciones generales a ese gate de vulnerabilidades.

### Hallazgos del análisis de código

Las defensas relevantes para explicar la solución son las listas permitidas de
rutas y métodos en la API GitHub, JSON separado de argumentos, validación del
commit y de referencias inmutables y destinos de escritura de reportes acotados.
La instalación Python usa locks con hashes y `--only-binary=:all:`.
La lectura del manifest de ECS selecciona entre dos ubicaciones fijas del
proyecto (`manifest.json` y `release/manifest.json`), sin abrir rutas arbitrarias
recibidas por CLI. Rechaza enlaces simbólicos de archivo o directorio, rutas
externas y segmentos `..`; una entrada inválida no reemplaza las variables de
la release anterior. La restricción se aplica también al despliegue antes de
consultar AWS.
La generación de variables Terraform se comparte mediante una función entre
CLI y CD. El despliegue utiliza el objeto JSON ya leído y validado y no reenvía
la ruta ni el commit a `subprocess.run` para preparar esa release. Las pruebas
comprueban igualdad de entradas, conservación de otros ambientes y rechazo de
argumentos maliciosos antes de consultar AWS o lanzar comandos.

Las descargas del plugin SSM limitan el protocolo inicial y las redirecciones a
HTTPS mediante `--proto '=https'` y `--proto-redir '=https'`, manteniendo la
comprobación de fingerprint, firma y versión antes de instalarlo. Esas opciones
se documentan en el [manual de curl](https://curl.se/docs/manpage.html#--proto-redir).

Las pruebas de `sonar_gate.py` y `normalize_coverage.py` comprueban que rutas
maliciosas dentro de un reporte se tratan como contenido y no cambian su destino.
Sustentan una propuesta de falso positivo para los hallazgos de path traversal
registrados. La clasificación o cierre definitivo del issue debe comprobarse en
SonarCloud; la prueba local no modifica el servicio remoto ni suprime sus reglas.

La IPv4 pública del host y la retención de tres días son puntos de revisión de
seguridad del diseño, distintos del flujo de lectura del manifest. La IPv4 se
usa para la salida HTTPS sin NAT; los tres ambientes tienen `operator_cidrs=[]`,
no publican DB/Redis ni SSH, y el CD usa túneles SSM. La retención corta limita
logs y costos del laboratorio; no ofrece un historial de auditoría prolongado.
Son decisiones de la etapa Academy, con TLS/exposición final y observabilidad
completa todavía pendientes. Esta justificación no equivale a haber cerrado
los hallazgos en SonarCloud: la decisión debe registrarse en el servicio.
La interfaz actual del proyecto marca **Security Hotspots** como obsoleto y
remite los hallazgos a **Issues**; el porcentaje revisado de la pantalla antigua
no demuestra que el quality gate esté aprobado.

Para conservar estas dos decisiones de la etapa Academy, el revisor debe abrir
los avisos de la PR en **Issues**, confirmar los controles y registrar la
aceptación del riesgo mediante `Open` → `Accept`, con las justificaciones
siguientes. El estado resultante es `Accepted`; no equivale a corregir el código
ni a declarar un falso positivo. Ver la
[gestión de estados de issues](https://docs.sonarsource.com/sonarqube-cloud/managing-your-projects/issues/editing).

- **IPv4 pública:** salida HTTPS a servicios AWS y al registro de imágenes sin
  NAT. Los tres ambientes mantienen el ingreso cerrado (`operator_cidrs=[]`),
  sin SSH ni puertos DB/Redis públicos; operación y CD por SSM.
- **Retención:** tres días de logs operativos para el laboratorio con presupuesto
  limitado. Se acepta perder el historial anterior; auditoría prolongada y
  observabilidad de una operación productiva quedan pendientes.

La revisión debe reevaluarse si se abren puertos o se amplía el alcance del
entorno. Los comentarios `checkov:skip` solo aplican a Checkov y no realizan
esta revisión en SonarCloud.

## Validación local del nuevo CD ECS

| Comprobación | Último resultado disponible |
| --- | --- |
| Pruebas `test_ecs_deployment.py` | 22 aprobadas con mocks y archivos temporales. |
| Suite Python completa | 129 ejecutadas: 128 aprobadas y una prueba previa de Compose con `PermissionError` al abrir un socket HTTP local. Incluye las 16 pruebas nuevas de observabilidad. |
| Preparación compartida de release | CLI y CD generan las mismas variables; entradas inválidas no reemplazan la release previa ni consultan AWS o ejecutan procesos. |
| Restricción del manifest | Cinco pruebas aprobadas: ubicaciones permitidas, traversal, rutas externas, symlinks y conservación de la release previa. |
| Instalador SSM | Tres pruebas con herramientas simuladas: HTTPS obligatorio y rechazo de firma o fingerprint incorrectos antes de instalar, con limpieza de temporales. |
| Cobertura de scripts | El reporte de CI y el gate de código nuevo en SonarCloud aprobaron para el commit promovido. |
| Tres workflows YAML | Parseados; acciones por SHA y sintaxis Bash de sus pasos correctas. |
| Scripts y comandos | AST/compilación Python, sintaxis Bash y revisión de espacios correctas. |
| Clave pública del plugin | Fingerprint comprobado: `7959637124CE093AD501D47A2C4D4AFF6F6757EE`. |

Las pruebas nuevas verifican el rechazo de cuenta, ambiente, host o disco
incorrectos; cambios de infraestructura fuera del CD; imágenes y rutas de datos
inesperadas; servicio estable sobre otra revisión por rollback; y comprobación
del montaje sin formateo. También cubren timeouts y consistencia eventual de
SSM, cierre de procesos de túnel, E2E/DAST solo en Test, retención del marcador
ante fallos y bloqueo cuando no se completa el apagado.

La prueba de Compose que requiere socket continúa en CI y no se omitió ni
modificó para ocultar el error. En esta revisión del CD no había Terraform,
Docker accesible, `actionlint` ni `coverage.py` utilizables para completar esos
checks locales. El diagnóstico de `trace` no reemplaza el reporte de cobertura
que genera CI. El paquete firmado del plugin aún no se descargó ni instaló en
este entorno; el código exige firma y versión válidas antes de usarlo.

Los mocks comprueban lógica y manejo de fallos, no permisos de Academy, tráfico
por túneles, lectura real del montaje, consumo de crédito ni apagado de EC2.

## Promoción automática comprobada y límites

La [PR #27](https://github.com/PablodeMelo1/Tero/pull/27) aprobó la
[ejecución 46560590325](https://github.com/PablodeMelo1/Tero/actions/runs/46560590325)
sobre `e8d2c259340dc7e4ae1be8db86ecedbaa1b96473`. Pasaron tests de servicios y
scripts, Terraform, Checkov, SonarCloud, seguridad, construcción y escaneo de
las seis imágenes, integración, compra E2E y **Required CI gate**. Incluye la
prueba con socket que el sandbox local no pudo ejecutar.

El código ya está integrado en `main`. La
[ejecución 46563935070](https://github.com/PablodeMelo1/Tero/actions/runs/46563935070),
commit `5c1348ad7815488041efd109064aeb505dcad4e6`, terminó **success** en su
intento 2: controles de CI, publicación en Docker Hub y los tres despliegues.
Los logs de cada ambiente confirman esa misma release validada en ECS y
`Host detenido` al terminar. GitHub registra aprobación de `PablodeMelo1` para
el Environment `prod`; el usuario también confirmó su intervención. Esto
demuestra la aprobación del despliegue, sin afirmar una revisión de PR por otra
persona.

| Ambiente | Validación exigida por el job aprobado | Evidencia de despliegue |
| --- | --- | --- |
| Dev | Cuenta/estado, plan acotado, montaje, revisión/digests, ocho contenedores sanos, smoke y apagado. | [Job Dev](https://github.com/PablodeMelo1/Tero/actions/runs/46563935070/job/142367333797) · [deployment-dev](https://github.com/PablodeMelo1/Tero/actions/runs/46563935070/artifacts/15449265652) |
| Test | Las mismas validaciones, compra E2E y gates ZAP de UI/Admin antes del apagado. | [Job Test](https://github.com/PablodeMelo1/Tero/actions/runs/46563935070/job/142368269872) · [deployment-test](https://github.com/PablodeMelo1/Tero/actions/runs/46563935070/artifacts/15448522230) |
| Prod | Aprobación humana, verificaciones del despliegue, smoke y apagado. | [Job Prod](https://github.com/PablodeMelo1/Tero/actions/runs/46563935070/job/142369816843) · [deployment-prod](https://github.com/PablodeMelo1/Tero/actions/runs/46563935070/artifacts/15449460754) |

El [manifest de la release](https://github.com/PablodeMelo1/Tero/actions/runs/46563935070/artifacts/15446438599)
vincula commit y seis digests. Cada artefacto de ambiente contiene los reportes
del flujo: `deployment.json`, `shutdown.json`, logs Terraform, montaje y pruebas;
Test agrega E2E y ZAP. Se verificaron los estados de jobs, sus logs de ejecución,
la aprobación y los metadatos de artefactos. Los ZIP no se descomprimieron en
esta revisión, por lo que no se transcriben nuevas revisiones ECS, IDs de órdenes
ni resultados numéricos de los reportes internos.

Las restricciones de los tres Environments aprobaron la consulta de reglas
reales. También aprobaron la instalación firmada del plugin SSM y las operaciones
de Run Command y port forwarding con Academy. El resultado describe esa sesión
y release, no garantiza permisos futuros ni el saldo disponible del laboratorio.
El apagado comprobado pertenece al cierre de cada job; renovar Academy o una
operación posterior puede volver a encender las instancias. Se conservaron los
discos, que continúan facturándose.

Un fallo E2E/DAST o de apagado debe bloquear la promoción. La revocación de
Academy puede impedir cleanup; la [guía CI/CD](ci-cd.md#encendido-apagado-y-tratamiento-de-fallos)
explica la intervención necesaria. El workflow manual de rollback está postergado.
El ensayo manual posterior de Test `:3 → :2 → :3` sí comprobó cambio real,
salud y restauración; sus límites se conservan en la
[evidencia de rollback](evidence/rollback-test-validation-2026-12-02.json).

Esta promoción anterior no demuestra la
[observabilidad y componente serverless](observability.md) incorporados después.
Su despliegue y ensayo de métricas/logs y alarmas/Lambda sí se comprobaron en
Prod, como registra la sección siguiente. TLS/exposición final,
backups/restauración y otras evidencias del obligatorio conservan sus pendientes.

## CI de observabilidad y serverless

La [PR #28](https://github.com/PablodeMelo1/Tero/pull/28) aprobó la
[ejecución 46731189202](https://github.com/PablodeMelo1/Tero/actions/runs/46731189202)
en su primer intento, sobre `36b96a823d4f8c4c88195ef800f39fc29e5e4927`.
La consulta de GitHub confirmó `success` y estos resultados:

| Control | Resultado comprobado en Actions |
| --- | --- |
| Servicios y automatización | Suites de los seis servicios y scripts aprobadas, incluido el módulo Go compartido y las pruebas que requieren sockets. |
| Terraform | Formato, inicialización, validación de esquema y pruebas de infraestructura con mocks aprobadas. No se aplicaron recursos. |
| Calidad y seguridad | SonarCloud, Semgrep, Gitleaks, Trivy de dependencias y Checkov aprobados. |
| Contenedores | Seis imágenes construidas y sus seis escaneos aprobados. |
| Integración | Integración y compra E2E aprobadas con los contenedores del commit. |
| Gates | `Source checks gate` y `Required CI gate` aprobados. |

Los metadatos de artefactos vinculan esta ejecución con los reportes de
[calidad](https://github.com/PablodeMelo1/Tero/actions/runs/46731189202/artifacts/15533073679),
[seguridad de código y dependencias](https://github.com/PablodeMelo1/Tero/actions/runs/46731189202/artifacts/15534345208),
[infraestructura](https://github.com/PablodeMelo1/Tero/actions/runs/46731189202/artifacts/15532358274)
e [integración](https://github.com/PablodeMelo1/Tero/actions/runs/46731189202/artifacts/15533591777),
además de cobertura, seis imágenes y seis reportes de escaneo. No se abrieron
los ZIP en esta comprobación; no se atribuyen valores numéricos nuevos a sus
reportes internos.

En esa ejecución de PR, la publicación Docker Hub y los tres despliegues figuran
`skipped`, como corresponde. Las PR #28 y #29 se integraron después en `main`.
La [ejecución 46774385515](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515),
commit `ca8c0af34fed718cede2654d7ac1977ac65e9524`, terminó **success** en su
primer intento: los 23 jobs aprobaron CI, calidad, seguridad, construcción y
escaneo de seis imágenes, integración, publicación y promoción completa.
Esta release acreditó la promoción corregida de las imágenes instrumentadas,
tras el fallo de `46750870259`. La promoción más reciente comprobada corresponde
a `6029368`, cuyo snapshot se enlaza en Seguridad de la configuración local.

La espera corregida consulta hasta que la revisión alcance `COMPLETED`, en
lugar de rechazar inmediatamente un estado `IN_PROGRESS` que puede dejar pasar
`services-stable`. Los logs de Test y Prod registran la espera y luego la
validación de la release. Los tres ambientes terminaron con `Host detenido`.
Las pruebas locales de la corrección habían aprobado 26 casos de despliegue,
25 de definición/preparación de aplicación y 11 de políticas de promoción;
esta ejecución agrega evidencia real de AWS para la espera y el flujo completo.

| Ambiente | Evidencia de la release instrumentada |
| --- | --- |
| Dev | [Job aprobado](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515/job/143098632281) · [deployment-dev](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515/artifacts/15554841251). Validación ECS, smoke y apagado. |
| Test | [Job aprobado](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515/job/143101372942) · [deployment-test](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515/artifacts/15555172483). Validación ECS, smoke, compra E2E, DAST y apagado. |
| Prod | [Job aprobado](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515/job/143104252327) · [deployment-prod](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515/artifacts/15554009260). Validación ECS, smoke y apagado. |

El [artefacto release](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515/artifacts/15553008479)
vincula el commit y sus seis digests. Se consultaron los metadatos de ejecución,
jobs y artefactos, además de los logs de publicación y de los tres despliegues.
No se descomprimieron los ZIP ni se atribuyen resultados numéricos nuevos a sus
reportes internos. La promoción de las imágenes no demuestra por sí sola los
logs JSON de los seis servicios en CloudWatch ni el circuito de alarmas.

El usuario compartió la aplicación del plan revisado de Prod:
`13 added, 0 changed, 0 destroyed`. La lista previa de cambios incluía únicamente
creaciones en `module.observability[0]`. Los outputs posteriores confirman
dashboard, dos alarmas, Lambda, SNS y cola de fallos, conservando commit
`ca8c0af34fed718cede2654d7ac1977ac65e9524`, revisión `tero-prod:2`, EC2 y EBS.
Esta evidencia proviene de las salidas CloudShell compartidas; no de una
consulta directa de AWS desde el entorno local.

La activación aplicada se integró en `main` con la PR #30, commit `c41c352`.
Las promociones posteriores conservaron esa configuración y recursos; los
reportes de `6029368` están en el snapshot de release enlazado anteriormente.

El verificador de observabilidad aprobó en CloudShell a las
`2026-12-02T01:07:42.762129+00:00`, con ventana de quince minutos. El reporte
compartido contiene seis puntos de CPU y seis de memoria; la última muestra,
de las 01:06 UTC, indica 13,087852 % de CPU y 18,481062 % de memoria. Se
encontraron registros HTTP JSON de Catalog (1), UI (4), Cart (1), Orders (1),
Checkout (1) y Admin (1). Verificó los ocho paneles definidos, configuración
de ambas alarmas en `OK` y Lambda activa con el rol/runtime previstos. La
generación de tráfico por SSM terminó `Success`; incluyó respuestas 404 y 401
controladas. El reporte se generó como `reports/observability.json` en la copia
temporal CloudShell y se compartió en el chat; sus resultados quedan consolidados
aquí. Esa carpeta temporal se perdió al renovar el entorno; el reporte se generó
de nuevo en la copia persistente al cerrar el ensayo, como se documenta abajo.

El ensayo de entrega partió con ambas alarmas en `OK`; se utilizó
`SetAlarmState` para pasar temporalmente a `ALARM`. El reporte
`reports/alarm-delivery.json`, compartido por el usuario desde la copia
persistente CloudShell, contiene cuatro avisos de Lambda:

| Alarma | Aviso ALARM (UTC, 02/12/2026) | Aviso OK (UTC, 02/12/2026) |
| --- | --- | --- |
| CPU | 02:08:45.065 | 02:10:04.126 |
| Memoria | 02:08:46.094 | 02:09:26.386 |

Los cuatro registros tienen `event=alarm_notification`, identificadores
individuales y `error_type=null`. El handler registra ese evento después de que
SNS acepte la publicación, por lo que la evidencia demuestra invocación,
validación y publicación de avisos de ambas alarmas y su vuelta a `OK`.
No demuestra recepción humana, disparo por saturación ni envío a la cola de fallos.

El ensayo de evaluación posterior aplicó un plan con solo dos modificaciones:
CPU y memoria al 1 %. Los estados compartidos muestran cruce de umbral en tres
de tres muestras, con un mínimo configurado de dos. La restauración también
modificó únicamente las dos alarmas, regresando a 80 % y 85 %:

| Alarma | ALARM por evaluación (UTC, 02/12/2026) | Recuperación OK (UTC, 02/12/2026) | Muestras ALARM / recuperación |
| --- | --- | --- | --- |
| CPU | 02:38:31.708 | 02:45:05.188 | 11,50–12,73 % sobre 1 % / 11,48–12,59 % bajo 80 %. |
| Memoria | 02:37:41.689 | 02:45:16.410 | 18,57–18,60 % sobre 1 % / 18,65–18,81 % bajo 85 %. |

Los cuatro avisos Lambda coinciden con esos timestamps y muestran
`event=alarm_notification`, `error_type=null` e identificadores diferentes.
Esto confirma publicación aceptada por SNS tanto al disparar como al recuperar.
Los motivos de recuperación incluyen puntos reales por debajo del umbral;
no son estados `OK` causados por ausencia de métricas. Se conservan en
`reports/alarm-drill-state.json`, `reports/alarm-recovery-state.json` y
`reports/alarm-drill-delivery.json`, según las salidas compartidas por el usuario.

La prueba valida evaluación sobre métricas reales con sensibilidad temporal,
sin demostrar saturación a los umbrales normales ni rendimiento bajo carga.
El cierre funcional también aprobó smoke por SSM, comando
`c464702d-5e99-494e-a887-a76aff6b61f4`, y el 401 esperado de Admin.
El reporte actualizado de `2026-12-02T02:55:19.261363+00:00`, ya generado en la
copia persistente, confirma catorce puntos de CPU y catorce de memoria.
La última muestra, a las 02:53 UTC, es 11,955456 % y 18,929312 %, respectivamente.
Repite los seis servicios con logs JSON y ambas alarmas en `OK`, con los
umbrales normales verificados. SQS devolvió cero en los tres contadores
aproximados: mensajes disponibles, en vuelo y demorados.

Se conserva la [captura de Prod](evidence/observability-prod-dashboard-2026-12-02.png)
compartida por el usuario. Muestra recursos, alarmas, Lambda, solicitudes, p95
y la tabla filtrada de errores/rechazos, incluidos Admin 401 y Checkout/UI 404.
El [snapshot consolidado](evidence/observability-prod-validation-2026-12-02.json)
preserva las cifras, estados y procedencia; no sustituye a los reportes originales
del cliente. La evidencia es de las salidas y captura compartidas, sin consultas
AWS directas desde el entorno local.

El usuario confirmó que todos los hosts quedaron apagados y que descargó
`tero-observabilidad-evidencias-2026-12-02.zip`, cerrando la sesión de ensayo.
No se compartió una nueva salida JSON ni timestamps del apagado; la procedencia
de esa comprobación es la confirmación del usuario. La activación ya está
integrada y las promociones posteriores aprobaron, según
[la guía operativa](observability.md#comprobación-en-prod-y-evidencia) y el
[snapshot de release](evidence/release-validation-2026-12-03.json).
