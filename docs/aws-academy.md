# Infraestructura de Tero en AWS Academy

## Resultado y alcance

Tero tiene tres ambientes desplegados en la cuenta Academy `975050188085`,
región `us-east-1`: Dev, Test y Prod. Cada ambiente dispone de una red, un
clúster ECS, una EC2 y almacenamiento de datos propios. Terraform describe esos
recursos y conserva un estado remoto independiente para cada ambiente.

Los tres ambientes fueron comprobados manualmente: ocho contenedores saludables,
rutas HTTP disponibles, compra completa y recuperación de la misma orden después
de apagar y encender la EC2. Al cierre operativo confirmado, los tres hosts
estaban detenidos. La [evidencia consolidada](ci-cd-validation.md) distingue esas
pruebas reales de las simulaciones locales. También se completó una promoción
real desde GitHub Actions a los tres ambientes, con comprobación del montaje,
salud, pruebas por SSM y apagado al finalizar cada job. GitHub registra la
aprobación humana antes de desplegar Prod.

La infraestructura sirve para ejecutar y demostrar la solución con el crédito
del laboratorio. Tiene una EC2 y una zona de disponibilidad por ambiente;
la disponibilidad depende de ese host. La cuenta y los roles Academy son
compartidos: la separación de ambientes se realiza mediante sus recursos,
configuración, secretos y datos, sin separación en cuentas AWS distintas.

## Arquitectura de un ambiente

```mermaid
flowchart LR
    TF[Terraform] --> S3[Estado y lock en S3]
    TF --> VPC[VPC propia del ambiente]
    VPC --> Host[EC2 con agente ECS]
    ECS[Clúster y servicio ECS] <--> Host
    Host --> Hub[Imágenes de Docker Hub]
    Host --> SSM[Session Manager y Parameter Store]
    Host --> CW[Logs en CloudWatch]
    Host --- Root[Disco de sistema de 30 GiB]
    Host --- Data[Disco de datos de 10 GiB]
    Operador[Operador o runner autorizado] --> SSM
```

ECS decide qué tarea ejecutar y su agente la inicia en la EC2 del ambiente.
La máquina descarga imágenes de Docker Hub y establece conexiones salientes
HTTPS con los servicios AWS. Session Manager permite administrar el host sin
abrir SSH. El disco de datos se monta en `/srv/tero` antes del arranque de ECS.
La [guía de aplicación ECS](ecs.md) explica los ocho contenedores y su comunicación.

## Identidad de los tres ambientes

| Ambiente | Función | VPC / subred IPv4 | Clúster y servicio |
| --- | --- | --- | --- |
| Dev | Validar la versión recién integrada. | `10.10.0.0/16` / `10.10.0.0/20` | `tero-dev` |
| Test | Comprobar integración, compra y seguridad antes de promover. | `10.20.0.0/16` / `10.20.0.0/20` | `tero-test` |
| Prod | Mantener la versión aprobada para la demostración del obligatorio. | `10.30.0.0/16` / `10.30.0.0/20` | `tero-prod` |

Los identificadores comprobados permiten reconocer los recursos durante la
operación. Los tres hosts y sus discos de datos están en `us-east-1a`.
La configuración fija la zona `a` de `aws_region` y consulta únicamente ese
nombre mediante el filtro `zone-name`. Con la región actual conserva
`us-east-1a`; la incorporación de otras zonas a AWS no amplía el resultado de
esa consulta. EC2 y EBS siguen utilizando la zona de la misma subred.

| Ambiente | EC2 | EBS de datos | VPC |
| --- | --- | --- | --- |
| Dev | `i-027ab2d473feb8bc2` | `vol-020fabf4abf355c97` | `vpc-05ea428533ef78234` |
| Test | `i-013b2e15747c735ae` | `vol-0aa36a8c1edf2c56c` | `vpc-0608ef45e4bc1fd79` |
| Prod | `i-0d0c439d9830bbef1` | `vol-08b540e78e807949f` | `vpc-0bb7c34f7aea7e021` |

Los outputs Terraform son la referencia operativa para consultar esos valores;
los IDs de esta tabla corresponden al despliegue validado. Las IP públicas son
dinámicas y pueden cambiar después de detener e iniciar una instancia.

## Red y acceso

Cada VPC contiene una subred conectada a un Internet Gateway mediante su tabla
de rutas. La EC2 recibe una IPv4 pública explícita para salir a Internet,
conservando `map_public_ip_on_launch=false` en la subred. Se evita así incorporar
NAT Gateway o una Elastic IP en esta etapa.

La IP pública no implica acceso entrante a la aplicación: `operator_cidrs=[]`
en los tres `.tfvars` deja sin reglas de ingreso al Security Group del host.
La salida de ese grupo permite TCP 443. El Security Group predeterminado de
cada VPC también queda sin reglas. PostgreSQL, Redis y SSH no tienen ingreso
público habilitado.

Las únicas reglas de ingreso que el módulo puede crear son 8080 para UI y
8081 para Admin, restringidas a los CIDR de operadores configurados. Actualmente
el acceso se realiza por Session Manager y, para las pruebas del CD, por túneles
SSM. La exposición final con TLS todavía está pendiente de diseño y validación.

## Cómputo y almacenamiento

Cada host es una `t3.medium` x86_64 con AMI ECS-optimized Amazon Linux 2023
fijada en `ami-040d19cc6b35e31c9`. Los créditos de CPU están en modo `standard`,
el monitoreo EC2 es básico y el acceso a metadatos exige IMDSv2 con hop limit 1.
Los contenedores de aplicación no reciben un task role de AWS.

| Almacenamiento por ambiente | Uso | Comportamiento |
| --- | --- | --- |
| Raíz: gp3 cifrado, 30 GiB | Sistema, agente e imágenes. | Se conserva al detener; se elimina al terminar la EC2. |
| Datos: gp3 cifrado, 10 GiB | PostgreSQL y Redis bajo `/srv/tero`. | Recurso independiente, protegido por `prevent_destroy`. |

El bootstrap identifica el disco de datos por el serial de su volumen EBS,
formatea en XFS únicamente un disco vacío y conserva un filesystem existente.
Registra el montaje por UUID en `fstab`; el servicio ECS depende de ese montaje
mediante `RequiresMountsFor`. Esto evita arrancar normalmente la tarea sobre un
directorio de datos vacío del disco raíz mientras falta el EBS.

EC2 y el servicio ECS también tienen `prevent_destroy`. La configuración
conserva `ignore_changes` solo para el atributo de asignación de IP pública,
porque su lectura con el host detenido puede proponer un reemplazo innecesario.
Los demás cambios de infraestructura continúan siendo visibles en los planes.

`enable_compute=true` representa la existencia del host y sus discos. Cambiarlo
a `false` propone eliminarlos y queda bloqueado por las protecciones; el apagado
operativo se realiza con `lab-power.sh`, conservando la configuración Terraform.

## Roles, secretos y estado remoto

Se reutilizan los recursos del laboratorio ya consultados en la cuenta:

| Identidad o almacenamiento | Responsabilidad |
| --- | --- |
| `LabInstanceProfile`, que contiene `LabRole` | Identidad del host para los agentes ECS y SSM. |
| `LabRole` como execution role | Permite al agente obtener secretos y enviar logs de la tarea. |
| Parameter Store | Tres secretos `SecureString` por ambiente; valores fuera de Git y de las variables Terraform. |
| S3 | Conserva el estado Terraform y su bloqueo por ambiente. |

El output heredado `task_role_arn` contiene el ARN de `LabRole`, usado como
execution role. Su nombre no implica que los microservicios tengan un task role.
La distinción entre ambos roles está explicada en la
[documentación de ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task_execution_IAM_role.html).

El bucket `tero-tfstate-975050188085-us-east-1` tiene bloqueo de acceso público,
cifrado SSE-S3 AES256, versionado y una política que exige transporte seguro.
Las claves `tero/dev/terraform.tfstate`, `tero/test/terraform.tfstate` y
`tero/prod/terraform.tfstate` separan los estados. El backend usa el bloqueo
nativo S3 (`use_lockfile=true`) y restringe la cuenta autorizada.

El bucket se preparó fuera de Terraform, según la excepción de la letra del
obligatorio. Los recursos de la infraestructura están descritos en módulos de
red, host y aplicación. El versionado del state ayuda a recuperar su historial;
no es un backup de las bases de datos.

## Diseño de Terraform

| Elemento | Qué permite explicar o modificar |
| --- | --- |
| `infra/environments/*.tfvars` | Ambiente, red, AMI, capacidad y acceso de operadores. |
| `infra/modules/network` | VPC, subred, rutas y cierre del grupo predeterminado. |
| `infra/modules/ecs-host` | Clúster, EC2, Security Group, EBS y bootstrap. |
| `infra/modules/ecs-app` | Tarea, servicio, volúmenes y logs de la aplicación. |
| `infra/backends/*.hcl.example` | Bucket y clave de estado de cada ambiente. |
| `scripts/terraform.sh` | Selección coherente de estado, variables y release. |

Se requiere Terraform `>=1.10,<2`; el pipeline fija 1.14.3. El provider AWS
está seleccionado en 6.74.0 mediante `infra/.terraform.lock.hcl`. El lock se
versiona; `.terraform/`, estados, planes binarios y configuración local quedan
fuera de Git. Las pruebas de infraestructura usan providers simulados y no
requieren crear recursos para validar sus invariantes.

La release se prepara en un archivo local `AMBIENTE.app.tfvars.json`, también
ignorado por Git. Ese archivo vincula ambiente, commit y los seis digests de
aplicación. El CD solo permite cambios de release en tareas y servicios;
los cambios de red, host o disco se revisan como cambios de infraestructura.

## Operación y presupuesto

Se utiliza una EC2 fija por ambiente, sin Auto Scaling. ECS mantiene una tarea
deseada, pero no aprovisiona un host sustituto cuando apagamos la máquina.
Al iniciar el host, el agente vuelve a participar en su clúster y la aplicación
puede recuperar sus datos persistentes. En la última consulta operativa los
tres hosts estaban `stopped`; una nueva sesión Academy puede volver a iniciarlos.

Desde CloudShell, con la copia operativa en `~/tero-infra` y los backends ya
configurados, se consultan y cambian los estados con estos comandos:

```bash
cd ~/tero-infra
bash scripts/lab-power.sh test status
bash scripts/lab-power.sh test start
bash scripts/lab-power.sh test stop
```

El script verifica cuenta, ambiente, ID y etiquetas antes de operar y espera el
estado resultante. No termina instancias ni elimina discos. Detener el host
interrumpe Tero en ese ambiente; los datos se conservan y EBS sigue facturándose.
Los tres ambientes mantienen 120 GiB provisionados en total entre raíz y datos.
También puede haber consumo por S3, logs, tráfico y otros servicios conservados.

El presupuesto inicial comunicado fue USD 50 y se busca conservar crédito
hasta al menos el 31/12/2026, con un objetivo orientativo de USD 5–6 por semana.
No se recibió un saldo actualizado ni una medición de costos que garantice ese
objetivo. La decisión operativa es encender durante pruebas y demostraciones y
apagar al terminar, incluido Prod de Academy. Los importes reales deben revisarse
en el laboratorio y las tarifas vigentes en [EC2](https://aws.amazon.com/ec2/pricing/),
[EBS](https://aws.amazon.com/ebs/pricing/) y [VPC](https://aws.amazon.com/vpc/pricing/).

## Recuperación de acceso y cambios de infraestructura

Un `AccessDenied` con `voc-cancel-cred` indica una denegación administrada por
Academy; ocurrió después de vencer una sesión. No demuestra pérdida de recursos.
La recuperación consiste en tener el laboratorio activo, abrir la consola desde
su enlace AWS y renovar CloudShell; si hace falta, usar **Actions → Restart**.
Si la denegación persiste en una consola renovada, corresponde revisar el estado
del laboratorio con el docente/soporte. Eliminar políticas, resetear el laboratorio
o desactivar el lock Terraform no resuelve de forma segura este problema.

Para la operación de observabilidad, conservar código, configuración local y
reportes en `~/tero-observabilidad`. La copia anterior bajo `/tmp` se perdió al
renovar CloudShell; esa pérdida de archivos locales no exige recrear recursos.
Reinicializar el backend S3 y consultar sus outputs permite recuperar su identidad.
Los providers grandes pueden descargarse en `/tmp/tero-terraform-cache` mediante
`TF_PLUGIN_CACHE_DIR`, manteniendo el código y las evidencias en el directorio
personal. Tras cada renovación, recrear ese cache y ejecutar `init` cuando sea
necesario. Consultar también las EC2: Academy puede volver a encender los tres
hosts. Durante el ensayo de observabilidad conservar solo Prod encendido.
Antes de cualquier nuevo plan, recuperar la release vigente y mantener
`enable_observability=true`, ya aplicado en el estado de Prod.

Para cambios de infraestructura se genera un plan nuevo, se revisa y se aplica
el archivo guardado. Es necesario conservar el archivo local de release del
ambiente para que Terraform siga describiendo su aplicación existente:

```bash
cd ~/tero-infra
bash scripts/terraform.sh test plan
bash scripts/terraform.sh test apply
```

`apply` pide escribir `test` y aplica únicamente el plan guardado. Un apply
interrumpido puede dejar recursos parcialmente creados; el siguiente paso es
consultar el estado y volver a planificar. No reutilizar planes desactualizados
ni quitar `prevent_destroy` para resolver un reemplazo que no se ha entendido.

## Límites y controles pendientes

Se mantienen las excepciones Checkov acotadas al diseño: Container Insights y
monitoreo detallado desactivados, administración por SSM con ECS Exec deshabilitado,
IPv4 pública dinámica, cifrado administrado sin CMK propia, Flow Logs y backups
pendientes. Las excepciones de logs y filesystem de contenedores se explican en
[ecs.md](ecs.md). El análisis remoto de infraestructura aprobó con esas
excepciones; no reemplaza los controles operativos que siguen pendientes.

No se incorporaron Fargate, EKS, NAT Gateway, ALB, Elastic IP ni Auto Scaling.
La [observabilidad y automatización serverless](observability.md) se aplicaron
en Prod: 13 recursos, métricas y logs reales, dashboard capturado y avisos
ALARM/OK comprobados mediante Lambda/SNS. Los umbrales normales 80/85 quedaron
restaurados tras el ensayo. Se reutilizó `LabRole`, con creación de Lambda y
publicación SNS verificadas, sin crear roles ni CMK propios. La entrega fallida
a SQS no se ensayó; sus contadores finales mostraron cero. Backups y
restauración probada y TLS/exposición final conservan sus pendientes. La promoción
desde Actions ya fue comprobada; las ejecuciones futuras requieren una sesión
Academy activa y sus credenciales vigentes.
