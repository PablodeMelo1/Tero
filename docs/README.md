# Documentación de Tero

Estas guías explican la solución construida, sus decisiones y la evidencia que
permite defenderla. Cada tema describe el estado vigente y las operaciones
necesarias para mantenerlo, sin depender de una crónica del trabajo.

## Cómo leer la solución

| Guía | Pregunta que responde |
| --- | --- |
| [Proyecto y aplicación](../README.md) | ¿Qué hace Tero, cómo se comunican sus servicios y cómo se ejecuta localmente? |
| [Infraestructura AWS Academy](aws-academy.md) | ¿Cómo quedaron separados Dev, Test y Prod, y por qué se eligieron esos recursos? |
| [Aplicación en ECS](ecs.md) | ¿Cómo corren los ocho contenedores y qué pasa con versiones, secretos, datos y reinicios? |
| [CI/CD](ci-cd.md) | ¿Cómo se valida, publica y promueve una release y qué bloquea su avance? |
| [Observabilidad y serverless](observability.md) | ¿Cómo funcionan los logs, métricas, dashboard y avisos aplicados en Prod, qué se probó y cuáles son sus límites? |
| [Validación y evidencia](ci-cd-validation.md) | ¿Qué se comprobó realmente y qué falta demostrar? |

## Estado consolidado

| Objetivo | Resultado disponible |
| --- | --- |
| Containerización | Seis imágenes optimizadas y referencias inmutables publicadas para la release validada. |
| Seguridad local | Compose exige credenciales externas; DB/Redis sin puertos publicados y UI/Admin solo en loopback. Admin rechaza secretos ausentes. PR #31 integrada y promovida como `6029368` en los tres ambientes; corrección BusyBox, reescaneos y compra E2E aprobados. Arranque local, smoke, compra persistida, login/consulta/logout de Admin y detención confirmados por el usuario. Revisión de credenciales históricas pendiente. |
| Infraestructura | Tres ambientes AWS con redes, clústeres, hosts, secretos, discos y estados propios. |
| Aplicación en AWS | Ocho contenedores sanos, cinco rutas HTTP, compra y conservación de una orden tras apagar/encender en cada ambiente. |
| Operación económica | Los tres jobs de despliegue confirmaron el apagado de sus EC2 al terminar; se conservan discos y datos. |
| CD hacia ECS | Promoción real aprobada en Actions: Dev → Test → aprobación humana → Prod, con validación y apagado por ambiente. |
| Protección de `main` | Ruleset activo verificado por API: PR, conversaciones resueltas, Required CI gate de Actions, rama actualizada y bloqueo de borrado/force push, sin bypass. Cero aprobaciones provisionalmente; revisión ajena pendiente de aclaración docente por trabajo individual. |
| Observabilidad y serverless | Dashboard, métricas/logs, alarmas y avisos comprobados. Umbrales restaurados a 80/85, smoke aprobado y cola sin pendientes en la consulta. Activación integrada en `main` y conservada por las promociones posteriores; el ensayo de alarmas pertenece a la release anterior. |
| Rollback manual | Test `:3 → :2 → :3` ensayado desde la consola AWS: cambio real, salud y restauración verificados. Compra/smoke durante el ensayo y comprobación de drift pendientes. |

La misma release fue promovida por el pipeline a los tres ambientes. Promover
código y separar sus datos son responsabilidades distintas: el pipeline mueve
imágenes y cada ambiente conserva sus secretos y almacenamiento.

Las restricciones de ramas de los tres GitHub Environments se verificaron
desde el CD y GitHub registró la aprobación de Pablo para Prod. La
[evidencia consolidada](ci-cd-validation.md#promoción-automática-comprobada-y-límites)
identifica el commit, los jobs y los artefactos de esta validación.
La [guía de observabilidad](observability.md) distingue las imágenes promovidas
de los recursos de monitoreo creados y su demostración comprobada en AWS. TLS, backups y recuperación
también conservan sus pendientes propios.

## Criterio de mantenimiento

La documentación se consolida al completar objetivos o cambiar de forma relevante
una solución. Se mantiene la guía temática con arquitectura, funcionamiento,
decisiones, validación y límites. Los procedimientos se incluyen cuando ayudan
a operar o recuperar el sistema. Los logs extensos pertenecen a reportes y
artefactos, y las conclusiones relevantes se resumen en la guía de evidencia.

Cuando una representación visual facilite comprender la arquitectura o sus
flujos, las guías incorporan diagramas Mermaid con una explicación breve,
diferenciando los componentes implementados de los que todavía están propuestos.

La regla está definida en [AGENTS.md](../AGENTS.md) y la skill
[documentar-implementaciones](../.agents/skills/documentar-implementaciones/SKILL.md).
Una actualización documental no equivale a ejecutar de nuevo los servicios,
los escáneres ni el pipeline; el alcance de cada evidencia debe mantenerse claro.

## Fuentes y herramientas

La descripción se basa en el código y configuración del repositorio, la letra
del obligatorio y las salidas y reportes disponibles. Las referencias oficiales
se enlazan en las guías donde sustentan una decisión o comportamiento.

Se utilizó Codex como apoyo para preparar código, infraestructura, pruebas,
análisis y documentación. Los resultados reales de AWS provienen de operaciones
y salidas compartidas desde el laboratorio; los resultados simulados se indican
como tales. La entrega y la defensa requieren que el equipo comprenda y verifique
la solución; esta nota no afirma una revisión humana que no esté registrada.
