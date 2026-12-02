"""Creación explícita e idempotencia del perfil de cliente."""

from services.ms2_taller.application.ports.repositorio_clientes import (
    ClienteDuplicadoError, PerfilCliente, PerfilClienteConflictoError, RepositorioClientes,
)


def crear[Cliente: PerfilCliente](
    perfiles: RepositorioClientes[Cliente], usuario_id: int, telefono: str | None,
) -> Cliente:
    with perfiles.alta():
        if perfiles.buscar(usuario_id) is not None:
            raise ClienteDuplicadoError("Ya existe un perfil de cliente para el usuario")
        return perfiles.agregar(usuario_id, telefono)


def asegurar[Cliente: PerfilCliente](
    perfiles: RepositorioClientes[Cliente], usuario_id: int, telefono: str | None,
) -> Cliente:
    cliente = perfiles.buscar(usuario_id)
    if cliente is not None:
        return cliente
    try:
        return crear(perfiles, usuario_id, telefono)
    except ClienteDuplicadoError:
        cliente = perfiles.buscar(usuario_id)
        if cliente is not None:
            return cliente
        raise


def preparar[Cliente: PerfilCliente](
    perfiles: RepositorioClientes[Cliente], usuario_id: int, telefono: str | None,
) -> tuple[Cliente, bool]:
    existente = perfiles.buscar(usuario_id)
    cliente = existente if existente is not None else asegurar(perfiles, usuario_id, telefono)
    if telefono is not None and cliente.telefono != telefono:
        raise PerfilClienteConflictoError("El perfil Cliente ya existe con otro teléfono; no se modificó")
    # El contrato informa si el perfil existía al comenzar; la clave única
    # reconcilia dos altas que se ejecuten en paralelo.
    return cliente, existente is None
