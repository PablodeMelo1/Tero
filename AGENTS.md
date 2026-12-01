# Instrucciones para trabajar en Tero

## Documentación al consolidar objetivos

Leer y aplicar la skill
[documentar-implementaciones](.agents/skills/documentar-implementaciones/SKILL.md)
al completar un objetivo de Tero, cambiar de forma relevante una solución
documentada o recibir una solicitud de documentación.

Antes de dar por terminado el objetivo, consolidar en español su resultado en
`docs/`: arquitectura final, funcionamiento, decisiones, validación, operación
esencial y límites. Actualizar la guía temática existente y enlazar las nuevas
desde `docs/README.md`. La documentación debe servir para comprender la solución
y preparar la defensa, sin depender del historial de la conversación.

Los avances intermedios se comunican en el chat. No crear una entrada por cada
comando, error corregido, intento o paso realizado. Si cambia una descripción
vigente, corregir su sección; al consolidar, integrar las correcciones y retirar
instrucciones obsoletas de las secciones afectadas. Incluir procedimientos solo
cuando sean útiles para operar o mantener la solución.

Una conversación explicativa o de planificación no exige modificar archivos,
salvo solicitud expresa del usuario. Distinguir siempre objetivos completados,
implementaciones parciales y comprobaciones pendientes. Al cerrar un objetivo,
enlazar la guía actualizada y resumir validaciones y pendientes relevantes.

## Contexto acordado para la infraestructura

- El entorno previsto es AWS Academy; el presupuesto inicial comunicado por el
  usuario es USD 50. No tomarlo como saldo actual ni como estimación de costos.
- La base acordada es ECS sobre EC2, conservando Docker Hub. ECS, Fargate y EKS
  están permitidos según el README del laboratorio; no cambiar de arquitectura
  sin una necesidad concreta o una nueva decisión del usuario.
- Conservar crédito hasta al menos el 31/12/2026: objetivo orientativo USD 5–6 por
  semana con uso ocasional y reserva, no un límite de facturación garantizado.
- Evitar NAT Gateway, ALB, Elastic IP y capacidad encendida sin necesidad.
  Cada ambiente tiene su estado, red, clúster y disco; la primera etapa usa una
  EC2 fija sin Auto Scaling para apagarla sin reemplazos y conservar datos.
- `LabRole` y `LabInstanceProfile` fueron consultados por el usuario en la cuenta
  Academy `975050188085`. Reutilizarlos; no intentar crear roles propios.
- Mantener estos acuerdos hasta que el usuario los cambie; no desplegar recursos
  ni cambiar de plataforma por el solo hecho de actualizar documentación.
