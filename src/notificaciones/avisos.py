import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from src.config.base_datos import SessionLocal, get_db
from src.config.modelos_db import Reserva, Usuario, TipoEvento, EstadoReservaEnum
from src.queue_atencion.logica import calcular_posicion_en_cola, calcular_tiempo_espera
from src.notificaciones.envio import enviar_whatsapp
from src.notificaciones.maps import calcular_tiempo_viaje, calcular_cuando_avisar

rutas_avisos = APIRouter()

INTERVALO_AVISO_MIN = 30   # cada cuántos minutos se repite el aviso de estado
TURNO_PROXIMO_MIN = 10     # sin ubicación del usuario: avisar cuando falten estos minutos
VENTANA_ATRAS_H = 12       # reservas creadas en las últimas 12 horas (todo el día de atención)...
VENTANA_ADELANTE_H = 4     # ...hasta 4 horas adelante
ESTADOS_ACTIVOS = [
    EstadoReservaEnum.PENDIENTE,
    EstadoReservaEnum.CONFIRMADA,
    EstadoReservaEnum.EN_ESPERA,
]


def _coordenadas_local(r):
    if r.ubicacion_lat is not None and r.ubicacion_lng is not None:
        return float(r.ubicacion_lat), float(r.ubicacion_lng)
    lat, lng = os.getenv("LOCAL_LAT"), os.getenv("LOCAL_LNG")
    if lat and lng:
        return float(lat), float(lng)
    return None, None


def _espera_restante(db, r, ahora):
    """Minutos hasta que llamen al usuario: personas delante x promedio,
    y nunca antes de la hora reservada."""
    base = calcular_tiempo_espera(db, r.id_empleado_asignado, r.id_tipo_evento)
    if base <= 0:
        tipo = db.query(TipoEvento).filter(TipoEvento.id == r.id_tipo_evento).first()
        base = tipo.tiempo_base_min if tipo else 15
    posicion = calcular_posicion_en_cola(db, r.id_empleado_asignado, r.fecha_hora_reserva)
    por_cola = (posicion - 1) * base
    hasta_turno = (r.fecha_hora_reserva - ahora).total_seconds() / 60
    return posicion, int(round(max(por_cola, hasta_turno, 0)))


def _procesar(db, r, ahora, enviar):
    usuario = db.query(Usuario).filter(Usuario.id == r.id_usuario).first()
    if not usuario or not usuario.telefono:
        return
    canal = r.canal_notif.value if hasattr(r.canal_notif, "value") else str(r.canal_notif)
    if canal != "whatsapp":
        return

    posicion, espera = _espera_restante(db, r, ahora)
    lat_l, lng_l = _coordenadas_local(r)
    viaje = None
    if r.usuario_lat is not None and r.usuario_lng is not None and lat_l is not None:
        v = calcular_tiempo_viaje(float(r.usuario_lat), float(r.usuario_lng), lat_l, lng_l)
        if v.get("ok"):
            viaje = v

    nombre = usuario.nombre

    # 1) Aviso de salida / turno próximo (se envía una sola vez)
    if viaje:
        aviso = calcular_cuando_avisar(espera, viaje["duracion_min"])
        if aviso["avisar_ahora"]:
            msg = (
                f"Hola {nombre}! Tu turno se acerca.\n"
                f"Espera estimada: {espera} min. Viaje al local: {viaje['duracion_texto']}.\n\n"
                f"{aviso['mensaje']}\n"
                f"Ruta: {viaje['maps_url']}"
            )
            if enviar(usuario.telefono, msg):
                r.aviso_salida_enviado = True
                r.ultimo_aviso_at = ahora
            return
    elif espera <= TURNO_PROXIMO_MIN:
        msg = (
            f"Hola {nombre}! Tu turno esta proximo.\n"
            f"Espera estimada: {espera} min. Por favor dirigite al local."
        )
        if enviar(usuario.telefono, msg):
            r.aviso_salida_enviado = True
            r.ultimo_aviso_at = ahora
        return

    # 2) Aviso periódico de estado de la fila
    if r.ultimo_aviso_at is None or ahora - r.ultimo_aviso_at >= timedelta(minutes=INTERVALO_AVISO_MIN):
        msg = (
            f"Hola {nombre}! Tu lugar en la fila: #{posicion}.\n"
            f"Espera estimada: {espera} min."
        )
        if viaje:
            msg += f"\n{aviso['mensaje']}\nRuta: {viaje['maps_url']}"
        if enviar(usuario.telefono, msg):
            r.ultimo_aviso_at = ahora


def procesar_avisos(simular=False):
    """Recorre las reservas activas y envía los avisos que correspondan.
    simular=True arma los mensajes pero no envía ni guarda nada."""
    db = SessionLocal()
    intentos = []

    def enviar(telefono, mensaje):
        intentos.append({"telefono": telefono, "mensaje": mensaje})
        return True if simular else enviar_whatsapp(telefono, mensaje)

    try:
        ahora = datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).replace(tzinfo=None)
        reservas = db.query(Reserva).filter(
            Reserva.estado.in_(ESTADOS_ACTIVOS),
            Reserva.id_empleado_asignado.isnot(None),
            Reserva.aviso_salida_enviado == False,
            Reserva.fecha_hora_reserva >= ahora - timedelta(hours=VENTANA_ATRAS_H),
            Reserva.fecha_hora_reserva <= ahora + timedelta(hours=VENTANA_ADELANTE_H),
        ).all()
        for r in reservas:
            _procesar(db, r, ahora, enviar)
        if simular:
            db.rollback()
        else:
            db.commit()
    except Exception as e:
        db.rollback()
        print(f"[AVISOS] Error: {e}")
    finally:
        db.close()
    return intentos


def job_avisos():
    """Lo ejecuta el scheduler cada 5 minutos. Apagado salvo NOTIFICACIONES_AUTO=1."""
    if os.getenv("NOTIFICACIONES_AUTO", "0") != "1":
        return
    intentos = procesar_avisos()
    print(f"[AVISOS] {len(intentos)} mensajes procesados")


@rutas_avisos.get("/simular")
def simular_avisos():
    return {"mensajes": procesar_avisos(simular=True)}


@rutas_avisos.post("/ejecutar-ahora")
def ejecutar_ahora():
    return {"mensajes": procesar_avisos(simular=False)}


@rutas_avisos.patch("/ubicacion/{reserva_id}")
def guardar_ubicacion(reserva_id: int, lat: float, lng: float, db: Session = Depends(get_db)):
    r = db.query(Reserva).filter(Reserva.id == reserva_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Reserva no encontrada")
    r.usuario_lat = lat
    r.usuario_lng = lng
    db.commit()
    return {"mensaje": "Ubicacion guardada", "reserva": reserva_id}
