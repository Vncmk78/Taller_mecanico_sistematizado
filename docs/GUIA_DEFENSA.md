# Guía de defensa de TallerConnect

## Mapa del repositorio

| Ruta | Qué buscar |
| --- | --- |
| [frontend](../frontend/README.md) | Pantallas React por rol, hooks, entidades, puertos, adaptadores HTTP y stores. |
| [backend/gateway](../backend/gateway/README.md) | API pública, proxy, contratos y documentación OpenAPI. |
| [backend/services/ms1_auth](../backend/services/ms1_auth/README.md) | Cuentas, roles, JWT y notificaciones. |
| [backend/services/ms2_taller](../backend/services/ms2_taller/README.md) | Perfiles, vehículos, órdenes, capacidad, estados e historial. |
| [backend/services/ms3_presupuestos](../backend/services/ms3_presupuestos/README.md) | Versiones, decisiones, proveedores, repuestos y stock. |
| [backend/services/ms4_evidencias](../backend/services/ms4_evidencias/README.md) | Evidencias y almacenamiento de archivos. |
| [backend/shared](../backend/shared) | Identidad y estados en `domain/`. JWT, OpenAPI y correlación en módulos técnicos. |
| [backend/tests](../backend/tests) | Contrato y flujos entre servicios. Los servicios también tienen pruebas propias. |
| [backend/scripts](../backend/scripts) y [backend/despliegue](../backend/despliegue) | Arranque, migraciones, diagnósticos y Compose. |
| [docs](README.md) | Operación, evidencias de despliegue y contratos con la app móvil. |

| Servicio | Datos y conexiones | Logs en Kubero |
| --- | --- | --- |
| Gateway | Enruta por prefijo y propaga `Authorization` y `X-Request-ID`. No tiene base. | `gateway` |
| MS1 | PostgreSQL `ms1-postgres`. Recibe avisos de MS2/MS3, consulta destinatarios en MS2 y usa los proveedores configurados. | `ms1` |
| MS2 | PostgreSQL `ms2-postgres`. Consulta usuarios en MS1 y hechos de presupuesto en MS3. | `ms2` |
| MS3 | PostgreSQL `ms3-postgres`. Verifica órdenes y les comunica decisiones o disponibilidad. Publica avisos hacia MS1. | `ms3` |
| MS4 | PostgreSQL `ms4-postgres` para metadatos y MinIO para objetos. Consulta MS2 y MS3 para validar asociaciones. | `ms4` |
| Web | React servido por Nginx. Comparte API con el consumidor de Integración IV. | `web` |

## Cómo seguir una operación

El [proxy de la Gateway](../backend/gateway/routers/proxy.py) recibe las rutas `/api/*`. Resuelve el destino mediante el [catálogo de prefijos](../backend/gateway/proxy/rutas.py) y reenvía el JWT. Cada microservicio valida las credenciales de las rutas que las requieren.

En el backend, el adaptador HTTP analiza la solicitud y traduce resultados y errores. Un caso de uso coordina la operación. Una regla de dominio toma decisiones con datos Python. Un puerto describe el contrato que necesita el caso de uso y el adaptador SQL o HTTP lo implementa. Los módulos de persistencia contienen los modelos ORM y conocen los detalles de la transacción.

En el alta de órdenes, `registro.py` recibe el ID de vehículo y `composicion.py` conecta `crear_orden` con `RegistroOrdenSQL`, que implementa `PersistenciaAltaOrden`. La regla del cupo opera con la jornada, el conteo y el máximo leídos bajo el bloqueo. Esta separación permite probar la decisión sin PostgreSQL. [Composición](../backend/services/ms2_taller/infrastructure/composicion.py) · [Puerto y alta](../backend/services/ms2_taller/application/use_cases/ordenes/registrar_orden.py) · [Regla de cupo](../backend/services/ms2_taller/domain/rules/cupo_ingresos.py).

En React, `useServicios` expone los puertos tipados y conecta las implementaciones HTTP en la composición. El listado de órdenes usa `consultarOrdenes` para aplicar el alcance del portal, con pruebas de sincronización de sesión y actualización automática. [Composición](../frontend/src/infrastructure/composicion.ts) · [Caso de uso](../frontend/src/application/use_cases/ordenes/consultar_ordenes.ts).

## Recorridos principales

Las rutas de esta sección pasan por el proxy descrito arriba. Los nombres de pantalla, adaptador y caso de uso son enlaces al código. Las bases y apps de Kubero se identifican por el servicio responsable en el mapa.

### Inicio de sesión

- `POST /api/auth/login`.
- Web. [LoginPage.tsx](../frontend/src/presentation/pages/auth/LoginPage.tsx) → [useAuthStore.ts](../frontend/src/infrastructure/stores/useAuthStore.ts) → [AuthPort.ts](../frontend/src/domain/ports/AuthPort.ts) → [AuthService.login](../frontend/src/infrastructure/api/AuthService.ts).
- Backend. [login](../backend/services/ms1_auth/adapters/inbound/http/rutas_autenticacion.py) → [validar_ingreso](../backend/services/ms1_auth/application/use_cases/autenticacion/iniciar_sesion.py) → [IntentosAccesoSQL](../backend/services/ms1_auth/adapters/outbound/persistence/intentos_acceso_sql.py).
- MS1 carga los roles, valida credenciales y registra intentos o bloqueo antes de emitir el JWT. La respuesta lleva el token y la sesión queda en el store. DB MS1, tabla `usuario`. [Pruebas](../backend/tests/test_credenciales_vacias_y_multirol.py).

### Registro de vehículo

- `POST /api/vehiculos`.
- Web. [ClientVehicleFormPage.tsx](../frontend/src/presentation/pages/client/ClientVehicleFormPage.tsx) → [useVehicleStore.ts](../frontend/src/infrastructure/stores/useVehicleStore.ts) → [VehiclePort.ts](../frontend/src/domain/ports/VehiclePort.ts) → [VehicleService.createVehicle](../frontend/src/infrastructure/api/VehicleService.ts).
- Backend. [registrar_vehiculo](../backend/services/ms2_taller/adapters/inbound/http/rutas_vehiculos.py) → [registrar_vehiculo](../backend/services/ms2_taller/application/use_cases/vehiculos/registrar.py) → [RegistroVehiculosSQL](../backend/services/ms2_taller/adapters/outbound/persistence/vehiculos_sql.py).
- MS2 resuelve el perfil local desde el JWT, verifica patente y guarda el vehículo dentro de la transacción. La API devuelve 201 con el vehículo. DB MS2, tabla `vehiculo`. [Pruebas](../backend/tests/test_vehiculos_api.py).

### Consulta de vehículos

- `GET /api/vehiculos`.
- Web. [ClientVehiclesPage.tsx](../frontend/src/presentation/pages/client/ClientVehiclesPage.tsx) → [useVehicleStore.ts](../frontend/src/infrastructure/stores/useVehicleStore.ts) → [VehiclePort.ts](../frontend/src/domain/ports/VehiclePort.ts) → [VehicleService.getMyVehicles](../frontend/src/infrastructure/api/VehicleService.ts).
- Backend. [consultar_vehiculos](../backend/services/ms2_taller/adapters/inbound/http/rutas_vehiculos.py) → [listar](../backend/services/ms2_taller/application/use_cases/vehiculos/consultar.py) → [listar_vehiculos](../backend/services/ms2_taller/adapters/outbound/persistence/vehiculos_sql.py).
- El rol administrador consulta toda la flota, el cliente consulta su perfil y el mecánico usa `GET /api/vehiculos/asignados`. La API devuelve la página y `X-Total-Count`. DB MS2, tabla `vehiculo`. [Pruebas](../backend/tests/test_vehiculos_api.py).

### Creación de orden

- `POST /api/ordenes`.
- Web. [RegistrarIngresoPanel.tsx](../frontend/src/presentation/components/orders/RegistrarIngresoPanel.tsx) → [tomarInstantaneaIngreso y verificarIngreso](../frontend/src/application/use_cases/ordenes/verificar_ingreso.ts) → [OrderPort.ts](../frontend/src/domain/ports/OrderPort.ts) → [OrderService.crearOrden](../frontend/src/infrastructure/api/OrderService.ts).
- Backend. [registrar_orden](../backend/services/ms2_taller/adapters/inbound/http/ordenes/registro.py) → [crear_orden](../backend/services/ms2_taller/application/use_cases/ordenes/registrar_orden.py) → [RegistroOrdenSQL](../backend/services/ms2_taller/adapters/outbound/persistence/registro_orden.py).
- MS2 bloquea el vehículo, comprueba órdenes activas y decide si reutiliza el ingreso o consume cupo. Guarda orden, historial y evento en la transacción. La API devuelve 201 con la orden. DB MS2, tablas `ingreso_vehiculo` y `orden_trabajo`. [Pruebas](../backend/tests/test_registro_orden_postgresql.py).

### Asignación de mecánico

- `PUT /api/ordenes/{orden_id}/mecanico`.
- Web. [OrderActionsPanel.tsx](../frontend/src/presentation/components/orders/OrderActionsPanel.tsx) → [OrderPort.ts](../frontend/src/domain/ports/OrderPort.ts) → [OrderService.asignarMecanico](../frontend/src/infrastructure/api/OrderService.ts).
- Backend. [actualizar_mecanico_responsable](../backend/services/ms2_taller/adapters/inbound/http/ordenes/asignacion.py) → [verificar_y_asignar_mecanico](../backend/services/ms2_taller/application/use_cases/ordenes/asignar_mecanico.py) → [AsignacionesOrdenSQL](../backend/services/ms2_taller/adapters/outbound/persistence/asignaciones_orden.py).
- MS2 verifica en MS1 que el mecánico esté activo, valida la capacidad y persiste asignación e historial. La API devuelve la orden actualizada. DB MS2, tabla `orden_trabajo`. [Pruebas](../backend/tests/test_asignacion_ordenes_api.py).

### Cambio de estado

- `PATCH /api/ordenes/{orden_id}/estado`.
- Web. [OrderActionsPanel.tsx](../frontend/src/presentation/components/orders/OrderActionsPanel.tsx) → [useEstadoOrden.ts](../frontend/src/presentation/hooks/useEstadoOrden.ts) → [OrderPort.ts](../frontend/src/domain/ports/OrderPort.ts) → [OrderService.cambiarEstado](../frontend/src/infrastructure/api/OrderService.ts).
- Backend. [cambiar_estado](../backend/services/ms2_taller/adapters/inbound/http/ordenes/estado.py) → [cambiar_estado](../backend/services/ms2_taller/application/use_cases/ordenes/cambiar_estado.py) → [TransicionesOrdenSQL](../backend/services/ms2_taller/adapters/outbound/persistence/transiciones_orden.py).
- El caso de uso comprueba rol, asignación y transición. Estado, historial y evento salen de la misma transacción. MS1 consume el aviso del outbox. La API devuelve la orden actualizada. DB MS2, tablas `orden_trabajo` e `historial_estado`. [Pruebas](../backend/tests/test_arquitectura_ordenes_ms2.py).

### Historial de estados

- `GET /api/ordenes/{orden_id}/historial`.
- Web. [OrderStatusAndHistory.tsx](../frontend/src/presentation/components/orders/OrderStatusAndHistory.tsx) → [useOrderHistory.ts](../frontend/src/presentation/hooks/useOrderHistory.ts) → [OrderPort.ts](../frontend/src/domain/ports/OrderPort.ts) → [OrderService.getOrderHistory](../frontend/src/infrastructure/api/OrderService.ts).
- MS2. [consultar_historial_orden](../backend/services/ms2_taller/adapters/inbound/http/ordenes/consultas.py) → [obtener_historial_orden](../backend/services/ms2_taller/application/use_cases/ordenes/consultar_ordenes.py) → [ConsultasOrdenesSQL](../backend/services/ms2_taller/adapters/outbound/persistence/consultas_orden.py). La consulta aplica el alcance de la orden. DB MS2, tabla `historial_estado`. [Puerto de órdenes](../backend/services/ms2_taller/application/ports/ordenes.py) · [Pruebas](../backend/tests/test_ordenes_api.py).

### Borradores y envío de presupuestos

- `POST /api/presupuestos` y envío mediante `POST /api/presupuestos/{presupuesto_id}/versiones/{numero}/envio`.
- Web. El personal de taller edita las partidas mediante el puerto de presupuestos. El cliente carga el resumen y luego las versiones con sus partidas. [Puerto](../frontend/src/domain/ports/PresupuestoPort.ts) · [Adaptador](../frontend/src/infrastructure/api/PresupuestoService.ts) · [Edición y envío](../frontend/src/application/use_cases/presupuestos/editar_y_enviar.ts) · [Consulta del detalle](../frontend/src/application/use_cases/presupuestos/consultar_detalle.ts).
- MS3. [rutas_presupuestos.py](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_presupuestos.py) → [crear](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/crear.py) y [reemplazar / versionar / modificar](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/versionar.py) → [repositorio de presupuestos](../backend/services/ms3_presupuestos/application/ports/repositorio_presupuestos.py) → [RegistroBorradoresSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/borradores_sql.py). Trabaja sobre `presupuesto`, `version_presupuesto` e `item_presupuesto`.
- El envío comprueba el estado de la orden con MS2 y comunica el primer envío después del commit de MS3. [CoordinacionPresupuestos](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/sincronizar_orden.py) · [Puerto de coordinación](../backend/services/ms3_presupuestos/application/ports/coordinacion_presupuestos.py) · [Puerto de órdenes de MS3](../backend/services/ms3_presupuestos/application/ports/servicio_ordenes.py) · [Adaptador MS2](../backend/services/ms3_presupuestos/adapters/outbound/integrations/cliente_ms2.py) · [Pruebas](../backend/tests/test_decisiones_presupuesto_integracion.py).

### Aprobación de presupuesto

- `POST /api/presupuestos/{presupuesto_id}/versiones/{numero}/decision`.
- Web. [ClientBudgetDetailPage.tsx](../frontend/src/presentation/pages/client/ClientBudgetDetailPage.tsx) → [useBudgetDetail.ts](../frontend/src/presentation/hooks/useBudgetDetail.ts) → [consultarDetallePresupuesto](../frontend/src/application/use_cases/presupuestos/consultar_detalle.ts) → [PresupuestoPort.ts](../frontend/src/domain/ports/PresupuestoPort.ts) → [PresupuestoService.decidir](../frontend/src/infrastructure/api/PresupuestoService.ts). El caso web valida la versión revisada y distingue una decisión que quedó pendiente de aplicar. [Decisión web](../frontend/src/application/use_cases/presupuestos/decidir_version.ts).
- Backend. [decidir](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_presupuestos.py) → [CoordinacionPresupuestos](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/sincronizar_orden.py) → [decidir](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/decidir.py) → [preparar_aprobacion](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/aprobar.py) → [RegistroDecisionSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/presupuestos_sql.py).
- MS3 verifica la pertenencia con MS2, bloquea versión e inventario y reserva stock en la transacción de aprobación cuando alcanza. Tras confirmar, la primera decisión avanza la orden a En reparación o Esperando repuestos. La respuesta contiene decisión y efecto aplicado o una ruta de reintento. DB MS3, tablas `version_presupuesto`, `decision_presupuesto` y `movimiento_inventario`. [Pruebas](../backend/tests/test_decisiones_presupuesto_integracion.py).

### Rechazo de presupuesto

- `POST /api/presupuestos/{presupuesto_id}/versiones/{numero}/decision`.
- Web. [ClientBudgetDetailPage.tsx](../frontend/src/presentation/pages/client/ClientBudgetDetailPage.tsx) → [useBudgetDetail.ts](../frontend/src/presentation/hooks/useBudgetDetail.ts) → [consultarDetallePresupuesto](../frontend/src/application/use_cases/presupuestos/consultar_detalle.ts) → [PresupuestoPort.ts](../frontend/src/domain/ports/PresupuestoPort.ts) → [PresupuestoService.decidir](../frontend/src/infrastructure/api/PresupuestoService.ts). El caso web valida la versión revisada y distingue una decisión que quedó pendiente de aplicar. [Decisión web](../frontend/src/application/use_cases/presupuestos/decidir_version.ts).
- Backend. [decidir](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_presupuestos.py) → [CoordinacionPresupuestos](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/sincronizar_orden.py) → [decidir](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/decidir.py) → [preparar_rechazo](../backend/services/ms3_presupuestos/application/use_cases/presupuestos/rechazar.py) → [RegistroDecisionSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/presupuestos_sql.py).
- La primera decisión de rechazo exige confirmación explícita de cancelación. El rechazo de una modificación conserva la versión aprobada. MS2 aplica la transición inicial tras el commit de MS3. DB MS3, tablas `decision_presupuesto` y `version_presupuesto`. [Pruebas](../backend/tests/test_decisiones_presupuesto_integracion.py).

### Control de inventario

- `POST /api/inventario/movimientos`.
- Web. [AdminInventoryMovementsPage.tsx](../frontend/src/presentation/pages/admin/AdminInventoryMovementsPage.tsx) → [InventarioPort.ts](../frontend/src/domain/ports/InventarioPort.ts) → [InventarioService.registrarMovimiento](../frontend/src/infrastructure/api/InventarioService.ts).
- Backend. [registrar](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_inventario.py) → [registrar](../backend/services/ms3_presupuestos/application/use_cases/inventario/registrar_movimiento.py) → [RegistroMovimientosSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/inventario_sql.py).
- La escritura de stock y movimientos se confirma junta. Para decidir un presupuesto, el caso de disponibilidad considera el stock comprometido por otras órdenes. La API devuelve el movimiento aplicado y el stock resultante. DB MS3, tablas `repuesto` y `movimiento_inventario`. [Pruebas](../backend/services/ms3_presupuestos/tests/test_api_inventario.py).

### Lecturas de stock, alertas y disponibilidad

Estos recorridos pasan por `rutas_inventario.py` de MS3. Los casos de uso reciben datos de negocio a través de sus puertos. SQLAlchemy vive en los adaptadores de salida y la conversión al contrato HTTP se realiza al devolver la respuesta. [Rutas HTTP](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_inventario.py) · [Puerto de inventario](../backend/services/ms3_presupuestos/application/ports/repositorio_inventario.py) · [presentar_stock / presentar_alertas / presentar_disponibilidad](../backend/services/ms3_presupuestos/adapters/inbound/http/presentar_inventario.py).

| Ruta pública | Recorrido en MS3 |
| --- | --- |
| `GET /api/inventario/stock/{repuesto_id}` | [stock](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_inventario.py) → [consultar_stock](../backend/services/ms3_presupuestos/application/use_cases/inventario/consultar_stock.py) → [ConsultaStockSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/inventario_sql.py). Calcula el stock disponible como existencia física menos compromisos y devuelve el detalle ordenado por orden. |
| `GET /api/inventario/alertas` | [alertas](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_inventario.py) → [consultar_alertas](../backend/services/ms3_presupuestos/application/use_cases/inventario/consultar_alertas.py) → [ConsultaStockSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/inventario_sql.py). Consulta hasta 200 repuestos bajo su umbral efectivo y prioriza los de mayor faltante. |
| `POST /api/inventario/disponibilidad` | [validar_disponibilidad](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_inventario.py) → [consultar_disponibilidad](../backend/services/ms3_presupuestos/application/use_cases/inventario/consultar_disponibilidad.py) → [ConsultaInventarioSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/inventario_sql.py). Acumula cantidades repetidas y considera los compromisos de otras órdenes. |
| `GET /api/inventario/ordenes/{orden_id}/disponibilidad` | [disponibilidad_de_orden](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_inventario.py) → [consultar_disponibilidad_de_orden / pendientes_de_orden](../backend/services/ms3_presupuestos/application/use_cases/inventario/consultar_disponibilidad.py) → [ConsultaPresupuestoVigenteSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/presupuesto_vigente_sql.py) y [ConsultaInventarioSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/inventario_sql.py). Toma la versión aprobada, redondea las cantidades por repuesto y descuenta consumos confirmados. |

La interfaz usa [InventarioService.getStock](../frontend/src/infrastructure/api/InventarioService.ts), [InventarioService.listAlertas](../frontend/src/infrastructure/api/InventarioService.ts) e [InventarioService.getDisponibilidadOrden](../frontend/src/infrastructure/api/InventarioService.ts). Para mostrar por qué la aprobación y la reserva reutilizan la lectura bloqueada, sigue [bloquear_y_leer_compromisos](../backend/services/ms3_presupuestos/adapters/outbound/persistence/inventario_sql.py) y [las pruebas de cantidad de consultas](../backend/services/ms3_presupuestos/tests/test_consultas_reserva.py).

### Confirmación de disponibilidad

- `POST /api/inventario/ordenes/{orden_id}/disponibilidad`.
- Web. [AdminOrderDetailPage.tsx](../frontend/src/presentation/pages/admin/AdminOrderDetailPage.tsx) → [InventarioPort.ts](../frontend/src/domain/ports/InventarioPort.ts) → [InventarioService.confirmarDisponibilidad](../frontend/src/infrastructure/api/InventarioService.ts). La revalidación consulta orden, historial y stock, conservando las lecturas que llegan. [actualizarOrdenYStock](../frontend/src/application/use_cases/ordenes/actualizar_orden_y_stock.ts).
- MS3. [confirmar_disponibilidad](../backend/services/ms3_presupuestos/adapters/inbound/http/rutas_inventario.py) → [reservar_repuestos_aprobados / aplicar_reserva_en_ms2](../backend/services/ms3_presupuestos/application/use_cases/inventario/disponibilidad_repuestos.py) → [puerto de disponibilidad](../backend/services/ms3_presupuestos/application/ports/disponibilidad_repuestos.py) → [ReservaDisponibilidadSQL](../backend/services/ms3_presupuestos/adapters/outbound/persistence/disponibilidad_repuestos_sql.py). Bloquea stock por ID y escribe movimientos idempotentes. Un rechazo definitivo de MS2 compensa la reserva. Una respuesta incierta permite reintentar con la misma clave. [Reglas de disponibilidad](../backend/services/ms3_presupuestos/domain/rules/disponibilidad.py) · [Pruebas](../backend/tests/test_disponibilidad_repuestos.py).

### Cancelación

- `POST /api/ordenes/{orden_id}/cancelacion y POST /api/ordenes/{orden_id}/cancelacion/confirmacion`.
- Web. [ClientOrderDetailPage.tsx](../frontend/src/presentation/pages/client/ClientOrderDetailPage.tsx) → [OrderPort.ts](../frontend/src/domain/ports/OrderPort.ts) → [OrderService.cancelarComoCliente](../frontend/src/infrastructure/api/OrderService.ts).
- Backend. [solicitar_cancelacion / confirmar_cancelacion](../backend/services/ms2_taller/adapters/inbound/http/ordenes/cancelaciones.py) → [solicitar_cancelacion / confirmar_cancelacion](../backend/services/ms2_taller/application/use_cases/ordenes/cancelar_orden.py) → [CancelacionesOrdenSQL](../backend/services/ms2_taller/adapters/outbound/persistence/cancelaciones_orden.py).
- El cliente solicita y el administrador confirma desde AdminCancelacionesPage. MS2 verifica en MS3 si existe aprobación inicial, conserva el historial y publica el cierre. MS3 libera reservas y MS1 consume el aviso según el evento. DB MS2, tablas `solicitud_cancelacion` y `orden_trabajo`. [Pruebas](../backend/tests/test_traza_cancelacion.py).

### Nueva atención

- `POST /api/ordenes/{orden_id}/nueva-atencion y POST /api/ordenes/nuevas-atenciones/{solicitud_id}/revision`.
- Web. [NuevaAtencionSection.tsx](../frontend/src/presentation/components/nuevaAtencion/NuevaAtencionSection.tsx) → [useSolicitudNuevaAtencion.ts](../frontend/src/presentation/hooks/useSolicitudNuevaAtencion.ts) → [NuevaAtencionPort.ts](../frontend/src/domain/ports/NuevaAtencionPort.ts) → [NuevaAtencionService.solicitar](../frontend/src/infrastructure/api/NuevaAtencionService.ts).
- Backend. [registrar_nueva_atencion / confirmar_revision_nueva_atencion](../backend/services/ms2_taller/adapters/inbound/http/rutas_nuevas_atenciones.py) → [solicitar](../backend/services/ms2_taller/application/use_cases/nuevas_atenciones/solicitar.py) y [revisar](../backend/services/ms2_taller/application/use_cases/nuevas_atenciones/aprobar.py) → [RegistroSolicitudSQL / RegistroRevisionSQL](../backend/services/ms2_taller/adapters/outbound/persistence/nuevas_atenciones_sql.py).
- La orden antecedente debe estar cancelada. Una vez que el administrador acepta la revisión, puede generar la orden con `POST /api/ordenes/nuevas-atenciones/{solicitud_id}/orden`. El flujo usa el alta habitual, registra la auditoría del cupo y vincula la orden en la misma transacción. El outbox notifica a MS1. DB MS2, tabla `solicitud_nueva_atencion`. [Pruebas](../backend/tests/test_revision_generacion_nueva_atencion_postgresql.py).

- Generación y contratos. [generar](../backend/services/ms2_taller/application/use_cases/nuevas_atenciones/generar_orden.py) → [puertos de nuevas atenciones](../backend/services/ms2_taller/application/ports/repositorio_nuevas_atenciones.py) → [GeneracionAtencionSQL](../backend/services/ms2_taller/adapters/outbound/persistence/generacion_atencion_sql.py) · [Reglas de nuevas atenciones](../backend/services/ms2_taller/domain/rules/nuevas_atenciones.py).

### Carga de evidencias

- `POST /api/evidencias`.
- Web. [EvidenceUploadForm.tsx](../frontend/src/presentation/components/evidence/EvidenceUploadForm.tsx) → [useEvidenceUpload.ts](../frontend/src/presentation/hooks/useEvidenceUpload.ts) → [EvidenciaPort.ts](../frontend/src/domain/ports/EvidenciaPort.ts) → [EvidenciaService.crear](../frontend/src/infrastructure/api/EvidenciaService.ts).
- Backend. [subir](../backend/services/ms4_evidencias/adapters/inbound/http/rutas_evidencias.py) → [validar_carga / registrar_evidencia](../backend/services/ms4_evidencias/application/use_cases/evidencias/registrar.py) → [RegistroEvidenciasSQL](../backend/services/ms4_evidencias/adapters/outbound/persistence/evidencias_sql.py).
- MS4 valida titularidad y estado contra MS2, y consulta MS3 si existe un presupuesto asociado. Comprueba tipo, firma y tamaño, transfiere a MinIO y confirma metadatos en DB MS4, tabla `evidencia`. La API devuelve la evidencia con 201. Si el registro falla, se compensa el objeto. [Pruebas](../backend/tests/test_ms4_recepcion_minio.py).

### Consulta y descarga de evidencias

- `GET /api/evidencias?orden_id={orden_id}`, `GET /api/evidencias/{evidencia_id}` y `GET /api/evidencias/{evidencia_id}/descarga`.
- Web. [EvidenceList.tsx](../frontend/src/presentation/components/evidence/EvidenceList.tsx) → [useOrderEvidence.ts](../frontend/src/presentation/hooks/useOrderEvidence.ts) → [EvidenciaPort.ts](../frontend/src/domain/ports/EvidenciaPort.ts) → [EvidenciaService.getDownloadUrl](../frontend/src/infrastructure/api/EvidenciaService.ts).
- MS4. [listar / detalle / descarga](../backend/services/ms4_evidencias/adapters/inbound/http/rutas_evidencias.py) → [listar / detalle / descarga](../backend/services/ms4_evidencias/application/use_cases/evidencias/consultar.py) → [consultas SQL](../backend/services/ms4_evidencias/adapters/outbound/persistence/evidencias_sql.py). La consulta usa el acceso a la orden de MS2 y aplica la visibilidad de la evidencia. El adaptador MinIO firma una URL con expiración para la descarga. [Reglas de permisos](../backend/services/ms4_evidencias/domain/rules/permisos.py) · [Puerto de órdenes](../backend/services/ms4_evidencias/application/ports/servicio_ordenes.py) · [generar_url_descarga](../backend/services/ms4_evidencias/adapters/outbound/integrations/almacenamiento_minio.py).
- El comando de mantenimiento compara claves en PostgreSQL y MinIO, espera la antigüedad mínima y reporta discrepancias. DB MS4, tabla `evidencia`. [conciliar](../backend/services/ms4_evidencias/application/use_cases/evidencias/conciliar.py) · [Puertos de conciliación](../backend/services/ms4_evidencias/application/ports/conciliacion.py) · [Pruebas](../backend/tests/test_ms4_huerfanos.py).

### Notificaciones

- `GET /api/notificaciones y PATCH /api/notificaciones/{notificacion_id}/leer`.
- Web. [NotificationsPage.tsx](../frontend/src/presentation/pages/shared/NotificationsPage.tsx) → [NotificationPort.ts](../frontend/src/domain/ports/NotificationPort.ts) → [NotificationService.getMyNotifications](../frontend/src/infrastructure/api/NotificationService.ts).
- Backend. [consultar_notificaciones / leer_notificacion](../backend/services/ms1_auth/adapters/inbound/http/rutas_notificaciones.py) → [consultar / marcar_leidas](../backend/services/ms1_auth/application/use_cases/notificaciones/bandeja.py) → [BandejaSQL](../backend/services/ms1_auth/adapters/outbound/persistence/notificaciones_sql.py).
- La bandeja consulta los avisos del usuario autenticado. MS1 registra los eventos de MS2 y MS3 y los intentos de correo o push. [Caso de uso de entregas](../backend/services/ms1_auth/application/use_cases/notificaciones/procesar_entregas.py). La lectura se marca de forma idempotente. Los casos de canales distinguen correo, push y dispositivos activos y registran el reintento con el aviso propio. [encolar](../backend/services/ms1_auth/application/use_cases/notificaciones/encolar_canales.py) · [registrar / desactivar](../backend/services/ms1_auth/application/use_cases/notificaciones/dispositivos.py) · [Canales SQL](../backend/services/ms1_auth/adapters/outbound/persistence/canales_sql.py). DB MS1, tablas `notificacion` y `entrega_notificacion`. [Pruebas](../backend/tests/test_canales_notificaciones.py).

### Entrega y devolución de vehículo

- `POST /api/ordenes/{orden_id}/entrega y POST /api/ordenes/{orden_id}/devolucion`.
- Web. [OrderActionsPanel.tsx](../frontend/src/presentation/components/orders/OrderActionsPanel.tsx) → [OrderPort.ts](../frontend/src/domain/ports/OrderPort.ts) → [OrderService.registrarEntrega](../frontend/src/infrastructure/api/OrderService.ts).
- Backend. [confirmar_entrega_orden / confirmar_devolucion_orden](../backend/services/ms2_taller/adapters/inbound/http/ordenes/salidas.py) → [registrar_entrega / registrar_devolucion](../backend/services/ms2_taller/application/use_cases/ordenes/salida_vehiculo.py) → [SalidasVehiculoSQL](../backend/services/ms2_taller/adapters/outbound/persistence/salidas_vehiculo.py).
- La entrega exige una orden Lista y registra Entregado. La devolución corresponde a una orden Cancelada. En ambos casos se cierra el ingreso físico y la respuesta permite actualizar la vista. DB MS2, tablas `orden_trabajo` e `ingreso_vehiculo`. [Pruebas](../backend/tests/test_salidas_vehiculo_postgresql.py).

## Modelos de persistencia

| Tabla o grupo | Implementación ORM |
| --- | --- |
| `usuario` y roles | [Usuario](../backend/services/ms1_auth/adapters/outbound/persistence/models/usuario.py), [Rol y UsuarioRol](../backend/services/ms1_auth/adapters/outbound/persistence/models/rol.py) |
| `notificacion` e intentos de entrega | [Notificacion](../backend/services/ms1_auth/adapters/outbound/persistence/models/notificacion.py), [EntregaNotificacion e IntentoEntrega](../backend/services/ms1_auth/adapters/outbound/persistence/models/entrega_notificacion.py) |
| `vehiculo` e `ingreso_vehiculo` | [Vehiculo](../backend/services/ms2_taller/adapters/outbound/persistence/models/vehiculo.py), [IngresoVehiculo](../backend/services/ms2_taller/adapters/outbound/persistence/models/ingreso_vehiculo.py) |
| `orden_trabajo` e `historial_estado` | [OrdenTrabajo](../backend/services/ms2_taller/adapters/outbound/persistence/models/orden_trabajo.py), [HistorialEstado](../backend/services/ms2_taller/adapters/outbound/persistence/models/historial_estado.py) |
| Cancelaciones y nuevas atenciones | [SolicitudCancelacion](../backend/services/ms2_taller/adapters/outbound/persistence/models/solicitud_cancelacion.py), [SolicitudNuevaAtencion](../backend/services/ms2_taller/adapters/outbound/persistence/models/solicitud_nueva_atencion.py) |
| Presupuestos, versiones y decisiones | [Presupuesto, VersionPresupuesto y DecisionPresupuesto](../backend/services/ms3_presupuestos/adapters/outbound/persistence/models/presupuesto.py) |
| Repuestos y movimientos | [Repuesto](../backend/services/ms3_presupuestos/adapters/outbound/persistence/models/proveedor.py), [MovimientoInventario](../backend/services/ms3_presupuestos/adapters/outbound/persistence/models/inventario.py) |
| `evidencia` | [Evidencia](../backend/services/ms4_evidencias/adapters/outbound/persistence/models/evidencia.py) |

## Operación y despliegue

- Un Dockerfile describe cómo construir una imagen. Un contenedor ejecuta esa imagen con variables de entorno. `SGTM_SERVICIO` selecciona Gateway, MS1 a MS4 o el proceso de migraciones desde una imagen backend común. La imagen web sirve el build de React y Nginx reenvía `/api/*` a la Gateway. [Dockerfile backend](../Dockerfile) · [Arranque](../backend/scripts/iniciar_servicio.py) · [Dockerfile web](../frontend/Dockerfile) · [Nginx](../frontend/nginx.conf.template).
- La integración continua ejecuta lint, pruebas y build web, y valida backend con PostgreSQL y MinIO. El despliegue continuo construye y publica dos imágenes en GHCR desde `main`, con `sha-<primeros 7 caracteres del commit>`. Los workflows se ejecutan de forma independiente. [Verificación](../.github/workflows/verificacion.yml) · [Publicación y despliegue](../.github/workflows/docker-build.yml).
- Kubero administra las apps que se ejecutan en Kubernetes. Una vez configurados los servicios, las variables, las bases PostgreSQL, el almacenamiento MinIO, los dominios, las sondas y las credenciales del registro, el script de despliegue actualiza el tag de las seis apps. El migrador usa el historial de Alembic de cada servicio. [Configuración inicial](02-despliegue-kubero.md) · [Actualización de apps](../.github/scripts/actualizar-kubero.sh).
- `/api/health/servicios` comprueba las dependencias desde la Gateway y `/healthz` verifica el servidor de la web. Cada servicio publica sus sondas. Busca el valor de `X-Request-ID` en los logs de Gateway y el servicio cuando una llamada cruza varios procesos. [Sondas](09-health-checks.md) · [Runbook](06-runbook-operacion.md).
