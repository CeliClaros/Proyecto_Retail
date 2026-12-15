from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from src.asignaciones.logica import (
    obtener_asignacion_activa,
    obtener_ranking_empleados,
    sugerir_rotacion,
)
from src.asignaciones.modelo import (
    AsignacionCrear,
    AsignacionRespuesta,
    AsignacionTransferir,
)
from src.config.base_datos import get_db
from src.config.modelos_db import AsignacionDiaria, Empleado, TipoEvento, Usuario

rutas_asignaciones = APIRouter()


def _hhmm(valor):
    """Normaliza una hora (time o texto) a 'HH:MM' para poder compararlas."""
    if valor is None:
        return None
    if hasattr(valor, "strftime"):
        return valor.strftime("%H:%M")
    return str(valor)[:5].zfill(5)


def _validar_horario(db: Session, id_empleado: int, hora_inicio, hora_fin, excluir_id: int | None = None):
    """Hora fin > hora inicio y sin superposicion con otra asignacion activa del mismo empleado."""
    inicio, fin = _hhmm(hora_inicio), _hhmm(hora_fin)
    if inicio and fin and fin <= inicio:
        raise HTTPException(status_code=400, detail="La hora de fin debe ser mayor que la hora de inicio")
    activas = db.query(AsignacionDiaria).filter(
        AsignacionDiaria.id_empleado == id_empleado,
        AsignacionDiaria.activo == True,
    )
    if excluir_id is not None:
        activas = activas.filter(AsignacionDiaria.id != excluir_id)
    for otra in activas.all():
        if inicio < _hhmm(otra.hora_fin) and _hhmm(otra.hora_inicio) < fin:
            raise HTTPException(
                status_code=409,
                detail=f"El empleado ya tiene una asignación activa de {_hhmm(otra.hora_inicio)} a "
                       f"{_hhmm(otra.hora_fin)} que se superpone con este horario. Dala de baja antes de crear la nueva.",
            )

@rutas_asignaciones.get("/", response_model=list[AsignacionRespuesta])
def listar_asignaciones(db: Session = Depends(get_db)):
    return db.query(AsignacionDiaria).filter(AsignacionDiaria.activo == True).all()

@rutas_asignaciones.post("/", response_model=AsignacionRespuesta, status_code=201)
def crear_asignacion(datos: AsignacionCrear, db: Session = Depends(get_db)):
    empleado = db.query(Empleado).filter(Empleado.id == datos.id_empleado).first()
    if not empleado:
        raise HTTPException(status_code=404, detail="Empleado no encontrado")
    tipo = db.query(TipoEvento).filter(TipoEvento.id == datos.id_tipo_evento).first()
    if not tipo:
        raise HTTPException(status_code=404, detail="Tipo de evento no encontrado")
    if not getattr(empleado, "activo", True):
        raise HTTPException(status_code=400, detail="El empleado está dado de baja")
    if not tipo.activo:
        raise HTTPException(status_code=400, detail="El tipo de trámite está deshabilitado")
    _validar_horario(db, datos.id_empleado, datos.hora_inicio, datos.hora_fin)
    asignacion = AsignacionDiaria(
        id_empleado    = datos.id_empleado,
        id_tipo_evento = datos.id_tipo_evento,
        fecha          = datetime.combine(datos.fecha, datetime.min.time()),
        hora_inicio    = datos.hora_inicio,
        hora_fin       = datos.hora_fin,
        activo         = True
    )
    db.add(asignacion)
    db.commit()
    db.refresh(asignacion)
    return asignacion

@rutas_asignaciones.get("/activa", summary="Ver quién atiende ahora un trámite")
def asignacion_activa(id_tipo_evento: int, db: Session = Depends(get_db)):
    asig = obtener_asignacion_activa(db, id_tipo_evento)
    if not asig:
        return {"mensaje": "No hay empleado asignado para este trámite ahora"}
    empleado = db.query(Empleado).filter(Empleado.id == asig.id_empleado).first()
    return {
        "id_asignacion": asig.id,
        "empleado":      f"{empleado.nombre} {empleado.apellido}",
        "legajo":        empleado.legajo,
        "hora_inicio":   asig.hora_inicio,
        "hora_fin":      asig.hora_fin,
    }

@rutas_asignaciones.delete("/{asignacion_id}", summary="Dar de baja una asignación")
def baja_asignacion(asignacion_id: int, db: Session = Depends(get_db)):
    asig = db.query(AsignacionDiaria).filter(AsignacionDiaria.id == asignacion_id).first()
    if not asig:
        raise HTTPException(status_code=404, detail="Asignación no encontrada")
    asig.activo = False
    db.commit()
    return {"mensaje": "Asignación desactivada correctamente"}

@rutas_asignaciones.post("/{asignacion_id}/transferir", summary="Transferir asignación a otro empleado")
def transferir_asignacion(asignacion_id: int, datos: AsignacionTransferir, db: Session = Depends(get_db)):
    asig = db.query(AsignacionDiaria).filter(AsignacionDiaria.id == asignacion_id).first()
    if not asig:
        raise HTTPException(status_code=404, detail="Asignación no encontrada")
    empleado_nuevo = db.query(Empleado).filter(Empleado.id == datos.id_empleado_nuevo).first()
    if not empleado_nuevo:
        raise HTTPException(status_code=404, detail="Empleado nuevo no encontrado")
    _validar_horario(db, datos.id_empleado_nuevo,
                     datos.hora_inicio or asig.hora_inicio,
                     datos.hora_fin or asig.hora_fin,
                     excluir_id=asig.id)
    asig.activo = False
    db.commit()
    nueva = AsignacionDiaria(
        id_empleado    = datos.id_empleado_nuevo,
        id_tipo_evento = asig.id_tipo_evento,
        fecha          = asig.fecha,
        hora_inicio    = datos.hora_inicio or asig.hora_inicio,
        hora_fin       = datos.hora_fin    or asig.hora_fin,
        activo         = True
    )
    db.add(nueva)
    db.commit()
    db.refresh(nueva)
    return {"mensaje": f"Asignación transferida a {empleado_nuevo.nombre} {empleado_nuevo.apellido}", "nueva_asignacion_id": nueva.id}

@rutas_asignaciones.get("/mi-asignacion-hoy")
def mi_asignacion_hoy(email: str, db: Session = Depends(get_db)):
    from datetime import date
    usuario = db.query(Usuario).filter(Usuario.email == email).first()
    if not usuario or not usuario.id_empleado:
        return {"asignacion": None, "mensaje": "Sin asignación vinculada"}
    hoy = date.today()
    asig = db.query(AsignacionDiaria).filter(
        AsignacionDiaria.id_empleado    == usuario.id_empleado,
        AsignacionDiaria.activo         == True,
        AsignacionDiaria.fecha          >= datetime.combine(hoy, datetime.min.time()),
        AsignacionDiaria.fecha          <  datetime.combine(hoy, datetime.max.time()),
    ).order_by(AsignacionDiaria.id.desc()).first()
    if not asig:
        # fallback: última asignación activa sin filtro de fecha
        asig = db.query(AsignacionDiaria).filter(
            AsignacionDiaria.id_empleado == usuario.id_empleado,
            AsignacionDiaria.activo      == True,
        ).order_by(AsignacionDiaria.id.desc()).first()
    if not asig:
        return {"asignacion": None, "mensaje": "Sin asignación para hoy"}
    tipo = db.query(TipoEvento).filter(TipoEvento.id == asig.id_tipo_evento).first()
    empleado = db.query(Empleado).filter(Empleado.id == usuario.id_empleado).first()
    return {
        "asignacion": {
            "id":               asig.id,
            "id_tipo_evento":   asig.id_tipo_evento,
            "nombre_evento":    tipo.nombre if tipo else "—",
            "tiempo_base_min":  tipo.tiempo_base_min if tipo else 0,
            "hora_inicio":      asig.hora_inicio,
            "hora_fin":         asig.hora_fin,
            "empleado":         f"{empleado.nombre} {empleado.apellido}" if empleado else "—",
            "legajo":           empleado.legajo if empleado else "—",
        },
        "mensaje": "OK"
    }


@rutas_asignaciones.get("/ranking/{id_tipo_evento}", summary="Ranking de empleados por tipo de trámite")
def ranking_empleados(id_tipo_evento: int, db: Session = Depends(get_db)):
    return obtener_ranking_empleados(db, id_tipo_evento)

@rutas_asignaciones.get("/sugerir-rotacion/{asignacion_id}", summary="Sugerir rotación de empleado")
def sugerir(asignacion_id: int, db: Session = Depends(get_db)):
    asig = db.query(AsignacionDiaria).filter(AsignacionDiaria.id == asignacion_id).first()
    if not asig:
        raise HTTPException(status_code=404, detail="Asignación no encontrada")
    return sugerir_rotacion(db, asig.id_tipo_evento, asig.id_empleado)

@rutas_asignaciones.get("/performance-general", summary="Performance de todos los empleados por tipo de evento")
def performance_general(db: Session = Depends(get_db)):
    from src.config.modelos_db import TipoEvento
    tipos = db.query(TipoEvento).filter(TipoEvento.activo == True).all()
    resultado = []
    for tipo in tipos:
        ranking = obtener_ranking_empleados(db, tipo.id)
        if ranking:
            resultado.append({
                "id_tipo_evento":   tipo.id,
                "nombre_evento":    tipo.nombre,
                "tiempo_base_min":  tipo.tiempo_base_min,
                "empleados":        ranking
            })
    return resultado
