# Secuencia completa del ciclo de una orden

SCRUM-524 / SCRUM-708 · Revisión de operaciones locales SCRUM-728

## Alcance y fuentes

La sistematización final, secciones 4.1 a 4.3 y 4.6 a 4.9, define ocho estados
de orden. La situación de una versión de presupuesto, una solicitud o un aviso
no agrega estados a ese catálogo. Esta guía conecta las operaciones existentes
con ese ciclo y señala las etapas que todavía no tienen una operación completa.

Fuentes técnicas: [máquina de estados](maquina-estados-ordenes.md),
[contratos de la Gateway](contratos-api-gateway.md), routers y servicios de
MS2/MS3 y [estudio de consultas históricas](estudio-consultas-historicas.md).
Web y móvil usan `/api/*` en la Gateway. Las llamadas MS2–MS3 son internas:
ningún cliente modifica directamente tablas de otro dominio.

## Preparación de una atención

El Cliente registra su cuenta, prepara su perfil con `POST /api/clientes/perfil`
y registra el vehículo mediante `POST /api/vehiculos`. El Administrador configura
la capacidad por mecánico y el cupo diario de ingresos físicos con los contratos
`/api/ordenes/configuracion/capacidad/mecanicos` y
`/api/ordenes/configuracion/capacidad/ingresos-diarios` (PUT).

La orden puede nacer sin mecánico. El cupo diario cuenta ingresos físicos de la
jornada del taller, no órdenes; reutilizar un ingreso abierto no consume otro
cupo. La capacidad del mecánico cuenta órdenes asignadas que no estén
`Entregado` ni `Cancelado`; `Listo` todavía ocupa capacidad. MS2 valida al
mecánico de destino por HTTP contra MS1. Un usuario inexistente, inactivo o
sin el rol Mecánico devuelve `422`; si MS1 no puede verificarlo, devuelve `503`.

## Recorrido normal y alternativa de espera

Todos los pasos requieren JWT. En esta tabla, `p` es el ID del presupuesto y
`n` el número de su versión; se usan los IDs retornados, no valores fijos.

| Paso | Actor y operación pública | Resultado y comprobación |
| --- | --- | --- |
| 1 | Administrador: `POST /api/ordenes`, body `{ "vehiculo_id": 12 }` | `201`, nueva orden en `Recibido` (1), ingreso nuevo o reutilizado e historial inicial en una transacción de MS2. |
| 2 | Administrador: `PUT /api/ordenes/{id}/mecanico`, body `{ "mecanico_id": 50 }` | `200`. La primera asignación lleva a `Esperando diagnóstico` (2) y registra historiales de estado y asignación. Reasignar conserva el estado. Un límite ausente o alcanzado devuelve `409`. |
| 3 | Mecánico asignado o Administrador: `POST /api/presupuestos` con `orden_id` e `items`; ajuste por `PUT /api/presupuestos/{p}/versiones/{n}/items` | `201` con el borrador de MS3; la orden conserva su estado. El Mecánico asignado puede registrar observaciones de diagnóstico con `POST /api/ordenes/{id}/bitacora` (`201`). El envío inicial es el evento que cambia el estado. Orden fuera de alcance: `404`; estado incompatible: `409`. |
| 4 | Administrador: `POST /api/presupuestos/{p}/versiones/{n}/envio` | `200` con el envío aplicado. MS3 guarda el envío y MS2 deriva `Esperando aprobación de presupuesto` (3) solo para el envío inicial. Si MS3 guardó el envío y queda pendiente su aplicación, devuelve `503` con la ruta de reintento. |
| 5a | Cliente propietario: `POST /api/presupuestos/{p}/versiones/{n}/decision`, body `{ "decision": "aprobado" }` | `201`. Si alcanza el stock libre, MS3 compromete las unidades y MS2 deriva `En reparación` (5). Si faltan unidades, MS3 conserva la decisión sin reserva parcial y MS2 deriva `Esperando repuestos` (4). |
| 5b | Administrador, cuando la orden está en 4: `POST /api/inventario/ordenes/{id}/disponibilidad` | MS3 evalúa stock libre y conserva compromisos. MS2 verifica la reserva y deriva 4 → 5. Si falta stock responde `409`; repetir no duplica la reserva ni el historial. |
| 6 | Mecánico asignado: `PATCH /api/ordenes/{id}/estado`, body `{ "estado_destino": 6, "observacion": "Trabajo autorizado terminado" }` | Deriva `Listo` (6) y conserva actor e historial. Solo se permite desde `En reparación`. La observación es opcional en esta transición; no constituye evidencia automática del alcance terminado. |
| 7 | Administrador: `POST /api/ordenes/{id}/entrega`, sin body obligatorio | `200` con `Entregado` (7), `entregado_en`, `entregado_por_id` e `historial_id`. MS2 cierra el ingreso físico. Un reintento conserva la auditoría original; una orden en otro estado devuelve `409`. |

Los ítems del presupuesto distinguen `mano_de_obra` y `repuesto`. El segundo
requiere `repuesto_id`. Las versiones enviadas/aprobadas no se sobrescriben:
`POST /api/presupuestos/{p}/versiones` crea una versión nueva. Las modificaciones
posteriores tienen su propia decisión; rechazarlas conserva el alcance aprobado
y no cancela automáticamente la orden.

```mermaid
sequenceDiagram
    actor A as Administrador
    actor C as Cliente
    actor M as Mecánico asignado
    participant G as Gateway
    participant O as MS2 Órdenes
    participant P as MS3 Presupuestos
    A->>G: Crear orden y asignar mecánico
    G->>O: Validar capacidad, guardar estado e historiales
    A->>G: Enviar presupuesto
    G->>P: Conservar envío
    P->>O: Solicitar aplicación del envío
    O->>P: Verificar hecho persistido
    O->>O: Estado 3 e historial
    C->>G: Aprobar presupuesto
    G->>P: Conservar decisión y evaluación de stock
    P->>O: Solicitar aplicación de decisión
    O->>P: Verificar decisión
    O->>O: Estado 4 o 5 e historial
    opt La orden espera repuestos
        A->>G: Confirmar disponibilidad
        G->>P: Reservar stock libre
        P->>O: Aplicar reserva verificable
        O->>O: Estado 5 e historial
    end
    M->>G: Declarar Listo
    G->>O: Validar responsable y transición 5 a 6
    A->>G: Registrar entrega física
    G->>O: Transición 6 a 7, fecha, responsable, historial y cierre del ingreso
```

La Gateway reenvía el JWT. Los servicios obtienen del token al actor y verifican
rol y recurso. Las flechas entre servicios no representan una transacción global.

## Rechazo inicial y cancelación independiente

El Cliente puede rechazar el presupuesto inicial enviado mediante su endpoint
de decisión, con body:

```json
{
  "decision": "rechazado",
  "motivo": "No continuaré con el servicio",
  "confirmar_cancelacion": true
}
```

MS3 conserva el rechazo confirmado y MS2 verifica la decisión antes de derivar
3 → `Cancelado` (8). Un rechazo inicial sin confirmación o sin motivo se rechaza
con `422`. Una decisión ajena no autoriza transiciones sobre la orden.

La cancelación sin rechazar un presupuesto es un flujo distinto, integrado en
`MartinH` por SCRUM-522 / SCRUM-706:

1. El Cliente propietario envía `POST /api/ordenes/{id}/cancelacion` con
   `{"motivo": "No continuaré con el servicio"}`. MS2 verifica propiedad, estado
   1/2/3 y ausencia de aprobación inicial en MS3. Devuelve una solicitud pendiente
   (`201`), sin cambiar el estado ni crear un historial de transición.
2. El Administrador consulta `GET /api/ordenes/cancelaciones/pendientes` y confirma
   con `POST /api/ordenes/{id}/cancelacion/confirmacion`, sin body. MS2 vuelve a
   consultar la aprobación persistida en MS3 antes de cancelar.
3. La confirmación guarda estado 8, motivo, solicitante, Administrador, fecha,
   historial y evento de outbox de forma atómica en MS2. Repetirla devuelve la
   orden sin duplicar historial o evento. Repetir la solicitud con el mismo motivo
   conserva su ID; cambiar el motivo de una solicitud ya registrada responde `409`.

Una aprobación ya persistida en MS3 impide solicitar o confirmar (`409`), incluso
si la aplicación de esa decisión en MS2 quedó atrasada. Un fallo al verificar MS3
responde `503` sin cancelar. Un fallo de persistencia revierte la confirmación y
conserva la solicitud pendiente para reintentar. El PATCH genérico a `Cancelado`
sigue bloqueado; enviar un motivo no lo habilita.

El frontend conserva el estado real de la orden después de solicitar y muestra
que falta confirmación administrativa. El Administrador usa el endpoint de
confirmación específico; no intenta cancelar por PATCH.

`Cancelado` y `Entregado` son terminales. Tras una cancelación, el
Administrador puede registrar la devolución con
`POST /api/ordenes/{id}/devolucion` y body `{}`. El `200` conserva
`Cancelado` y cierra el ingreso. El Cliente puede solicitar una nueva
atención, que genera otra orden al completar la revisión y el alta.

En las dos rutas de cancelación sin compromisos previos, el stock y los
movimientos se conservaron. En la prueba con una unidad comprometida
manualmente, la unidad siguió reservada después de cancelar y después del
reintento válido. Una operación posterior de presupuesto que detectó la
orden cerrada devolvió `409` y registró una única `liberacion`. El stock
físico se conservó y el stock libre recuperó esa unidad. Queda por confirmar
cuándo corresponde liberarla. [Evidencia de SCRUM-730](https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-730?focusedCommentId=10101) · [Seguimiento en SCRUM-642](https://taller-mecanico-sistematizado.atlassian.net/browse/SCRUM-642?focusedCommentId=10102).

## Persistencia, errores y reintentos

- Desde el contrato 3.0.0 solo se permite una orden activa por vehículo:
  cualquier estado salvo Entregado o Cancelado. Crear otra devuelve `409`
  indicando la orden existente, sin efectos. Se conserva el ingreso abierto
  cuando una atención posterior sucede después de cancelar sin salida física.
  [Regla, migración y despliegue](orden-activa-por-vehiculo.md).
- MS2 bloquea la orden al cambiar su estado y confirma estado e historial en
  una transacción local. El historial conserva estado anterior/nuevo, actor,
  origen, fecha y observación cuando corresponde. Un fallo revierte el conjunto.
- El registro del cambio también encola un evento en el outbox de MS2 en la
  misma transacción. El worker reintenta HTTP hacia MS1, que persiste el aviso
  web idempotentemente por `evento_id`. Un fallo de entrega del aviso no revierte
  el negocio. No se afirma entrega de correo o push.
- MS3 confirma sus hechos en su propia base antes de coordinar con MS2. Si la
  aplicación queda pendiente, responde `503` con la referencia y ruta de
  reintento; no corresponde volver a crear otra decisión ni otro envío.
- La aplicación del envío usa su referencia de presupuesto; la decisión usa
  `decision_id`; la disponibilidad usa `disp:{orden_id}:{version_id}`. Las
  claves se conservan para no duplicar historial al repetir la aplicación.
- `401` identifica problemas de JWT; `403`, autorización; `404`, recurso
  inexistente o no visible; `409`, conflicto de estado/capacidad/stock; `422`,
  entrada inválida; `500`, persistencia; `502`, fallo de proxy; `503`, servicio
  requerido o coordinación temporalmente no disponible. Cada endpoint publica
  su subconjunto en OpenAPI.

## Consulta y evidencia de verificación

El Cliente puede consultar el estado e historial por
`GET /api/ordenes/{id}` y `GET /api/ordenes/{id}/historial`. El historial por
vehículo usa `GET /api/ordenes/vehiculo/{vehiculo_id}/historial?limit=20&offset=0`
y conserva las atenciones anteriores con los permisos del usuario autenticado.

Las pruebas relevantes son `test_ordenes_api.py`, `test_asignacion_ordenes_api.py`,
`test_decisiones_presupuesto_integracion.py`, `test_disponibilidad_repuestos.py`
y `test_eventos_notificaciones_integracion.py`, dentro de `backend/tests/`.
SCRUM-707 agrega la secuencia finalización/entrega y el rollback de una entrega
fallida. Son comprobaciones de operaciones y contratos en entornos aislados;
las pruebas de PostgreSQL usan bases y esquemas locales descartables, no un
despliegue de producción.

La integración reúne las ramas de migraciones con `0005_integracion_ms1`
(login y notificaciones) y `0012_integracion_ms2` (cancelación/bitácora y
outbox/disponibilidad). Las revisiones de unión no eliminan tablas ni datos.
El entorno Alembic de MS2 amplía `alembic_version.version_num` a 64 caracteres
para conservar un ID histórico que excede los 32 predeterminados.
Se comprobó la migración de bases vacías y la actualización de un esquema
histórico de MartinH en `0009_ms2` con una orden e historial existentes:
sus datos se conservaron y quedaron disponibles bitácora, cancelación y outbox.

Queda pendiente definir cómo acreditar que todo el trabajo autorizado terminó
antes de `Listo`. La bitácora registra observaciones, y devolución y nueva
atención tienen operaciones explícitas. Las pruebas y la comparación del
despliegue se detallan en el
[traspaso de OpenAPI](versionado-contrato-openapi.md#verificación-local-y-traspaso-a-despliegue-scrum-728).


## Nueva atención después de cancelar

La cancelación conserva la orden y no registra una salida física. El Cliente
puede solicitar otra atención desde ese antecedente sin exigir una devolución
previa. La solicitud tiene su propia revisión; aceptarla no crea una orden.

```mermaid
sequenceDiagram
    actor C as Cliente propietario
    actor A as Administrador
    participant G as Gateway
    participant O as MS2
    participant N as MS1 Notificaciones
    C->>G: Solicitar nueva atención sobre una orden Cancelada
    G->>O: Descripción, identidad desde JWT
    O->>O: Guardar solicitud pendiente (índice A)
    A->>G: Aceptar o rechazar con respuesta
    G->>O: Revisión inmutable, actor y hora del servidor
    O->>O: Confirmar revisión y outbox juntos
    O-->>N: Publicar aviso de revisión, con reintentos
    alt Solicitud aceptada
        A->>G: Generar orden (body vacío)
        G->>O: Usar núcleo sin commit intermedio
        alt Vehículo permanece en taller
            O->>O: Reutilizar ingreso abierto
        else Vehículo fue devuelto
            O->>O: Validar cupo y crear ingreso
        end
        O->>O: Confirmar orden Recibida y vínculo en una transacción
        O-->>G: 201 nueva / 200 misma orden en reintento
    else Solicitud rechazada
        C->>G: Puede presentar una nueva solicitud
    end
```

Una solicitud aceptada con orden generada sigue bloqueando otra sobre el mismo
antecedente. Si la nueva orden también se cancela, el siguiente pedido se hace
sobre esa nueva orden. Una sola orden activa por vehículo rige ambos caminos
de creación. La devolución de una cancelada con otra activa en su ingreso
responde 409; entregar la activa registra la salida física.
