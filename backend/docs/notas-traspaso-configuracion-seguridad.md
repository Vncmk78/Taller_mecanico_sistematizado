# Notas de traspaso: configuración y seguridad

Grupo 10 · Taller de Integración II · 02-12-2026

Este documento resume la configuración y los controles de seguridad que debe
conocer quien continúe la operación, el despliegue o el desarrollo del backend.
No reemplaza los documentos fuente; ante dudas, contrastar con ellos. **No
contiene secretos reales**: el repositorio es público.

## Documentos fuente

| Tema | Documento |
| --- | --- |
| Variables por aplicación y secretos compartidos | [`docs/03-variables-entorno.md`](../../docs/03-variables-entorno.md) |
| Verificación de secretos/config por ambiente | [`docs/11-verificacion-secretos-configuracion.md`](../../docs/11-verificacion-secretos-configuracion.md) |
| Operación, reinicios, migraciones, respaldos y rotación | [`docs/06-runbook-operacion.md`](../../docs/06-runbook-operacion.md) |
| Despliegue Kubero, dominios y addons | [`docs/02-despliegue-kubero.md`](../../docs/02-despliegue-kubero.md) |
| Pendientes/deuda (correo, FCM, MinIO, respaldos) | [`docs/08-pendientes-y-deuda.md`](../../docs/08-pendientes-y-deuda.md) |
| Revisión de seguridad de rutas | [`checklist-revision-seguridad-rutas.md`](checklist-revision-seguridad-rutas.md) |
| Seguridad de evidencias / MinIO | [`checklist-seguridad-evidencias.md`](checklist-seguridad-evidencias.md) |
| Plantilla local de variables | [`backend/.env.example`](../.env.example) |

## Modelo de configuración

- La configuración se carga por variables de entorno. En Kubero se define en el
  panel de cada app; **no** se usan `.env` en el clúster ni se versionan
  archivos de entorno reales (`.gitignore` cubre `.env`, `.env.pruebas`,
  `.env.despliegue`, `.env.*.local`).
- Cada microservicio/gateway tiene su propio prefijo: `GATEWAY_*`, `MS1_*`,
  `MS2_*`, `MS3_*`, `MS4_*`. `SGTM_SERVICIO` selecciona el servicio a levantar.
- La Gateway solo enruta; no recibe JWT compartido, DSN ni secretos de servicio.
  Cada microservicio valida el JWT y autoriza por rol/recurso.
- URLs internas entre servicios en Kubernetes van **sin puerto** (Service en 80).
  No configurar `PORT` salvo necesidad explícita.

## Secretos y valores sensibles

Los valores reales están en el panel de Kubero y deben guardarse en un gestor de
contraseñas. Nunca pegarlos en issues, commits, capturas ni docs.

| Secreto | Usado por | Regla |
| --- | --- | --- |
| `MSn_JWT_SECRET_KEY` | MS1, MS2, MS3, MS4 | Mismo valor en los 4, HS256, ≥ 32 caracteres. |
| `MS1_EVENT_SHARED_SECRET` / `MS2_EVENT_SHARED_SECRET` | MS1, MS2 | Igual en ambos lados, ≥ 32, distinto al JWT. |
| `MS1_MS3_EVENT_SHARED_SECRET` / `MS3_EVENT_SHARED_SECRET` | MS1, MS3 | Igual en ambos lados, ≥ 32, distinto al JWT. |
| `MS1_MS2_NOTIFICATION_SECRET` / `MS2_NOTIFICATION_LOOKUP_SECRET` | MS1, MS2 | Igual en ambos lados, ≥ 32, distinto al JWT. |
| `MSn_DATABASE_URL` | cada MS con su addon PostgreSQL | DSN por servicio, base independiente, esquema `postgresql+psycopg`. |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | MinIO | Solo administración de MinIO. |
| `MS4_S3_ACCESS_KEY` / `MS4_S3_SECRET_KEY` | MS4 (+ usuario en MinIO) | Credencial limitada para el bucket de evidencias; no usar root. |
| SMTP (`MS1_SMTP_*`) | MS1 | Solo si se habilita correo; hoy desactivado. |
| FCM/credenciales push | MS1 | Pendiente; hoy no hay proyecto FCM configurado. |

## Controles de seguridad relevantes

### Autenticación y autorización
- Contrato JWT en `backend/shared/auth.py`: `sub` string entero positivo,
  `roles` lista no vacía de roles oficiales (`cliente`, `mecanico`,
  `administrador`), `exp` obligatorio; algoritmo solo `HS256`; clave ≥ 32.
- MS1 emite el token; MS1–MS4 lo validan localmente con la misma clave. La
  Gateway no lo valida, solo reenvía.
- La autorización se aplica en cada microservicio por rol y alcance del recurso.
  No confiar en que la Gateway filtre acceso.

### CORS y exposición pública
- CORS de Gateway se configura con `GATEWAY_CORS_ORIGINS` (lista explícita) y
  opcionalmente `GATEWAY_CORS_ORIGIN_REGEX`. En Kubero: solo orígenes HTTPS,
  sin `*`, sin `localhost`, regex vacío salvo necesidad justificada.
- Tráfico externo de negocio entra por `https://api-tallerconnect.inf.uct.cl/api/*`.
  Los microservicios no deben consumirse directo desde fuera.
- La web sirve por HTTPS; verificado HSTS en el ambiente público
  (ver `docs/11-verificacion-secretos-configuracion.md`).

### Secretos de servicio a servicio
- Eventos MS2→MS1: secreto compartido + worker `MS2_EVENT_WORKER_ENABLED=true`.
- Avisos MS3→MS1: secreto compartido + worker `MS3_EVENT_WORKER_ENABLED=true`.
  Si falta el worker, la outbox acumula y no llegan avisos.
- Consulta de destinatario MS2→MS1: secreto compartido dedicado.
- Rotar estos secretos requiere cambio coordinado en ambos lados y reinicio.

### Datos y almacenamiento
- Cada servicio tiene su propia base PostgreSQL; no hay claves foráneas cruzadas.
- Evidencias: MS4 guarda metadatos en PostgreSQL y binarios en MinIO/S3.
  `MS4_S3_ENDPOINT` es interno; `MS4_S3_PUBLIC_ENDPOINT` es público para URLs
  prefirmadas. No confundirlos.
- MinIO usa credencial limitada para MS4; la consola tiene credenciales root y no
  debería exponerse innecesariamente (pendiente S/2.6 en docs de pendientes).

### Límites y protección operativa
- Gateway limita bodies: 1 MiB JSON general, 12 MiB para evidencias; timeouts por
  fase y por servicio configurables. Ajustar con cuidado: el límite de evidencia
  afecta videos grandes (ver deuda 1.3).
- Login tiene bloqueo por intentos fallidos (`MS1_LOGIN_MAX_INTENTOS`,
  `MS1_LOGIN_BLOQUEO_MINUTOS`).
- No hay tokens JWT persistidos para revocar; la revocación efectiva es rotar
  `MSn_JWT_SECRET_KEY` (invalida todas las sesiones).

## Verificación antes de cambios/despliegues

Usar el script de verificación sin exponer secretos:

```bash
cd backend
python scripts/verificar_config_ambiente.py --repo
python scripts/verificar_config_ambiente.py --ambiente local --archivo .env
# Kubero: exportar variables del panel a archivos locales temporales y borrarlos al terminar
python scripts/verificar_config_ambiente.py --ambiente kubero \
  --archivo gateway=.env.gateway.kubero.local \
  --archivo .env.ms1.kubero.local --archivo .env.ms2.kubero.local \
  --archivo .env.ms3.kubero.local --archivo .env.ms4.kubero.local
```

El script sale con código 1 ante fallas. Cubre coincidencia de secretos
compartidos, largos mínimos, HS256, CORS, localhost en Kubero, DSN, claves
débiles/default de S3, y ausencia de secretos versionados.

Pruebas del script:

```bash
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_verificar_config_ambiente.py -q
```

## Rotación y respuesta ante exposición

Seguir `docs/06-runbook-operacion.md` §8. Resumen:

1. Generar secreto nuevo (≥ 32 caracteres).
2. Actualizarlo en **todas** las apps que lo comparten.
3. Reiniciar apps afectadas.
4. Verificar `/api/health/servicios`, login y un flujo de notificación.
5. Guardar el nuevo valor en el gestor de contraseñas.

Impacto: rotar JWT cierra sesiones activas; rotar secretos de eventos puede
dejar eventos pendientes hasta que el worker reprocesa con la nueva config;
rotar DSN/MinIO requiere coordinar addon/app.

## Pendientes y riesgos conocidos

| Riesgo | Estado | Referencia |
| --- | --- | --- |
| SMTP desactivado; correo no sale aunque la cola/canal existe | Pendiente alta | `docs/08-pendientes-y-deuda.md` 1.1 |
| FCM sin credenciales/proyecto; push no entrega | Pendiente alta | 1.2 |
| Respaldos PostgreSQL/MinIO manuales | Pendiente alta | 2.3 |
| Consola MinIO expuesta | Pendiente media | 2.6 |
| `MS4_S3_*` tiene defaults en código; script lo marca en Kubero | Pendiente media | `docs/11...` S1, deuda 3.x |
| `server_tokens` de Nginx visible en errores | Pendiente baja | `docs/11...` S2 |
| `KUBERO_TOKEN` de GitHub Actions con expiración | Pendiente media | 2.8 |
| Límite 12 MiB en Gateway para videos | Pendiente media | 1.3 |

## Checklist de traspaso

- [ ] El responsable receptor tiene acceso al panel de Kubero y al gestor de contraseñas.
- [ ] Se identificaron los owners de: JWT, secretos de eventos, DSN PostgreSQL, MinIO, SMTP/FCM, `KUBERO_TOKEN`.
- [ ] Se ejecutó `verificar_config_ambiente.py --repo` sin fallas nuevas.
- [ ] Se ejecutó verificación `--ambiente kubero` con export temporal del panel (y se borraron los archivos temporales).
- [ ] Se confirmó que `MS3_EVENT_WORKER_ENABLED=true` y `MS2_EVENT_WORKER_ENABLED=true` en Kubero.
- [ ] Se confirmó que CORS no incluye `*` ni `localhost` en producción.
- [ ] Se revisó la fecha de expiración de `KUBERO_TOKEN`.
- [ ] Se validó que respaldos/restore tienen responsable y cadencia definida.
- [ ] Se entregó este documento junto con `docs/03`, `docs/06`, `docs/08`, `docs/11`.
