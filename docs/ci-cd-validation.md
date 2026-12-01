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
| CD hacia ECS | CI, publicación y promoción Dev → Test → aprobación → Prod aprobadas en Actions. | Probar rollback y recuperación; completar las mejoras operativas de cada objetivo. |

La arquitectura y sus decisiones están en [AWS Academy](aws-academy.md) y
[ECS](ecs.md); los gates y la operación del pipeline están en [CI/CD](ci-cd.md).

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
explica la intervención necesaria. El workflow manual de rollback está postergado
y tampoco se ejercitó un rollback real de ECS.

La [observabilidad y componente serverless](observability.md) tienen una nueva
implementación con CI aprobado, además de pruebas locales de contratos y privacidad. Su
despliegue, comprobación de métricas/logs y ensayo de alarmas/Lambda en AWS siguen
pendientes: esta promoción anterior no los demuestra. TLS/exposición final,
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
`skipped`, como corresponde. La PR #28 se integró después en `main`.
La [ejecución 46750870259](https://github.com/PablodeMelo1/Tero/actions/runs/46750870259),
commit `b76c7b46b3ae1af988825158f7641a65e6fcf06b`, aprobó CI y la publicación.
Su primer intento falló por `ExpiredToken`; el segundo llegó a AWS y falló en
la comprobación estricta del servicio. El apagado de Dev terminó correctamente;
Test y Prod quedaron omitidos. La consulta de ECS compartida por el usuario
mostró `tero-dev:2` en `IN_PROGRESS`, sin un rollback confirmado.

Se corrigió localmente la espera para consultar hasta que la revisión alcance
`COMPLETED`, en lugar de rechazar inmediatamente el estado `IN_PROGRESS` que
puede dejar pasar `services-stable`. Se conserva `ecs-service.json` para
diagnosticar errores o timeout. Las pruebas simulan tareas pendientes, una tarea
en ejecución con rollout incompleto, finalización, fallo, revisión anterior,
servicio inválido, timeout y credenciales vencidas. Aprobaron localmente las 26
pruebas de `test_ecs_deployment.py`, las 25 de `test_ecs_application.py` y las 11
de `test_pipeline.py`; `git diff --check` no detectó errores. Estas pruebas no
usan AWS. La corrección debe pasar CI y un nuevo despliegue AWS antes de
considerar recuperada la promoción.

El módulo de observabilidad sigue desactivado por defecto y sus métricas,
alarmas y Lambda aún requieren la comprobación real descrita en
[la guía operativa](observability.md#comprobación-en-prod-y-evidencia).
