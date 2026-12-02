"""Presupuestos, inventario y catálogo del taller."""
def __getattr__(nombre: str):
    if nombre in {"ResumenCarga", "clave_movimiento", "cargar_integracion", "verificar_existencias", "diferencias_con_semilla"}:
        from services.ms3_presupuestos import semilla_integracion
        return getattr(semilla_integracion, nombre)
    raise AttributeError(nombre)
