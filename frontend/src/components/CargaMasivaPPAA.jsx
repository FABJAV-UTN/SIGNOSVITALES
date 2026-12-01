import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import * as XLSX from "xlsx";
import api from "../api";
import { formatExcelDate } from "../utils/excelDates";
import {
  INSTRUCCIONES_PERSONA,
  filasConDatos,
  leerPersona,
  mapearColumnas,
  numeroFila,
  verificarColumnas,
  verificarTipoPlanilla,
} from "../utils/planillaPersona";
import ResultadoCarga from "./ResultadoCarga";
import RevisionCarga from "./RevisionCarga";
import SelectorArchivos from "./SelectorArchivos";
import useArchivosExcel from "./useArchivosExcel";

const ALIAS_PPAA = {
  fecha: ["fecha", "fecha atencion", "fecha de atencion", "fecha ppaa", "fecha de ppaa", "date"],
  detalle: [
    "detalle",
    "motivo",
    "motivo de atencion",
    "motivo de la atencion",
    "atencion",
    "atencion realizada",
    "primeros auxilios",
  ],
  lugar: ["lugar", "puesto", "puesto sanitario", "equipo", "ubicacion"],
};

const texto = (valor) => {
  if (valor === null || valor === undefined) return null;
  const limpio = String(valor).replace(/\s+/g, " ").trim();
  return limpio || null;
};

function detalleError(err, porDefecto) {
  const detail = err.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((e) => (e.loc ? `${e.loc[e.loc.length - 1]}: ${e.msg}` : e.msg)).join(" — ");
  if (typeof detail === "string") return detail;
  return porDefecto;
}

function descargarPlanillaModelo() {
  const hoja = XLSX.utils.aoa_to_sheet([
    ["Nombre", "Apellido", "DNI", "Fecha de nacimiento", "Fecha", "Motivo", "Lugar"],
    ["Juan", "Pérez", "30123456", "02/01/1980", "07/04/2026", "Curación en la mano", "Puesto sanitario"],
    ["Ana", "Gómez", "", "", "07/04/2026", "Control de presión", ""],
    ["", "", "28999888", "", "07/04/2026", "Herida en el pie", "Museo Ferroviario"],
  ]);
  hoja["!cols"] = [{ wch: 16 }, { wch: 16 }, { wch: 12 }, { wch: 20 }, { wch: 12 }, { wch: 32 }, { wch: 22 }];
  const instrucciones = XLSX.utils.aoa_to_sheet([
    ["Cómo completar esta planilla"],
    [""],
    ...INSTRUCCIONES_PERSONA.map((t, i) => [`${i + 1}. ${t}`]),
    [`${INSTRUCCIONES_PERSONA.length + 1}. Fecha: el día de la atención (AAAA-MM-DD o DD/MM/AAAA).`],
    [
      `${INSTRUCCIONES_PERSONA.length + 2}. Motivo: qué se atendió (curación, control, primeros auxilios). Opcional.`,
    ],
    [`${INSTRUCCIONES_PERSONA.length + 3}. Lugar: puesto, equipo o lugar de la atención. Opcional.`],
    [
      `${INSTRUCCIONES_PERSONA.length + 4}. Una fila = una persona atendida ese día. PPAA es atención de salud; no es el kit de higiene (PPAAS).`,
    ],
  ]);
  instrucciones["!cols"] = [{ wch: 110 }];
  const libro = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(libro, hoja, "PPAA");
  XLSX.utils.book_append_sheet(libro, instrucciones, "Instrucciones");
  XLSX.writeFile(libro, "Planilla_carga_masiva_ppaa.xlsx");
}

/** Filas de un Excel de PPAA (cada archivo con sus propias columnas). */
function procesarPlanilla(rawRows, { date1904 }) {
  const filteredRows = filasConDatos(rawRows);
  const encabezados = Object.keys(rawRows[0]);
  verificarTipoPlanilla(encabezados, "ppaas");
  const keyMap = mapearColumnas(encabezados, ALIAS_PPAA);
  verificarColumnas(keyMap, encabezados, ["fecha"]);
  return filteredRows.map((rawRow, i) => ({
    fila: numeroFila(rawRow, i),
    ...leerPersona(rawRow, keyMap, { date1904 }),
    fecha: formatExcelDate(rawRow[keyMap.fecha], { date1904 }),
    detalle: keyMap.detalle ? texto(rawRow[keyMap.detalle]) : null,
    lugar: keyMap.lugar ? texto(rawRow[keyMap.lugar]) : null,
  }));
}

export default function CargaMasivaPPAA() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(null);
  const [resultado, setResultado] = useState(null);
  const pedido = useRef(0);

  async function revisar(combinado) {
    setError("");
    setResultado(null);
    setRevision(null);
    if (!combinado) return;
    const id = ++pedido.current;
    const data = { rows: combinado.rows };
    setLoading(true);
    try {
      const response = await api.post("/ppaas/bulk/preview", data);
      if (id !== pedido.current) return;
      setRevision({ id, data, preview: response.data, origenes: combinado.origenes, repetidas: combinado.repetidas });
    } catch (err) {
      if (id === pedido.current) setError(detalleError(err, "No se pudo revisar la carga."));
    } finally {
      if (id === pedido.current) setLoading(false);
    }
  }

  const carga = useArchivosExcel(procesarPlanilla, revisar);

  return (
    <main className="page-shell">
      <section className="card card-form">
        <div className="form-actions-row">
          <h1>Carga masiva de atenciones PPAA</h1>
          <Link to="/ppaas/registrar" className="button button-outline button-small">
            Registro individual
          </Link>
        </div>
        <p>
          Subí uno o varios Excel (.xls/.xlsx) con una fila por persona atendida y las columnas{" "}
          <strong>Nombre</strong>, <strong>Apellido</strong>, <strong>DNI</strong> y <strong>Fecha</strong>. Opcional:{" "}
          <strong>Fecha de nacimiento</strong>, <strong>Motivo</strong> y <strong>Lugar</strong>.
        </p>
        <p className="text-muted">
          PPAA es la atención de salud (curación, control, primeros auxilios). No es el kit de higiene (PPAAS) y no hace
          falta cargar signos ni kit. Nombre, Apellido y DNI pueden quedar en blanco: alcanza con el nombre y apellido,
          o solo con el DNI.
        </p>
        <div className="button-row">
          <button type="button" className="button button-outline button-small" onClick={descargarPlanillaModelo}>
            Descargar planilla modelo
          </button>
        </div>
        <SelectorArchivos carga={carga} repetidas={revision?.repetidas} />
        {loading && <p className="text-muted">Revisando...</p>}
        {error && <div className="alert alert-error">{error}</div>}
      </section>

      {revision && (
        <RevisionCarga
          key={revision.id}
          data={revision.data}
          endpoint="/ppaas/bulk"
          preview={revision.preview}
          origenes={revision.origenes}
          onCancelar={() => setRevision(null)}
          onTerminado={(res) => {
            setRevision(null);
            setResultado(res);
            carga.limpiar(false);
          }}
        />
      )}

      <ResultadoCarga resultado={resultado} unidad="atención(es) PPAA guardada(s)" />
    </main>
  );
}
