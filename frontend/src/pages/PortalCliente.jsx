import { useState, useEffect } from "react"
import api from "../services/api"
import { LogOut, RefreshCw, Clock, MapPin, XCircle, CheckCircle, ArrowDown, Plus, X, History } from "lucide-react"

function getMapsUrl(lat, lng) {
  return "https://www.google.com/maps/dir/?api=1&destination=" + lat + "," + lng
}

const ESTADOS_ACTIVOS   = ["PENDIENTE","CONFIRMADA","EN_ESPERA","EN_CURSO"]
const ESTADOS_HISTORICO = ["ATENDIDA","CANCELADA"]

export default function PortalCliente({ onLogout }) {
  const [reservas, setReservas]             = useState([])
  const [tipoEventos, setTipoEventos]       = useState([])
  const [loading, setLoading]               = useState(false)
  const [tab, setTab]                       = useState("activos") // "activos" | "historial"
  const [mensaje, setMensaje]               = useState("")
  const [mostrarForm, setMostrarForm]       = useState(false)
  const [loadingReserva, setLoadingReserva] = useState(false)
  const [idTipoEvento, setIdTipoEvento]     = useState("")
  const [errorForm, setErrorForm]           = useState("")
  const [ultimaReserva, setUltimaReserva]   = useState(null)
  const [ubicacionUsuario, setUbicacionUsuario] = useState(null)
  const [tiempoViaje, setTiempoViaje]           = useState(null)

  useEffect(() => {
    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (pos) => setUbicacionUsuario({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
        () => console.log("Ubicación no disponible")
      )
    }
  }, [])

  const calcularDistancia = (lat1, lng1, lat2, lng2) => {
    const R = 6371
    const dLat = (lat2 - lat1) * Math.PI / 180
    const dLng = (lng2 - lng1) * Math.PI / 180
    const a = Math.sin(dLat/2)**2 + Math.cos(lat1*Math.PI/180) * Math.cos(lat2*Math.PI/180) * Math.sin(dLng/2)**2
    const distKm = R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a))
    const minutos = Math.round(distKm * 4)
    return minutos > 120 ? 25 : minutos
  }
  const [paginaHistorial, setPaginaHistorial] = useState(1)

  const nombre    = localStorage.getItem("nombre")
  const idUsuario = localStorage.getItem("id")
  const POR_PAGINA = 5

  useEffect(() => {
    cargarReservas()
    cargarTipoEventos()
  }, [])

  const cargarReservas = async () => {
    setLoading(true)
    try {
      const r = await api.get("/reservas/mis-reservas/" + idUsuario)
      setReservas(r.data)
    } catch (e) {
      console.error(e)
    } finally {
      setLoading(false)
    }
  }

  const cargarTipoEventos = async () => {
    try {
      const r = await api.get("/tipo-eventos/")
      setTipoEventos(r.data)
      if (r.data.length > 0) setIdTipoEvento(r.data[0].id)
    } catch (e) {
      console.error(e)
    }
  }

  const compartirUbicacion = (idReserva, silencioso = false) => {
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
    if (!idTipoEvento) {
      setErrorForm("Seleccioná un tipo de trámite")
      return
    }
    setLoadingReserva(true)
    setErrorForm("")
    try {
      const r = await api.post("/reservas/", {
        id_usuario:      parseInt(idUsuario),
        id_tipo_evento:  parseInt(idTipoEvento),
        canal_notif:     "whatsapp",
        ubicacion_lat:   -34.6,
        ubicacion_lng:   -58.4,
      })
      const pos = r.data.posicion_en_cola || 1
      const eta = r.data.tiempo_espera_estimado_min || 0
      const lat = r.data.ubicacion_lat || -34.6
      const lng = r.data.ubicacion_lng || -58.4
      const mapsUrl = `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`
      setUltimaReserva({ pos, eta, lat, lng, id: r.data.id })
      compartirUbicacion(r.data.id, true)
      setMostrarForm(false)
      setTab("activos")
      cargarReservas()
    } catch (e) {
      const msg = e.response?.data?.detail
      if (typeof msg === "string") setErrorForm("⚠️ " + msg)
      else setErrorForm("No se pudo crear la reserva. Intentá de nuevo.")
    } finally {
      setLoadingReserva(false)
    }
  }

  const cancelarReserva = async (id) => {
    try {
      await api.patch("/reservas/" + id + "/cancelar")
      setMensaje("✅ Reserva cancelada")
      cargarReservas()
    } catch (e) {
      setMensaje("❌ Error al cancelar")
    }
  }

  const moverAlFinal = async (id) => {
    try {
      await api.patch("/reservas/" + id + "/mover-al-final")
      setMensaje("✅ Te movimos al final de la cola. Tu tiempo de espera fue actualizado.")
      cargarReservas()
    } catch (e) {
      setMensaje("❌ Error al mover la reserva")
    }
  }

  const estadoColor = {
    PENDIENTE:  "bg-yellow-100 text-yellow-800",
    CONFIRMADA: "bg-blue-100 text-blue-800",
    EN_ESPERA:  "bg-purple-100 text-purple-800",
    EN_CURSO:   "bg-orange-100 text-orange-800",
    ATENDIDA:   "bg-green-100 text-green-800",
    CANCELADA:  "bg-red-100 text-red-800",
  }

  const estadoIcono = {
    PENDIENTE:  "🕐",
    CONFIRMADA: "✅",
    EN_ESPERA:  "👥",
    EN_CURSO:   "🔄",
    ATENDIDA:   "🎉",
    CANCELADA:  "❌",
  }

  const reservasActivas   = reservas.filter(r => ESTADOS_ACTIVOS.includes(r.estado))
  const reservasHistorial = reservas.filter(r => ESTADOS_HISTORICO.includes(r.estado))
  const tipoSeleccionado  = tipoEventos.find(t => t.id === parseInt(idTipoEvento))

  const totalPaginasHistorial = Math.ceil(reservasHistorial.length / POR_PAGINA)
  const historialPagina = reservasHistorial.slice((paginaHistorial-1)*POR_PAGINA, paginaHistorial*POR_PAGINA)

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-blue-100">
      {/* Header */}
      <div className="bg-white shadow px-6 py-4 flex justify-between items-center">
        <div>
          <h1 className="text-xl font-bold text-blue-800">RetailQueue Pro</h1>
          <p className="text-gray-500 text-sm">Hola, {nombre}!</p>
        </div>
        <div className="flex gap-3">
          <button onClick={cargarReservas}
            className="flex items-center gap-2 text-blue-600 px-3 py-2 rounded-lg hover:bg-blue-50">
            <RefreshCw size={16} /> Actualizar
          </button>
          <button onClick={onLogout}
            className="flex items-center gap-2 text-gray-600 px-3 py-2 rounded-lg hover:bg-gray-100">
            <LogOut size={16} /> Salir
          </button>
        </div>
      </div>

      <div className="max-w-2xl mx-auto p-6">

        {/* Mensaje feedback */}
        {mensaje && (
          <div className="mb-4 p-4 bg-white rounded-xl shadow border-l-4 border-blue-500 text-sm">
            {mensaje}
          </div>
        )}

        {/* Tabs */}
        <div className="flex rounded-xl bg-white shadow p-1 mb-6">
          <button onClick={() => setTab("activos")}
            className={"flex-1 flex items-center justify-center gap-2 py-2 rounded-lg text-sm font-medium transition " +
              (tab === "activos" ? "bg-blue-600 text-white" : "text-gray-500 hover:text-gray-700")}>
            <Clock size={15} /> Mis turnos activos
            {reservasActivas.length > 0 && (
              <span className={"px-2 py-0.5 rounded-full text-xs " +
                (tab === "activos" ? "bg-white text-blue-600" : "bg-blue-100 text-blue-600")}>
                {reservasActivas.length}
              </span>
            )}
          </button>
          <button onClick={() => setTab("historial")}
            className={"flex-1 flex items-center justify-center gap-2 py-2 rounded-lg text-sm font-medium transition " +
              (tab === "historial" ? "bg-blue-600 text-white" : "text-gray-500 hover:text-gray-700")}>
            <History size={15} /> Historial
            {reservasHistorial.length > 0 && (
              <span className={"px-2 py-0.5 rounded-full text-xs " +
                (tab === "historial" ? "bg-white text-blue-600" : "bg-blue-100 text-blue-600")}>
                {reservasHistorial.length}
              </span>
            )}
          </button>
        </div>

        {/* Card confirmación de reserva */}
        {ultimaReserva && (
          <div className="mb-4 bg-green-50 border border-green-200 rounded-xl p-5">
            <div className="flex justify-between items-start mb-3">
              <h3 className="font-semibold text-green-800 text-lg">✅ ¡Reserva confirmada!</h3>
              <button onClick={() => setUltimaReserva(null)} className="text-green-400 hover:text-green-600 text-xl">×</button>
            </div>
            <div className="grid grid-cols-2 gap-3 mb-4">
              <div className="bg-white rounded-lg p-3 text-center border border-green-100">
                <p className="text-xs text-gray-500 mb-1">Tu posición en la fila</p>
                <p className="text-3xl font-bold text-green-700">#{ultimaReserva.pos}</p>
              </div>
              <div className="bg-white rounded-lg p-3 text-center border border-green-100">
                <p className="text-xs text-gray-500 mb-1">Tiempo de espera estimado</p>
                <p className="text-3xl font-bold text-blue-700">{ultimaReserva.eta} min</p>
              </div>
            </div>
            <p className="text-sm text-green-700 mb-3">📱 Te enviamos un WhatsApp con estos datos y la ruta al local.</p>
            <a href={`https://www.google.com/maps/dir/?api=1&destination=${ultimaReserva.lat},${ultimaReserva.lng}`}
              target="_blank" rel="noopener noreferrer"
              className="flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg text-sm font-medium transition w-full">
              📍 Ver ruta al local en Google Maps
            </a>
          </div>
        )}

        {/* TAB: TURNOS ACTIVOS */}
        {tab === "activos" && (
          <div>
            {/* Botón reservar */}
            <div className="flex justify-between items-center mb-4">
              <p className="text-sm text-gray-500">{reservasActivas.length} turno{reservasActivas.length !== 1 ? "s" : ""} activo{reservasActivas.length !== 1 ? "s" : ""}</p>
              <button onClick={() => { setMostrarForm(!mostrarForm); setErrorForm("") }}
                className="flex items-center gap-2 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-xl font-medium transition text-sm">
                {mostrarForm ? <><X size={14}/> Cancelar</> : <><Plus size={14}/> Reservar turno</>}
              </button>
            </div>

            {/* Formulario */}
            {mostrarForm && (
              <div className="bg-white rounded-2xl shadow-md border border-blue-100 p-6 mb-4">
                <h3 className="font-semibold text-gray-800 mb-1">Reservar turno</h3>
                <p className="text-sm text-gray-500 mb-4">Te anotás ahora y el sistema te avisa cuándo salir para llegar justo a tu turno.</p>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">¿Qué trámite necesitás?</label>
                    <select value={idTipoEvento} onChange={e => setIdTipoEvento(e.target.value)}
                      className="w-full border border-gray-300 rounded-lg px-4 py-2 focus:outline-none focus:ring-2 focus:ring-blue-500">
                      {tipoEventos.map(te => (
                        <option key={te.id} value={te.id}>{te.nombre}</option>
                      ))}
                    </select>
                    {tipoSeleccionado && (
                      <div className="mt-3 p-4 bg-blue-50 rounded-xl text-sm">
                        <div className="flex items-center gap-2 text-blue-700 mb-1">
                          <Clock size={14} />
                          <span className="font-medium">Duración estimada: {tipoSeleccionado.tiempo_base_min} minutos</span>
                        </div>
                        {tipoSeleccionado.requisitos && (
                          <p className="text-blue-600">📋 Requisitos: <strong>{tipoSeleccionado.requisitos}</strong></p>
                        )}
                        {tipoSeleccionado.descripcion && (
                          <p className="text-blue-500 mt-1 text-xs">{tipoSeleccionado.descripcion}</p>
                        )}
                      </div>
                    )}
                  </div>
                  <div className="bg-yellow-50 border border-yellow-200 rounded-xl p-3 text-sm text-yellow-700">
                    ⏰ Horario de atención: <strong>Lunes a Viernes de 9:00 a 23:00hs</strong>
                  </div>
                  {errorForm && (
                    <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-red-600 text-sm">
                      {errorForm}
                    </div>
                  )}
                  <button onClick={anotarseEnFila} disabled={loadingReserva}
                    className="w-full bg-blue-600 hover:bg-blue-700 text-white font-semibold py-3 rounded-lg transition disabled:opacity-50 flex items-center justify-center gap-2">
                    {loadingReserva ? "Reservando..." : <><Plus size={18}/> Reservar ahora</>}
                  </button>
                </div>
              </div>
            )}

            {loading && <div className="text-center py-12 text-gray-400">Cargando...</div>}

            {reservasActivas.length === 0 && !loading && !mostrarForm && (
              <div className="text-center py-12 bg-white rounded-2xl shadow">
                <p className="text-4xl mb-4">📋</p>
                <p className="text-gray-500 mb-4">No tenés turnos activos</p>
                <button onClick={() => setMostrarForm(true)}
                  className="flex items-center gap-2 mx-auto bg-blue-600 hover:bg-blue-700 text-white px-5 py-2 rounded-xl font-medium transition">
                  <Plus size={16}/> Reservar turno
                </button>
              </div>
            )}

            <div className="space-y-4">
              {reservasActivas.map(r => (
                <div key={r.id} className="bg-white rounded-2xl shadow-sm border border-gray-100 p-6">
                  <div className="flex justify-between items-start mb-4">
                    <div>
                      <p className="text-lg font-semibold text-gray-800">
                        {estadoIcono[r.estado]} Reserva #{r.id} — {tipoEventos.find(t => t.id === r.id_tipo_evento)?.nombre || "Trámite"}
                      </p>
                      <p className="text-gray-500 text-sm mt-1">
                        {new Date(r.fecha_hora_reserva).toLocaleString("es-AR")}
                      </p>
                    </div>
                    <span className={"px-3 py-1 rounded-full text-sm font-medium " + (estadoColor[r.estado] || "")}>
                      {r.estado}
                    </span>
                  </div>

                  <div className="bg-blue-50 rounded-xl p-4 mb-4">
                    <div className="flex items-center gap-2 text-blue-700 mb-2">
                      <Clock size={16} />
                      <span className="font-medium">Tiempo de espera estimado</span>
                    </div>
                    <p className="text-3xl font-bold text-blue-800">{r.tiempo_espera_estimado_min} min</p>
                    <p className="text-blue-600 text-sm mt-1">Posición en fila: #{r.posicion_en_cola}</p>
                    {ubicacionUsuario && r.ubicacion_lat && (() => {
                      const minViaje = calcularDistancia(ubicacionUsuario.lat, ubicacionUsuario.lng, r.ubicacion_lat, r.ubicacion_lng)
                      const debesSalir = r.tiempo_espera_estimado_min <= minViaje + 5
                      return (
                        <div className={"mt-3 p-3 rounded-lg text-sm font-medium " + (debesSalir ? "bg-red-100 text-red-700" : "bg-green-100 text-green-700")}>
                          {debesSalir
                            ? `🚨 ¡Salí ahora! Estás a ~${minViaje} min del local y tu turno está próximo.`
                            : `📍 Estás a ~${minViaje} min del local. Tiempo de espera: ${r.tiempo_espera_estimado_min} min. Podés esperar.`
                          }
                        </div>
                      )
                    })()}
                  </div>

                  <div className="flex gap-3 mt-2 flex-wrap">
                    {r.ubicacion_lat && r.ubicacion_lng && (
                      <a href={getMapsUrl(r.ubicacion_lat, r.ubicacion_lng)} target="_blank" rel="noopener noreferrer"
                        className="flex items-center gap-2 bg-blue-500 hover:bg-blue-600 text-white px-4 py-2 rounded-lg text-sm">
                        <MapPin size={14} /> Ver ruta al local
                      </a>
                    )}
                    {["PENDIENTE","CONFIRMADA","EN_ESPERA"].includes(r.estado) && (
                      <>
                        <button onClick={() => compartirUbicacion(r.id)}
                          className="flex items-center gap-2 bg-green-100 hover:bg-green-200 text-green-700 px-4 py-2 rounded-lg text-sm">
                          <MapPin size={14} /> Compartir mi ubicación
                        </button>
                        <button onClick={() => moverAlFinal(r.id)}
                          className="flex items-center gap-2 bg-yellow-100 hover:bg-yellow-200 text-yellow-700 px-4 py-2 rounded-lg text-sm">
                          <ArrowDown size={14} /> No llego, moverme al final
                        </button>
                        <button onClick={() => cancelarReserva(r.id)}
                          className="flex items-center gap-2 bg-red-100 hover:bg-red-200 text-red-700 px-4 py-2 rounded-lg text-sm">
                          <XCircle size={14} /> Cancelar
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB: HISTORIAL */}
        {tab === "historial" && (
          <div>
            <p className="text-sm text-gray-500 mb-4">{reservasHistorial.length} atenciones en historial</p>

            {reservasHistorial.length === 0 && !loading && (
              <div className="text-center py-12 bg-white rounded-2xl shadow">
                <p className="text-4xl mb-4">📚</p>
                <p className="text-gray-500">Tu historial de atenciones aparecerá aquí</p>
              </div>
            )}

            <div className="space-y-3">
              {historialPagina.map(r => (
                <div key={r.id} className="bg-white rounded-xl shadow-sm border border-gray-100 p-4">
                  <div className="flex justify-between items-center">
                    <div>
                      <p className="font-medium text-gray-800">
                        {estadoIcono[r.estado]} Reserva #{r.id} — {tipoEventos.find(t => t.id === r.id_tipo_evento)?.nombre || "Trámite"}
                      </p>
                      <p className="text-gray-500 text-sm">
                        {new Date(r.fecha_hora_reserva).toLocaleString("es-AR")}
                      </p>
                    </div>
                    <span className={"px-3 py-1 rounded-full text-sm font-medium " + (estadoColor[r.estado] || "")}>
                      {r.estado}
                    </span>
                  </div>
                  {r.estado === "ATENDIDA" && r.duracion_real_min && (
                    <div className="mt-3 flex items-center gap-2 text-green-600 text-sm">
                      <CheckCircle size={14} />
                      <span>Atención completada en {r.duracion_real_min} minutos</span>
                    </div>
                  )}
                </div>
              ))}
            </div>

            {totalPaginasHistorial > 1 && (
              <div className="flex justify-center items-center gap-3 mt-6">
                <button onClick={() => setPaginaHistorial(p => Math.max(1, p-1))} disabled={paginaHistorial===1}
                  className="px-4 py-2 bg-white rounded-lg shadow text-sm disabled:opacity-40 hover:bg-gray-50">
                  ← Anterior
                </button>
                <span className="text-sm text-gray-600">Página {paginaHistorial} de {totalPaginasHistorial}</span>
                <button onClick={() => setPaginaHistorial(p => Math.min(totalPaginasHistorial, p+1))} disabled={paginaHistorial===totalPaginasHistorial}
                  className="px-4 py-2 bg-white rounded-lg shadow text-sm disabled:opacity-40 hover:bg-gray-50">
                  Siguiente →
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
