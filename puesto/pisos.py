PISOS_EC_POR_PREFIJO = (
    ('EC-2', 'Segundo subsuelo'),
    ('EC-1', 'Primer subsuelo'),
    ('EC0', 'Planta baja'),
    ('EC1', 'Entrepiso'),
    ('EC2', 'Primer piso'),
    ('EC3', 'Segundo piso'),
    ('EC4', 'Tercer piso'),
    ('EC5', 'Terraza / Azotea'),
)

_ORDEN_PISOS = {
    etiqueta.casefold(): orden
    for orden, (_, etiqueta) in enumerate(PISOS_EC_POR_PREFIJO)
}
_ETIQUETAS_PISO = {
    etiqueta.casefold(): etiqueta
    for _, etiqueta in PISOS_EC_POR_PREFIJO
}


def piso_por_codigo_ec(codigo):
    codigo = (codigo or '').strip().upper()
    return next(
        (
            etiqueta
            for prefijo, etiqueta in PISOS_EC_POR_PREFIJO
            if codigo.startswith(prefijo)
        ),
        '',
    )


def etiqueta_piso(piso):
    piso = (piso or '').strip()
    if not piso:
        return 'Sin piso asignado'
    return _ETIQUETAS_PISO.get(piso.casefold(), f'Piso {piso}')


def clave_orden_piso(piso):
    piso = (piso or '').strip()
    if not piso:
        return (3, 0, '')

    piso_normalizado = piso.casefold()
    if piso_normalizado in _ORDEN_PISOS:
        return (0, _ORDEN_PISOS[piso_normalizado], '')

    try:
        return (1, float(piso), '')
    except ValueError:
        return (2, 0, piso_normalizado)
