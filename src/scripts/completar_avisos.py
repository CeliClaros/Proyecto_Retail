"""
RetailQueue Pro - Completa los avisos por WhatsApp y la ubicación del cliente.

Correr UNA vez desde la raíz del proyecto:
    python src/scripts/completar_avisos.py

Se puede volver a correr sin problema: lo que ya está aplicado lo saltea.
Para deshacer los cambios de código:  git checkout -- src/ frontend/ arrancar.sh
(las 4 columnas nuevas de la base no molestan aunque se deshaga el código).
"""
import os
import re
import sys

ok, saltados, errores = [], [], []


def editar(ruta, nombre, viejo, nuevo, ya_aplicado=None):
    """Reemplaza `viejo` por `nuevo` una sola vez. Si `ya_aplicado` está en el archivo, lo saltea."""
    if not os.path.exists(ruta):
        errores.append(f"{nombre}: no existe {ruta}")
        return
    s = open(ruta, encoding="utf8").read()
    if (ya_aplicado or nuevo) in s:
        saltados.append(nombre)
        return
    if s.count(viejo) != 1:
        errores.append(f"{nombre}: no encontré el texto a reemplazar en {ruta}")
        return
    open(ruta, "w", encoding="utf8").write(s.replace(viejo, nuevo, 1))
    ok.append(nombre)


# 1) Modelo: 4 columnas nuevas en Reserva -----------------------------------
editar(
    "src/config/modelos_db.py", "Modelo Reserva: columnas de avisos",
    "    ubicacion_lng              = Column(Numeric(11, 8), nullable=True)\n",
    "    ubicacion_lng              = Column(Numeric(11, 8), nullable=True)\n"
    "    usuario_lat                = Column(Numeric(10, 8), nullable=True)\n"
    "    usuario_lng                = Column(Numeric(11, 8), nullable=True)\n"
    "    aviso_salida_enviado       = Column(Boolean, default=False)\n"
    "    ultimo_aviso_at            = Column(DateTime, nullable=True)\n",
    ya_aplicado="aviso_salida_enviado",
)

# 2) Scheduler: usar el job nuevo de avisos.py ------------------------------
editar(
    "src/config/scheduler.py", "Scheduler: job de avisos cada 5 min",
    """    scheduler.add_job(
        func=lambda: avisar_usuarios_proximos(next(get_db())),
        trigger="interval",
        minutes=5,
        id="avisar_proximos",
        name="Avisar usuarios próximos a ser atendidos",
        replace_existing=True
    )""",
    """    from src.notificaciones.avisos import job_avisos
    scheduler.add_job(
        job_avisos,
        trigger="interval",
        minutes=5,
        id="avisar_proximos",
        name="Avisos de turno por WhatsApp (src/notificaciones/avisos.py)",
        replace_existing=True
    )""",
    ya_aplicado="from src.notificaciones.avisos import job_avisos",
)

# 3) main: publicar las rutas /api/avisos ------------------------------------
editar(
    "src/main.py", "main: import de rutas_avisos",
    "from src.notificaciones.envio import rutas_notificaciones\n",
    "from src.notificaciones.envio import rutas_notificaciones\n"
    "from src.notificaciones.avisos import rutas_avisos\n",
    ya_aplicado="from src.notificaciones.avisos import rutas_avisos",
)
editar(
    "src/main.py", "main: rutas /api/avisos",
    'app.include_router(rutas_notificaciones, prefix="/api/notificaciones", tags=["Notificaciones"])\n',
    'app.include_router(rutas_notificaciones, prefix="/api/notificaciones", tags=["Notificaciones"])\n'
    'app.include_router(rutas_avisos,         prefix="/api/avisos",         tags=["Avisos"])\n',
    ya_aplicado='prefix="/api/avisos"',
)

# 4) avisos.py: hora de Argentina y ventana del día --------------------------
editar(
    "src/notificaciones/avisos.py", "avisos: import ZoneInfo",
    "from datetime import datetime, timedelta\n",
    "from datetime import datetime, timedelta\nfrom zoneinfo import ZoneInfo\n",
    ya_aplicado="from zoneinfo import ZoneInfo",
)
editar(
    "src/notificaciones/avisos.py", "avisos: hora de Argentina",
    "        ahora = datetime.utcnow()\n",
    "        ahora = datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).replace(tzinfo=None)\n",
)
editar(
    "src/notificaciones/avisos.py", "avisos: revisar reservas de todo el día",
    "VENTANA_ATRAS_H = 1        # solo reservas desde 1 hora atrás...\n",
    "VENTANA_ATRAS_H = 12       # reservas creadas en las últimas 12 horas (todo el día de atención)...\n",
)

# 5) Reservas: asignar empleado al crear y validar la cancelación ------------
editar(
    "src/queue_atencion/rutas.py", "Reservas: asignar empleado automáticamente",
    '    datos["fecha_hora_reserva"] = ahora_ba.replace(tzinfo=None)\n',
    '    datos["fecha_hora_reserva"] = ahora_ba.replace(tzinfo=None)\n'
    '    # Asignar automáticamente el empleado que atiende ese trámite en este momento\n'
    '    if not datos.get("id_empleado_asignado"):\n'
    '        from src.asignaciones.logica import obtener_asignacion_activa\n'
    '        asig = obtener_asignacion_activa(\n'
    '            db, datos["id_tipo_evento"], ahora_ba.date(), ahora_ba.strftime("%H:%M")\n'
    '        )\n'
    '        if asig:\n'
    '            datos["id_empleado_asignado"] = asig.id_empleado\n'
    '            datos["id_asignacion"] = asig.id\n',
    ya_aplicado="from src.asignaciones.logica import obtener_asignacion_activa",
)
editar(
    "src/queue_atencion/rutas.py", "Reservas: cancelar solo reservas activas",
    '''        raise HTTPException(status_code=404, detail="Reserva no encontrada")
    reserva.estado = EstadoReservaEnum.CANCELADA''',
    '''        raise HTTPException(status_code=404, detail="Reserva no encontrada")
    if reserva.estado not in [EstadoReservaEnum.PENDIENTE, EstadoReservaEnum.CONFIRMADA, EstadoReservaEnum.EN_ESPERA]:
        raise HTTPException(status_code=400, detail="Solo se pueden cancelar reservas que todavía no comenzaron a atenderse")
    reserva.estado = EstadoReservaEnum.CANCELADA''',
    ya_aplicado="Solo se pueden cancelar reservas que todavía no comenzaron a atenderse",
)

# 6) Portal cliente: enviar la ubicación y botón "Compartir mi ubicación" ----
JSX = "frontend/src/pages/PortalCliente.jsx"
editar(
    JSX, "Portal: función compartirUbicacion",
    "  const anotarseEnFila = async () => {\n",
    """  const compartirUbicacion = (idReserva, silencioso = false) => {
    if (!navigator.geolocation) {
      if (!silencioso) setMensaje("❌ Tu navegador no permite compartir la ubicación")
      return
    }
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        const lat = pos.coords.latitude
        const lng = pos.coords.longitude
        setUbicacionUsuario({ lat, lng })
        try {
          await api.patch(`/avisos/ubicacion/${idReserva}?lat=${lat}&lng=${lng}`)
          setMensaje("📍 Ubicación compartida: te avisaremos por WhatsApp cuándo salir hacia el local.")
        } catch (e) {
          if (!silencioso) setMensaje("❌ No se pudo guardar tu ubicación")
        }
      },
      () => {
        if (!silencioso) setMensaje("⚠️ No diste permiso de ubicación. Igual te avisaremos por WhatsApp cuando falten 10 minutos.")
      }
    )
  }

  const anotarseEnFila = async () => {
""",
    ya_aplicado="const compartirUbicacion",
)
editar(
    JSX, "Portal: enviar ubicación al reservar",
    "      setUltimaReserva({ pos, eta, lat, lng, id: r.data.id })\n",
    "      setUltimaReserva({ pos, eta, lat, lng, id: r.data.id })\n"
    "      compartirUbicacion(r.data.id, true)\n",
    ya_aplicado="compartirUbicacion(r.data.id, true)",
)
editar(
    JSX, "Portal: botón Compartir mi ubicación",
    """                      <>
                        <button onClick={() => moverAlFinal(r.id)}""",
    """                      <>
                        <button onClick={() => compartirUbicacion(r.id)}
                          className="flex items-center gap-2 bg-green-100 hover:bg-green-200 text-green-700 px-4 py-2 rounded-lg text-sm">
                          <MapPin size={14} /> Compartir mi ubicación
                        </button>
                        <button onClick={() => moverAlFinal(r.id)}""",
    ya_aplicado="Compartir mi ubicación",
)

# 7) arrancar.sh: hora de Argentina y avisos automáticos encendidos ----------
if os.path.exists("arrancar.sh"):
    s = open("arrancar.sh", encoding="utf8").read()
    if "NOTIFICACIONES_AUTO" in s:
        saltados.append("arrancar.sh: TZ y NOTIFICACIONES_AUTO")
    else:
        extra = "export TZ=America/Argentina/Buenos_Aires\nexport NOTIFICACIONES_AUTO=1\n"
        lineas = s.split("\n", 1)
        if lineas[0].startswith("#!"):
            s = lineas[0] + "\n" + extra + (lineas[1] if len(lineas) > 1 else "")
        else:
            s = extra + s
        open("arrancar.sh", "w", encoding="utf8").write(s)
        ok.append("arrancar.sh: TZ y NOTIFICACIONES_AUTO")
else:
    errores.append("arrancar.sh: no existe en esta carpeta (¿estás en la raíz del proyecto?)")

# 8) Base de datos: 4 columnas nuevas (no toca datos existentes) -------------
url = os.environ.get("DATABASE_URL")
if not url and os.path.exists(".env"):
    for linea in open(".env", encoding="utf8"):
        if linea.startswith("DATABASE_URL="):
            url = linea.split("=", 1)[1].strip().strip('"').strip("'")
if not url:
    errores.append("Base de datos: no encontré DATABASE_URL en .env")
else:
    try:
        import psycopg2
        conn = psycopg2.connect(url)
        cur = conn.cursor()
        cur.execute("""
            ALTER TABLE reservas
              ADD COLUMN IF NOT EXISTS usuario_lat          NUMERIC(10, 8),
              ADD COLUMN IF NOT EXISTS usuario_lng          NUMERIC(11, 8),
              ADD COLUMN IF NOT EXISTS aviso_salida_enviado BOOLEAN NOT NULL DEFAULT FALSE,
              ADD COLUMN IF NOT EXISTS ultimo_aviso_at      TIMESTAMP
        """)
        conn.commit()
        conn.close()
        ok.append("Base de datos: columnas nuevas en reservas")
    except Exception as e:
        errores.append(f"Base de datos: {e}")

# Resumen -------------------------------------------------------------------
print("\nAPLICADO:")
for x in ok:
    print("  ✓", x)
if saltados:
    print("YA ESTABA APLICADO:")
    for x in saltados:
        print("  =", x)
if errores:
    print("ERRORES:")
    for x in errores:
        print("  ✗", x)
    sys.exit(1)
print("\nListo. Reiniciá el backend con ./arrancar.sh")
