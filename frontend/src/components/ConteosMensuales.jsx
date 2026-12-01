import { useEffect, useState } from "react";
import api from "../api";

const NOMBRES_MES = [
  "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
  "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
];

const nombreMes = (valor) => {
  const [anio, mes] = valor.split("-");
  return `${NOMBRES_MES[Number(mes) - 1]} ${anio}`;
};

/**
 * Conteo mensual de personas atendidas.
 * Cada persona cuenta una sola vez en el mes. Los conjuntos (varones, mujeres,
 * kit abrigo, kit higiene, comida, PPAA) se muestran por separado y pueden superponerse.
 */
export default function ConteosMensuales() {
  const [estado, setEstado] = useState({ loading: true, datos: [], error: "" });

  useEffect(() => {
    let cancelado = false;
    api
      .get("/reportes/conteo-mensual")
      .then((res) => !cancelado && setEstado({ loading: false, datos: res.data, error: "" }))
      .catch((err) => {
        if (cancelado) return;
        const detalle = err.response?.data?.detail;
        setEstado({
          loading: false,
          datos: [],
          error: typeof detalle === "string" ? detalle : "No se pudo calcular el conteo mensual.",
        });
      });
    return () => {
      cancelado = true;
    };
  }, []);

  return (
    <main className="page-shell">
      <section className="card table-card">
        <h1>Conteos mensuales</h1>
        <p className="text-muted">
          Cada persona cuenta <strong>una sola vez por mes</strong>, aunque haya venido varios días. Los conjuntos se
          cuentan por separado: una misma persona puede aparecer en varones/mujeres, en kit de abrigo, en kit de higiene,
          en comida y en PPAA a la vez.
        </p>
        <p className="text-muted small">
          <strong>PPAA</strong> es la atención de salud (curación, control, primeros auxilios). No es el kit de higiene
          (PPAAS).
        </p>

        {estado.error && <div className="alert alert-error">{estado.error}</div>}
        {estado.loading ? (
          <p className="text-muted">Calculando...</p>
        ) : estado.datos.length === 0 ? (
          <p className="text-muted">Todavía no hay atenciones cargadas.</p>
        ) : (
          <div className="table-scroll">
            <table className="tabla-conteos-mensuales">
              <thead>
                <tr>
                  <th rowSpan="2">Mes</th>
                  <th rowSpan="2" className="num" title="Personas distintas en el mes (unión de todos los tipos)">
                    Personas
                  </th>
                  <th colSpan="4" className="grupo-col">Por género</th>
                  <th rowSpan="2" className="num" title="Personas a las que se les tomaron signos en el mes">
                    Con signos
                  </th>
                  <th colSpan="2" className="grupo-col">Kit de abrigo</th>
                  <th colSpan="2" className="grupo-col">Kit de higiene</th>
                  <th colSpan="2" className="grupo-col">Comida</th>
                  <th colSpan="2" className="grupo-col">PPAA (salud)</th>
                </tr>
                <tr>
                  <th className="num">Varones</th>
                  <th className="num">Mujeres</th>
                  <th className="num">No binario</th>
                  <th className="num">Sin dato</th>
                  <th className="num" title="Personas que recibieron kit de abrigo">Personas</th>
                  <th className="num" title="Kits de abrigo entregados">Kits</th>
                  <th className="num" title="Personas que recibieron kit de higiene (PPAAS)">Personas</th>
                  <th className="num" title="Kits de higiene entregados">Kits</th>
                  <th className="num" title="Personas que recibieron comida">Personas</th>
                  <th className="num" title="Registros de comida del mes">Registros</th>
                  <th className="num" title="Personas atendidas con PPAA">Personas</th>
                  <th className="num" title="Atenciones PPAA registradas">Atenciones</th>
                </tr>
              </thead>
              <tbody>
                {estado.datos.map((m) => (
                  <tr key={m.mes}>
                    <td>{nombreMes(m.mes)}</td>
                    <td className="num">{m.personas.total}</td>
                    <td className="num">{m.personas.varones}</td>
                    <td className="num">{m.personas.mujeres}</td>
                    <td className="num">{m.personas.no_binario}</td>
                    <td className="num">{m.personas.sin_dato}</td>
                    <td className="num">{m.personas_con_signos}</td>
                    <td className="num">{m.personas_con_abrigo}</td>
                    <td className="num">{m.kits.abrigo}</td>
                    <td className="num">{m.personas_con_higiene}</td>
                    <td className="num">{m.kits.higiene}</td>
                    <td className="num">{m.personas_con_comida}</td>
                    <td className="num">{m.comidas.total}</td>
                    <td className="num">{m.personas_con_ppaa}</td>
                    <td className="num">{m.ppaas.total}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <p className="text-muted small">
          Los totales de personas no se suman entre meses: alguien puede venir en abril y en mayo. Los conjuntos sí se
          pueden superponer dentro del mismo mes (por ejemplo, una persona con signos que también recibió kit y comida).
        </p>
      </section>
    </main>
  );
}
