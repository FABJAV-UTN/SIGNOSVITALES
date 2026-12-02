import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import api from "../api";
import { generoTexto } from "../utils/genero";
import { fechaCorta } from "../utils/persona";

function Stat({ valor, label, activo, onClick }) {
  return (
    <button
      type="button"
      className={`stat stat-button${activo ? " stat-active" : ""}`}
      onClick={onClick}
      aria-pressed={activo}
      title="Hacé clic para ver el detalle"
    >
      <span className="stat-value">{valor}</span>
      <span className="stat-label">{label}</span>
    </button>
  );
}

function DetalleConteo({ estado, onCerrar }) {
  const [busqueda, setBusqueda] = useState("");
  const { cargando, error, datos } = estado;

  const itemsFiltrados = useMemo(() => {
    const lista = datos?.items || [];
    const q = busqueda.trim().toLowerCase();
    if (!q) return lista;
    return lista.filter((item) => {
      const texto = [
        item.nombre,
        item.apellido,
        item.dni,
        item.detalle,
        item.fecha ? fechaCorta(item.fecha) : "",
        ...(item.fechas || []).map(fechaCorta),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return texto.includes(q);
    });
  }, [datos, busqueda]);

  const esPersonas = datos?.tipo_vista === "personas";

  return (
    <div className="conteo-detalle">
      <div className="conteo-detalle-header">
        <div>
          <h4>
            {datos ? `${datos.titulo} (${datos.total})` : "Cargando detalle..."}
          </h4>
          {datos && busqueda.trim() && (
            <span className="text-muted small">
              Mostrando {itemsFiltrados.length} de {datos.total}
            </span>
          )}
        </div>
        <div className="conteo-detalle-acciones">
          {datos && datos.items.length > 5 && (
            <input
              type="search"
              className="conteo-detalle-filtro"
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
              placeholder="Filtrar por nombre, DNI o fecha..."
              aria-label="Filtrar detalle"
            />
          )}
          <button type="button" className="button button-outline button-small" onClick={onCerrar}>
            Cerrar
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {cargando && !datos ? (
        <p className="text-muted">Cargando detalle...</p>
      ) : datos && itemsFiltrados.length === 0 ? (
        <p className="text-muted">No hay registros para mostrar.</p>
      ) : (
        datos && (
          <div className="table-scroll table-scroll-y">
            <table>
              <thead>
                <tr>
                  {!esPersonas && <th>Fecha</th>}
                  <th>Persona</th>
                  <th>DNI</th>
                  <th>Género</th>
                  {esPersonas && <th className="num">Cant.</th>}
                  {esPersonas && <th>Fechas</th>}
                  <th>Detalle</th>
                </tr>
              </thead>
              <tbody>
                {itemsFiltrados.map((item, idx) => (
                  <tr key={`${item.persona_id}-${item.fecha || "p"}-${idx}`}>
                    {!esPersonas && <td>{fechaCorta(item.fecha)}</td>}
                    <td>
                      <Link to={`/historial?persona=${item.persona_id}`} className="conteo-persona-link">
                        {item.nombre} {item.apellido}
                      </Link>
                    </td>
                    <td>{item.dni || <span className="text-muted">Sin DNI</span>}</td>
                    <td>{generoTexto(item.genero)}</td>
                    {esPersonas && <td className="num">{item.cantidad}</td>}
                    {esPersonas && <td>{(item.fechas || []).map(fechaCorta).join(", ") || "—"}</td>}
                    <td>{item.detalle || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </div>
  );
}

/**
 * Conteo de personas beneficiarias del período, por género, y de kits por tipo.
 * Usa las mismas fechas que el historial. Opciones para comparar con conteos a mano:
 * qué cuenta como atención (signos / kits / comida) y si se cuentan personas distintas o atenciones.
 * Muestra además, por separado, cuántas personas tienen signos, kit y comida.
 */
export default function ConteoBeneficiarios({ desde, hasta }) {
  const [incluirSignos, setIncluirSignos] = useState(true);
  const [incluirKits, setIncluirKits] = useState(true);
  const [incluirComida, setIncluirComida] = useState(true);
  const [incluirPpaa, setIncluirPpaa] = useState(true);
  const [modo, setModo] = useState("personas");
  const [grupoActivo, setGrupoActivo] = useState(null);
  const key = JSON.stringify({ desde, hasta, incluirSignos, incluirKits, incluirComida, incluirPpaa, modo });
  const detalleKey = grupoActivo ? JSON.stringify({ key, grupoActivo }) : null;
  const [estado, setEstado] = useState({ key: null, datos: null, error: "" });
  const [detalleEstado, setDetalleEstado] = useState({ key: null, datos: null, error: "" });

  useEffect(() => {
    let cancelado = false;
    const params = {
      incluir_signos: incluirSignos,
      incluir_kits: incluirKits,
      incluir_comida: incluirComida,
      incluir_ppaa: incluirPpaa,
      modo,
    };
    if (desde) params.desde = desde;
    if (hasta) params.hasta = hasta;
    api
      .get("/reportes/conteo", { params })
      .then((res) => !cancelado && setEstado({ key, datos: res.data, error: "" }))
      .catch((err) => {
        if (cancelado) return;
        const detalle = err.response?.data?.detail;
        setEstado({ key, datos: null, error: typeof detalle === "string" ? detalle : "No se pudo calcular el conteo." });
      });
    return () => {
      cancelado = true;
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!grupoActivo) return undefined;
    let cancelado = false;
    const params = {
      grupo: grupoActivo,
      incluir_signos: incluirSignos,
      incluir_kits: incluirKits,
      incluir_comida: incluirComida,
      incluir_ppaa: incluirPpaa,
      modo,
    };
    if (desde) params.desde = desde;
    if (hasta) params.hasta = hasta;
    api
      .get("/reportes/conteo/detalle", { params })
      .then((res) => !cancelado && setDetalleEstado({ key: detalleKey, datos: res.data, error: "" }))
      .catch((err) => {
        if (cancelado) return;
        const detalle = err.response?.data?.detail;
        setDetalleEstado({
          key: detalleKey,
          datos: null,
          error: typeof detalle === "string" ? detalle : "No se pudo cargar el detalle.",
        });
      });
    return () => {
      cancelado = true;
    };
  }, [detalleKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const alternarGrupo = (grupo) => setGrupoActivo((prev) => (prev === grupo ? null : grupo));

  const cargando = estado.key !== key;
  const d = estado.datos;
  const periodo = desde || hasta ? `del ${desde || "inicio"} al ${hasta || "hoy"}` : "de todo el historial";
  const elegidas = [
    incluirSignos && "signos",
    incluirKits && "kits",
    incluirComida && "comida",
    incluirPpaa && "PPAA",
  ].filter(Boolean);
  const queCuenta =
    elegidas.length === 0
      ? "nada elegido"
      : elegidas.length === 1
        ? `solo con ${elegidas[0]}`
        : `con ${elegidas.slice(0, -1).join(", ")} o ${elegidas[elegidas.length - 1]}`;
  const titulo = modo === "personas" ? "Personas atendidas" : "Atenciones";

  return (
    <div className="conteo-block">
      <h3>Conteo de personas beneficiarias</h3>

      <div className="conteo-opciones">
        <span className="text-muted small">Contar:</span>
        <label className="checkbox-label">
          <input type="checkbox" checked={incluirSignos} onChange={(e) => setIncluirSignos(e.target.checked)} />
          Signos
        </label>
        <label className="checkbox-label">
          <input type="checkbox" checked={incluirKits} onChange={(e) => setIncluirKits(e.target.checked)} />
          Kits
        </label>
        <label className="checkbox-label">
          <input type="checkbox" checked={incluirComida} onChange={(e) => setIncluirComida(e.target.checked)} />
          Comida
        </label>
        <label className="checkbox-label">
          <input type="checkbox" checked={incluirPpaa} onChange={(e) => setIncluirPpaa(e.target.checked)} />
          PPAA (salud)
        </label>
        <span className="conteo-separador" />
        <label className="checkbox-label">
          <input type="radio" name="modo-conteo" checked={modo === "personas"} onChange={() => setModo("personas")} />
          Personas distintas (sin repetir)
        </label>
        <label className="checkbox-label">
          <input type="radio" name="modo-conteo" checked={modo === "atenciones"} onChange={() => setModo("atenciones")} />
          Atenciones (si vino 4 veces, cuenta 4)
        </label>
      </div>

      <p className="text-muted small">
        {modo === "personas"
          ? `Personas distintas atendidas ${periodo} (${queCuenta}), cada una contada una sola vez.`
          : `Atenciones ${periodo} (${queCuenta}): una por persona y por día.`}{" "}
        Hacé clic en cualquier tarjeta para ver el detalle.
      </p>
      {estado.error && <div className="alert alert-error">{estado.error}</div>}
      {cargando && !d ? (
        <p className="text-muted">Calculando...</p>
      ) : (
        d && (
          <>
            <div className="conteo-grid">
              <Stat valor={d.personas.total} label={titulo} activo={grupoActivo === "total"} onClick={() => alternarGrupo("total")} />
              <Stat valor={d.personas.mujeres} label="Mujeres" activo={grupoActivo === "mujeres"} onClick={() => alternarGrupo("mujeres")} />
              <Stat valor={d.personas.varones} label="Varones" activo={grupoActivo === "varones"} onClick={() => alternarGrupo("varones")} />
              {d.personas.no_binario > 0 && (
                <Stat valor={d.personas.no_binario} label="No binario" activo={grupoActivo === "no_binario"} onClick={() => alternarGrupo("no_binario")} />
              )}
              <Stat valor={d.personas.sin_dato} label="Sin género cargado" activo={grupoActivo === "sin_dato"} onClick={() => alternarGrupo("sin_dato")} />
            </div>

            <h4 className="conteo-subtitulo">Cada tipo de atención (personas distintas)</h4>
            <div className="conteo-grid">
              <Stat valor={d.personas_con_signos ?? 0} label="Con signos" activo={grupoActivo === "con_signos"} onClick={() => alternarGrupo("con_signos")} />
              <Stat valor={d.personas_con_kit ?? 0} label="Con kit" activo={grupoActivo === "con_kit"} onClick={() => alternarGrupo("con_kit")} />
              <Stat valor={d.personas_con_comida ?? 0} label="Con comida" activo={grupoActivo === "con_comida"} onClick={() => alternarGrupo("con_comida")} />
              <Stat valor={d.personas_con_ppaa ?? 0} label="Con PPAA (salud)" activo={grupoActivo === "con_ppaa"} onClick={() => alternarGrupo("con_ppaa")} />
              <Stat valor={d.comidas?.total ?? 0} label="Comidas registradas" activo={grupoActivo === "comidas_total"} onClick={() => alternarGrupo("comidas_total")} />
              <Stat valor={d.ppaas?.total ?? 0} label="Atenciones PPAA" activo={grupoActivo === "ppaas_total"} onClick={() => alternarGrupo("ppaas_total")} />
            </div>

            <div className="conteo-grid">
              <Stat valor={d.kits.total} label="Kits entregados" activo={grupoActivo === "kits_total"} onClick={() => alternarGrupo("kits_total")} />
              <Stat valor={d.kits.higiene} label="Kits de higiene" activo={grupoActivo === "kits_higiene"} onClick={() => alternarGrupo("kits_higiene")} />
              <Stat valor={d.kits.abrigo} label="Kits de abrigo" activo={grupoActivo === "kits_abrigo"} onClick={() => alternarGrupo("kits_abrigo")} />
              <Stat valor={d.personas_con_kit ?? 0} label="Personas que recibieron kit" activo={grupoActivo === "con_kit"} onClick={() => alternarGrupo("con_kit")} />
            </div>

            {grupoActivo && (
              <DetalleConteo
                key={grupoActivo}
                estado={{
                  cargando: detalleEstado.key !== detalleKey,
                  datos: detalleEstado.key === detalleKey ? detalleEstado.datos : null,
                  error: detalleEstado.key === detalleKey ? detalleEstado.error : "",
                }}
                onCerrar={() => setGrupoActivo(null)}
              />
            )}

            {d.por_dia.length > 0 && (
              <details className="conteo-dias">
                <summary>Ver por día ({d.por_dia.length} día/s) — para comparar con cada planilla</summary>
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Fecha</th>
                        <th>Lugar</th>
                        <th className="num" title="Personas distintas ese día (sin repetir entre signos, kits y comida)">Personas</th>
                        <th className="num">Mujeres</th>
                        <th className="num">Varones</th>
                        <th className="num">Sin género</th>
                        <th className="num">Signos</th>
                        <th className="num">Kits</th>
                        <th className="num">Comida</th>
                        <th className="num">PPAA</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.por_dia.map((dia) => (
                        <tr key={dia.fecha}>
                          <td>{dia.fecha}</td>
                          <td>{dia.lugares}</td>
                          <td className="num">{dia.total}</td>
                          <td className="num">{dia.mujeres}</td>
                          <td className="num">{dia.varones}</td>
                          <td className="num">{dia.sin_dato + dia.no_binario}</td>
                          <td className="num">{dia.con_signos ?? 0}</td>
                          <td className="num">{dia.con_kit ?? 0}</td>
                          <td className="num">{dia.con_comida ?? 0}</td>
                          <td className="num">{dia.con_ppaa ?? 0}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
          </>
        )
      )}
    </div>
  );
}
