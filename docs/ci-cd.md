# CI/CD y promoción de versiones

## Resultado y estado

El pipeline describe una cadena común de validación, construcción y publicación,
seguida de la promoción de una misma release por Dev, Test y Prod. Su definición
principal es `.github/workflows/pipeline.yml`; reutiliza `ci.yml` para controles
y `deploy.yml` para desplegar cada ambiente.

La adaptación del CD reemplaza SSH/Compose por Terraform, ECS y Session Manager
y ya está integrada en `main`. Los controles de código, infraestructura,
imágenes e integración aprobaron en Actions y la publicación en Docker Hub está
comprobada. La primera promoción real por Dev → Test → Prod se completó con éxito,
incluida la aprobación humana de Prod y el apagado de cada EC2 al finalizar.
La última release comprobada es `60293687289c4f2a0607a909af00feb72df5d0d8`, en la
[ejecución 47021649681, intento 2](https://github.com/PablodeMelo1/Tero/actions/runs/47021649681/attempts/2).
Integra la configuración local segura y la corrección BusyBox. Los reportes
confirman revisión `:4`, ocho contenedores sanos, rollout `COMPLETED`, smoke y
apagado en cada ambiente; Test también aprobó compra E2E y el gate ZAP.
El funcionamiento se explica en [ECS](ecs.md); los resultados y sus límites
se respaldan en [validación](ci-cd-validation.md).

## Qué inicia el flujo

| Evento | Resultado definido |
| --- | --- |
| Pull request hacia `main` | Build, pruebas, calidad, seguridad, imágenes e integración; sin publicación ni despliegue. |
| Push a `main`, incluido un merge | Los mismos controles, publicación y promoción secuencial. |
| `workflow_dispatch` | Ejecución manual del pipeline; publicar/desplegar sigue restringido a `main`. |

```mermaid
flowchart TD
    Change[PR o cambio en main] --> Source[Build, pruebas, calidad y seguridad de código]
    Source --> Images[Construir seis imágenes y escanearlas]
    Images --> Integration[Integración y compra E2E en un stack temporal]
    Integration --> Gate[Required CI gate]
    Gate --> Publish[Publicar en Docker Hub: solo main]
    Publish --> Manifest[Manifest: commit y seis digests]
    Manifest --> Dev[Dev: reescaneo, despliegue, smoke y apagado]
    Dev --> Test[Test: reescaneo, despliegue, smoke, E2E, ZAP y apagado]
    Test --> Approval[Aprobación humana de Prod]
    Approval --> Prod[Prod: reescaneo, despliegue, smoke y apagado]
```

Las dependencias de jobs bloquean la publicación o promoción cuando una etapa
obligatoria falla, se cancela o queda salteada. Las releases de `main` se
serializan, incluida la espera de aprobación de Prod; cada ambiente también
tiene su grupo de concurrencia. Las pruebas funcionales validan el recorrido
de compra antes de permitir que esa release avance.

Dev recibe la versión recién integrada. Test comprueba la integración del
producto antes de promoverla. Prod representa la versión aprobada del obligatorio.
Los datos de un ambiente no se copian al siguiente: se promueven imágenes,
mientras se conservan los secretos y discos propios de cada destino.

## Gestión de cambios

La estrategia es GitHub Flow: `main`, ramas de trabajo y pull requests. Permite
que un equipo pequeño revise cambios concretos y relacione cada release con un
commit, manteniendo una sola línea de integración para los tres ambientes.
La separación Dev/Test/Prod corresponde al despliegue y sus datos, no a mantener
tres copias divergentes del código.

`main` está protegida por el ruleset activo
[`Main-protection`](https://github.com/PablodeMelo1/Tero/rules/28688612), creado
por el usuario y verificado por API el 03/12/2026. Aplica exclusivamente a
`refs/heads/main`, sin actores con bypass. Exige PR, resolución de conversaciones,
el check **Required CI gate** de GitHub Actions y que la rama esté actualizada
antes de fusionar. Bloquea borrado y force push; también restringe la creación
de esa referencia, que ya existe. El gate reúne controles de fuentes, seis
imágenes e integración: su nombre estable permite exigir el resultado conjunto.

La [evidencia de configuración](evidence/main-protection-validation-2026-12-03.json)
conserva el ruleset, `protected=true` y la correspondencia del check con GitHub
Actions (integración `15368`). La protección clásica aparece deshabilitada;
el control se aplica mediante el ruleset. No se intentó un push directo ni un
merge rechazado para probarlo. La próxima PR permitirá observar el requisito
en su flujo normal, sin confundir el CI anterior con una prueba nueva de bloqueo.

Se requieren **0 aprobaciones provisionalmente**, porque el usuario trabaja
solo. La letra exige aprobación de un revisor distinto del autor; queda aclarar
con el docente cómo acreditar ese requisito individualmente. No se declara una
excepción concedida ni una revisión ajena realizada. Esa revisión y la aprobación
del despliegue en el Environment Prod son controles diferentes.

## Identidad y reproducibilidad de una release

Los seis servicios son `ui`, `admin`, `catalog`, `cart`, `checkout` y `orders`.
Cada imagen se construye una sola vez por ejecución, se escanea y se conserva
como artefacto Docker. La integración carga esas imágenes. Publicación hace
`load`, `tag` y `push`, sin reconstruirlas, y obtiene sus digests de Docker Hub.

`manifest.json` relaciona el SHA completo del commit con exactamente seis
referencias `docker.io/USUARIO/tero-SERVICIO@sha256:...`. Los ambientes descargan
el manifest de la misma ejecución; el validador rechaza otro SHA, tags mutables
o imágenes faltantes. Antes de cada despliegue se vuelven a escanear los mismos
digests contra la base de vulnerabilidades disponible en ese momento.

Acciones por SHA, bases y escáneres en contenedor por digest, locks de dependencias
y versiones de herramientas fijadas reducen variaciones accidentales. Esto
permite identificar lo que se ejecutó y promoverlo sin otro build; no promete
que dos builds independientes produzcan el mismo contenido bit a bit.

## Controles y quality gates

| Control | Implementación | Condición de aprobación |
| --- | --- | --- |
| Compilación y unitarias | Node/c8, Go con `-race`, pytest y cobertura de scripts. | Compilan los seis servicios y pasan sus pruebas. |
| Calidad | SonarCloud y `sonar_gate.py`. | Gate remoto aprobado, cobertura nueva ≥80 %, duplicación nueva ≤3 %, cero bugs y vulnerabilidades nuevos. |
| SAST | Semgrep con reglas versionadas. | Sin hallazgos bloqueantes; los errores del analizador también fallan. |
| Secretos | Gitleaks sobre historial y árbol de trabajo. | Sin secretos detectados. |
| SCA e imágenes | Trivy filesystem e image. | Cero HIGH/CRITICAL, incluidos los que no tienen parche disponible. |
| Dockerfiles e infraestructura | Checkov y pruebas Terraform con mocks. | Controles aplicables aprobados; excepciones puntuales justificadas. |
| Integración previa a publicar | Stack temporal con PostgreSQL y Redis. | Salud, smoke y compra completa aprobados. |
| Dev | Reescaneo, release y salud ECS, smoke. | Todos aprobados y apagado completado. |
| Test | Lo anterior, E2E y ZAP en UI/Admin. | Sin fallos funcionales ni alertas High de ZAP; apagado completado. |
| Prod | Test aprobado, reglas del Environment y revisión humana. | Reescaneo, despliegue y smoke aprobados; apagado completado. |

Los umbrales están en `.ci/policy.json`. La cobertura nueva no es la cobertura
total del repositorio ni la de un solo servicio; SonarCloud necesita un período
de código nuevo válido. Si un análisis sin líneas nuevas aplicables devuelve
solo los contadores de bugs y vulnerabilidades, el control valida ambos y no
exige cobertura ni duplicación. Una respuesta vacía, un contador de incidencias
ausente o un reporte parcial de líneas siguen fallando; los errores de red
tampoco se convierten en aprobación. El gate remoto de SonarCloud sigue siendo
obligatorio. Los reportes de cobertura se normalizan antes de subirlos para que
sus rutas correspondan al checkout del análisis.

La compra E2E es una prueba por HTTP/API. Comprueba contenido y cálculos a través
de la UI y sus backends; aún no automatiza clics en un navegador. ZAP complementa
ese recorrido con análisis dinámico, pero no sustituye los tests funcionales ni
la revisión de seguridad. Los alcances están detallados en
[pruebas funcionales](ci-cd-validation.md#pruebas-funcionales).

## Cómo despliega el job ECS

El CD utiliza infraestructura existente y los estados S3 de cada ambiente.
`deploy_ecs.py` comprueba la cuenta, región, ambiente, host, disco y servicio
antes de promover la release. La preparación manual (`prepare-ecs.py`) y el CD
comparten una función de `ecs_release.py` que valida y escribe las variables del
manifest. El CD llama a esa función directamente, sin pasar la ruta del manifest
ni el commit a un proceso auxiliar. `terraform.sh` selecciona el backend y los
`.tfvars` correspondientes.
La entrada de release solo puede ser `manifest.json` o `release/manifest.json`
dentro del proyecto; se admiten sus rutas absolutas, pero se rechazan otras
ubicaciones, segmentos `..` y enlaces simbólicos antes de leer el JSON. Tanto
la preparación manual como el CD aplican esa restricción.

La política revisa el plan antes de encender capacidad. Solo permite actualizar
el servicio existente y registrar o actualizar su definición de tarea, con los
seis digests esperados y los directorios de datos previstos. Rechaza cambios de
red, EC2 o EBS, altas inesperadas y eliminación/reemplazo del servicio. Un cambio
de infraestructura debe revisarse y aplicarse por su propio procedimiento.

Después enciende el host con `lab-power.sh`, espera EC2 y SSM, y consulta por
Run Command que `/srv/tero` sea XFS sobre el serial del EBS esperado. Aplica el
plan guardado y comprueba una tarea saludable, ocho contenedores, la EC2 correcta,
los digests y la revisión solicitada. Si ECS volvió a otra revisión por circuit
breaker, estar estable no alcanza para aprobar el job.

La espera consulta `describe-services` cada diez segundos, hasta 61 consultas,
y exige `rolloutState=COMPLETED` para la revisión esperada, un único despliegue,
una tarea ejecutándose y ninguna pendiente. Conserva la última respuesta y el
ARN esperado en `reports/ecs-service.json`, dentro del artefacto del ambiente.
Un estado `IN_PROGRESS` continúa esperando durante aproximadamente diez minutos;
un fallo de la revisión, cambio de revisión, servicio inválido o error de acceso
bloquea el job. No se usa como criterio suficiente el waiter
[`services-stable`](https://docs.aws.amazon.com/cli/latest/reference/ecs/wait/services-stable.html):
solo exige un despliegue y que `runningCount` coincida con `desiredCount`, por lo
que puede terminar antes de que el rollout esté `COMPLETED`. Luego se comprueba
por separado la salud de los ocho contenedores y se ejecutan las pruebas HTTP.

Las pruebas acceden al ambiente por túneles Session Manager: runner 18080 hacia
UI 8080 y runner 18081 hacia Admin 8081. ZAP corre en Docker en la red host del
runner y utiliza esos túneles. El Security Group conserva el ingreso cerrado;
no hay conexión SSH ni necesidad de exponer públicamente UI/Admin para el CD.

El runner fija Terraform 1.14.3 y Session Manager plugin 1.2.896.0. El plugin se
instala solo si su firma coincide con la clave pública versionada y fingerprint
`7959637124CE093AD501D47A2C4D4AFF6F6757EE`, y la versión instalada es la prevista.
Referencias: [port forwarding SSM](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html),
[firma del plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/install-plugin-linux-verify-signature.html)
e [historial de versiones](https://docs.aws.amazon.com/systems-manager/latest/userguide/plugin-version-history.html).

## Encendido, apagado y tratamiento de fallos

Cada job intenta detener su host mediante un paso `always()`, incluso cuando
falla la validación. El marcador de operación se guarda antes del intento de
encendido; cleanup comprueba que el ambiente y host coincidan con el estado
antes de detenerlo. Si no hubo intento de encendido, cleanup no opera capacidad.
Un fallo de apagado también hace fallar el job y bloquea la promoción.

En esta etapa económica, incluido Prod, una release validada termina con el
host detenido. Estar promovida significa que esa revisión quedó configurada y
fue comprobada, no que la aplicación permanezca accesible continuamente.
Una demostración puede iniciarla mediante los comandos de
[operación AWS](aws-academy.md#operación-y-presupuesto). EBS y los demás recursos
persistentes continúan consumiendo crédito.

Una revocación de credenciales Academy, pérdida de red o cancelación forzada
del runner puede impedir el apagado. El paso `always()` no garantiza éxito si
AWS ya no autoriza la operación. Corresponde recuperar acceso, consultar el
host informado en el artefacto y detenerlo manualmente cuando sea necesario.
`ExpiredToken` o `voc-cancel-cred` se tratan como fallos de acceso, sin quitar
políticas ni desactivar el bloqueo del estado.

Un reintento prepara un plan nuevo para el estado actual. Un apply interrumpido
puede dejar recursos parcialmente actualizados y un plan desactualizado;
no se debe repetir a ciegas ese archivo. Tampoco deben solaparse operaciones
manuales del ambiente con su job activo.

## Configuración de GitHub y credenciales

Los repositorios Docker Hub son `USUARIO/tero-SERVICIO`. Los siguientes valores
conectan los servicios externos con el pipeline:

| Ámbito en GitHub | Nombres | Función |
| --- | --- | --- |
| Secrets del repositorio | `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` | Publicar y reescanear imágenes. |
| Secret del repositorio | `SONAR_TOKEN` | Autenticar el análisis de calidad. |
| Variables del repositorio | `SONAR_PROJECT_KEY`, `SONAR_ORGANIZATION` | Identificar el proyecto SonarCloud. |
| Secrets de cada Environment | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | Autenticar el job ante la cuenta Academy. |

Los Environments se llaman `dev`, `test` y `prod`. La política
`.ci/environments.json` restringe despliegues a `main` y exige al menos un
reviewer en Prod. El job consulta las reglas reales por API; crear un Environment
sin restricciones no satisface esa comprobación. Para configurarlos se dispone
de `github_environments.py`. El ruleset de `main` ya exige PR y el check
**Required CI gate**; la revisión ajena sigue pendiente de aclaración docente
para la modalidad individual, como se detalla en Gestión de cambios.

En **Settings → Environments → AMBIENTE → Deployment branches and tags**, la
opción debe ser **Selected branches and tags**, con una única regla de tipo
**Branch** cuyo nombre sea `main`. Configurar los tres ambientes de esa forma;
Prod debe tener además al menos un **Required reviewer**. `No restriction` no
satisface la política y el endpoint de reglas requiere habilitar la selección
de ramas, según la [API de GitHub](https://docs.github.com/en/rest/deployments/branch-policies).
Cambiar esas opciones permite reintentar los jobs fallidos sin modificar el
workflow ni volver a publicar la release.

Las credenciales temporales se obtienen de **AWS Details → AWS CLI** con el
laboratorio activo y se guardan en **Settings → Environments → AMBIENTE →
Environment secrets**. Los tres ambientes Academy comparten cuenta, por lo que
pueden usar los mismos valores vigentes, con alcance de Environment. Los secretos
de la aplicación siguen en Parameter Store; no se copian al chat ni al repositorio.

El workflow reutilizable recibe `secrets: inherit` y declara el Environment del
job. Los secretos de Environment prevalecen sobre otros de repositorio con el
mismo nombre, según [GitHub](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows).
El job exige que existan los tres valores AWS; el acceso efectivo y la vigencia
se comprueban al ejecutar. El CD verificó las reglas reales de los tres
Environments y utilizó sus credenciales Academy en la promoción comprobada.
GitHub registró la aprobación de `PablodeMelo1` para el Environment Prod.

El laboratorio debe permanecer activo durante las operaciones. Las credenciales
pueden necesitar renovación antes de aprobar Prod si la espera se prolonga.
Los PR desde forks no reciben `SONAR_TOKEN` y el control de calidad falla
cerrado; no se utiliza `pull_request_target` para ejecutar código ajeno con secretos.

## Evidencias y rollback

Actions conserva imágenes intermedias 7 días, cobertura y seguridad 30 días,
y manifest y artefactos `deployment-dev|test|prod` 90 días. El manifest vincula
la release con los digests; los artefactos de ambiente registran plan, apply,
montaje, salud, pruebas y apagado. `deployment.json` distingue preparado de
validado y `shutdown.json` registra un apagado completado. No se suben state,
plan binario, JSON completo del plan, marcador local ni archivos de credenciales.

ECS conserva circuit breaker y revisiones anteriores. El usuario ensayó
manualmente Test `:3 → :2 → :3` desde la consola AWS, con cambio real de revisión,
ocho contenedores sanos, restauración y apagado comprobados. La
[evidencia del ensayo](evidence/rollback-test-validation-2026-12-02.json)
no incluye compra/smoke durante el rollback ni un plan posterior sin drift.
La operación y sus límites están en [ECS](ecs.md#recuperación-y-límites).
El workflow manual de rollback sigue postergado; no fue utilizado en el ensayo.
Un fallo E2E/DAST bloquea la promoción y activa el intento de apagado, sin un
rollback funcional adicional implementado. Las herramientas Compose anteriores
no gobiernan el servicio ECS. Volver de imagen tampoco revierte datos ni esquemas.

## Mantenimiento y validación pendiente

Las dependencias se mantienen con locks: npm `ci`, Yarn `--immutable`, módulos
Go en modo readonly y Python con hashes. Los runtimes finales reducen herramientas
y paquetes de build, mantienen usuarios no root y healthchecks. Una actualización
de bases o dependencias requiere nuevos escaneos y pruebas; un resultado sin
CVEs bloqueantes solo describe el momento de ese análisis.

`remediate-dependencies.sh` prepara cambios en una copia aislada y exige pruebas,
escaneo e integridad de las entradas antes de copiar los locks validados.
`validate-infra.sh` comprueba formato, esquema y planes con mocks sin crear
recursos AWS. Los escáneres y pruebas siguen siendo obligatorios en el pipeline.

La instrumentación nueva incluye `src/telemetry`, compartido por Catalog y
Orders. Actions suministra ese directorio como contexto Docker nombrado y las
pruebas Go incluyen su cobertura. El módulo tiene su propio `go.mod`/`go.sum` y
CI valida su grafo y compilación de forma independiente para no depender del
estado de los módulos consumidores. Las pruebas Python de scripts incluyen el
handler Lambda; la normalización conserva ambas ubicaciones para SonarCloud.
Estos cambios aprobaron CI para `36b96a8` en la
[ejecución 46731189202](https://github.com/PablodeMelo1/Tero/actions/runs/46731189202),
incluidos builds, escaneos, integración y compra E2E. La ejecución de PR omitió
publicación y despliegues; cada commit futuro debe repetir sus controles.

Los locks de UI/Admin y Checkout fijan `cross-spawn` 7.1.0 mediante overrides y
resolutions. UI también fija `http-proxy-middleware` 3.0.11, que corrige la
vulnerabilidad HIGH CVE-2026-140102 de manejo de conexiones Upgrade, según el
[aviso del mantenedor](https://github.com/chimurai/http-proxy-middleware/security/advisories/GHSA-hvp5-3mrg-q5hg).
La política de Trivy sigue bloqueando HIGH/CRITICAL en dependencias de
desarrollo y ejecución; las actualizaciones no excluyen hallazgos ni reducen la
severidad exigida. Las pruebas del control Sonar cubren el reporte sin líneas,
los contadores obligatorios y el rechazo de métricas parciales; el escaneo de
dependencias y el gate remoto se validan en cada ejecución de Actions.

Las imágenes finales de UI, Admin, Checkout y Cart exigen `libcrypto3` y
`libssl3` >=3.5.10-r0 desde los repositorios de Alpine 3.23 para corregir los
hallazgos HIGH CVE-2026-107494 y CVE-2026-124709 de sus bases fijadas por digest.
La versión está disponible en los paquetes oficiales
[libcrypto3](https://pkgs.alpinelinux.org/package/v3.23/main/x86_64/libcrypto3) y
[libssl3](https://pkgs.alpinelinux.org/package/v3.23/main/x86_64/libssl3).
Cart conserva además su mínimo de Kerberos. Si el repositorio no ofrece las
versiones exigidas, la construcción falla; no se silencian los hallazgos.
Estos mínimos y la corrección BusyBox de la PR #31 ya aprobaron construcción,
escaneo e integración en Actions y promoción como `6029368`. Cada nueva release
debe repetir los controles; el resultado no garantiza CVEs futuras.

El módulo de [observabilidad](observability.md) tiene activación explícita en Prod,
aplicada inicialmente por CloudShell e integrada en `main` mediante la PR #30.
`infra/environments/prod.tfvars` conserva `enable_observability=true`; las
promociones de `c41c352` y `6029368` ya aprobaron con esa configuración.
Su primera creación y las actualizaciones de Lambda, dashboard o alarmas se
aplican mediante un plan de infraestructura revisado. El CD mantiene su política
de actualizar únicamente tarea y servicio: rechaza esos cambios ajenos a una
release de aplicación. Mantener versionada la activación tras aplicar evita
proponer la destrucción del módulo en una promoción posterior.

La promoción ECS desde Actions, la instalación firmada del plugin y el acceso
Academy por Run Command y túneles SSM aprobaron en los tres ambientes. Cada
ejecución futura debe repetir sus controles con credenciales y base de CVEs
vigentes. Quedan pendientes la comprobación funcional del rollback manual,
un plan posterior sin drift, recuperación de backups y
las mejoras de operación identificadas en
[validación de la solución](ci-cd-validation.md).
