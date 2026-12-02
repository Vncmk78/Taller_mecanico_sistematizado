"""Errores que los puertos de MS3 comunican a sus consumidores."""

class ErrorDePersistencia(Exception):
    """Base de los errores de la capa de datos de MS3."""

    codigo_http: int = 500

    def __init__(self, mensaje: str, *, restriccion: str | None = None) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje
        # Nombre de la restricción violada (p. ej. uq_proveedor_nombre); útil
        # para que un service dé un mensaje más específico.
        self.restriccion = restriccion


class RecursoNoEncontrado(ErrorDePersistencia):
    codigo_http = 404


class ConflictoDeDatos(ErrorDePersistencia):
    """El dato ya existe (clave única repetida)."""

    codigo_http = 409


class ReglaDeDatosViolada(ErrorDePersistencia):
    """La base rechazó el dato por una regla (CHECK, FK, NOT NULL o trigger)."""

    codigo_http = 422
