import { useEffect, useRef, useState } from "react";
import { Link, NavLink } from "react-router-dom";
import { useAuth } from "./AuthContext";
import useCumpleanos from "./useCumpleanos";

const navItems = [
  { path: "/dashboard", label: "Inicio" },
  { path: "/personas/buscar", label: "Buscar Persona" },
  { path: "/personas/nueva", label: "Nueva Persona" },
  { path: "/personas/carga-masiva", label: "Carga Masiva de Personas" },
  { path: "/signos/registrar", label: "Registrar Signos" },
  { path: "/signos/carga-masiva", label: "Carga Masiva" },
  { path: "/operativo/config", label: "Operativo" },
  { path: "/kits/entregar", label: "Entregar Kit" },
  { path: "/kits/historial", label: "Historial Kits" },
  { path: "/comidas/registrar", label: "Registrar Comida" },
  { path: "/comidas/carga-masiva", label: "Carga Masiva de Comida" },
  { path: "/ppaas/registrar", label: "Registrar PPAA" },
  { path: "/ppaas/carga-masiva", label: "Carga Masiva PPAA" },
];

export default function Navbar() {
  const [open, setOpen] = useState(false);
  const { token, logout, isAdmin } = useAuth();
  const { proximos } = useCumpleanos();
  const headerRef = useRef(null);

  // Publica la altura real de la navbar (cambia según el ancho) para los paneles "sticky".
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

  return (
    <header className="navbar" ref={headerRef}>
      <div className="navbar-brand">
        <Link to="/dashboard" className="brand-link">
          Cruz Roja / Signos Vitales
        </Link>
        <button className="menu-button" onClick={() => setOpen((prev) => !prev)} aria-label="Menú">
          ☰
          {proximos.length > 0 && <span className="nav-badge">🎂 {proximos.length}</span>}
        </button>
      </div>
      <nav className={`navbar-menu ${open ? "open" : ""}`}>
        {navItems.map((item) => (
          <NavLink
            key={item.path}
            to={item.path}
            className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
            onClick={() => setOpen(false)}
          >
            {item.label}
          </NavLink>
        ))}
        {token && (
          <NavLink
            to="/cumpleanos"
            className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
            onClick={() => setOpen(false)}
            title={proximos.length ? `${proximos.length} cumpleaños en los próximos 7 días` : undefined}
          >
            Cumpleaños
            {proximos.length > 0 && <span className="nav-badge">{proximos.length}</span>}
          </NavLink>
        )}
        {isAdmin && (
          <NavLink
            to="/historial"
            className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
            onClick={() => setOpen(false)}
          >
            Historial
          </NavLink>
        )}
        {isAdmin && (
          <NavLink
            to="/conteos"
            className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
            onClick={() => setOpen(false)}
          >
            Conteos
          </NavLink>
        )}
        {isAdmin && (
          <NavLink
            to="/personas/repetidas"
            className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}
            onClick={() => setOpen(false)}
          >
            Repetidas
          </NavLink>
        )}
        {token ? (
          <button className="button button-secondary" onClick={logout}>
            Cerrar sesión
          </button>
        ) : (
          <Link to="/login" className="button button-secondary" onClick={() => setOpen(false)}>
            Ingresar
          </Link>
        )}
      </nav>
    </header>
  );
}
