# Cómo funciona Tero en ECS

## Resultado y alcance

Cada ambiente ejecuta una instalación de Tero mediante un servicio ECS sobre
su EC2. El servicio mantiene una tarea con ocho contenedores: seis microservicios,
PostgreSQL y Redis. Dev, Test y Prod tienen datos y secretos propios, y fueron
validados manualmente y mediante una promoción real de CI/CD. Al terminar cada
job, su EC2 quedó detenida para cuidar el crédito de Academy.

La definición de tarea describe imágenes, recursos, dependencias, secretos y
montajes. Una tarea es la ejecución de esa definición; el servicio mantiene su
cantidad deseada y reemplaza tareas que fallan. La EC2 aporta la capacidad donde
se ejecutan y el clúster agrupa esa capacidad. Estos componentes están definidos
en `infra/modules/ecs-app` y `infra/modules/ecs-host`.

El CD de GitHub Actions ya promovió la misma release a Dev, Test y Prod con
éxito, verificando montaje, revisión, ocho contenedores saludables, digests y
pruebas por SSM. Test agregó compra E2E y ZAP; Prod requirió aprobación humana.
La evidencia manual, los mocks y la automatización comprobada están
centralizados en [validación](ci-cd-validation.md).

## Recorrido de una solicitud

```mermaid
flowchart LR
    Browser[Navegador o prueba HTTP] --> UI[UI]
    UI --> Catalog[Catalog]
    UI --> Carts[Carts]
    UI --> Checkout[Checkout]
    UI --> Orders[Orders]
    Checkout --> Orders
    Checkout --> Redis[Redis]
    Catalog --> DB[PostgreSQL]
    Carts --> DB
    Orders --> DB
    Admin[Admin] --> DB
```

La UI recibe las solicitudes de la tienda y las deriva a los backends. Checkout
conserva el estado del proceso en Redis y crea la orden mediante Orders cuando
se confirma la compra. Admin consulta directamente PostgreSQL para sus funciones
de gestión. No hay un gateway adicional ni descubrimiento de servicios externo.

| Contenedor | Responsabilidad | Dependencias de arranque |
| --- | --- | --- |
| `db` | PostgreSQL 16; bases `catalogdb`, `cartdb` y `orders`. | Datos persistentes disponibles. |
| `redis` | Redis 7; estado de checkout con AOF. | Directorio de datos disponible. |
| `catalog` | Catálogo de productos. | PostgreSQL saludable. |
| `carts` | Carritos; la imagen del servicio se llama `tero-cart`. | PostgreSQL saludable. |
| `orders` | Creación y consulta de órdenes. | PostgreSQL saludable. |
| `checkout` | Cálculos y confirmación de compra. | Redis y Orders saludables. |
| `ui` | Tienda y proxy hacia los cuatro backends. | Catalog, Carts, Checkout y Orders saludables. |
| `admin` | Administración y acceso a las bases. | PostgreSQL saludable. |

Las dependencias usan la condición `HEALTHY` y controles de salud específicos
de cada contenedor. El orden de dependencias también interviene en el apagado.
Todos los contenedores son esenciales para esta tarea.

## Unidad de despliegue y conectividad

Se eligió un servicio ECS con una tarea de ocho contenedores por ambiente.
El modo de red es `bridge` y los enlaces `links` permiten usar nombres como
`db`, `orders` o `catalog` dentro de la tarea. Solo UI y Admin tienen mapeos
hacia el host: 8080 y 8081. PostgreSQL y Redis no publican puertos del host.
El ingreso real depende del Security Group, actualmente sin reglas entrantes;
la operación y las pruebas utilizan Session Manager.

Este diseño simplifica la primera instalación con presupuesto limitado, pero
los microservicios se despliegan y reinician juntos. Una caída esencial puede
reemplazar toda la tarea y no se escala un microservicio de manera independiente.
La restricción `attribute:environment == dev|test|prod` mantiene cada tarea en
el host de su ambiente.

La tarea constituye una unidad de confianza. Los enlaces Docker pueden propagar
variables del contenedor enlazado; el diseño actual no garantiza aislamiento de
secretos por microservicio. La separación comprobada es entre ambientes. Un
requisito de aislamiento interno exigirá revisar la red y dividir los servicios.

Los límites máximos de memoria suman 2496 MiB y las reservas 1280 MiB, dejando
capacidad para sistema y agentes en la `t3.medium`. Son límites de configuración,
no mediciones de consumo ni una prueba de capacidad bajo carga.

## Versiones e imágenes

Los seis microservicios se publican en Docker Hub y la release los identifica
por digest SHA-256. El digest fija el contenido de la imagen; el commit identifica
el código asociado a la release. Un `manifest.json` reúne el commit y los seis
digests, y se reutiliza en los ambientes sin reconstruir las imágenes.

PostgreSQL 16 Alpine y Redis 7 Alpine también están fijados por digest en la
plantilla de tarea, pero no forman parte de las seis imágenes publicadas por el
equipo. La familia de tarea es `tero-dev`, `tero-test` o `tero-prod`; sus revisiones
son configuraciones registradas en ECS, no números de versión del producto.
La revisión inicial comprobada manualmente en cada ambiente fue la 1. El CD
compara la revisión realmente ejecutada con el ARN obtenido tras el apply; su
valor para una release se conserva en `deployment.json` del ambiente.

| Runtime de aplicación | Diseño de la imagen final |
| --- | --- |
| UI, Admin y Checkout | Node 22 sobre Alpine, build separado y ejecución sin npm/Corepack/Yarn. |
| Catalog y Orders | Binarios Go compilados con `CGO_ENABLED=0`, runtime distroless nonroot. |
| Cart | Python 3.12 sobre Alpine, dependencias bloqueadas y runtime no root. |

Los Dockerfiles definen healthchecks y usuarios sin privilegios para los seis
microservicios. En ECS también se utilizan raíz de solo lectura, capacidades
adicionales vacías, `drop=ALL`, proceso init y `/tmp` temporal. PostgreSQL y Redis
necesitan escritura para su inicialización y datos; sus raíces no son de solo
lectura. Estas excepciones están acotadas, no aplicadas a toda la tarea.

## Persistencia y actualización

| Datos | Directorio del host | Directorio del contenedor |
| --- | --- | --- |
| PostgreSQL | `/srv/tero/postgres` | `/var/lib/postgresql/data` |
| Redis | `/srv/tero/redis` | `/data` |

Los dos directorios están en el EBS independiente del ambiente. La EC2 puede
detenerse sin eliminarlos. El bootstrap y la dependencia de montaje de ECS están
explicados en [infraestructura AWS](aws-academy.md#cómputo-y-almacenamiento).

PostgreSQL recibe `init-db.sql` durante la inicialización de un directorio nuevo.
El SQL prepara bases y permisos; no vuelve a crear las bases en cada arranque
ni sustituye un sistema de migraciones. Su codificación base64 dentro de la
definición de tarea sirve para transportarlo como texto, sin aportar cifrado.
Redis usa AOF para persistir su estado, pero aún no se comprobó por separado la
conservación de una sesión Redis en un ciclo de recuperación.

El servicio tiene `desired_count=1`, mínimo saludable 0 % y máximo 100 %.
Durante una actualización detiene la tarea anterior antes de iniciar la nueva;
esto evita dos PostgreSQL escribiendo simultáneamente al mismo directorio.
La actualización y el rollback tienen interrupción de servicio. Aumentar la
cantidad o permitir tareas simultáneas exige rediseñar primero la persistencia.

## Secretos y logs

| Parámetro por ambiente | Consumo |
| --- | --- |
| `/tero/AMBIENTE/db-password` | PostgreSQL y servicios que consultan sus bases. |
| `/tero/AMBIENTE/admin-password` | Autenticación del panel Admin. |
| `/tero/AMBIENTE/admin-jwt-secret` | Firma de los tokens de Admin. |

Los parámetros son `SecureString` Standard y se inyectan mediante el campo
`secrets` de la tarea. Terraform conoce sus ARN, no sus valores. El usuario de
Admin configurado en ECS es `tero-admin`. El execution role es `LabRole`; no se
asigna un task role a los procesos de aplicación.

`scripts/ecs-secrets.py` verifica la cuenta y el tipo de los parámetros, conserva
los existentes y crea únicamente los faltantes. La CLI recibe el JSON sensible
mediante un archivo temporal privado, que se elimina al terminar; el script no
imprime los valores. Una rotación debe coordinarse con la aplicación y la base:
cambiar un parámetro no cambia por sí solo la contraseña de PostgreSQL ni los
valores ya cargados en una tarea en ejecución.

Los ocho contenedores envían logs al grupo `/tero/AMBIENTE/application` de
CloudWatch, con retención de tres días y cifrado administrado. Cada flujo permite
identificar el contenedor. El código nuevo agrega `TERO_ENVIRONMENT` y logs JSON
de solicitudes en los seis servicios, con rutas de plantilla y sin cuerpos,
cabeceras ni identificadores de clientes. PostgreSQL y Redis conservan su formato
nativo. La release `ca8c0af34fed718cede2654d7ac1977ac65e9524` promovió las
imágenes instrumentadas a los tres ambientes; en Prod se verificaron registros
JSON de los seis servicios, métricas, dashboard y avisos de alarmas. El dashboard,
las métricas seleccionadas, alarmas y Lambda aplicados se explican en
[observabilidad](observability.md), con sus pruebas y límites.

## Promoción de una release

El CD comprobado sigue este recorrido:

**Release aprobada → plan del ambiente → host encendido → montaje comprobado →
apply de la tarea/servicio → revisión y salud comprobadas → pruebas por SSM →
intento de apagado.**

Dev y Prod ejecutan smoke tests; Test agrega compra E2E y ZAP sobre UI y Admin.
Un fallo de validación o de apagado bloquea la promoción. El script compara la
revisión realmente ejecutada con la solicitada para no aceptar como éxito un
servicio que quedó estable después de volver a una revisión anterior.

GitHub conserva las aprobaciones y credenciales por Environment. El mecanismo,
la configuración requerida y los artefactos se explican en [CI/CD](ci-cd.md).
Este flujo opera sobre hosts y servicios existentes; no crea redes o discos
como parte de una promoción de aplicación.

## Operación esencial

Para consultar tareas y sus contenedores desde CloudShell o un equipo con
credenciales vigentes, el clúster y servicio del ejemplo son los de Prod:

```bash
task_arn=$(aws ecs list-tasks \
  --cluster tero-prod --service-name tero-prod --region us-east-1 \
  --query 'taskArns[0]' --output text --no-cli-pager)
if [[ -n "$task_arn" && "$task_arn" != "None" ]]; then
  aws ecs describe-tasks \
    --cluster tero-prod --tasks "$task_arn" --region us-east-1 \
    --query 'tasks[0].containers[].{Nombre:name,Estado:lastStatus,Salud:healthStatus}' \
    --output table --no-cli-pager
fi
```

El acceso al sistema operativo utiliza el ID del host de Prod:

```bash
aws ssm start-session --target i-0d0c439d9830bbef1 --region us-east-1
```

Dentro de esa sesión, `findmnt /srv/tero` consulta el montaje y
`curl -fsS http://127.0.0.1:8080/health` consulta la salud de UI. El loopback
corresponde a la máquina donde se ejecuta el comando: CloudShell y la EC2 son
hosts distintos. Para salir de SSM se utiliza `exit`.

Los logs pueden consultarse desde CloudShell sin entrar al host:

```bash
aws logs tail /tero/prod/application --since 10m --region us-east-1
```

Las pruebas reutilizables son `scripts/smoke.py` y `scripts/e2e.py`; la segunda
crea una orden sintética y conserva esa orden. Deben alcanzar los puertos del
ambiente mediante el host o los túneles SSM; no se necesitan copias inline del
script en la documentación. Su alcance está en [validación](ci-cd-validation.md#pruebas-funcionales).

## Recuperación y límites

ECS tiene circuit breaker con rollback y conserva revisiones anteriores mediante
`skip_destroy=true`. Ante un fallo de despliegue detectado por ECS puede volver
a un despliegue anterior completado. La estabilidad del servicio no demuestra
que la release solicitada se mantuvo: hay que comprobar su revisión. El
[comportamiento oficial](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/deployment-circuit-breaker.html)
no cubre todos los errores funcionales de una aplicación saludable.

El usuario ensayó el **02/12/2026** un rollback real en Test desde la consola
AWS, sin CLI, scripts ni un workflow nuevo: `tero-test:3 → tero-test:2 →
tero-test:3`. Se comprobó una tarea en ejecución, ocho contenedores sanos,
arranque UI en `:2`, restauración del servicio y apagado final de los tres hosts.
La [evidencia resumida](evidence/rollback-test-validation-2026-12-02.json)
identifica qué muestran las capturas y sus límites. No se ejecutó compra ni
smoke HTTP durante el ensayo y no se comprobó un plan final sin drift. La
compra posterior de la release `:4` no completa esos criterios del rollback.

Para repetir la práctica, registrar primero la revisión y digests actuales,
elegir una revisión anterior compatible y actualizar el servicio desde la
consola ECS conservando una tarea deseada y porcentajes mínimo 0/máximo 100,
para detener la tarea anterior antes de iniciar otra que escriba sobre el mismo
PostgreSQL. Comprobar revisión, salud y flujo funcional; volver a la revisión
inicial, comprobar alineación con Terraform y apagar el host desde EC2.
Los números `:3/:2` describen el ensayo histórico; no se seleccionan a ciegas
para otra release.

No se implementó un workflow manual para elegir una release anterior.
Las herramientas `deploy.sh` y `rollback.sh` son
del flujo Compose anterior y no gobiernan ECS. Recuperar imágenes anteriores
reutiliza los mismos datos; no deshace migraciones ni restaura una base. Los
cambios de esquema deben mantener compatibilidad o tener recuperación propia.

Esta etapa no ofrece alta disponibilidad, escalado independiente, TLS final ni
actualizaciones sin interrupción. Se comprobó conservación de una orden por
ambiente, no restauración de backups, durabilidad frente a pérdida del volumen,
rendimiento bajo carga ni persistencia independiente de Redis. La comprobación
de filesystem y serial del EBS por Run Command aprobó en los tres jobs del CD;
no equivale a restaurar o recuperar un disco perdido.

Referencias: [parámetros de tareas EC2](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_definition_parameters_ec2.html),
[secretos de Parameter Store](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/secrets-envvar-ssm-paramstore.html)
y [bind mounts](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/bind-mounts.html).
