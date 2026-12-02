/** Nombres visibles para los tipos de kit guardados en la base ("PPAAS" -> Higiene, "ABRIGO" -> Abrigo). */
export function nombreKit(tipo) {
  if (tipo === "PPAAS") return "Higiene";
  if (tipo === "ABRIGO") return "Abrigo";
  return tipo || "";
}

export function etiquetaKit(tipo) {
  if (tipo === "PPAAS") return "Kit de higiene";
  if (tipo === "ABRIGO") return "Kit de abrigo";
  return `Kit ${tipo}`;
}
