# Observabilidad y automatización de alertas

## Resultado y estado de validación

El código prepara logs JSON para los seis microservicios, un dashboard de Prod,
dos alarmas de recursos y una Lambda que transforma sus cambios de estado en
avisos operativos. Los recursos nuevos están definidos en el módulo Terraform
`observability`, con activación explícita mediante `enable_observability=true`.
El valor predeterminado es `false`: incorporar este código no crea recursos por sí
solo. Dev y Test reciben la instrumentación de aplicación al promover las imágenes;
dashboard, alarmas, Lambda, SNS y cola de fallos se reservan para Prod.

**CI aprobado; aplicación y demostración en AWS pendientes.** La
[ejecución 46731189202](https://github.com/PablodeMelo1/Tero/actions/runs/46731189202)
aprobó el commit `36b96a823d4f8c4c88195ef800f39fc29e5e4927`: pruebas, Terraform
con mocks, seguridad, SonarCloud, builds y escaneos de seis imágenes, integración
y compra E2E. Tras integrar la PR #28, la
[ejecución de main 46750870259](https://github.com/PablodeMelo1/Tero/actions/runs/46750870259)
aprobó CI y publicó las imágenes, pero el reintento de Dev falló al comprobar
el estado de la revisión. La consulta de ECS compartida mostró `tero-dev:2`
en `IN_PROGRESS`; Test y Prod no se ejecutaron. La corrección local de la espera
se explica en [CI/CD](ci-cd.md#cómo-despliega-el-job-ecs).
La promoción AWS registrada en
[validación](ci-cd-validation.md#promoción-automática-comprobada-y-límites)
corresponde a la release anterior y no demuestra esta instrumentación. Todavía
deben comprobarse permisos de Academy, datos reales del dashboard, disparos de
alarmas, procesamiento Lambda y recuperación.

Esta guía cubre TERO-050 a TERO-055. Su cierre requiere conservar evidencias reales;
tener código o forzar un estado de alarma no completa todos esos criterios.

## Arquitectura preparada

```mermaid
flowchart LR
    App[Seis microservicios: JSON por stdout] --> Driver[Driver awslogs existente]
    Driver --> Logs[CloudWatch Logs: application]
    ECS[ECS: CPU y memoria del servicio] --> Metrics[CloudWatch Metrics]
    EC2[EC2: red del host] --> Metrics
    Logs --> Dash[Dashboard de Prod]
    Metrics --> Dash
    Metrics --> Alarms[Dos alarmas: CPU y memoria]
    Alarms -->|ALARM y OK| Lambda[Lambda: validar y agregar respuesta]
    Lambda --> SNS[SNS: avisos operativos]
    Lambda --> Receipt[Logs JSON de procesamiento]
    Lambda -. fallos agotados .-> Queue[SQS: eventos fallidos]
```

El dibujo representa el código preparado, no una confirmación de despliegue.
La base conserva ECS sobre una EC2 por ambiente y ocho contenedores por tarea.
No agrega agentes, servidores de monitoreo, puertos públicos, NAT ni balanceadores.
PostgreSQL y Redis siguen enviando sus logs nativos al mismo grupo; el formato
JSON de solicitudes se aplica a los seis servicios de aplicación.

## Logs y privacidad

Cada solicitud de aplicación genera un objeto JSON en una línea con `timestamp`,
`severity`, `service`, `environment`, `event=http_request`, `method`, `route`,
`status` y `duration_ms`. `service=cart` identifica al contenedor ECS `carts`.
Terraform agrega `TERO_ENVIRONMENT` a la configuración; fuera de ECS el valor
predeterminado es `local`.

Las rutas usan plantillas como `/checkout/:customerId`, `/carts/{customer_id}`
o una familia fija como `/api/orders/*`. No se serializan URLs completas, queries,
cuerpos, cabeceras, cookies, IP, credenciales, SQL ni mensajes de excepciones que
puedan contenerlos. Un 4xx se registra como `WARN`; un 5xx, como `ERROR`.
UI/Admin/Checkout registran como 499 una conexión cerrada antes de terminar.
`/health` y `/metrics` se excluyen de los registros HTTP para reducir ruido.

Catalog y Orders comparten `src/telemetry`, un módulo Go con `slog` y middleware
Gin. Se desactiva el logger SQL por defecto para evitar parámetros en los logs.
Cart usa middleware ASGI y un formatter JSON para Uvicorn. Checkout utiliza un
logger de Nest que omite mensajes y stacks arbitrarios; los errores de Redis se
identifican mediante eventos fijos. Admin deriva los rechazos de sus handlers
asíncronos al manejador de errores seguro de Express.

La contrapartida es que estos logs no contienen el detalle de una consulta SQL ni
el stack completo de una excepción. El diagnóstico combina servicio, evento,
estado HTTP, latencia, métricas y eventos ECS; cualquier inspección adicional
debe evitar copiar datos sensibles. Los logs de runtime de Cart identifican
componente y severidad sin reproducir el mensaje original.

CloudWatch permite buscar los campos JSON directamente en
[Logs Insights](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AnalyzingLogData.html).
Terraform conserva dos consultas: `tero-prod/http-by-service` y `tero-prod/errors`.
Ejemplo para revisar rechazos de autenticación sin registrar credenciales:

```text
fields @timestamp, service, environment, route, status, duration_ms
| filter service = 'admin' and event = 'http_request' and status = 401
| sort @timestamp desc
| limit 50
```

## Métricas y dashboard

Se usan `AWS/ECS/CPUUtilization` y `MemoryUtilization`, con dimensiones exactas
`ClusterName=tero-prod` y `ServiceName=tero-prod`. Son métricas del servicio
completo: no permiten atribuir consumo a un contenedor particular. El porcentaje
se calcula respecto de las reservas de la tarea, no de toda la RAM/CPU de EC2.
[ECS publica estas métricas cada minuto cuando hay tareas RUNNING](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/available-metrics.html).

El dashboard `tero-prod-operations` contiene ocho paneles:

| Panel | Cómo se interpreta |
| --- | --- |
| Contexto | Explica ambiente, reservas, apagados y alcance. |
| CPU y memoria ECS | Uso agregado del servicio en períodos de un minuto. |
| Red EC2 | Bytes de entrada/salida por cinco minutos, usando monitoreo básico. |
| Alarmas | Estado de las dos alarmas de recursos. |
| Lambda y fallos | Invocaciones, errores, errores de envío a DLQ y mensajes pendientes en SQS. |
| Solicitudes por servicio | Logs Insights agrupa solicitudes cada cinco minutos. |
| Latencia p95 | Tiempo de atención HTTP por servicio a partir de los logs. |
| Errores recientes | Eventos `WARN`/`ERROR`, con ruta y estado cuando corresponda. |

Los paneles de Logs Insights consultan logs al visualizar el dashboard; no crean
series de métricas personalizadas. El tráfico de UI y de sus backends cuenta como
solicitudes de servicios diferentes, no como compradores únicos. Los healthchecks
no integran esas cuentas. Los endpoints Prometheus existentes de Catalog, Cart y
Orders se conservan, pero esta solución no incorpora un recolector Prometheus.

Los logs de aplicación se retienen tres días; los avisos y errores de Lambda,
catorce días. La ventana de dos semanas permite investigar las alertas entre
sesiones del laboratorio sin ampliar la retención de los seis servicios. Alarmas, dashboard,
consultas, ingesta, Lambda, SNS/KMS y SQS pueden consumir crédito aun cuando no
haya una EC2 encendida; no se supone una bonificación de Free Tier ni un saldo.
Consultar [precios de CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) y el
consumo real del laboratorio. Se mantiene Container Insights desactivado y se
acota la ventana de consulta, sin añadir capacidad permanente.

## Alarmas y respuesta

| Alarma | Condición predeterminada | Ventana | Datos ausentes |
| --- | --- | --- | --- |
| `tero-prod-cpu-high` | CPU ECS promedio ≥ 80% | 2 de 3 períodos de 60 segundos | `notBreaching` |
| `tero-prod-memory-high` | Memoria ECS promedio ≥ 85% | 2 de 3 períodos de 60 segundos | `notBreaching` |

Ambas cubren uso de recursos, una categoría admitida por la letra. No son alarmas
de disponibilidad ni garantizan que una compra funcione. `notBreaching` permite
apagar Academy sin declarar una saturación por falta de métricas. Por el mismo
motivo, un estado `OK` puede resultar de un apagado o de telemetría ausente:
confirmar datos recientes y ejecutar smoke antes de dar un incidente por resuelto.
Los valores son umbrales iniciales, pendientes de calibración con tráfico real.

### CPU

Confirmar que el host está encendido y que hay datos recientes. Comparar CPU con
tráfico, p95 y errores, y consultar eventos ECS y logs por servicio. Acceder por
SSM y utilizar `docker stats --no-stream` para identificar el consumo por
contenedor; la gráfica ECS agrega los ocho. Si el origen es una prueba, detener
esa carga. Si coincide con una release defectuosa, evaluar volver a una release
compatible siguiendo el procedimiento de recuperación disponible; el workflow
manual de rollback todavía está pendiente. Verificar revisión, salud, métricas y
smoke después de intervenir, y registrar causa y resultado.

### Memory

Confirmar datos recientes y revisar eventos ECS por salida del proceso u OOM.
Consultar consumo por contenedor mediante SSM, límites y cambios respecto de la
release anterior. Identificar si la presión corresponde a aplicación, PostgreSQL
o Redis antes de intervenir. No borrar `/srv/tero` ni volúmenes para liberar
memoria. Revisar una posible fuga o ajustar límites mediante un plan acotado,
respetando la memoria del host. Tras la intervención, comprobar salud, compra o
smoke según el caso, datos recientes y continuidad de los datos persistentes.

## Lambda y entrega de avisos

CloudWatch invoca directamente `tero-prod-alarm-handler` en transiciones a
`ALARM` y `OK`. Su política permite únicamente los dos ARN de alarma y la cuenta
Academy, con el principal
[`lambda.alarms.cloudwatch.amazonaws.com`](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-actions-Lambda.html).
La función también comprueba origen, cuenta, región, nombre, ARN, estado y fecha
del evento. No publica `reason`, configuración ni campos arbitrarios recibidos.

El aviso agrega ambiente, alarma, estado, fecha, un identificador estable, enlace
al dashboard y pasos de respuesta. Lo publica en `tero-prod-operations` de SNS y
registra el recibo en `/aws/lambda/tero-prod-alarm-handler` únicamente después de
que SNS acepte `Publish`. Se usa Python 3.12, 128 MiB, timeout de 30 segundos y
concurrencia reservada de dos. El SDK del runtime se reutiliza con timeouts y
reintentos acotados; no se agregaron dependencias externas al paquete de la función.

SNS utiliza `alias/aws/sns`; no se crea una clave KMS propia. **No hay suscripciones
humanas configuradas.** El registro CloudWatch permite inspeccionar los avisos
aceptados; SNS queda preparado como destino para una integración posterior.
Aceptar una publicación no demuestra recepción por correo o por otro consumidor,
y SNS no funciona como archivo consultable de mensajes. Cualquier destinatario
debe configurarse expresamente y comprobar su suscripción y recepción.

Lambda puede reintentar dos veces errores de ejecución, con edad máxima del
evento de una hora. Los eventos agotados se envían a la cola cifrada
`tero-prod-alarm-failures`, con retención de un día. Los errores se propagan con
un mensaje fijo y el tipo de excepción para activar ese tratamiento sin imprimir
el payload ni el mensaje original.
Los [reintentos asíncronos](https://docs.aws.amazon.com/lambda/latest/dg/invocation-async-error-handling.html)
pueden duplicar entregas: el identificador del aviso es estable, pero no hay una
base de deduplicación ni garantía de exactamente una notificación. Revisar también
`DeadLetterErrors`: si faltan permisos de envío, la cola no protege ese evento.

La automatización orienta al operador; no reinicia servicios, modifica secretos
ni corrige incidentes automáticamente. Esto evita una intervención sobre los
datos sin diagnóstico y mantiene un propósito serverless concreto de observabilidad.

## Aplicación desde CloudShell

Se necesita la cuenta `975050188085`, región `us-east-1`, sesión Academy vigente,
backends ya configurados y el manifest/app.tfvars de la release elegida. Verificar
primero la cuenta y el trust de `LabRole` mediante consultas de solo lectura.
Lambda requiere que ese rol admita `lambda.amazonaws.com`, escritura de logs,
`sns:Publish` sobre el tópico, uso de la clave administrada SNS y `sqs:SendMessage`
sobre la cola. Terraform también necesita crear los recursos y pasar `LabRole`.
No se crea, adjunta ni modifica ninguna política IAM. Si Academy impide esas
operaciones, conservar el error y resolver la limitación del laboratorio.

Primero aprobar los checks de la rama y promover las imágenes instrumentadas.
Los builds Go necesitan el contexto nombrado `telemetry`: Actions y Compose ya lo
declaran. Un build manual desde la raíz usa, por ejemplo:

```bash
docker build --build-context telemetry=./src/telemetry -t tero-catalog:local ./src/catalog
```

El módulo compartido evita duplicar el contrato Go; los
[contextos nombrados de Docker](https://docs.docker.com/build/concepts/context/#named-contexts)
permiten copiarlo sin ampliar el contexto principal de cada servicio.

En CloudShell, validar el código de infraestructura antes de aplicar:

```bash
bash scripts/validate-infra.sh
```

El script agrega la validación y los planes con mocks del módulo nuevo, reutilizando
los providers de la raíz. El provider `archive` está fijado en 2.7.1; los hashes
ZIP del lock provienen de los
[checksums oficiales](https://releases.hashicorp.com/terraform-provider-archive/2.7.1/terraform-provider-archive_2.7.1_SHA256SUMS).
Se comprobaron los ZIP descargados contra los hashes del lock y Terraform
inicializó los providers desde un mirror temporal. El sandbox impide abrir los
sockets del protocolo de plugins, por lo que la validación de esquema y los
planes con mocks requieren el runner de CI o CloudShell.

Activar `enable_observability = true` en `infra/environments/prod.tfvars` como
cambio revisable. Generar y revisar el plan con la release actual; comprobar que
no destruye ni reemplaza red, host, disco o servicio. `archive_file` genera el
ZIP durante el plan, por lo que debe conservarse hasta el apply. Encender Prod
para que cualquier actualización de tarea alcance estabilidad y aplicar el plan
revisado. La [operación AWS](aws-academy.md) explica los comandos y precauciones.

El CD de aplicación rechaza creaciones o modificaciones de infraestructura ajena
a la tarea/servicio, incluidas estas alarmas o Lambda. Aplicar esa infraestructura
por el flujo Terraform revisado y mantener versionada su activación antes de la
siguiente promoción. Dejar `false` sobre un estado donde ya existe el módulo
propone destruirlo y también bloquea el CD; no es un interruptor para apagar EC2.
Futuros cambios a Lambda, dashboard o alarmas requieren el mismo flujo de revisión.

## Comprobación en Prod y evidencia

Con Prod encendido y la release instrumentada, ejecutar smoke y generar tráfico
en los seis servicios mediante los accesos SSM existentes. Smoke recorre Checkout,
Catalog, Carts y Orders a través de UI; agregar una petición a Admin `/auth/me`
sin cookie produce un 401 controlado y un registro JSON sin acceder a datos.
Esperar la ingesta de logs y las métricas de ECS. Desde CloudShell:

```bash
python3 scripts/check-observability.py --minutes 15
```

Este comando verifica cuenta y estado, host encendido, puntos reales de CPU y
memoria, los ocho paneles, configuración/dimensiones/acciones de las dos alarmas,
registros JSON de los seis servicios y Lambda activa con `LabRole`. No enciende
capacidad ni publica avisos. Rechaza una ventana sin métricas, servicios sin logs,
registros ajenos al contrato y alarmas distintas de las definidas. Solo al aprobar
escribe `reports/observability.json`, sin copiar mensajes crudos.

Guardar la captura del dashboard con un rango que incluya tráfico, un error
controlado encontrado mediante filtros y el reporte. Las pruebas siguientes
tienen alcances diferentes:

1. **Entrega de avisos.** Con las alarmas inicialmente en `OK` y sin incidentes,
   utilizar `aws cloudwatch set-alarm-state` sobre cada nombre para simular
   `ALARM`. Observar su historial, el aviso procesado en los logs de Lambda y
   la publicación SNS. Comprobar también la transición posterior a `OK`.
   [SetAlarmState](https://docs.aws.amazon.com/AmazonCloudWatch/latest/APIReference/API_SetAlarmState.html)
   modifica temporalmente el estado y ejecuta acciones; puede volver al estado
   evaluado en segundos. Registrar esta prueba como simulación de entrega:
   **no demuestra el umbral, el tráfico ni una saturación real**.
2. **Evaluación y recuperación.** Medir primero CPU y memoria reales. En una
   sesión de ensayo, bajar temporalmente `observability_thresholds` a valores
   positivos menores que las mediciones observadas. Revisar y aplicar un plan
   que solo cambie los dos umbrales; esperar la evaluación de dos de tres minutos
   y comprobar las acciones. Restaurar 80/85 mediante otro plan revisado y
   demostrar recuperación con puntos reales por debajo del umbral. Registrar
   valores, tiempos, transiciones, avisos y diagnóstico con los runbooks.
   Este ensayo valida evaluación sobre datos reales con sensibilidad temporal;
   no demuestra que la aplicación soporta una carga alta.

No inyectar métricas artificiales en `AWS/ECS`, ni forzar un agotamiento de memoria
del host de Prod. Tras el ensayo, verificar configuración normal con el script,
salud y ausencia de mensajes pendientes en la cola, conservar evidencia y apagar
el host por `lab-power.sh`. Los logs y la cola vencen: exportar evidencia saneada
antes de los plazos de retención. No exportar state, planes, secretos o eventos
crudos de una cola sin revisar su contenido.

## Validación local y límites

Las 16 pruebas Python nuevas comprueban el contrato ASGI y la privacidad de Cart,
identidad/fecha/estado del evento, avisos CPU/memoria y recuperación, ID estable,
publicación saneada, propagación segura de errores, reutilización del cliente
SNS y rechazo de evidencia cloud incompleta. Las nueve pruebas TypeScript de
observabilidad ejercitan resultados HTTP, cierres, rutas, redacción de datos y
errores seguros, con 100% de cobertura local en los módulos de logging ejercitados;
los tres proyectos compilan y la suite de Checkout aprueba. Ese porcentaje no
describe toda la aplicación ni el gate remoto. Se agrega una prueba Go del módulo
compartido y planes Terraform con mocks para alarmas, permisos, cifrado,
retención, concurrencia, dashboard y umbrales válidos.

La configuración corregida pasa `terraform fmt -check` con Terraform 1.14.3.
El módulo Go compartido tiene `go.mod` y `go.sum` propios, generados con Go
1.26.11, y puede resolver su grafo con `go list -mod=readonly -m all` y compilar
de forma independiente. Sus versiones transitivas conservan los mínimos ya
seleccionados en Catalog; Orders se alinea con ese grafo al usar el módulo.
CI comprueba ese módulo antes de las pruebas de Catalog y suma su lock al cache.

Los tres proyectos Node fijan `cross-spawn` en 7.1.0 mediante overrides npm o
resolutions Yarn, con locks regenerados por sus gestores. Esto corrige el
hallazgo CRITICAL registrado por Trivy en 7.0.6; el gate sigue incluyendo las
dependencias de desarrollo y no se agregó ninguna excepción al CVE.

El entorno local no tiene Docker accesible ni las dependencias Python de Cart.
Las herramientas Go y Terraform se prepararon temporalmente para estas
comprobaciones; sus descargas y dependencias se contrastaron con checksums.
La suite Python ejecutó
129 pruebas: 128 aprobaron y una conserva un fallo previo al abrir un socket
local; las suites HTTP existentes de UI y
Admin también requieren sockets que el sandbox bloquea. No se omitieron esos
controles en CI. Tampoco se ejecutaron aquí builds de contenedores, escáneres ni
SonarCloud. En cambio, el runner de la [PR #28](https://github.com/PablodeMelo1/Tero/pull/28)
aprobó todos esos controles para `36b96a8`, incluida la validación de esquema y
los planes Terraform con mocks, las suites HTTP y la prueba Python que no puede
abrir un socket aquí. También aprobó los builds y escaneos de las seis imágenes
y la integración con compra completa. La
[evidencia consolidada](ci-cd-validation.md#ci-de-observabilidad-y-serverless)
identifica alcance y artefactos; cada commit futuro debe repetir sus controles.
El diagrama Mermaid se revisó como código, sin comprobar su renderizado.
Estos resultados no demuestran un despliegue AWS.

El bloque sigue parcial hasta aplicar la infraestructura y conservar las pruebas
reales descritas. Persisten además los límites de la solución general: sin alta
disponibilidad, TLS final, backups/restauración probada ni rollback manual
ejercitado. Esta implementación no convierte el laboratorio en una operación
productiva continua ni valida por sí sola toda la rúbrica.
