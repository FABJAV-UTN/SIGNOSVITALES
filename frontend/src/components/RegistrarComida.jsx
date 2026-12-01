import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import api from "../api";
import { fechaCorta } from "../utils/persona";
import PersonaSelector from "./PersonaSelector";

const hoy = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

/** Los jueves no se carga comida por regla; el aviso es solo informativo (se puede forzar). */
const esJueves = (iso) => {
  if (!iso) return false;
  const d = new Date(`${iso}T00:00:00`);
  return !Number.isNaN(d.getTime()) && d.getDay() === 4;
};

function ComidasPrevias({ personaId, fecha }) {
  const [comidas, setComidas] = useState(null);

  useEffect(() => {
    let cancelado = false;
    api
      .get(`/comidas/persona/${personaId}`)
      .then((res) => !cancelado && setComidas(res.data))
      .catch(() => !cancelado && setComidas([]));
    return () => {
      cancelado = true;
    };
  }, [personaId]);

  if (comidas === null) return <p className="text-muted small">Cargando asistencias anteriores...</p>;
  const yaEseDia = comidas.some((c) => c.fecha === fecha);
  return (
    <div className="kits-previos">
      {yaEseDia && <div className="alert alert-warning">Ojo: esta persona ya tiene registrada comida ese día.</div>}
      {comidas.length === 0 ? (
        <p className="text-muted small">No registra comidas anteriores.</p>
      ) : (
        <p className="text-muted small">
          Últimas comidas:{" "}
          {comidas
            .slice(0, 3)
            .map((c) => fechaCorta(c.fecha))
            .join(" · ")}
          {comidas.length > 3 && ` · y ${comidas.length - 3} más`}
        </p>
      )}
    </div>
  );
}

export default function RegistrarComida() {
  const navigate = useNavigate();
  const location = useLocation();
  const personaInicial = location.state?.personaId || null;

  const [persona, setPersona] = useState(location.state?.persona || null);
  const [fecha, setFecha] = useState(hoy());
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
      await api.post("/comidas", { persona_id: persona.id, fecha });
      setMessage(`Comida del ${fechaCorta(fecha)} registrada para ${persona.nombre} ${persona.apellido}.`);
      if (personaInicial) {
        setTimeout(() => navigate("/personas/buscar"), 1500);
      } else {
        // Listo para la siguiente persona; se mantiene la fecha.
        setPersona(null);
      }
    } catch (err) {
      const detail = err.response?.data?.detail;
      if (Array.isArray(detail)) {
        setError(detail.map((e) => (e.loc ? `${e.loc[e.loc.length - 1]}: ${e.msg}` : e.msg)).join(" — "));
      } else if (typeof detail === "string") {
        setError(detail);
      } else {
        setError("No se pudo registrar la comida.");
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
            <h1>Registrar comida</h1>
            <p className="text-muted">Asistencia con comida o alimento (sin exigir signos ni kit)</p>
          </div>
          <Link to="/comidas/carga-masiva" className="button button-outline button-small">
            Carga masiva
          </Link>
        </div>

        {message && <div className="alert alert-success">{message}</div>}

        <PersonaSelector persona={persona} onChange={elegirPersona} personaIdInicial={personaInicial}>
          {persona && <ComidasPrevias key={persona.id} personaId={persona.id} fecha={fecha} />}
        </PersonaSelector>

        {persona && (
          <form onSubmit={handleSubmit} className="form-after-persona">
            <label>
              Fecha de la comida
              <input type="date" value={fecha} onChange={(e) => setFecha(e.target.value)} required />
            </label>
            {esJueves(fecha) && (
              <div className="alert alert-warning">
                El {fechaCorta(fecha)} es jueves. Por regla los jueves no se carga comida; si igual corresponde, se puede
                guardar igual.
              </div>
            )}
            {error && <div className="alert alert-error">{error}</div>}
            <button type="submit" className="button button-primary" disabled={loading}>
              {loading ? "Guardando..." : "Registrar comida"}
            </button>
          </form>
        )}
      </section>
    </main>
  );
}
