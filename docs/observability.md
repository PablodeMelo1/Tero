# Observabilidad y automatización de alertas

## Resultado y estado de validación

CloudWatch centraliza los logs, muestra métricas en un dashboard y evalúa dos
alarmas de recursos. Una Lambda prepara avisos y los publica en SNS.
El módulo Terraform `observability` está activo en Prod mediante
`enable_observability=true`. Dev y Test reciben la instrumentación de aplicación.

El ensayo del 02/12/2026, sobre `ca8c0af`, comprobó telemetría, dashboard,
disparo y recuperación de alarmas y avisos aceptados por SNS.
Los límites de CPU/memoria se restauraron a 80/85.
La [evidencia](evidence/observability-prod-validation-2026-12-02.json)
y la [captura](evidence/observability-prod-dashboard-2026-12-02.png)
conservan sus resultados.

La promoción posterior `67d4797`, del 04/12, conservó los recursos y aprobó
salud, pruebas y apagado por ambiente. No repitió el ensayo de alarmas.
El [reporte de release](evidence/release-validation-2026-12-04.json)
identifica ese despliegue.

## Arquitectura implementada

```mermaid
flowchart LR
    App[Seis microservicios: logs JSON] --> Driver[awslogs]
    DB[PostgreSQL y Redis: logs nativos] --> Driver
    Driver --> Logs[CloudWatch Logs]
    ECS[ECS: CPU y memoria] --> Metrics[CloudWatch Metrics]
    EC2[EC2: red] --> Metrics
    Logs --> Dash[Dashboard de Prod]
    Metrics --> Dash
    Metrics --> Alarms[Alarmas CPU y memoria]
    Alarms -->|ALARM y OK| Lambda[Lambda: preparar respuesta]
    Lambda --> SNS[SNS: avisos]
    Lambda --> Receipt[Logs de procesamiento]
    Lambda -. fallos agotados .-> Queue[SQS: cola de fallos]
```

Se aprovechan servicios administrados sin agregar servidores de monitoreo.
El diseño conserva ECS sobre EC2 y los ocho contenedores por ambiente.

## Logs y privacidad

Los seis microservicios emiten registros HTTP JSON con servicio, ambiente,
fecha, severidad, ruta normalizada, estado y duración. Se omiten cuerpos,
cabeceras, credenciales e identificadores de clientes. PostgreSQL y Redis
conservan sus formatos nativos en el mismo grupo de aplicación.

`/health` y `/metrics` se excluyen de los registros HTTP para reducir ruido.
Los logs permiten buscar errores y tiempos de respuesta por servicio.
Terraform conserva las consultas `tero-prod/http-by-service` y
`tero-prod/errors`. Por ejemplo, para revisar rechazos de Admin:

```text
fields @timestamp, service, route, status, duration_ms
| filter service = 'admin' and event = 'http_request' and status = 401
| sort @timestamp desc
| limit 50
```

Los logs de aplicación se retienen tres días y los de Lambda catorce.
Las métricas y los eventos ECS complementan estos registros durante el diagnóstico.

## Métricas y dashboard

El dashboard `tero-prod-operations` reúne CPU y memoria ECS, red EC2,
estado de alarmas, invocaciones/fallos de Lambda y SQS, solicitudes,
latencia p95 y errores por servicio. Tiene ocho paneles.

CPU y memoria son métricas agregadas del servicio ECS, no de cada contenedor.
Los paneles de aplicación consultan Logs Insights; no crean métricas
personalizadas. Los endpoints Prometheus existentes no implican que se haya
desplegado un recolector Prometheus.

Los períodos de apagado pueden dejar huecos sin muestras; no significan
consumo cero. Los recursos conservados y las consultas pueden consumir crédito.
Referencias: [métricas ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/available-metrics.html)
y [Logs Insights](https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/AnalyzingLogData.html).

## Alarmas y respuesta

| Alarma | Condición | Evaluación |
| --- | --- | --- |
| `tero-prod-cpu-high` | CPU ECS promedio ≥80 % | 2 de 3 períodos de 60 segundos. |
| `tero-prod-memory-high` | Memoria ECS promedio ≥85 % | 2 de 3 períodos de 60 segundos. |

Ambas usan `notBreaching` ante ausencia de datos para contemplar el apagado
del laboratorio. Un estado OK sin muestras recientes no demuestra salud;
hay que comprobar datos actuales y una respuesta funcional.

### CPU

Confirmar host encendido y muestras recientes. Comparar consumo con tráfico,
latencia, errores y eventos ECS. Desde SSM, `docker stats --no-stream` ayuda
a identificar el contenedor responsable. Corregir la causa, revisar la release
si corresponde y comprobar salud y smoke después de intervenir.

### Memory

Revisar consumo por contenedor, reinicios, eventos OOM y límites.
Identificar si el origen está en la aplicación, PostgreSQL o Redis.
No borrar volúmenes para liberar memoria. Tras corregir la causa, comprobar
salud, datos persistentes y smoke o compra según el incidente.
La [guía ECS](ecs.md#recuperación-y-límites) explica la recuperación de versiones.

## Lambda y entrega de avisos

CloudWatch invoca `tero-prod-alarm-handler` al pasar una alarma a ALARM u OK.
La función valida el origen y prepara un aviso con ambiente, alarma, estado,
fecha y pasos de respuesta. Lo publica en SNS y registra el resultado en
`/aws/lambda/tero-prod-alarm-handler`.

La función utiliza el rol Academy existente. Tiene dos reintentos asíncronos
y una cola cifrada `tero-prod-alarm-failures` para eventos agotados.
La automatización orienta al operador; no reinicia servicios ni modifica datos.

SNS no tiene suscripciones humanas configuradas. Una publicación aceptada
no demuestra recepción por correo. La entrega real a la cola de fallos tampoco
fue ensayada; los reintentos pueden producir avisos duplicados.
Referencias: [acciones Lambda de CloudWatch](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-actions-Lambda.html)
y [reintentos asíncronos](https://docs.aws.amazon.com/lambda/latest/dg/invocation-async-error-handling.html).

## Aplicación desde CloudShell

Los cambios del módulo requieren un plan de infraestructura, separado del CD
de aplicación. Se necesitan Academy activo, cuenta/región correctas, backends
configurados y permisos del rol existente. Mantener código y reportes en una
carpeta persistente, fuera de `/tmp`.

Antes del plan, validar Terraform y recuperar la release vigente desde los
outputs del backend inicializado. Este ejemplo guarda solo nombres e imágenes:

```bash
bash scripts/validate-infra.sh
mkdir -p reports release
bash scripts/terraform.sh prod output > reports/prod-before-observability.json
prod_commit=$(jq -er '.application.value.commit' reports/prod-before-observability.json)
prod_revision=$(jq -er '.application.value.task_definition_arn' reports/prod-before-observability.json)

aws ecs describe-task-definition --task-definition "$prod_revision" \
  --region us-east-1 --query 'taskDefinition.containerDefinitions[].{name:name,image:image}' \
  --output json --no-cli-pager > reports/prod-images.json

jq --arg commit "$prod_commit" '{
  commit: $commit,
  images: (map(select(.name != "db" and .name != "redis")) |
    map({key: (if .name == "carts" then "cart" else .name end), value: .image}) |
    from_entries)
}' reports/prod-images.json > release/manifest.json

python3 scripts/prepare-ecs.py prod --manifest release/manifest.json --commit "$prod_commit"
bash scripts/terraform.sh prod plan
```

Revisar que el plan conserve la release y no destruya ni reemplace red, host,
disco o servicio. Conservar el ZIP generado por `archive_file` hasta el apply.
Si el plan actualiza la aplicación, encender Prod antes de aplicarlo.
El comando `bash scripts/terraform.sh prod apply` pide confirmar el ambiente.

Mantener `enable_observability=true` mientras el módulo exista. Cambiarlo a
false propone eliminar recursos; no apaga EC2. La [guía AWS](aws-academy.md)
explica el inicio y cierre de los hosts.

## Comprobación en Prod y evidencia

Con Prod encendido, ejecutar smoke y generar tráfico en los seis servicios,
incluido un 401 controlado de Admin. Esperar métricas y logs recientes y ejecutar:

```bash
python3 scripts/check-observability.py --minutes 15
```

El script consulta cuenta, estado, métricas reales, logs, dashboard, alarmas
y Lambda. Solo escribe `reports/observability.json` al aprobar; no enciende
hosts ni publica avisos.

El ensayo archivado redujo temporalmente los umbrales al 1 % para evaluar
las alarmas con datos reales. Al restaurar 80/85 ambas volvieron a OK.
Lambda publicó cuatro avisos ALARM/OK aceptados por SNS; el cierre mostró
catorce puntos por métrica y la cola sin mensajes en sus contadores aproximados.
Esto comprueba el circuito de alertas, no saturación ni rendimiento bajo carga.

Para repetirlo, revisar planes limitados a las dos alarmas, guardar valores
y transiciones y restaurar los umbrales normales. Forzar el estado con
`SetAlarmState` solo prueba las acciones; no demuestra evaluación de métricas.
Al finalizar, verificar salud y configuración, conservar evidencia saneada y
detener el host mediante `lab-power.sh`.

![Dashboard de Prod durante el ensayo del 02/12/2026](evidence/observability-prod-dashboard-2026-12-02.png)

## Validación local y límites

Las pruebas de automatización comprueban el contrato de logs, la validación
del evento Lambda y el manejo de errores con servicios simulados.
Los resultados reales de AWS pertenecen al ensayo identificado arriba.
No hay recepción humana de SNS, entrega fallida a SQS ni pruebas de carga
comprobadas. Las promociones posteriores conservan el módulo sin repetir
automáticamente el ensayo de alarmas.
