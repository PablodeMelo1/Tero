# Tero

Tero es una tienda en línea con catálogo, carrito, checkout, órdenes y panel de
administración. Está organizada en seis microservicios con PostgreSQL y Redis.
El proyecto incorpora construcción de imágenes, controles de calidad y seguridad,
infraestructura Terraform y despliegue sobre ECS en AWS Academy.

La [documentación técnica](docs/README.md) reúne la arquitectura, las decisiones
y los resultados que respaldan la solución para su operación y defensa.

## Arquitectura de la aplicación

La UI recibe las solicitudes de la tienda y las deriva a Catalog, Carts,
Checkout y Orders. Checkout conserva su estado en Redis y solicita a Orders la
creación de la orden al confirmar la compra. Catalog, Carts y Orders utilizan
bases PostgreSQL separadas dentro del mismo servidor. Admin accede directamente
a PostgreSQL para sus funciones de gestión.

| Servicio | Implementación | Persistencia y responsabilidad |
| --- | --- | --- |
| `ui` | TypeScript / Express, Node 22. | Tienda y proxy hacia los backends. |
| `catalog` | Go / Gin y GORM. | Productos en `catalogdb`. |
| `cart` / contenedor `carts` | Python 3.12 / FastAPI. | Carritos en `cartdb`. |
| `checkout` | TypeScript / NestJS, Node 22. | Cálculos y proceso de compra; estado en Redis. |
| `orders` | Go / Gin y GORM. | Órdenes en la base `orders`. |
| `admin` | TypeScript / Express, Node 22. | Administración mediante PostgreSQL y autenticación JWT. |

PostgreSQL 16 y Redis 7 completan los ocho contenedores. La [guía ECS](docs/ecs.md)
explica su comunicación, dependencias y unidad de despliegue en la nube.

## Imágenes y ejecución

Los Dockerfiles usan etapas de build separadas, usuarios no root y healthchecks
para los seis microservicios. UI/Admin/Checkout ejecutan Node sobre Alpine con
los gestores de paquetes fuera de la etapa final. Catalog/Orders se compilan con
Go 1.26.11 y ejecutan binarios estáticos en distroless. Cart utiliza Python 3.12
sobre Alpine y dependencias bloqueadas con hashes.

Cada servicio tiene `.dockerignore` para acotar su contexto de construcción y
excluir dependencias locales, resultados de build y otros archivos innecesarios.

El pipeline publica seis imágenes en Docker Hub y las identifica por digest.
El manifest vincula esos digests con un commit para promover el mismo contenido
entre ambientes. PostgreSQL y Redis usan imágenes externas también fijadas por
digest en la configuración de despliegue.

## Ambientes AWS

| Ambiente | Función |
| --- | --- |
| Dev | Comprobar los cambios recién integrados. |
| Test | Validar integración, compra y seguridad antes de promover. |
| Prod | Ejecutar la versión aprobada del obligatorio. |

Cada ambiente tiene red, clúster ECS, EC2, secretos, discos y estado Terraform
propios. El servicio mantiene una tarea con ocho contenedores. Se comprobó
manualmente salud, cinco rutas HTTP, compra completa y conservación de la misma
orden tras apagar/encender en los tres. Al cierre operativo las tres EC2 estaban
detenidas; los discos conservados siguen facturándose.

La [guía AWS](docs/aws-academy.md) explica los recursos, acceso por Session Manager
y operación económica. La topología tiene una EC2 por ambiente y actualizaciones
con interrupción; no se presenta como una arquitectura de alta disponibilidad.

## CI/CD

GitHub Actions ejecuta build, pruebas, SonarCloud, Semgrep, Gitleaks, Checkov y
Trivy antes de publicar. Los mismos digests se promueven por **Dev → Test → Prod**,
con aprobación humana de Prod. La configuración del CD está adaptada localmente
a Terraform/ECS, pruebas por túneles SSM e intento de apagado al finalizar.
Test agrega una compra E2E y ZAP sobre UI y Admin.

La promoción real desde Actions aprobó CI, publicación y despliegue en los tres
ambientes, incluida la aprobación humana de Prod y el apagado de los hosts.
Configuración, gates, credenciales temporales y tratamiento de fallos están en
[CI/CD](docs/ci-cd.md), y los resultados en [validación](docs/ci-cd-validation.md).

## Observabilidad en Prod

Los seis servicios incorporan logs HTTP JSON sin datos sensibles. El código
Terraform permite activar en Prod un dashboard, dos alarmas de CPU/memoria y una
Lambda que publica avisos operativos en SNS, con registro CloudWatch y cola de
fallos. Los 13 recursos se crearon en Prod mediante un plan Terraform revisado,
sin modificar aplicación, red, EC2 o discos. La activación aplicada está preparada
en la configuración de Prod para integrar a `main` antes de otra promoción.
Se comprobaron métricas reales, logs JSON de los seis servicios y avisos Lambda/SNS.
Las alarmas se evaluaron con umbrales temporales del 1 % y se recuperaron con
datos reales tras restaurar 80/85. Se conserva la captura del dashboard y
aprobaron smoke y la consulta de cola sin pendientes. El usuario confirmó la
descarga de reportes y el apagado de los hosts; queda integrar la activación. Las
imágenes instrumentadas ya se promovieron a Dev, Test y Prod en la
[ejecución 46774385515](https://github.com/PablodeMelo1/Tero/actions/runs/46774385515). La
[guía de observabilidad y serverless](docs/observability.md) explica arquitectura,
runbooks, pruebas y límites.

## Desarrollo local

Se requiere Docker 24+ y Docker Compose v2.20+. Desde la raíz del proyecto:

```bash
docker compose up --build
```

| Acceso local | URL |
| --- | --- |
| Tienda | http://localhost:8080 |
| Admin | http://localhost:8081 |

`docker-compose.yml` conserva la configuración original de desarrollo, incluidos
puertos de datos publicados y credenciales de ejemplo. La configuración cloud
utiliza secretos de Parameter Store y no abre esos puertos. Las opciones locales
no describen la seguridad aplicada a Dev/Test/Prod en AWS; su revisión forma parte
del cierre de los requisitos de seguridad de la entrega.

`deploy/compose.yml` es la configuración parametrizada usada por la integración
CI y por las herramientas Compose anteriores. El workflow de despliegue actual
opera ECS; `deploy.sh` y `rollback.sh` de Compose no controlan sus revisiones.

Comandos de operación local:

```bash
docker compose logs -f catalog
docker compose up --build catalog
docker compose down
```

`down` detiene y elimina los contenedores del proyecto local, conservando sus
volúmenes. Agregar `-v` elimina los datos de esos volúmenes y no forma parte de
la operación de los ambientes AWS.

## Estructura relevante

```text
Tero/
├── src/                    # Los seis microservicios y sus Dockerfiles
│   └── telemetry/          # Contrato Go compartido de logs y middleware HTTP
├── .github/workflows/      # Pipeline, controles y despliegue reutilizable
├── .ci/                    # Políticas y configuración de herramientas
├── infra/                  # Módulos, variables y backends de Terraform
├── scripts/                # Validación, publicación, despliegue y operación
├── tests/                  # Pruebas de políticas y automatización
├── deploy/                 # Compose parametrizado para integración y flujo anterior
├── docs/                   # Arquitectura, operación y evidencia consolidada
├── docker-compose.yml      # Desarrollo local original
└── init-db.sql             # Inicialización de bases y permisos
```

## Alcance pendiente

La promoción ECS y la observabilidad/serverless ya fueron comprobadas en AWS.
Queda la integración de la activación de observabilidad,
además de TLS/exposición final, backups/restauración y rollback ejercitado. Las pruebas funcionales
actuales son por HTTP/API; el recorrido visual de navegador y el E2E cloud de
administración no están automatizados.

La [guía de evidencia](docs/ci-cd-validation.md) identifica qué está demostrado,
sus límites y qué falta comprobar. Las fuentes y herramientas de apoyo están
centralizadas en el [índice documental](docs/README.md#fuentes-y-herramientas).
