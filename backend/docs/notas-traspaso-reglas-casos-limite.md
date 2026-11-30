# Notas de traspaso: reglas y casos límite

Grupo 10 · Taller de Integración II · Actualización SCRUM-733 · 23-11-2026

Guía breve para mantener o demostrar los flujos de vehículos y órdenes.
Complementa la documentación de [SCRUM-728][728]. Para las reglas
funcionales, consultar la sistematización final, en especial §4.7 para
capacidad.

## Preparar la comprobación local

Levantar el [ambiente desechable](ambiente-pruebas.md#primera-vez) con
PostgreSQL 16 y migraciones de Alembic. Usar datos sintéticos, JWT de Cliente,
Mecánico y Administrador, y los IDs que devuelva la Gateway. Para comprobar
visibilidad y reasignación, preparar dos clientes y dos mecánicos. Para el caso
de cupo diario, empezar con una jornada sin ingresos de prueba.

Las llamadas públicas pasan por la Gateway. MS1 gestiona identidad y avisos,
MS2 gestiona vehículos, ingresos y órdenes, MS3 gestiona presupuestos e
inventario y MS4 gestiona evidencia multimedia. Cada servicio usa su propia
base. El [contrato de la Gateway](contratos-api-gateway.md), la
[matriz de roles](matriz-autorizacion-roles.md) y el
[ciclo completo](ciclo-completo-orden.md) contienen los cuerpos y las respuestas.

## Reglas y comprobaciones

| Caso | Regla | Cómo comprobarla | Evidencia local y detalle |
| --- | --- | --- | --- |
| Roles y visibilidad | Cliente ve sus vehículos y órdenes, Mecánico ve sus asignaciones y Administrador tiene alcance global. Los roles de lectura se acumulan. Decidir un presupuesto exige que el actor sea el Cliente propietario. | Registrar un vehículo como Cliente y consultar vehículo, orden e historiales con el dueño, otro cliente, el mecánico asignado y un administrador. Una lectura por ID fuera de alcance devuelve `404`. Verificar que el Mecánico usa el listado de vehículos asignados. | [SCRUM-727][727] · [Vehículos](contratos-api-gateway.md#vehículos-ms2) · [Órdenes](contratos-api-gateway.md#órdenes-de-trabajo-ms2). |
| Una orden activa por vehículo | La orden nace en `Recibido` (1), con historial inicial. Se admite una sola orden activa por vehículo. `Entregado` (7) y `Cancelado` (8) son terminales. | Crear una orden con el Administrador (`201`) y repetir el alta para el mismo vehículo mientras siga activa (`409`). Consultar el historial del vehículo y confirmar que permanece una sola orden. | [SCRUM-727][727] · [Regla y migración](orden-activa-por-vehiculo.md). |
| Cupo diario de ingresos | Se cuentan ingresos físicos nuevos en la jornada local del taller. Cancelar conserva el cupo usado. Otra atención puede reutilizar un ingreso todavía abierto. | Como Administrador, fijar 4 en `ingresos-diarios` y usar cinco vehículos. Los tres primeros y el cuarto devuelven `201`; el quinto devuelve `409`. Tras cancelar una orden, crear otra para ese vehículo con el ingreso abierto y verificar que se conserva `ingreso_id` y el consumo sigue en 4. | [SCRUM-731][731] · [Preparación y capacidad](ciclo-completo-orden.md#preparación-de-una-atención). |
| Capacidad y reasignación | Cada mecánico ocupa cupo por las órdenes que tiene asignadas en estados 1 a 6. La primera asignación pasa de 1 a 2. Reasignar traslada la carga y conserva el estado. `Listo` retiene el cupo; entregar o confirmar la cancelación lo libera. | Con máximo 4 y cinco órdenes distintas, las primeras cuatro asignaciones devuelven `200`; la quinta y la reasignación a un destino lleno devuelven `409`. Mover una orden a otro mecánico con cupo y comparar cargas e historial de asignación. Con dos peticiones simultáneas para el último cupo, verificar un `200`, un `409` y carga final 4. | [SCRUM-731][731] · [Matriz de transiciones](maquina-estados-ordenes.md#5-matriz-de-transiciones-y-evidencia). |
| Aprobación con y sin stock | Enviar el primer presupuesto lleva a estado 3. La aprobación con stock libre suficiente compromete unidades y lleva a `En reparación` (5). Con faltantes queda en `Esperando repuestos` (4), sin reserva parcial. | Aprobar como Cliente propietario en dos órdenes con stock preparado para cada caso. Para la segunda, confirmar disponibilidad como Administrador: con faltantes devuelve `409`; después de reponer debe aplicar 4 → 5. Repetir y comprobar que reserva e historial aparecen una sola vez. | [SCRUM-724][724] · [SCRUM-731][731] (ruta sin stock y reanudación) · [Recorrido normal y alternativa](ciclo-completo-orden.md#recorrido-normal-y-alternativa-de-espera). |
| Finalización y entrega | El Mecánico asignado marca `Listo` (6) desde 5. El Administrador confirma la entrega física, pasa a 7 y cierra el ingreso. | Intentar entregar antes de 6 (`409`). Completar y entregar desde 6 (`200`). Comparar el estado del detalle, la última transición y PostgreSQL. Repetir la entrega y comprobar que conserva fecha, responsable e historial. | [SCRUM-724][724] · [SCRUM-727][727] · [Ciclo completo](ciclo-completo-orden.md#recorrido-normal-y-alternativa-de-espera). |
| Rechazo del primer presupuesto | El Cliente propietario puede cancelar desde el estado 3 mediante el rechazo inicial con motivo y confirmación. | Enviar el primer presupuesto y rechazarlo con `confirmar_cancelacion: true`. Verificar una sola transición 3 → 8 y una notificación vinculada a la orden tras reintentar. El motivo queda en la decisión de MS3 y se aplica al historial de MS2. | [SCRUM-730][730] · [Rechazo y cancelación](ciclo-completo-orden.md#rechazo-inicial-y-cancelación-independiente). |
| Cancelación solicitada y confirmada | En estados 1, 2 o 3, sin aprobación inicial persistida, solicita el Cliente propietario y confirma el Administrador. La solicitud deja el estado intacto. La devolución física posterior conserva `Cancelado`. | Solicitar con motivo (`201`), consultar pendientes, confirmar (`200`) y reintentar. Comparar estado anterior, actor, fecha, motivo e historial. Comprobar una sola transición a 8 y una notificación vinculada. | [SCRUM-730][730] · [Rechazo y cancelación](ciclo-completo-orden.md#rechazo-inicial-y-cancelación-independiente). |
| Historial y auditoría | MS2 guarda estado e historial juntos. Un rechazo de cupo o capacidad preserva los datos de negocio y deja una auditoría propia. | Consultar historial de orden y de vehículo. Para un `409` por capacidad, comparar orden, estado y asignación antes y después. En la base local de MS2, consultar `historial_validacion_cupo_ingreso` o `historial_validacion_capacidad_mecanico` para ver motivo, actor, fecha, uso y límite. | [SCRUM-727][727] · [SCRUM-731][731] · [Historial, actor y atomicidad](maquina-estados-ordenes.md#35-historial-actor-y-atomicidad). |

Para el diagnóstico de cancelación, el `X-Request-ID` acompañó la llamada
síncrona Gateway → MS2 → MS3 → MS2. Con MS3 detenido, el ID de la respuesta
`503` permitió localizar el fallo de conexión en MS2. Para el aviso asíncrono,
usar el `orden_id` de la orden y el `evento_id` que une la outbox de MS2 con
la notificación en MS1. La outbox carece del `request_id` original.
[Evidencia de correlación][723].

## Pendientes y alcance del traspaso

- **Capacidad para la demostración.** El perfil congelado usa 4 ingresos
  diarios y 4 órdenes activas por mecánico. Inicia con tres ingresos y deja
  libre el cupo de DEMO09 para el ejercicio en vivo.
  [Perfil compacto](datos-demostracion.md#perfil-compacto-de-demostración-scrum-732) ·
  [SCRUM-694][694] · [SCRUM-731][731].
- **Liberación del compromiso manual.** Antes de la primera aprobación,
  comprometer manualmente una unidad y cancelar por cualquiera de las dos
  rutas. La unidad sigue comprometida tras cancelar y tras el reintento.
  Una operación posterior de presupuesto que detecta la orden cerrada
  devuelve `409` y registra una única liberación, sin modificar el stock
  físico. Confirmar cuándo debería liberarse antes de cambiar la lógica.
  [Reproducción y seguimiento en SCRUM-642][642] · [Validación de las rutas][730].
- **Integración y despliegue.** Para repetir las pruebas que modifican datos,
  usa un entorno aislado. Comprueba Swagger, migraciones, salud y valores
  efectivos en el ambiente que corresponda. Para verificar OpenAPI, compara
  el JSON publicado con el del commit desplegado según
  [SCRUM-665][665] y el [procedimiento de traspaso](versionado-contrato-openapi.md#verificación-local-y-traspaso-a-despliegue-scrum-728).
  El [guion de demo](../../docs/14-swagger-despliegue-y-demo.md) reúne la evidencia
  publicada por el equipo.

[723]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-723?focusedCommentId=10099
[724]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-724?focusedCommentId=10098
[727]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-727?focusedCommentId=10104
[728]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-728?focusedCommentId=10103
[730]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-730?focusedCommentId=10101
[731]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-731
[642]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-642?focusedCommentId=10102
[694]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-694
[665]: https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-665
