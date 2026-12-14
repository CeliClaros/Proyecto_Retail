"""
RetailQueue Pro - Datos de prueba para el ranking de performance.

Le asigna duraciones realistas a las reservas ATENDIDAS que ya están en la base
(check-out = check-in + N minutos) y recalcula performance_empleados, para que el
ranking del Dashboard Supervisor muestre promedios distintos por empleado.

Uso:
    export DATABASE_URL="postgresql://usuario:clave@host/base?sslmode=require"   # la de Neon

    python cargar_duraciones_prueba.py               # SIMULACRO: muestra qué haría, no guarda nada
    python cargar_duraciones_prueba.py --aplicar     # guarda los cambios (antes hace un backup)
    python cargar_duraciones_prueba.py --restaurar AAAAMMDDHHMM   # vuelve atrás usando ese backup

Requiere:  pip install psycopg2-binary
"""
import os
import random
import sys
from datetime import datetime, timedelta

import psycopg2

# --------------------------------------------------------------------------- configuración
# Nombres de tablas (según la ERS). Las columnas se detectan solas entre estos candidatos;
# si tu base usa otro nombre, agregalo a la lista correspondiente.
T_RESERVAS, T_HISTORIAL, T_PERF, T_TIPOS, T_EMP = (
    'reservas', 'historial_atenciones', 'performance_empleados', 'tipo_eventos', 'empleados')

CANDIDATOS = {
    'res_emp':     ['id_empleado_asignado', 'id_empleado', 'empleado_id'],
    'res_tipo':    ['id_tipo_evento', 'tipo_evento_id', 'id_tipo'],
    'estado':      ['estado'],
    'checkin':     ['fecha_hora_checkin', 'checkin', 'hora_checkin'],
    'checkout':    ['fecha_hora_checkout', 'checkout', 'hora_checkout'],
    'duracion':    ['duracion_real_min', 'duracion_min', 'duracion'],
    'res_fecha':   ['fecha_hora_reserva', 'fecha_hora', 'fecha'],
    'hist_res':    ['id_reserva', 'reserva_id'],
    'perf_emp':    ['id_empleado', 'empleado_id'],
    'perf_tipo':   ['id_tipo_evento', 'tipo_evento_id', 'id_tipo'],
    'perf_prom':   ['promedio_duracion_min', 'promedio_min', 'promedio_duracion', 'duracion_promedio_min',
                    'tiempo_promedio_min', 'promedio'],
    'perf_cant':   ['cantidad_atenciones', 'total_atenciones', 'atenciones', 'cantidad'],
    'tipo_base':   ['tiempo_base_min', 'tiempo_base'],
    'tipo_nombre': ['nombre', 'nombre_tipo'],
    'emp_nombre':  ['nombre'],
    'emp_apellido': ['apellido'],
}

# Qué tan rápido es cada empleado respecto del tiempo base (1.0 = igual al base).
# En cada tipo de trámite se reparten en distinto orden, así el ranking cambia según el trámite
# y aparece algún empleado "más lento" que el base.
FACTORES = [0.70, 0.90, 1.10, 1.30, 0.80, 1.20]
VARIACION = 0.20          # cada atención varía ±20 % alrededor del promedio del empleado
SEMILLA = 2026            # misma semilla = mismos datos cada vez que se corre


# --------------------------------------------------------------------------- utilidades
def columnas(cur, tabla):
    cur.execute("""SELECT column_name, data_type FROM information_schema.columns
                   WHERE table_schema = current_schema() AND table_name = %s""", (tabla,))
    return dict(cur.fetchall())


def elegir(cols, clave, tabla, obligatoria=True):
    for c in CANDIDATOS[clave]:
        if c in cols:
            return c
    if obligatoria:
        sys.exit(f"\n✗ No encontré en la tabla '{tabla}' una columna para '{clave}'.\n"
                 f"  Columnas que tiene: {', '.join(sorted(cols))}\n"
                 f"  Agregá el nombre correcto a CANDIDATOS['{clave}'] al principio del script.")
    return None


def clave_primaria(cur, tabla):
    cur.execute("""SELECT a.attname FROM pg_index i
                   JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
                   WHERE i.indrelid = %s::regclass AND i.indisprimary""", (tabla,))
    pk = [r[0] for r in cur.fetchall()]
    if len(pk) != 1:
        sys.exit(f"✗ La tabla {tabla} no tiene una clave primaria simple; no puedo hacer backup/restauración segura.")
    return pk[0]


def es_entero(tipo_sql):
    return tipo_sql in ('integer', 'bigint', 'smallint')


def existe(cur, tabla):
    cur.execute("SELECT to_regclass(%s)", (tabla,))
    return cur.fetchone()[0] is not None


# --------------------------------------------------------------------------- restaurar
def restaurar(conn, sufijo):
    cur = conn.cursor()
    for tabla in (T_RESERVAS, T_HISTORIAL, T_PERF):
        bkp = f'bkp_{tabla}_{sufijo}'
        if not existe(cur, bkp):
            print(f'  (no hay backup {bkp}, se omite)')
            continue
        pk = clave_primaria(cur, tabla)
        cols = [c for c in columnas(cur, bkp) if c != pk]
        sets = ', '.join(f'"{c}" = b."{c}"' for c in cols)
        cur.execute(f'UPDATE "{tabla}" t SET {sets} FROM "{bkp}" b WHERE t."{pk}" = b."{pk}"')
        print(f'  ✓ {tabla}: {cur.rowcount} filas restauradas desde {bkp}')
    conn.commit()
    print('\nListo. Si ya no los necesitás, podés borrar las tablas bkp_*_' + sufijo)


# --------------------------------------------------------------------------- principal
def main():
    aplicar = '--aplicar' in sys.argv
    url = os.environ.get('DATABASE_URL')
    if not url:
        sys.exit('✗ Definí la variable de entorno DATABASE_URL con la conexión a la base (la de Neon).')
    conn = psycopg2.connect(url)
    cur = conn.cursor()

    if '--restaurar' in sys.argv:
        restaurar(conn, sys.argv[sys.argv.index('--restaurar') + 1])
        return

    # 1) detectar columnas
    cr, cp, ct, ce = (columnas(cur, t) for t in (T_RESERVAS, T_PERF, T_TIPOS, T_EMP))
    for nombre, cols in ((T_RESERVAS, cr), (T_PERF, cp), (T_TIPOS, ct), (T_EMP, ce)):
        if not cols:
            sys.exit(f'✗ No existe la tabla {nombre}. Revisá los nombres de tabla al principio del script.')
    R = {k: elegir(cr, k, T_RESERVAS) for k in ('res_emp', 'res_tipo', 'estado', 'checkin', 'checkout')}
    R['duracion'] = elegir(cr, 'duracion', T_RESERVAS, obligatoria=False)
    R['res_fecha'] = elegir(cr, 'res_fecha', T_RESERVAS, obligatoria=False)
    P = {k: elegir(cp, k, T_PERF) for k in ('perf_emp', 'perf_tipo', 'perf_prom')}
    P['perf_cant'] = elegir(cp, 'perf_cant', T_PERF, obligatoria=False)
    tipo_base, tipo_nombre = elegir(ct, 'tipo_base', T_TIPOS), elegir(ct, 'tipo_nombre', T_TIPOS)
    emp_nom, emp_ape = elegir(ce, 'emp_nombre', T_EMP), elegir(ce, 'emp_apellido', T_EMP, obligatoria=False)
    pk_res, pk_perf = clave_primaria(cur, T_RESERVAS), clave_primaria(cur, T_PERF)

    ch = columnas(cur, T_HISTORIAL) if existe(cur, T_HISTORIAL) else {}
    H = None
    if ch:
        H = {'hist_res': elegir(ch, 'hist_res', T_HISTORIAL, obligatoria=False),
             'checkin': elegir(ch, 'checkin', T_HISTORIAL, obligatoria=False),
             'checkout': elegir(ch, 'checkout', T_HISTORIAL, obligatoria=False),
             'duracion': elegir(ch, 'duracion', T_HISTORIAL, obligatoria=False)}
        if not H['hist_res']:
            print(f'⚠ {T_HISTORIAL} no tiene columna que la vincule con la reserva: no se va a actualizar.')
            H = None

    dur_entera = R['duracion'] and es_entero(cr[R['duracion']])
    print('Columnas detectadas:')
    print(f'  {T_RESERVAS}: {R}')
    print(f'  {T_PERF}: {P}')
    if H:
        print(f'  {T_HISTORIAL}: {H}')

    # 2) datos de referencia
    cur.execute(f'SELECT id, "{tipo_nombre}", "{tipo_base}" FROM "{T_TIPOS}"')
    tipos = {i: (n, float(b or 10)) for i, n, b in cur.fetchall()}
    ape = f""" || ' ' || COALESCE("{emp_ape}", '')""" if emp_ape else ''
    cur.execute(f'SELECT id, "{emp_nom}"{ape} FROM "{T_EMP}"')
    empleados = dict(cur.fetchall())

    # 3) reservas atendidas
    checkin_expr = f'COALESCE("{R["checkin"]}", "{R["res_fecha"]}")' if R['res_fecha'] else f'"{R["checkin"]}"'
    cur.execute(f'''SELECT "{pk_res}", "{R["res_emp"]}", "{R["res_tipo"]}", {checkin_expr}
                    FROM "{T_RESERVAS}"
                    WHERE upper("{R["estado"]}"::text) = 'ATENDIDA'
                      AND "{R["res_emp"]}" IS NOT NULL AND {checkin_expr} IS NOT NULL
                    ORDER BY "{pk_res}"''')
    atendidas = cur.fetchall()
    if not atendidas:
        sys.exit('✗ No hay reservas ATENDIDAS con empleado y check-in: no hay nada que modificar.')

    # 4) factor de cada empleado en cada tipo de trámite (orden distinto por trámite)
    rng = random.Random(SEMILLA)
    factor = {}
    pares = sorted({(e, t) for _, e, t, _ in atendidas})
    cur.execute(f'SELECT "{P["perf_emp"]}", "{P["perf_tipo"]}" FROM "{T_PERF}"')
    pares = sorted(set(pares) | set(cur.fetchall()))
    for t in sorted({t for _, t in pares}):
        emps = sorted(e for e, tt in pares if tt == t)
        orden = FACTORES[:]
        rng.shuffle(orden)
        for k, e in enumerate(emps):
            factor[(e, t)] = orden[k % len(orden)]

    # 5) nuevas duraciones
    nuevos = []   # (pk, checkin, checkout, duracion)
    for pk, e, t, cin in atendidas:
        base = tipos.get(t, ('?', 10.0))[1]
        minutos = max(1.0, base * factor[(e, t)] * rng.uniform(1 - VARIACION, 1 + VARIACION))
        minutos = round(minutos) if dur_entera else round(minutos, 1)
        nuevos.append((pk, cin, cin + timedelta(minutes=minutos), minutos))

    # 6) resumen esperado
    acum = {}
    for (pk, e, t, _), (_, _, _, m) in zip(atendidas, nuevos):
        acum.setdefault((e, t), []).append(m)
    print(f'\nReservas ATENDIDAS a modificar: {len(nuevos)}\n')
    print(f'{"Trámite":<22}{"Base":>6}  {"Empleado":<22}{"Atenc.":>7}{"Promedio":>10}   vs Base')
    for t in sorted({t for _, t in acum}, key=lambda x: tipos.get(x, ("?",))[0]):
        nombre, base = tipos.get(t, ('?', 10.0))
        filas = sorted(((sum(v) / len(v), len(v), e) for (e, tt), v in acum.items() if tt == t))
        for prom, n, e in filas:
            dif = base - prom
            txt = f'{abs(dif):.1f} min más {"rápido" if dif >= 0 else "lento"}'
            print(f'{nombre[:21]:<22}{base:>5.0f}m  {str(empleados.get(e, e))[:21]:<22}{n:>7}{prom:>9.1f}m   {txt}')
        print()

    if not aplicar:
        print('SIMULACRO: no se guardó nada. Para guardar, corré de nuevo con --aplicar')
        conn.rollback()
        return

    # 7) backup
    sufijo = datetime.now().strftime('%Y%m%d%H%M')
    cur.execute(f'''CREATE TABLE "bkp_{T_RESERVAS}_{sufijo}" AS SELECT * FROM "{T_RESERVAS}"
                    WHERE "{pk_res}" = ANY(%s)''', ([n[0] for n in nuevos],))
    cur.execute(f'CREATE TABLE "bkp_{T_PERF}_{sufijo}" AS SELECT * FROM "{T_PERF}"')
    if H:
        cur.execute(f'CREATE TABLE "bkp_{T_HISTORIAL}_{sufijo}" AS SELECT * FROM "{T_HISTORIAL}"')

    # 8) actualizar reservas e historial
    sets = [f'"{R["checkin"]}" = %s', f'"{R["checkout"]}" = %s'] + ([f'"{R["duracion"]}" = %s'] if R['duracion'] else [])
    for pk, cin, cout, m in nuevos:
        vals = [cin, cout] + ([m] if R['duracion'] else [])
        cur.execute(f'UPDATE "{T_RESERVAS}" SET {", ".join(sets)} WHERE "{pk_res}" = %s', vals + [pk])
        if H:
            hs, hv = [], []
            for k, v in (('checkin', cin), ('checkout', cout), ('duracion', m)):
                if H[k]:
                    if k == 'duracion' and es_entero(ch[H[k]]):
                        v = round(v)
                    hs.append(f'"{H[k]}" = %s'); hv.append(v)
            if hs:
                cur.execute(f'UPDATE "{T_HISTORIAL}" SET {", ".join(hs)} WHERE "{H["hist_res"]}" = %s', hv + [pk])

    # 9) recalcular performance_empleados (promedio y cantidad por empleado + trámite)
    cur.execute(f'SELECT "{pk_perf}", "{P["perf_emp"]}", "{P["perf_tipo"]}" FROM "{T_PERF}"')
    actualizadas = 0
    for pk, e, t in cur.fetchall():
        if (e, t) in acum:
            prom, cant = sum(acum[(e, t)]) / len(acum[(e, t)]), len(acum[(e, t)])
        else:   # par sin reservas atendidas: se le da un promedio coherente y se deja la cantidad
            prom, cant = tipos.get(t, ('?', 10.0))[1] * factor.get((e, t), 1.0), None
        if es_entero(cp[P['perf_prom']]):
            prom = round(prom)
        else:
            prom = round(prom, 2)
        if P['perf_cant'] and cant is not None:
            cur.execute(f'UPDATE "{T_PERF}" SET "{P["perf_prom"]}" = %s, "{P["perf_cant"]}" = %s WHERE "{pk_perf}" = %s',
                        (prom, cant, pk))
        else:
            cur.execute(f'UPDATE "{T_PERF}" SET "{P["perf_prom"]}" = %s WHERE "{pk_perf}" = %s', (prom, pk))
        actualizadas += 1

    conn.commit()
    print(f'✓ Guardado. {len(nuevos)} reservas y {actualizadas} registros de performance actualizados.')
    print(f'  Backup: tablas bkp_*_{sufijo}')
    print(f'  Para volver atrás:  python {os.path.basename(__file__)} --restaurar {sufijo}')


if __name__ == '__main__':
    main()
