import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import api from "../api";
import { fechaCorta } from "../utils/persona";
import PersonaSelector from "./PersonaSelector";
import HelpTip from "./HelpTip";

const hoy = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function AtencionesPrevias({ personaId, fecha }) {
  const [atenciones, setAtenciones] = useState(null);

  useEffect(() => {
    let cancelado = false;
    api
      .get(`/ppaas/persona/${personaId}`)
      .then((res) => !cancelado && setAtenciones(res.data))
      .catch(() => !cancelado && setAtenciones([]));
    return () => {
      cancelado = true;
    };
  }, [personaId, fecha]);

  if (atenciones === null) return <p className="text-muted small">Cargando atenciones anteriores...</p>;
  const yaEseDia = atenciones.some((a) => a.fecha === fecha);
  return (
    <div className="kits-previos">
      {yaEseDia && <div className="alert alert-warning">Ojo: esta persona ya tiene una atención PPAA ese día.</div>}
      {atenciones.length === 0 ? (
        <p className="text-muted small">No registra atenciones PPAA anteriores.</p>
      ) : (
        <div className="text-muted small">
          <p>
            Últimas atenciones:{" "}
            {atenciones
              .slice(0, 3)
              .map((a) => fechaCorta(a.fecha))
              .join(" · ")}
            {atenciones.length > 3 && ` · y ${atenciones.length - 3} más`}
          </p>
          {atenciones.slice(0, 2).map((a) => (
            <p key={a.id}>
              {fechaCorta(a.fecha)}
              {a.detalle ? `: ${a.detalle}` : ""}
              {a.lugar ? ` (${a.lugar})` : ""}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

export default function RegistrarPPAA() {
  const navigate = useNavigate();
  const location = useLocation();
  const personaInicial = location.state?.personaId || null;

  const [persona, setPersona] = useState(location.state?.persona || null);
  const [fecha, setFecha] = useState(hoy());
  const [detalle, setDetalle] = useState("");
  const [lugar, setLugar] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  function elegirPersona(p) {
    setPersona(p);
    setError("");
    if (p) setMessage("");
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (!persona || !fecha) return;
    setError("");
    setMessage("");
    setLoading(true);
    try {
      await api.post("/ppaas", {
        persona_id: persona.id,
        fecha,
        detalle: detalle.trim() || null,
        lugar: lugar.trim() || null,
      });
      setMessage(`Atención PPAA del ${fechaCorta(fecha)} registrada para ${persona.nombre} ${persona.apellido}.`);
      setDetalle("");
      setLugar("");
      if (personaInicial) {
        setTimeout(() => navigate("/personas/buscar"), 1500);
      } else {
        setPersona(null);
      }
    } catch (err) {
      const detail = err.response?.data?.detail;
      if (Array.isArray(detail)) {
        setError(detail.map((e) => (e.loc ? `${e.loc[e.loc.length - 1]}: ${e.msg}` : e.msg)).join(" — "));
      } else if (typeof detail === "string") {
        setError(detail);
      } else {
        setError("No se pudo registrar la atención PPAA.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="page-shell">
      <section className="card card-form">
        <div className="form-actions-row">
          <div>
            <div className="heading-with-help">
              <h1>Registrar atención PPAA</h1>
              <HelpTip
                label="Atención PPAA"
                text="Atención de salud; es distinta del kit de higiene. No requiere cargar signos ni kit."
              />
            </div>
            <p className="text-muted">Registro de una atención de salud.</p>
          </div>
          <Link to="/ppaas/carga-masiva" className="button button-outline button-small">
            Carga masiva
          </Link>
        </div>

        {message && <div className="alert alert-success">{message}</div>}

        <PersonaSelector persona={persona} onChange={elegirPersona} personaIdInicial={personaInicial}>
          {persona && <AtencionesPrevias key={persona.id} personaId={persona.id} fecha={fecha} />}
        </PersonaSelector>

        {persona && (
          <form onSubmit={handleSubmit} className="form-after-persona">
            <label>
              Fecha de la atención
              <input type="date" value={fecha} onChange={(e) => setFecha(e.target.value)} required />
            </label>
            <div>
              <div className="field-label-row">
                <label htmlFor="ppaa-detalle">Motivo / atención realizada</label>
                <HelpTip label="Motivo de PPAA" text="Opcional. Describí brevemente la atención si se conoce." />
              </div>
              <input
                id="ppaa-detalle"
                type="text"
                value={detalle}
                onChange={(e) => setDetalle(e.target.value)}
                placeholder="Opcional"
                maxLength={300}
              />
            </div>
            <div>
              <div className="field-label-row">
                <label htmlFor="ppaa-lugar">Lugar / puesto</label>
                <HelpTip label="Lugar de PPAA" text="Opcional. Dejalo vacío si no está disponible." />
              </div>
              <input
                id="ppaa-lugar"
                type="text"
                value={lugar}
                onChange={(e) => setLugar(e.target.value)}
                placeholder="Opcional"
                maxLength={180}
              />
            </div>
            {error && <div className="alert alert-error">{error}</div>}
            <button type="submit" className="button button-primary" disabled={loading}>
              {loading ? "Guardando..." : "Registrar atención PPAA"}
            </button>
          </form>
        )}
      </section>
    </main>
  );
}
