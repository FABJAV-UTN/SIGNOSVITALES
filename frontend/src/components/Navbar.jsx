import { useEffect, useRef, useState } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { useAuth } from "./AuthContext";
import useCumpleanos from "./useCumpleanos";

const grupos = [
  {
    label: "Personas",
    items: [
      { path: "/personas/buscar", label: "Buscar persona" },
      { path: "/personas/nueva", label: "Registrar persona" },
    ],
  },
  {
    label: "Atención",
    items: [
      { path: "/signos/registrar", label: "Registrar signos" },
      { path: "/kits/entregar", label: "Entregar kit" },
      { path: "/comidas/registrar", label: "Registrar comida" },
      { path: "/ppaas/registrar", label: "Registrar PPAA" },
    ],
  },
  {
    label: "Cargas",
    items: [
      { path: "/personas/carga-masiva", label: "Personas" },
      { path: "/signos/carga-masiva", label: "Signos" },
      { path: "/kits/carga-masiva", label: "Kits" },
      { path: "/comidas/carga-masiva", label: "Comida" },
      { path: "/ppaas/carga-masiva", label: "PPAA" },
    ],
  },
  {
    label: "Operativo",
    items: [{ path: "/operativo/config", label: "Configurar operativo" }],
  },
  {
    label: "Historial",
    items: [
      { path: "/kits/historial", label: "Historial de kits" },
      { path: "/historial", label: "Historial administrativo", admin: true },
    ],
  },
  {
    label: "Administración",
    items: [
      { path: "/personas/repetidas", label: "Personas repetidas", admin: true },
      { path: "/reportes/pdf", label: "Exportar PDF", admin: true },
    ],
  },
];

function enlaceClass({ isActive }) {
  return isActive ? "nav-link active" : "nav-link";
}

export default function Navbar() {
  const [open, setOpen] = useState(false);
  const [openGrupo, setOpenGrupo] = useState(null);
  const { token, logout, isAdmin } = useAuth();
  const { pathname } = useLocation();
  const { proximos } = useCumpleanos();
  const headerRef = useRef(null);

  useEffect(() => {
    const el = headerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const actualizar = () =>
      document.documentElement.style.setProperty("--navbar-height", `${el.getBoundingClientRect().height}px`);
    actualizar();
    const observer = new ResizeObserver(actualizar);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!openGrupo) return undefined;
    const alClickFuera = (event) => {
      if (headerRef.current && !headerRef.current.contains(event.target)) {
        setOpenGrupo(null);
      }
    };
    const alEscape = (event) => {
      if (event.key === "Escape") setOpenGrupo(null);
    };
    document.addEventListener("pointerdown", alClickFuera);
    document.addEventListener("keydown", alEscape);
    return () => {
      document.removeEventListener("pointerdown", alClickFuera);
      document.removeEventListener("keydown", alEscape);
    };
  }, [openGrupo]);

  const cerrarMenu = () => {
    setOpen(false);
    setOpenGrupo(null);
  };

  const toggleGrupo = (event, label) => {
    event.preventDefault();
    setOpenGrupo((prev) => (prev === label ? null : label));
  };

  return (
    <header className="navbar" ref={headerRef}>
      <div className="navbar-brand">
        <Link to="/dashboard" className="brand-link" onClick={cerrarMenu}>
          Cruz Roja / Signos Vitales
        </Link>
        <button
          type="button"
          className="menu-button"
          onClick={() => setOpen((prev) => !prev)}
          aria-label={open ? "Cerrar menú" : "Abrir menú"}
          aria-expanded={open}
          aria-controls="navbar-principal"
        >
          <span aria-hidden="true">{open ? "×" : "☰"}</span>
          {proximos.length > 0 && <span className="nav-badge">🎂 {proximos.length}</span>}
        </button>
      </div>
      <nav
        id="navbar-principal"
        aria-label="Navegación principal"
        className={`navbar-menu ${open ? "open" : ""}`}
      >
        <NavLink to="/dashboard" className={enlaceClass} onClick={cerrarMenu}>
          Inicio
        </NavLink>
        {grupos.map((grupo) => {
          const items = grupo.items.filter((item) => !item.admin || isAdmin);
          if (items.length === 0) return null;
          const activo = items.some((item) => item.path === pathname);
          return (
            <details
              key={grupo.label}
              className={`navbar-group ${activo ? "is-active" : ""}`}
              open={openGrupo === grupo.label}
            >
              <summary className="navbar-group-label" onClick={(e) => toggleGrupo(e, grupo.label)}>
                {grupo.label}
                <span aria-hidden="true">▾</span>
              </summary>
              <div className="navbar-submenu">
                {items.map((item) => (
                  <NavLink key={item.path} to={item.path} className={enlaceClass} onClick={cerrarMenu}>
                    {item.label}
                  </NavLink>
                ))}
              </div>
            </details>
          );
        })}
        {token && (
          <NavLink to="/cumpleanos" className={enlaceClass} onClick={cerrarMenu}>
            Cumpleaños
            {proximos.length > 0 && <span className="nav-badge">{proximos.length}</span>}
          </NavLink>
        )}
        {token ? (
          <button type="button" className="button button-secondary" onClick={logout}>
            Cerrar sesión
          </button>
        ) : (
          <Link to="/login" className="button button-secondary" onClick={cerrarMenu}>
            Ingresar
          </Link>
        )}
      </nav>
    </header>
  );
}
