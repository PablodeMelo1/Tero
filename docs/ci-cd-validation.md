# Validación y evidencia de la solución

## Qué está demostrado

Esta guía reúne los resultados que sostienen el estado de Tero al consolidar
la documentación el 30/11/2026. Distingue aplicación real en AWS, validaciones
de imágenes y pruebas locales del código de automatización. Los resultados
corresponden a sus versiones y contexto; no son una garantía sobre una release
futura ni sobre checks remotos todavía no ejecutados.

| Objetivo | Evidencia disponible | Alcance pendiente |
| --- | --- | --- |
| Imágenes optimizadas y publicadas | Seis imágenes de aplicación por digest; la release publicada alimentó el despliegue manual. | Reescanear futuras releases con la base de CVEs vigente. |
| Tres ambientes ECS | Recursos y aplicación creados en Dev, Test y Prod; revisión 1 en cada servicio. | Disponibilidad continua, alta disponibilidad y escalado independiente. |
| Funcionamiento de Tero | Ocho contenedores saludables, cinco rutas HTTP y compra completa por ambiente. | Recorrido visual de navegador y E2E de gestión de Admin en la nube. |
| Conservación de datos | La misma orden se recuperó después de apagar/encender cada EC2. | Backup/restauración, pérdida de volumen y prueba independiente de Redis. |
| Cierre operativo | Los tres hosts fueron consultados en estado `stopped`. | Comprobar otra vez al renovar Academy, que puede reiniciarlos. |
| CD hacia ECS | Código publicado en la PR #27; tests de servicios y scripts aprobados en Actions. | Resolver gates de infraestructura y SonarCloud, revisar la PR y ejecutar la promoción completa. |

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

Los servicios aplicados son `tero-dev:1`, `tero-test:1` y `tero-prod:1`. Las
salidas de ECS compartidas mostraron sus ocho contenedores `RUNNING` y `HEALTHY`.
Session Manager permitió acceder a los hosts. Se recibió evidencia explícita de
`/srv/tero` montado en XFS en Dev y Test; la salida equivalente de Prod no fue
compartida, aunque sus pruebas de aplicación y conservación de orden pasaron.
La verificación del serial y filesystem que incorpora el nuevo CD sigue pendiente
de ejecución real.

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
completa todavía pendientes. Esta justificación no equivale a haber marcado
los hotspots como revisados en SonarCloud: esa revisión debe realizarse y
conservarse en el servicio. Ver la distinción de
[hotspots y su revisión](https://docs.sonarsource.com/sonarqube-cloud/managing-your-projects/issues/reviewing-security-hotspots).
Para registrar la decisión sobre estos dos puntos en la etapa Academy, el
revisor puede usar el estado `Safe` después de confirmar esos controles y dejar
las siguientes justificaciones en su historial de revisión:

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
| Suite Python completa | 113 ejecutadas: 112 aprobadas y una prueba previa de Compose con `PermissionError` al abrir un socket HTTP local. |
| Preparación compartida de release | CLI y CD generan las mismas variables; entradas inválidas no reemplazan la release previa ni consultan AWS o ejecutan procesos. |
| Restricción del manifest | Cinco pruebas aprobadas: ubicaciones permitidas, traversal, rutas externas, symlinks y conservación de la release previa. |
| Instalador SSM | Tres pruebas con herramientas simuladas: HTTPS obligatorio y rechazo de firma o fingerprint incorrectos antes de instalar, con limpieza de temporales. |
| Cobertura de scripts | CI genera el reporte y aplica el gate de código nuevo en SonarCloud; pendiente para la preparación compartida actual. |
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

## Qué falta para cerrar la promoción automática

Los GitHub Environments fueron informados como configurados y el código está en
la [PR #27](https://github.com/PablodeMelo1/Tero/pull/27), commit
`2d50434a513b5bdc3f523b3ae0251221268e8c8f`. La
[ejecución 46556462451](https://github.com/PablodeMelo1/Tero/actions/runs/46556462451)
aprobó los tests de los seis servicios, los tests y cobertura de scripts, SAST,
secretos y dependencias. Esto incluye la prueba con socket que no pudo ejecutarse
en el sandbox local. No implica que todos los gates estén aprobados.

Terraform quedó bloqueado en formato, antes de validar esquema o ejecutar sus
tests; Checkov falló y SonarCloud señaló vulnerabilidades nuevas. Las correcciones
locales del manifest, HTTPS y formato requieren otro análisis remoto. El JSON
`checkov-terraform.json` del artefacto `security-infrastructure` informa 32
controles aprobados, nueve omitidos según sus excepciones, cero errores de
parseo y un único fallo: `CKV_AWS_394`, por consultar zonas sin fijar su identidad.
La configuración corregida filtra por `zone-name` para conservar `us-east-1a`
en los tres ambientes, sin añadir una excepción al control. Es el criterio de
la [regla de Checkov](https://github.com/bridgecrewio/checkov/blob/main/checkov/terraform/checks/data/aws/AWSAvailabilityZonesUnfiltered.py);
la nueva ejecución del escáner y el plan contra AWS siguen pendientes.
No se construyeron ni publicaron
imágenes nuevas ni se ejecutaron despliegues en ese run. Los scripts de
validación muestran las diferencias de formato y el JSON de Checkov en el log,
conservando el fallo del comando y los reportes como artefactos.

Quedan resolver esos controles, revisar la PR y promover una release por
Dev → Test → Prod con su aprobación. Se necesita
conservar la evidencia de revisión, digests, resultados funcionales y apagado de
cada ambiente, y comprobar los permisos de Run Command y port forwarding con las
credenciales temporales seleccionadas.

Un fallo E2E/DAST o de apagado debe bloquear la promoción. La revocación de
Academy puede impedir cleanup; la [guía CI/CD](ci-cd.md#encendido-apagado-y-tratamiento-de-fallos)
explica la intervención necesaria. El workflow manual de rollback está postergado
y tampoco se ejercitó un rollback real de ECS.

La observabilidad completa, TLS/exposición final, backups/restauración, componente
serverless y otras evidencias del obligatorio se mantienen como pendientes de
sus objetivos, sin darlos por cumplidos a partir de estos resultados.
