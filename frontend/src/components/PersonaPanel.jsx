import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api from "../api";
import { useAuth } from "./AuthContext";
import GeneroSelector from "./GeneroSelector";
import HelpTip from "./HelpTip";
import { generoTexto } from "../utils/genero";
import { proximoCumple } from "../utils/cumpleanos";
import { fechaCorta, textoDni } from "../utils/persona";
import { etiquetaKit } from "../utils/kits";

function detalleError(err, porDefecto) {
  const detail = err.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((e) => (e.loc ? `${e.loc[e.loc.length - 1]}: ${e.msg}` : e.msg)).join(" — ");
  if (typeof detail === "string") return detail;
  return porDefecto;
}

/** Formulario para corregir a mano los datos de la persona (DNI, nacimiento, etc.). */
function EditarPersona({ persona, onGuardada, onCancelar }) {
  const [form, setForm] = useState({
    nombre: persona.nombre || "",
    apellido: persona.apellido || "",
    dni: persona.dni || "",
    fecha_nacimiento: persona.fecha_nacimiento || "",
    genero: persona.genero || "",
    situacion_de_calle: Boolean(persona.situacion_de_calle),
  });
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState("");
  const cambiar = (campo) => (e) => setForm((f) => ({ ...f, [campo]: e.target.value }));

  async function guardar(event) {
    event.preventDefault();
    setError("");
    setGuardando(true);
    try {
      const res = await api.patch(`/personas/${persona.id}`, {
        nombre: form.nombre.trim(),
        apellido: form.apellido.trim(),
        dni: form.dni.trim() || null,
        fecha_nacimiento: form.fecha_nacimiento || null,
        genero: form.genero || null,
        situacion_de_calle: form.situacion_de_calle,
      });
      onGuardada(res.data);
    } catch (err) {
      setError(detalleError(err, "No se pudieron guardar los cambios."));
    } finally {
      setGuardando(false);
    }
  }

  return (
    <form className="persona-editar" onSubmit={guardar}>
      <label>
        Nombre
        <input value={form.nombre} onChange={cambiar("nombre")} required />
      </label>
      <label>
        Apellido
        <input value={form.apellido} onChange={cambiar("apellido")} required />
      </label>
      <div>
        <div className="field-label-row">
          <label htmlFor={`persona-dni-${persona.id}`}>DNI</label>
          <HelpTip label="DNI" text="Opcional. No inventes el número; podés completarlo cuando esté confirmado." />
        </div>
        <input
          id={`persona-dni-${persona.id}`}
          value={form.dni}
          onChange={cambiar("dni")}
          placeholder="Opcional"
          inputMode="numeric"
        />
      </div>
      <div>
        <div className="field-label-row">
          <label htmlFor={`persona-fecha-nacimiento-${persona.id}`}>Fecha de nacimiento</label>
          <HelpTip label="Fecha de nacimiento" text="Opcional. Si no está disponible, dejala vacía." />
        </div>
        <span className="input-con-boton">
          <input
            id={`persona-fecha-nacimiento-${persona.id}`}
            type="date"
            value={form.fecha_nacimiento}
            max={new Date().toISOString().slice(0, 10)}
            onChange={cambiar("fecha_nacimiento")}
          />
          {form.fecha_nacimiento && (
            <button
              type="button"
              className="button button-outline button-small"
              onClick={() => setForm((f) => ({ ...f, fecha_nacimiento: "" }))}
            >
              Borrar
            </button>
          )}
        </span>
      </div>
      <GeneroSelector value={form.genero} onChange={(g) => setForm((f) => ({ ...f, genero: g }))} name={`genero-${persona.id}`} />
      <label className="checkbox-label">
        <input
          type="checkbox"
          checked={form.situacion_de_calle}
          onChange={(e) => setForm((f) => ({ ...f, situacion_de_calle: e.target.checked }))}
        />
        En situación de calle
      </label>
      {error && <div className="alert alert-error">{error}</div>}
      <div className="button-row">
        <button type="submit" className="button button-primary" disabled={guardando}>
          {guardando ? "Guardando..." : "Guardar cambios"}
        </button>
        <button type="button" className="button button-outline" onClick={onCancelar} disabled={guardando}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

/**
 * Ficha de una persona: datos, totales de atenciones, acciones y kits recibidos.
 * Se usa en "Buscar persona" (panel lateral) y en "Historial" (columna izquierda).
 * Los datos se pueden corregir a mano con "Editar datos" (onActualizada recibe la persona guardada).
 */
export default function PersonaPanel({ persona, onClose, onActualizada, mostrarVerHistorial = true, totalSignos }) {
  const { isAdmin } = useAuth();
  const [kits, setKits] = useState([]);
  const [comidas, setComidas] = useState([]);
  const [ppaas, setPpaas] = useState([]);
  const [errorComidas, setErrorComidas] = useState("");
  const [errorPpaas, setErrorPpaas] = useState("");
  // El componente se monta con key={id}: al cambiar de persona arranca de cero.
  const [loadingKits, setLoadingKits] = useState(true);
  const [loadingComidas, setLoadingComidas] = useState(true);
  const [loadingPpaas, setLoadingPpaas] = useState(true);
  const [editando, setEditando] = useState(false);
  const [guardada, setGuardada] = useState(null);
  const datos = guardada || persona;

  useEffect(() => {
    if (!persona?.id) return undefined;
    let cancelado = false;
    api
      .get(`/kits/persona/${persona.id}`)
      .then((res) => !cancelado && setKits(res.data))
      .catch(() => !cancelado && setKits([]))
      .finally(() => !cancelado && setLoadingKits(false));
    return () => {
      cancelado = true;
    };
  }, [persona?.id]);

  useEffect(() => {
    if (!persona?.id) return undefined;
    let cancelado = false;
    api
      .get(`/comidas/persona/${persona.id}`)
      .then((res) => !cancelado && setComidas(res.data))
      .catch(() => !cancelado && setComidas([]))
      .finally(() => !cancelado && setLoadingComidas(false));
    return () => {
      cancelado = true;
    };
  }, [persona?.id]);

  useEffect(() => {
    if (!persona?.id) return undefined;
    let cancelado = false;
    api
      .get(`/ppaas/persona/${persona.id}`)
      .then((res) => !cancelado && setPpaas(res.data))
      .catch(() => !cancelado && setPpaas([]))
      .finally(() => !cancelado && setLoadingPpaas(false));
    return () => {
      cancelado = true;
    };
  }, [persona?.id]);

  if (!persona) return null;

  const signos = totalSignos ?? datos.total_signos;
  const cumple = proximoCumple(datos.fecha_nacimiento);
  const totalKits = loadingKits ? datos.total_kits : kits.length;
  const totalComidas = loadingComidas ? datos.total_comidas : comidas.length;
  const totalPpaas = loadingPpaas ? datos.total_ppaas : ppaas.length;

  async function quitarComida(comida) {
    if (!window.confirm(`¿Quitar la comida del ${fechaCorta(comida.fecha)}?`)) return;
    setErrorComidas("");
    try {
      await api.delete(`/comidas/${comida.id}`);
      setComidas((lista) => lista.filter((c) => c.id !== comida.id));
    } catch {
      setErrorComidas("No se pudo quitar la comida.");
    }
  }

  async function quitarPpaa(atencion) {
    if (!window.confirm(`¿Quitar la atención PPAA del ${fechaCorta(atencion.fecha)}?`)) return;
    setErrorPpaas("");
    try {
      await api.delete(`/ppaas/${atencion.id}`);
      setPpaas((lista) => lista.filter((a) => a.id !== atencion.id));
    } catch {
      setErrorPpaas("No se pudo quitar la atención PPAA.");
    }
  }

  return (
    <div className="persona-panel">
      <div className="persona-panel-header">
        <div>
          <h3>
            {datos.nombre} {datos.apellido}
          </h3>
          <span className="text-muted">{textoDni(datos)}</span>
        </div>
        {onClose && (
          <button type="button" className="icon-button" onClick={onClose} aria-label="Cerrar ficha">
            ✕
          </button>
        )}
      </div>

      {editando ? (
        <EditarPersona
          persona={datos}
          onCancelar={() => setEditando(false)}
          onGuardada={(p) => {
            setGuardada(p);
            setEditando(false);
            onActualizada?.(p);
          }}
        />
      ) : (
        <>
          <div className="stat-row">
            <div className="stat">
              <span className="stat-value">{signos ?? "—"}</span>
              <span className="stat-label">Signos tomados</span>
            </div>
            <div className="stat">
              <span className="stat-value">{totalKits ?? "—"}</span>
              <span className="stat-label">Kits entregados</span>
            </div>
            <div className="stat">
              <span className="stat-value">{totalComidas ?? "—"}</span>
              <span className="stat-label">Comidas registradas</span>
            </div>
            <div className="stat">
              <span className="stat-value">{totalPpaas ?? "—"}</span>
              <span className="stat-label">Atenciones PPAA</span>
            </div>
          </div>

          <dl className="persona-datos">
            <dt>DNI</dt>
            <dd>{datos.dni || <span className="text-muted">No informado</span>}</dd>
            <dt>Género</dt>
            <dd>{generoTexto(datos.genero)}</dd>
            <dt>Nacimiento</dt>
            <dd>
              {datos.fecha_nacimiento ? fechaCorta(datos.fecha_nacimiento) : <span className="text-muted">No informado</span>}
              {cumple && (
                <span className="text-muted small">
                  {" "}
                  ({cumple.dias === 0 ? cumple.edad : cumple.edad - 1} años
                  {cumple.dias <= 7 ? ` · cumple ${cumple.edad} ${cumple.dias === 0 ? "hoy 🎂" : `en ${cumple.dias} día(s)`}` : ""})
                </span>
              )}
            </dd>
            <dt>Situación de calle</dt>
            <dd>{datos.situacion_de_calle ? "Sí" : "No"}</dd>
          </dl>

          <div className="button-row">
            <Link to="/signos/registrar" state={{ personaId: datos.id }} className="button button-primary">
              Registrar signos
            </Link>
            <Link to="/kits/entregar" state={{ personaId: datos.id, persona: datos }} className="button button-primary">
              Entregar kit
            </Link>
            <Link to="/comidas/registrar" state={{ personaId: datos.id, persona: datos }} className="button button-outline">
              Registrar comida
            </Link>
            <Link to="/ppaas/registrar" state={{ personaId: datos.id, persona: datos }} className="button button-outline">
              Registrar PPAA
            </Link>
            <button type="button" className="button button-outline" onClick={() => setEditando(true)}>
              Editar datos
            </button>
            {isAdmin && mostrarVerHistorial && (
              <Link to={`/historial?persona=${datos.id}`} className="button button-outline">
                Ver historial de signos
              </Link>
            )}
          </div>
        </>
      )}

      <div className="kits-block">
        <h4>📦 Kits recibidos</h4>
        {loadingKits ? (
          <p className="text-muted">Cargando kits...</p>
        ) : kits.length === 0 ? (
          <p className="text-muted">Esta persona no registra entregas de kits.</p>
        ) : (
          <ul className="kits-list">
            {kits.map((k) => (
              <li key={k.id}>
                <span>{fechaCorta(k.fecha_entrega)}</span>
                <span className={`kit-badge ${k.tipo === "ABRIGO" ? "kit-abrigo" : "kit-otro"}`}>{etiquetaKit(k.tipo)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="kits-block">
        <h4>🍽️ Comidas registradas</h4>
        {errorComidas && <div className="alert alert-error">{errorComidas}</div>}
        {loadingComidas ? (
          <p className="text-muted">Cargando comidas...</p>
        ) : comidas.length === 0 ? (
          <p className="text-muted">Esta persona no registra asistencias con comida.</p>
        ) : (
          <>
            <ul className="kits-list">
              {comidas.slice(0, 10).map((c) => (
                <li key={c.id}>
                  <span>{fechaCorta(c.fecha)}</span>
                  {isAdmin ? (
                    <button type="button" className="button-link" onClick={() => quitarComida(c)}>
                      Quitar
                    </button>
                  ) : (
                    <span className="kit-badge kit-otro">Comida</span>
                  )}
                </li>
              ))}
            </ul>
            {comidas.length > 10 && <p className="text-muted small">y {comidas.length - 10} más...</p>}
          </>
        )}
      </div>

      <div className="kits-block">
        <h4>🩺 Atenciones PPAA (salud)</h4>
        {errorPpaas && <div className="alert alert-error">{errorPpaas}</div>}
        {loadingPpaas ? (
          <p className="text-muted">Cargando atenciones PPAA...</p>
        ) : ppaas.length === 0 ? (
          <p className="text-muted">Esta persona no registra atenciones PPAA.</p>
        ) : (
          <>
            <ul className="kits-list">
              {ppaas.slice(0, 10).map((a) => (
                <li key={a.id}>
                  <span>
                    {fechaCorta(a.fecha)}
                    {a.detalle ? ` · ${a.detalle}` : ""}
                    {a.lugar ? ` (${a.lugar})` : ""}
                  </span>
                  {isAdmin ? (
                    <button type="button" className="button-link" onClick={() => quitarPpaa(a)}>
                      Quitar
                    </button>
                  ) : (
                    <span className="kit-badge kit-otro">PPAA</span>
                  )}
                </li>
              ))}
            </ul>
            {ppaas.length > 10 && <p className="text-muted small">y {ppaas.length - 10} más...</p>}
          </>
        )}
      </div>
    </div>
  );
}
