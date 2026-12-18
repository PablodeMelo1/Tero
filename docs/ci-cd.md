# CI/CD y promoción de versiones

## Resultado y estado

El pipeline principal está en `.github/workflows/pipeline.yml`; reutiliza
`ci.yml` para controles y `deploy.yml` para cada ambiente.
La última promoción archivada es `67d4797`, del 04/12/2026:
[run 47241048722, intento 2](https://github.com/PablodeMelo1/Tero/actions/runs/47241048722/attempts/2),
con 23 jobs aprobados y aprobación humana de Prod.
Los resultados están en [validación](ci-cd-validation.md).

## Qué inicia el flujo

| Evento | Resultado |
| --- | --- |
| PR hacia `main` | Build, pruebas, calidad, seguridad, imágenes e integración. |
| Push o merge a `main` | Lo anterior, publicación y promoción Dev → Test → Prod. |
| Ejecución manual | Mismos controles; publicar y desplegar sigue restringido a `main`. |

```mermaid
flowchart TD
    Change[PR o cambio en main] --> Source[Build, pruebas, calidad y seguridad]
    Source --> Images[Construir y escanear seis imágenes]
    Images --> Integration[Integración y compra E2E]
    Integration --> Gate[Required CI gate]
    Gate --> Publish[Publicar en Docker Hub: solo main]
    Publish --> Manifest[Manifest con commit y digests]
    Manifest --> Dev[Dev: reescaneo, despliegue, smoke y apagado]
    Dev --> Test[Test: reescaneo, despliegue, E2E, ZAP y apagado]
    Test --> Approval[Aprobación humana]
    Approval --> Prod[Prod: reescaneo, despliegue, smoke y apagado]
```

Un control obligatorio fallido, cancelado u omitido bloquea el avance.
Las releases de `main` se ejecutan en orden, incluida la espera de Prod.
Se promueven imágenes; cada ambiente conserva sus datos y secretos.

## Gestión de cambios

Se utiliza GitHub Flow: una rama principal, ramas cortas y PR. Este modelo
mantiene una línea de integración para el trabajo individual y permite relacionar
cada cambio con sus controles y despliegues.

```mermaid
flowchart LR
    Main[main] --> Branch[Rama de trabajo]
    Branch --> PR[Pull request]
    PR --> Checks[Build, pruebas, calidad y seguridad]
    Checks --> Merge[Merge en main]
    Merge --> Release[Promoción Dev, Test y Prod]
```

El ruleset [Main-protection](https://github.com/PablodeMelo1/Tero/rules/28688612)
exige PR, conversaciones resueltas, rama actualizada y `Required CI gate`.
Bloquea borrado y force push y no tiene actores con bypass. En la PR #32
se observó el merge bloqueado mientras CI estaba incompleto y habilitado
después de aprobar el gate.

La configuración requiere cero aprobaciones provisionalmente por trabajo
individual. La letra pide revisión por otra persona; esa exigencia sigue
pendiente de aclaración docente. La aprobación del despliegue de Prod cumple
una función distinta. La
[evidencia del ruleset](evidence/main-protection-validation-2026-12-03.json)
conserva la configuración consultada.

## Identidad y reproducibilidad de una release

Las seis imágenes se construyen una vez por ejecución. Integración y publicación
utilizan esos mismos artefactos. Un manifest vincula el commit con los seis
digests SHA-256 de Docker Hub; el validador rechaza otra versión o imágenes
faltantes. Cada ambiente reescanea esos digests antes de desplegar.

Las acciones por SHA, las imágenes por digest y los locks reducen variaciones.
Este mecanismo identifica y promueve el contenido probado; no garantiza que
dos builds independientes produzcan archivos idénticos.

## Controles y quality gates

| Control | Herramienta | Condición |
| --- | --- | --- |
| Compilación y pruebas | Node, Go y Python | Build y suites aprobados. |
| Calidad | SonarCloud | Cobertura nueva ≥80 %, duplicación nueva ≤3 %, cero bugs y vulnerabilidades nuevos; gate remoto aprobado. |
| Código | Semgrep | Sin hallazgos ni errores bloqueantes. |
| Secretos | Gitleaks | Sin detecciones en las rutas analizadas del árbol e historial. |
| Dependencias e imágenes | Trivy | Cero HIGH/CRITICAL, también sin parche disponible. |
| Configuración | Checkov y Terraform tests | Controles aprobados, con excepciones documentadas. |
| Integración | Stack con PostgreSQL/Redis | Salud, smoke y compra E2E aprobados. |
| Test | E2E y ZAP | Compra aprobada y cero alertas altas; los hallazgos medios/bajos permanecen visibles. |

Los umbrales están en `.ci/policy.json`. La cobertura mínima corresponde al
código nuevo, no a una cobertura global por servicio. `sonar_gate.py` contempla
análisis sin líneas nuevas y rechaza reportes incompletos. La cobertura se
normaliza antes de enviarla a SonarCloud.

Las [pruebas funcionales](ci-cd-validation.md#pruebas-funcionales) ejercitan
las APIs y verifican efectos de la compra. ZAP analiza UI/Admin y complementa
las pruebas; no equivale a un pentest ni a una prueba visual de navegador.

## Cómo despliega el job ECS

`deploy_ecs.py` valida cuenta, región, ambiente, manifest y recursos existentes.
Comparte la preparación de variables con `prepare-ecs.py`, mediante
`ecs_release.py`. `terraform.sh` selecciona backend y variables por ambiente.

El plan de aplicación solo admite cambios de tarea y servicio con los digests
y directorios de datos esperados. Cambios de red, host, discos u observabilidad
requieren un plan de infraestructura separado.

El job inicia el host, verifica el montaje EBS en `/srv/tero`, aplica el plan
y espera la revisión solicitada en `COMPLETED`. Comprueba una tarea con ocho
contenedores sanos y ejecuta las pruebas mediante túneles Session Manager.
Una revisión anterior estable por circuit breaker no se acepta como éxito.

UI y Admin se prueban sin abrir ingreso público ni SSH. El runner instala
Session Manager plugin con verificación de firma contra la clave pública
versionada en `.ci/session-manager-plugin.asc`.
Referencias: [túneles SSM](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html)
y [firma del plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/install-plugin-linux-verify-signature.html).

## Encendido, apagado y tratamiento de fallos

Cada job intenta apagar su EC2 al finalizar, incluso si falla la validación.
Un marcador previo al encendido permite identificar qué host debe detenerse.
Un fallo de apagado también bloquea la promoción.

El laboratorio queda detenido después de validar la versión. EBS y otros
recursos conservados pueden seguir consumiendo crédito. La
[operación AWS](aws-academy.md#operación-y-presupuesto) explica cómo iniciar
una demostración y detenerla al terminar.

Las credenciales vencidas o una cancelación forzada pueden impedir el apagado.
En ese caso, recuperar acceso, consultar el host del reporte y detenerlo.
Una ejecución interrumpida requiere consultar el estado y generar otro plan;
no se reutilizan planes viejos ni se solapan operaciones del mismo ambiente.

## Configuración de GitHub y credenciales

| Ámbito | Configuración |
| --- | --- |
| Secrets del repositorio | `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `SONAR_TOKEN`. |
| Variables del repositorio | `SONAR_PROJECT_KEY`, `SONAR_ORGANIZATION`. |
| Secrets por Environment | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`. |

Los Environments son `dev`, `test` y `prod`. En Deployment branches and tags
se selecciona una única regla de rama `main`; Prod exige además un reviewer.
`.ci/environments.json` define esta política y `github_environments.py`
permite configurarla o verificarla. El CD consulta las reglas reales antes
de desplegar.

Las credenciales temporales se obtienen de AWS Details → AWS CLI con Academy
activo y se guardan como secretos de cada Environment. Deben seguir vigentes
al aprobar Prod. Los secretos de aplicación permanecen en Parameter Store.
Los forks no reciben `SONAR_TOKEN`; la calidad falla si no puede autenticarse.

## Evidencias y rollback

Actions conserva imágenes intermedias 7 días, cobertura/seguridad 30 días y
manifests/despliegues 90 días. Los artefactos registran versión, plan, montaje,
salud, pruebas y apagado. No incluyen state, planes binarios ni credenciales.

El rollback manual en Test `:3 → :2 → :3` comprobó revisión, salud y restauración.
No incluyó compra/smoke ni un plan posterior sin drift. El
[procedimiento ECS](ecs.md#recuperación-y-límites) explica sus límites.
No hay un workflow manual de rollback; recuperar una imagen no revierte datos.

## Mantenimiento

Las dependencias se actualizan junto con sus locks y vuelven a pasar build,
pruebas y escaneos. Los módulos Terraform se validan con
`bash scripts/validate-infra.sh`. Las pruebas Go incluyen el módulo compartido
`src/telemetry` y las de automatización incluyen la Lambda.

Catalog y Orders usan `replace retail-store/telemetry => ../telemetry`.
Al actualizar una dependencia compartida como `golang.org/x/net`, resolver
primero `src/telemetry` y luego los servicios, conservando los tres pares
`go.mod`/`go.sum` coherentes. Ejecutar `go mod tidy` en cada módulo y validar
build y tests con `-mod=readonly`, como en Actions. El control de dependencias
se repite desde la raíz con `bash scripts/trivy.sh fs . reports/dependencies.json`;
requiere la versión de Trivy fijada en CI y una base de vulnerabilidades vigente.

El escaneo del código no cubre la biblioteca estándar que Go incorpora al
binario ni los paquetes del sistema operativo de las imágenes. Go se mantiene
en 1.26.12 tanto en Actions como en los tres `toolchain` y las imágenes de
compilación fijadas por digest. Los Dockerfiles Alpine exigen versiones mínimas
corregidas de BusyBox, OpenSSL y, en Cart, Kerberos y SQLite. Al subir esos mínimos
se invalida la capa de instalación anterior de Docker; reconstruir las seis
imágenes y ejecutar `bash scripts/trivy.sh image IMAGEN reports/SERVICIO.json`
antes de probar la integración con `scripts/ci-stack.sh` y publicar.

La suite de scripts se ejecuta desde la raíz con
`python3 -m unittest discover -s tests -v`.

La infraestructura de observabilidad ya está activa en Prod. Sus cambios se
aplican mediante un plan revisado, conservando la release actual y
`enable_observability=true`. El CD mantiene su alcance de tarea y servicio.

La integración temporal utiliza `deploy/compose.yml`. El mecanismo de
despliegue y recuperación en la nube utiliza ECS y sus revisiones.
