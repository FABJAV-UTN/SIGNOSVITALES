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
import HelpTip from "./HelpTip";
import SelectorArchivos from "./SelectorArchivos";
import useArchivosExcel from "./useArchivosExcel";

const ALIAS_KITS = {
  fecha: ["fecha", "fecha entrega", "fecha de entrega", "date"],
  tipo: ["tipo", "tipo kit", "tipo de kit", "kit"],
};

function detalleError(err, porDefecto) {
  const detail = err.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((e) => (e.loc ? `${e.loc[e.loc.length - 1]}: ${e.msg}` : e.msg)).join(" — ");
  if (typeof detail === "string") return detail;
  return porDefecto;
}

function descargarPlanillaModelo() {
  const hoja = XLSX.utils.aoa_to_sheet([
    ["Nombre", "Apellido", "DNI", "Fecha de nacimiento", "Fecha", "Tipo"],
    ["Juan", "Pérez", "30123456", "02/01/1980", "04/06/2026", "HIGIENE"],
    ["Ana", "Gómez", "", "", "04/06/2026", "ABRIGO"],
    ["", "", "28999888", "", "04/06/2026", "HIGIENE"],
  ]);
  hoja["!cols"] = [{ wch: 16 }, { wch: 16 }, { wch: 12 }, { wch: 20 }, { wch: 12 }, { wch: 10 }];
  const instrucciones = XLSX.utils.aoa_to_sheet([
    ["Cómo completar esta planilla"],
    [""],
    ...INSTRUCCIONES_PERSONA.map((t, i) => [`${i + 1}. ${t}`]),
    [`${INSTRUCCIONES_PERSONA.length + 1}. Fecha: el día en que se entregó el kit (AAAA-MM-DD o DD/MM/AAAA).`],
    [`${INSTRUCCIONES_PERSONA.length + 2}. Tipo: HIGIENE o ABRIGO.`],
    [`${INSTRUCCIONES_PERSONA.length + 3}. Una fila = un kit entregado. La misma persona puede aparecer en varias filas.`],
  ]);
  instrucciones["!cols"] = [{ wch: 110 }];
  const libro = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(libro, hoja, "Kits");
  XLSX.utils.book_append_sheet(libro, instrucciones, "Instrucciones");
  XLSX.writeFile(libro, "Planilla_carga_masiva_kits.xlsx");
}

/** Filas de un Excel de kits (cada archivo con sus propias columnas). */
function procesarPlanilla(rawRows, { date1904 }) {
  const filteredRows = filasConDatos(rawRows);
  const encabezados = Object.keys(rawRows[0]);
  verificarTipoPlanilla(encabezados, "kits");
  const keyMap = mapearColumnas(encabezados, ALIAS_KITS);
  verificarColumnas(keyMap, encabezados, ["fecha", "tipo"]);
  return filteredRows.map((rawRow, i) => ({
    fila: numeroFila(rawRow, i),
    ...leerPersona(rawRow, keyMap, { date1904 }),
    fecha: formatExcelDate(rawRow[keyMap.fecha], { date1904 }),
    tipo: rawRow[keyMap.tipo]?.toString().trim(),
  }));
}

export default function CargaMasivaKits() {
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
      const response = await api.post("/kits/bulk/preview", data);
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
          <div className="heading-with-help">
            <h1>Carga masiva de kits</h1>
            <HelpTip
              label="Requisitos de la planilla de kits"
              text="Una fila por kit. Fecha y tipo (HIGIENE o ABRIGO) obligatorios. Identificación: nombre y apellido o DNI; nacimiento opcional. Revisá las sugerencias antes de confirmar."
            />
          </div>
          <Link to="/kits/entregar" className="button button-outline button-small">
            Entrega individual
          </Link>
        </div>
        <p className="text-muted">Subí archivos Excel (.xls/.xlsx); revisarás las filas antes de guardar.</p>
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
          endpoint="/kits/bulk"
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

      <ResultadoCarga resultado={resultado} unidad="entrega(s) de kits guardada(s)" />
    </main>
  );
}
