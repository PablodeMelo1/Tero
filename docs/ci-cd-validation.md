# Validación y evidencia de la solución

## Qué está demostrado

La evidencia corresponde a las versiones y fechas indicadas. Una ejecución
aprobada no garantiza la disponibilidad actual ni el resultado de un nuevo
escaneo.

| Objetivo | Resultado comprobado | Evidencia |
| --- | --- | --- |
| Promoción de aplicación | `67d4797`, 23 jobs aprobados, Dev/Test/Prod y aprobación humana de Prod. | [Release del 04/12](evidence/release-validation-2026-12-04.json). |
| Aplicación en AWS | Revisión `:4`, ocho contenedores sanos, smoke y apagado por ambiente; Test agregó compra E2E y ZAP. | Mismo reporte de release. |
| Persistencia | Recuperación de una misma orden después de apagar/encender cada EC2. | Validación por ambiente descrita debajo. |
| Ejecución local | Arranque, smoke, compra persistida y login/consulta/logout de Admin. | [Validación local](evidence/local-compose-validation-2026-12-03.json). |
| Observabilidad | Dashboard, métricas, logs, disparo/recuperación de alarmas y avisos SNS. | [Ensayo de Prod](evidence/observability-prod-validation-2026-12-02.json). |
| Rollback manual | Test `:3 → :2 → :3`: revisión, salud y restauración. | [Ensayo del 02/12](evidence/rollback-test-validation-2026-12-02.json). |
| Protección de rama | PR, CI obligatorio, rama actualizada y bloqueo de borrado/force push. | [Ruleset](evidence/main-protection-validation-2026-12-03.json). |

## Protección de la rama principal

`Main-protection` está configurado sobre `main`, sin bypass. En la PR #32
se observó el merge bloqueado mientras CI estaba incompleto y habilitado
al aprobar `Required CI gate`.

Las aprobaciones requeridas son cero provisionalmente por trabajo individual.
No hay revisión ajena acreditada en las PR #31 y #32. Sigue pendiente aclarar
ese requisito con el docente; aprobar Prod no sustituye una revisión de código.

## Seguridad de la configuración local

El Compose exige `DB_PASSWORD`, `ADMIN_USERNAME`, `ADMIN_PASSWORD` y
`ADMIN_JWT_SECRET`, sin credenciales de respaldo. La plantilla `.env.example`
deja los secretos vacíos y el archivo privado está excluido de Git.
Admin rechaza contraseñas y secreto JWT ausentes, vacíos o en blanco.

Solo UI/Admin publican puertos, ambos en loopback. PostgreSQL y Redis utilizan
la red interna. Cuatro pruebas del parser verifican variables obligatorias,
consumidores de las credenciales y puertos publicados.

La ejecución local del 03/12 utilizó el proyecto `tero-local-validacion` y su
volumen propio. Se construyeron las seis imágenes y arrancaron ocho contenedores:
siete saludables y Redis en ejecución sin healthcheck de contenedor.
Smoke, compra E2E y login/consulta/logout de Admin se comprobaron desde la
terminal y el navegador del autor. La detención sin eliminar el volumen fue
confirmada por el autor; no se aportó una nueva lectura de la orden tras reiniciar.
El [README](../README.md#comprobar-el-arranque-local-seguro) permite repetirlo.

Retirar credenciales del código vigente no borra su historial. Queda pendiente
identificar cualquier credencial anterior que haya sido real y verificar
su rotación o revocación.

## Release y recursos comprobados

La referencia de despliegue es
`67d4797165254cb56ca57c80c344dd1a96b05f71`,
[run 47241048722, intento 2](https://github.com/PablodeMelo1/Tero/actions/runs/47241048722/attempts/2),
finalizado el 04/12/2026. Se cotejaron los hashes SHA-256 de los cuatro ZIP
originales con GitHub, su integridad CRC y los reportes contenidos.

| Ambiente | Revisión ECS | Salud y despliegue | Pruebas | Cierre |
| --- | --- | --- | --- | --- |
| Dev | `tero-dev:4` | 8 RUNNING/HEALTHY, COMPLETED | Smoke | EC2 stopped |
| Test | `tero-test:4` | 8 RUNNING/HEALTHY, COMPLETED | Smoke, compra E2E y ZAP | EC2 stopped |
| Prod | `tero-prod:4` | 8 RUNNING/HEALTHY, COMPLETED | Smoke y aprobación manual | EC2 stopped |

Los reportes identifican la misma release y sus digests. Los planes registraron
actualización de la definición de tarea sin reemplazar red, host ni disco.
La [guía AWS](aws-academy.md#identidad-de-los-tres-ambientes) identifica los
recursos. Un cambio de commit no implica por sí solo otra revisión ECS.

Los artefactos `release`, `deployment-dev`, `deployment-test` y
`deployment-prod` están en el run, sujetos a retención. El snapshot del
[03/12](evidence/release-validation-2026-12-03.json) corresponde a la promoción
anterior `6029368`; se conserva como antecedente y no como resultado de `67d4797`.

## Pruebas funcionales

### Disponibilidad básica y contratos HTTP

`scripts/smoke.py` comprueba UI, Admin y las rutas de Catalog, Carts, Orders
y Checkout. Verifica disponibilidad básica; no equivale a una compra.

### Compra completa por API

`scripts/e2e.py` consulta productos, agrega artículos al carrito, calcula el
checkout, confirma la compra y recupera la orden persistida. Comprueba
cantidades, subtotal y total, además de las respuestas HTTP.
El cliente de prueba envía los artículos al checkout; no demuestra una
transferencia automática del carrito ni automatiza clics en el navegador.

La compra se ejecuta en el stack temporal de CI y en Test. Las comprobaciones
manuales iniciales también ejercitaron una compra en cada ambiente AWS.
Los reportes de cada ensayo delimitan sus aserciones; una ejecución anterior
no acredita automáticamente las aserciones agregadas después.

### Conservación de la misma orden

En Dev, Test y Prod se recuperó una orden después de apagar y encender el host.
Esto comprueba persistencia en el EBS conservado. No demuestra backup,
restauración, tolerancia a pérdida del volumen ni persistencia independiente
de una sesión Redis.

## Calidad y seguridad de las imágenes

Las suites incluyen lógica de los seis servicios, scripts y Lambda. Parte de
sus dependencias se simula o mantiene en memoria; los tests Terraform usan
providers simulados. La integración agrega PostgreSQL y Redis reales.

La suite vigente de automatización aprobó 135 pruebas locales el 07/12/2026.
Incluye mocks de AWS y validaciones con el parser de Compose; no representa
otro despliegue ni un nuevo escaneo de vulnerabilidades.

SonarCloud exige cobertura nueva ≥80 %, duplicación nueva ≤3 %, cero bugs y
vulnerabilidades nuevos, además del gate remoto. Estos umbrales no describen
la cobertura global ni garantizan ausencia de defectos.

Trivy analiza dependencias e imágenes y bloquea HIGH/CRITICAL, también sin
parche. Los 18 reescaneos de promoción del 04/12 registran cero HIGH/CRITICAL
para los digests evaluados. ZAP aprobó el gate de alertas altas, conservando
cuatro tipos medios y dos bajos en UI, y tres medios y dos bajos en Admin.

### Hallazgos del análisis de código

Se corrigieron dependencias y librerías de las imágenes, incluidos OpenSSL,
Kerberos y BusyBox. La PR #31 fue bloqueada por BusyBox y aprobó después de
actualizar los paquetes y repetir build, escaneo e integración.

Admin, UI y Checkout fijan `cross-spawn` 7.1.1 para corregir
[CVE-2026-137197](https://github.com/moxystudio/node-cross-spawn/security/advisories/GHSA-w3gc-668g-rf8f),
detectada por Trivy en la PR #33. Se actualizaron los tres manifests y locks,
verificando la integridad del paquete y su checksum Yarn. Las compilaciones,
tests de los servicios y el escaneo de dependencias aprobaron en la
[ejecución #31](https://github.com/PablodeMelo1/Tero/actions/runs/50218836046).

La ejecución [#30 de Actions](https://github.com/PablodeMelo1/Tero/actions/runs/50205739510)
detectó tres vulnerabilidades HIGH en dependencias Go, con siete hallazgos
entre Catalog, Orders y Telemetry. Los tres módulos fijan ahora
`golang.org/x/net` v0.64.0 para corregir CVE-2026-97044 y CVE-2026-97047;
Catalog fija además `github.com/klauspost/compress` v1.20.2 para corregir
CVE-2026-116591. Go resolvió también las versiones transitivas necesarias de
`x/crypto`, `x/sys`, `x/text` y `x/sync`, regenerando los `go.sum`.

La biblioteca estándar incluida en los binarios y los paquetes del sistema
operativo requieren un control adicional al de los manifests. La ejecución
#31 aprobó el análisis de código y bloqueó las seis imágenes por estos
componentes. Catalog y Orders se compilan ahora con Go 1.26.12, fijado por
digest y alineado con Actions y los tres `toolchain`: corrige CVE-2026-97044,
CVE-2026-97047, CVE-2026-97048, CVE-2026-97049 y CVE-2026-97053 en `stdlib`.
UI, Admin, Checkout y Cart exigen BusyBox, busybox-binsh y ssl_client desde
1.37.0-r34, que corrige CVE-2026-124747 y CVE-2026-38754. Cart exige además
Kerberos 1.22.4-r0 para CVE-2026-137717 y SQLite 3.54.1-r1 para
CVE-2026-119373, CVE-2026-119374, CVE-2026-119379 y CVE-2026-119586.

La [validación local del 18/12/2026](evidence/image-security-validation-2026-12-18.json)
registra las seis imágenes reconstruidas y los nueve archivos de dependencias
con cero HIGH/CRITICAL en Trivy 0.76.1 y base vigente. Conserva el análisis de
dependencias de desarrollo y el bloqueo de vulnerabilidades sin parche.
Telemetry compiló con Go 1.26.12 y `-mod=readonly`; Catalog y Orders aprobaron
sus tests con `-race` y la cobertura de CI. Checkov aprobó los 18 controles de
Dockerfiles y pasaron los 11 tests de políticas del pipeline. Con esas mismas
imágenes, `scripts/ci-stack.sh` comprobó salud, smoke y compra hasta una orden
persistida usando PostgreSQL y Redis aislados; eliminó sus contenedores, red y
volúmenes al terminar. Esta evidencia es local: queda repetir Actions después
de subir el cambio; no acredita publicación ni despliegue.

Semgrep revisa seguridad del código; Checkov analiza Dockerfiles y Terraform.
Las excepciones Checkov están acotadas y justificadas en el código; no omiten
los gates de Trivy o SonarCloud.

Los resultados muestran que los recorridos ejercitados funcionan con las
imágenes evaluadas y que los controles bloquearon problemas antes de publicar.
Como mejoras quedan escenarios negativos entre servicios, automatización
del panel Admin, recorridos de navegador y pruebas de carga. Los escaneos
deben repetirse porque cambian las dependencias y la base de vulnerabilidades.

## Promoción automática comprobada y límites

La PR #32 aprobó sus 19 jobs aplicables. Después del merge, el primer intento
falló por credenciales Academy vencidas, antes de iniciar Dev. La renovación
permitió completar los 23 jobs en el intento 2, sin reducir los controles.

Los jobs comprobaron versión, salud, pruebas y apagado. Una promoción validada
deja el host detenido por la operación económica del laboratorio; no ofrece
disponibilidad continua. Ante un fallo de acceso que impida cleanup, la
[guía CI/CD](ci-cd.md#encendido-apagado-y-tratamiento-de-fallos)
indica cómo recuperar acceso y detener el host.

## CI de observabilidad y serverless

La instrumentación y el módulo aprobaron CI y se integraron mediante la PR #30.
El ensayo del 02/12 sobre `ca8c0af` comprobó recursos, telemetría, evaluación
con umbrales temporales y cuatro avisos de activación/recuperación aceptados
por SNS. Los límites normales quedaron restaurados a 80/85.

Las promociones posteriores conservaron esos recursos sin repetir el ensayo.
La [guía de observabilidad](observability.md#comprobación-en-prod-y-evidencia)
y su captura explican los resultados. La aceptación de SNS no demuestra
recepción por correo; la cola de fallos no tiene un ensayo de entrega real.

## Límites y pendientes

| Tema | Alcance pendiente |
| --- | --- |
| Git | Revisión por otra persona o aclaración docente para modalidad individual. |
| Secretos | Rotación/revocación de credenciales históricas que hayan sido reales. |
| Terraform | Los parámetros SSM se aprovisionan mediante script; Terraform referencia sus ARN. |
| Rollback | Compra/smoke durante el ensayo y plan posterior sin drift. |
| Recuperación | Backups y restauración probada frente a pérdida de datos. |
| Operación | TLS, exposición final, carga y alta disponibilidad. |
| Observabilidad | Recepción humana de avisos y entrega fallida a SQS. |

Las pruebas futuras deben conservar versión, fecha, entorno y resultado.
El código preparado y los mocks no se presentan como operaciones realizadas
en AWS.
