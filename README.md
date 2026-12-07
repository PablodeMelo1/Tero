# Tero

Tero es una tienda en línea con catálogo, carrito, checkout, órdenes y un panel
de administración. Sus seis microservicios utilizan PostgreSQL y Redis.
El proyecto incluye pruebas, controles de calidad y seguridad, infraestructura
Terraform y despliegue en AWS Academy.

## Arquitectura de la aplicación

| Servicio | Tecnología | Función |
| --- | --- | --- |
| UI | TypeScript / Express | Tienda y acceso a las APIs internas. |
| Catalog | Go / Gin | Productos y categorías en PostgreSQL. |
| Carts | Python / FastAPI | Carritos en PostgreSQL. |
| Checkout | TypeScript / NestJS | Proceso de compra en Redis y creación de órdenes mediante Orders. |
| Orders | Go / Gin | Registro y consulta de órdenes en PostgreSQL. |
| Admin | TypeScript / Express | Administración con autenticación JWT. |

PostgreSQL y Redis completan los ocho contenedores. La UI se comunica con
Catalog, Carts, Checkout y Orders; Admin accede directamente a PostgreSQL.
El [diagrama de arquitectura](docs/aws-academy.md#arquitectura-de-un-ambiente)
y la [guía ECS](docs/ecs.md) explican las conexiones y los datos.

## Desarrollo local

Se requieren Git, Docker Engine 24+ y Compose v2.20+ con soporte de contextos
adicionales de build. Python 3 permite ejecutar las pruebas funcionales.
Los puertos 8080 y 8081 deben estar disponibles.

Desde la raíz del repositorio:

```bash
cp .env.example .env
chmod 600 .env
```

Completar `DB_PASSWORD`, `ADMIN_PASSWORD` y `ADMIN_JWT_SECRET` con tres valores
aleatorios diferentes de al menos 32 bytes, y definir `ADMIN_USERNAME`.
El archivo privado `.env` está excluido de Git; la aplicación exige esas
credenciales y no incluye valores de respaldo.

```bash
docker compose config --quiet
docker compose up --build -d --wait --wait-timeout 240
```

| Aplicación | Acceso |
| --- | --- |
| Tienda | http://127.0.0.1:8080 |
| Admin | http://127.0.0.1:8081 |

Solo UI y Admin publican puertos, ambos en loopback. PostgreSQL y Redis
permanecen en la red interna. Para detener el proyecto conservando sus datos:

```bash
docker compose down
```

Agregar `-v` elimina los volúmenes. Cambiar `DB_PASSWORD` en el archivo no cambia
la contraseña de una base ya inicializada: la rotación requiere coordinar
PostgreSQL y los servicios que lo utilizan.

### Comprobar el arranque local seguro

Para probar con datos separados de otro proyecto Compose:

```bash
docker compose -p tero-local-validacion config --quiet
docker compose -p tero-local-validacion up --build -d --wait --wait-timeout 240
docker compose -p tero-local-validacion ps
python3 scripts/smoke.py http://127.0.0.1:8080 http://127.0.0.1:8081
python3 scripts/e2e.py http://127.0.0.1:8080
docker compose -p tero-local-validacion down
```

Smoke consulta salud y rutas; E2E realiza una compra por API y conserva la orden.
El acceso al panel se comprueba entrando con las credenciales del `.env`,
consultando productos y órdenes y cerrando sesión. `config --quiet` valida
sin imprimir los secretos interpolados.

## Ambientes AWS y CI/CD

Dev, Test y Prod tienen red, clúster ECS, EC2, secretos, disco de datos y estado
Terraform propios. Cada ambiente utiliza una tarea de ocho contenedores.
La administración y las pruebas acceden mediante Session Manager.

GitHub Actions ejecuta build, pruebas, SonarCloud, Semgrep, Gitleaks, Checkov
y Trivy. Publica seis imágenes en Docker Hub y promueve los mismos digests por
**Dev → Test → aprobación humana → Prod**. Test agrega compra E2E y ZAP.
Las imágenes usan etapas de build separadas, bases reducidas y usuarios no root.

La última promoción archivada corresponde a `67d4797`, con
[23 jobs aprobados](https://github.com/PablodeMelo1/Tero/actions/runs/47241048722/attempts/2),
ocho contenedores sanos por ambiente y apagado de las EC2 al terminar.
Estos resultados corresponden al 04/12/2026; no describen disponibilidad actual.
Los discos y otros recursos conservados pueden seguir consumiendo crédito.

CloudWatch centraliza los logs. Prod cuenta con dashboard, dos alarmas de
CPU/memoria y una Lambda que publica avisos en SNS. El ensayo de alarmas es
del 02/12/2026 y se documenta por separado de la promoción posterior.

## Documentación y estructura

| Ruta | Contenido |
| --- | --- |
| `src/` | Microservicios, Dockerfiles y módulo Go compartido de telemetría. |
| `.github/workflows/`, `.ci/` | Pipeline, políticas y configuración de controles. |
| `infra/` | Módulos Terraform, variables y ejemplos de backend por ambiente. |
| `scripts/`, `tests/` | Automatización vigente y sus pruebas. |
| `deploy/compose.yml` | Stack temporal de integración utilizado por CI. |
| `docs/` | Arquitectura, operación y evidencia de validación. |

El [índice documental](docs/README.md) reúne las guías de instalación AWS, ECS,
CI/CD y observabilidad, los tres diagramas y las decisiones de diseño.

## Alcance pendiente

La solución tiene una EC2 por ambiente y actualizaciones con interrupción.
Quedan pendientes TLS y exposición pública, backups/restauración, carga,
CRUD completo de Admin en AWS y persistencia independiente de Redis.
El rollback manual tiene evidencia de revisión y salud, pero no de compra
durante el ensayo ni de un plan final sin drift.

`main` exige PR y CI; las revisiones ajenas requeridas por la letra siguen
pendientes de aclaración docente por trabajo individual. También falta comprobar
la rotación de cualquier credencial histórica que haya sido real.
La [guía de validación](docs/ci-cd-validation.md) distingue resultados y límites.
