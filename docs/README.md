# Documentación de Tero

Estas guías explican la arquitectura, las decisiones, la operación y los
resultados del proyecto.

## Guías

| Guía | Contenido |
| --- | --- |
| [Proyecto y ejecución local](../README.md) | Servicios, prerrequisitos, variables y arranque. |
| [Infraestructura AWS Academy](aws-academy.md) | Recursos, redes, estados y operación por ambiente. |
| [Aplicación en ECS](ecs.md) | Contenedores, datos, secretos y recuperación. |
| [CI/CD](ci-cd.md) | GitHub Flow, pipeline, gates y promoción. |
| [Observabilidad y serverless](observability.md) | Logs, dashboard, alertas, Lambda y respuesta. |
| [Validación y evidencia](ci-cd-validation.md) | Pruebas, resultados y límites comprobados. |

Los diagramas de arquitectura, pipeline y estrategia Git están en las guías
de AWS y CI/CD. Las decisiones se explican junto a los componentes que afectan.

## Estado consolidado

La última promoción archivada es `67d4797`, del 04/12/2026: 23 jobs aprobados,
despliegue en Dev/Test/Prod, ocho contenedores sanos y apagado por ambiente.
Test aprobó compra E2E y ZAP. El
[reporte de release](evidence/release-validation-2026-12-04.json)
y los artefactos de Actions conservan los resultados.

El ensayo de observabilidad del 02/12 comprobó métricas, logs, dashboard,
disparo y recuperación de dos alarmas y publicación de avisos Lambda/SNS.
El rollback manual comprobó cambio de revisión, salud y restauración.
Cada evidencia identifica su versión y alcance; no acredita el estado actual
de AWS ni pruebas que no se realizaron.

## Mantenimiento

Mantener la guía temática cuando cambie la solución y conservar su evidencia.
Los procedimientos describen la operación vigente; los reportes contienen
el detalle de las ejecuciones. Las dependencias se actualizan junto con sus
locks y deben aprobar nuevamente pruebas y escaneos antes de publicar.

El despliegue vigente usa ECS. El Compose de `deploy/` se conserva porque CI
lo utiliza para integración; el arranque de desarrollo está en el README.

## Fuentes y herramientas

La documentación se basa en el código, las configuraciones, la letra y las
evidencias archivadas. Se utilizó **OpenAI Codex** como apoyo para código,
infraestructura, revisión de errores, pruebas y redacción. Las decisiones de
arquitectura, herramientas, alcance y operación corresponden a Pablo de Melo.
Las verificaciones reales y las pruebas con mocks se identifican por separado.
