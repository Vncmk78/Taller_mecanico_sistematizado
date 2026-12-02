"""Microservicio de evidencias. El arranque HTTP vive en main."""


def __getattr__(nombre: str):
    if nombre == "app":
        from services.ms4_evidencias.main import app

        return app
    raise AttributeError(f"El módulo {__name__!r} no tiene el atributo {nombre!r}")
