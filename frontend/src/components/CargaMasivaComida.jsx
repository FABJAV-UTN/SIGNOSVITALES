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

const ALIAS_COMIDA = {
  fecha: ["fecha", "fecha comida", "fecha de comida", "fecha atencion", "fecha de atencion", "date"],
};

function detalleError(err, porDefecto) {
  const detail = err.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((e) => (e.loc ? `${e.loc[e.loc.length - 1]}: ${e.msg}` : e.msg)).join(" — ");
  if (typeof detail === "string") return detail;
  return porDefecto;
}

function descargarPlanillaModelo() {
  const hoja = XLSX.utils.aoa_to_sheet([
    ["Nombre", "Apellido", "DNI", "Fecha de nacimiento", "Fecha"],
    ["Juan", "Pérez", "30123456", "02/01/1980", "07/04/2026"],
    ["Ana", "Gómez", "", "", "07/04/2026"],
    ["", "", "28999888", "", "07/04/2026"],
  ]);
  hoja["!cols"] = [{ wch: 16 }, { wch: 16 }, { wch: 12 }, { wch: 20 }, { wch: 12 }];
  const instrucciones = XLSX.utils.aoa_to_sheet([
    ["Cómo completar esta planilla"],
    [""],
    ...INSTRUCCIONES_PERSONA.map((t, i) => [`${i + 1}. ${t}`]),
    [`${INSTRUCCIONES_PERSONA.length + 1}. Fecha: el día en que se dio comida (AAAA-MM-DD o DD/MM/AAAA).`],
    [
      `${INSTRUCCIONES_PERSONA.length + 2}. Una fila = una persona que comió ese día. No hace falta cargar signos ni kits.`,
    ],
    [
      `${INSTRUCCIONES_PERSONA.length + 3}. Si la fecha no es jueves, la comida también se genera sola al cargar signos o kits.`,
    ],
  ]);
  instrucciones["!cols"] = [{ wch: 110 }];
  const libro = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(libro, hoja, "Comida");
  XLSX.utils.book_append_sheet(libro, instrucciones, "Instrucciones");
  XLSX.writeFile(libro, "Planilla_carga_masiva_comida.xlsx");
}

/** Filas de un Excel de comida (cada archivo con sus propias columnas). */
function procesarPlanilla(rawRows, { date1904 }) {
  const filteredRows = filasConDatos(rawRows);
  const encabezados = Object.keys(rawRows[0]);
  verificarTipoPlanilla(encabezados, "comidas");
  const keyMap = mapearColumnas(encabezados, ALIAS_COMIDA);
  verificarColumnas(keyMap, encabezados, ["fecha"]);
  return filteredRows.map((rawRow, i) => ({
    fila: numeroFila(rawRow, i),
    ...leerPersona(rawRow, keyMap, { date1904 }),
    fecha: formatExcelDate(rawRow[keyMap.fecha], { date1904 }),
  }));
}

export default function CargaMasivaComida() {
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
      const response = await api.post("/comidas/bulk/preview", data);
      if (id !== pedido.current) return; // llegó otra revisión más nueva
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
          <h1>Carga masiva de comida</h1>
          <Link to="/comidas/registrar" className="button button-outline button-small">
            Registro individual
          </Link>
        </div>
        <p>
          Subí uno o varios Excel (.xls/.xlsx) con una fila por persona que recibió comida y las columnas{" "}
          <strong>Nombre</strong>, <strong>Apellido</strong>, <strong>DNI</strong> y <strong>Fecha</strong>. Opcional:
          <strong> Fecha de nacimiento</strong>.
        </p>
        <p className="text-muted">
          Nombre, Apellido y DNI pueden quedar en blanco: alcanza con el nombre y apellido, o solo con el DNI. Antes de
          guardar se muestra una revisión: confirmás los nombres parecidos, completás DNI o fecha de nacimiento a quien
          ya existe y elegís a quién crear.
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
          endpoint="/comidas/bulk"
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

      <ResultadoCarga resultado={resultado} unidad="registro(s) de comida guardado(s)" />
    </main>
  );
}
