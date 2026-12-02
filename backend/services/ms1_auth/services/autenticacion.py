"""Operaciones de aplicación para registro público y autenticación."""

from __future__ import annotations

from datetime import datetime, timezone

from services.ms1_auth.application.ports.repositorio_usuarios import (
    ConfiguracionRolesError, CorreoRegistradoError, UsuarioNoEncontradoError, UsuarioSinRolesError,
)
from services.ms1_auth.application.use_cases.autenticacion.registrar_usuario import registrar_usuario
from services.ms1_auth.adapters.outbound.persistence.usuarios_sql import (
    AdministracionRolesSQL, AltaUsuariosSQL, buscar_usuario_activo_por_id, buscar_usuario_por_correo,
    buscar_usuario_por_id, contar_usuarios, listar_usuarios,
)
from services.ms1_auth.application.ports.intentos_acceso import PersistenciaAutenticacionError
from services.ms1_auth.adapters.outbound.persistence.intentos_acceso_sql import IntentosAccesoSQL
from services.ms1_auth.application.use_cases.autenticacion.iniciar_sesion import validar_ingreso
from services.ms1_auth.application.use_cases.usuarios import administrar_roles
from services.ms1_auth.domain.entities.cuenta import CredencialesCuenta
from services.ms1_auth.domain.rules.autenticacion import (
    CredencialesInvalidasError, CuentaBloqueadaError,
)

from sqlalchemy.orm import Session

from services.ms1_auth.adapters.outbound.persistence.models.usuario import Usuario
from services.ms1_auth.adapters.outbound.security.passwords import hash_contrasena, verificar_contrasena
from services.ms1_auth.services.notificaciones import encolar_bienvenida_cliente
from shared.domain.identidad import NombreRol


# Hash dummy para normalizar el tiempo de verificación y evitar enumeración
# de usuarios por diferencias de tiempo entre cuentas existentes e inexistentes.
_DUMMY_HASH_VERIFICACION = hash_contrasena("TallerMecanico_Dummy_Timing_9f3e8a2b!")


def registrar_cliente(db: Session, *, correo: str, contrasena: str, nombre: str) -> Usuario:
    return registrar_usuario(
        AltaUsuariosSQL(db, encolar_bienvenida_cliente), hash_contrasena,
        correo=correo, contrasena=contrasena, nombre=nombre,
    )


def autenticar_usuario(db: Session, *, correo: str, contrasena: str) -> Usuario:
    """Valida credenciales sin revelar si el correo existe.

    Si la cuenta acumula `LOGIN_MAX_INTENTOS` fallos consecutivos queda
    bloqueada `LOGIN_BLOQUEO_MINUTOS` minutos: mientras el bloqueo siga
    vigente no se verifica la contraseña y se lanza `CuentaBloqueadaError`.
    Un ingreso correcto reinicia el contador y el bloqueo.

    Para evitar enumeración de usuarios, cuando el correo no existe se
    ejecuta una verificación con hash dummy con el mismo tiempo aproximado,
    se registra el fallo sin usuario y se devuelve el mismo error genérico.
    """

    usuario = buscar_usuario_por_correo(db, correo.strip().lower())

    cuenta = (
        CredencialesCuenta(usuario.activo, usuario.contrasena_hash, usuario.bloqueado_hasta)
        if usuario is not None else None
    )
    validar_ingreso(
        cuenta, contrasena, ahora=_ahora(), verificar=verificar_contrasena,
        hash_alternativo=_DUMMY_HASH_VERIFICACION, intentos=IntentosAccesoSQL(db, usuario),
    )
    assert usuario is not None
    return usuario


def _ahora() -> datetime:
    """Instante actual en UTC, consciente de zona horaria."""

    return datetime.now(timezone.utc)


def asignar_rol_restringido(
    db: Session, *, usuario_id: int, rol: NombreRol, administrador_id: int,
) -> Usuario:
    return administrar_roles.asignar(AdministracionRolesSQL(db), usuario_id, rol, administrador_id)


def retirar_rol_restringido(
    db: Session, *, usuario_id: int, rol: NombreRol, administrador_id: int,
) -> Usuario:
    return administrar_roles.retirar(AdministracionRolesSQL(db), usuario_id, rol, administrador_id)


def roles_del_usuario(usuario: Usuario) -> frozenset[NombreRol]:
    return administrar_roles.roles_validos(asignacion.rol.nombre for asignacion in usuario.roles)
