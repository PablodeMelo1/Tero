---
name: documentar-implementaciones
description: Consolidar en español la documentación del resultado de un objetivo de Tero, explicando arquitectura, funcionamiento, decisiones y evidencia, con diagramas Mermaid cuando ayuden a comprender la solución y preparar la defensa. Aplicar al completar un objetivo, cambiar de forma relevante una solución documentada o recibir una solicitud de documentación; los avances intermedios no requieren una bitácora.
---

# Documentar el resultado de los objetivos de Tero

Las guías deben permitir entender y explicar la solución que quedó implementada:
qué resuelve, cómo funciona, por qué se eligió y qué se comprobó. Su audiencia
es el equipo que prepara la defensa y que deberá operar y mantener Tero.

## Cuándo actualizar

Consolidar la documentación al completar un objetivo funcional o técnico, por
ejemplo desplegar los tres ambientes AWS o integrar el despliegue con CI/CD.
Actualizarla antes de dar ese objetivo por terminado, sin esperar otro pedido.

Durante un objetivo, comunicar avances en el chat. No añadir una entrada por
comando, intento de despliegue, error corregido o intercambio con el usuario.
Si un cambio intermedio vuelve incorrecta una descripción vigente, corregir esa
sección brevemente. Si un objetivo queda parcial, señalar su alcance y pendiente
cuando se documente, sin presentarlo como completado.

Una explicación en chat no exige archivos salvo solicitud expresa del usuario.

## Dónde y cómo consolidar

La raíz es Tero, donde están `AGENTS.md`, `src/`, `docs/` y `.github/`.
Consultar `docs/README.md` y actualizar la guía temática existente: CI/CD en
`docs/ci-cd.md`, AWS en `docs/aws-academy.md` y aplicación ECS en `docs/ecs.md`.
Crear otra guía solo si hay un tema implementado que necesita explicación propia.

Reescribir las secciones afectadas para reflejar la solución vigente. Integrar
las correcciones en su explicación y retirar instrucciones obsoletas de esas
secciones. Evitar anexar capítulos cronológicos por cada avance o duplicar el
mismo contenido entre guías. Enlazar las nuevas guías desde el índice y ajustar
el README principal cuando cambie la forma de usar u operar el proyecto.

## Qué explicar para la defensa

Usar la profundidad que requiera el objetivo, sin imponer secciones vacías:

- **Resultado y alcance:** qué quedó disponible, dónde y qué problema resuelve.
- **Arquitectura:** componentes, función de cada uno, conexiones y recorrido de
  una petición, una release o los datos. Usar una tabla o diagrama si aclara.
- **Decisiones:** motivos de la solución y sus consecuencias para operación,
  seguridad, persistencia, costo y restricciones del laboratorio.
- **Funcionamiento:** relación entre ambientes, disparadores, gates, secretos,
  almacenamiento y responsabilidades de cada servicio, según el tema.
- **Validación y evidencia:** qué pruebas se hicieron, qué demuestran y dónde
  consultar sus resultados. Separar AWS real, ejecución de Actions y mocks locales.
- **Operación esencial:** cómo consultar estado/logs, iniciar/detener, desplegar
  o recuperar cuando sea necesario para mantener la solución. Incluir solo los
  comandos útiles para esas acciones, con su contexto y efecto sobre datos.
- **Límites y pendientes:** alcance que falta, limitaciones conocidas y diferencia
  entre código preparado, configuración aplicada y comportamiento comprobado.

Explicar los términos técnicos al usarlos y relacionarlos con Tero. Priorizar
texto conectado y ejemplos concretos sobre listados de archivos o salidas de
consola. Una guía debe poder leerse sin conocer el historial de la conversación.

## Gráficos y diagramas

Incluir gráficos cuando ayuden a visualizar o explicar la solución. Preferir
**Mermaid** dentro del Markdown para arquitectura, relaciones entre componentes,
separación de ambientes, flujos de CI/CD, recorridos de solicitudes y secuencias
de interacción. Elegir el tipo de diagrama que mejor aclare el concepto.

Representar la solución vigente con nombres consistentes con el código. Marcar
claramente cualquier componente o flujo propuesto que todavía esté pendiente.
Acompañar el gráfico con una explicación breve de cómo leerlo y qué decisión o
comportamiento permite entender. Mantenerlo legible; dividirlo si combina temas
que se explican mejor por separado.

Los gráficos complementan la explicación, sin reemplazar sus decisiones,
evidencias o límites. No agregarlos por decoración ni exigir uno en cada sección.
Revisar su sintaxis y coherencia con la guía; comprobar el renderizado cuando
haya una herramienta disponible y distinguirlo de una revisión solo del código.

## Ejemplo de alcance: tres ambientes AWS

Al completar ese objetivo, explicar cómo quedaron Dev, Test y Prod: recursos
propios, separación de red y datos, función de ECS y EC2, contenedores, secretos,
logs, estado Terraform y comportamiento al apagar o encender los hosts.
Relacionar las decisiones con Academy y el presupuesto, y resumir las pruebas
de salud, HTTP, compra y persistencia efectivamente comprobadas por ambiente.
Distinguir el despliegue manual de la promoción automática si esta sigue pendiente.

No reconstruir la secuencia de creación de cada recurso, los comandos que el
usuario pegó ni todos los fallos que ocurrieron. Si un fallo dejó una limitación
vigente o exige recuperación, explicar su efecto y la operación necesaria.

## Criterios de cierre

Contrastar la guía con el código y la evidencia disponible. No inventar pruebas,
recursos, permisos, costos ni revisiones humanas; mantener las estimaciones
separadas de consumos o saldos comprobados. Nunca incluir valores secretos.
Revisar enlaces y comandos de las secciones modificadas. Conservar referencias
oficiales cuando sustenten decisiones o límites externos.

Registrar solo la evidencia necesaria para sostener las conclusiones; los logs
extensos pertenecen a reportes o artefactos. Conservar la atribución de fuentes
y herramientas requerida por la entrega en una nota breve o sección centralizada,
sin repetirla como parte de una crónica de trabajo.

Al cerrar el objetivo, enlazar la guía actualizada y resumir las comprobaciones
y los pendientes relevantes. No afirmar que toda la documentación histórica
fue consolidada por haber actualizado una sección o esta skill.
