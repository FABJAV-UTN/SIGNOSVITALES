import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { AuthProvider, useAuth } from "./components/AuthContext";
import Navbar from "./components/Navbar";
import Login from "./components/Login";
import Dashboard from "./components/Dashboard";
import RegistrarPersona from "./components/RegistrarPersona";
import BuscarPersona from "./components/BuscarPersona";
import RegistrarSignos from "./components/RegistrarSignos";
import ConfigurarOperativo from "./components/ConfigurarOperativo";
import EntregarKit from "./components/EntregarKit";
import HistorialKits from "./components/HistorialKits";
import Historial from "./components/Historial";
import CargaMasivaSignos from "./components/CargaMasivaSignos";
import CargaMasivaPersonas from "./components/CargaMasivaPersonas";
import CargaMasivaKits from "./components/CargaMasivaKits";
import RegistrarComida from "./components/RegistrarComida";
import CargaMasivaComida from "./components/CargaMasivaComida";
import RegistrarPPAA from "./components/RegistrarPPAA";
import CargaMasivaPPAA from "./components/CargaMasivaPPAA";
import ConteosMensuales from "./components/ConteosMensuales";
import Cumpleanos from "./components/Cumpleanos";
import PersonasRepetidas from "./components/PersonasRepetidas";
import ExportarPdf from "./components/ExportarPdf";
import "./App.css";

function ProtectedRoute({ children }) {
  const { token, loading } = useAuth();
  if (loading) return <div className="page-shell">Cargando sesión...</div>;
  return token ? children : <Navigate to="/login" replace />;
}

function AdminRoute({ children }) {
  const { isAdmin, loading } = useAuth();
  if (loading) return <div className="page-shell">Cargando sesión...</div>;
  return isAdmin ? children : <Navigate to="/dashboard" replace />;
}

function AppRoutes() {
  return (
    <BrowserRouter>
      <Navbar />
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route
          path="/dashboard"
          element={
            <ProtectedRoute>
              <Dashboard />
            </ProtectedRoute>
          }
        />
        <Route
          path="/personas/nueva"
          element={
            <ProtectedRoute>
              <RegistrarPersona />
            </ProtectedRoute>
          }
        />
        <Route
          path="/personas/buscar"
          element={
            <ProtectedRoute>
              <BuscarPersona />
            </ProtectedRoute>
          }
        />
        <Route
          path="/signos/registrar"
          element={
            <ProtectedRoute>
              <RegistrarSignos />
            </ProtectedRoute>
          }
        />
        <Route
          path="/personas/carga-masiva"
          element={
            <ProtectedRoute>
              <CargaMasivaPersonas />
            </ProtectedRoute>
          }
        />
        <Route
          path="/signos/carga-masiva"
          element={
            <ProtectedRoute>
              <CargaMasivaSignos />
            </ProtectedRoute>
          }
        />
        <Route
          path="/operativo/config"
          element={
            <ProtectedRoute>
              <ConfigurarOperativo />
            </ProtectedRoute>
          }
        />
        <Route
          path="/kits/entregar"
          element={
            <ProtectedRoute>
              <EntregarKit />
            </ProtectedRoute>
          }
        />
        <Route
          path="/kits/carga-masiva"
          element={
            <ProtectedRoute>
              <CargaMasivaKits />
            </ProtectedRoute>
          }
        />
        <Route
          path="/comidas/registrar"
          element={
            <ProtectedRoute>
              <RegistrarComida />
            </ProtectedRoute>
          }
        />
        <Route
          path="/comidas/carga-masiva"
          element={
            <ProtectedRoute>
              <CargaMasivaComida />
            </ProtectedRoute>
          }
        />
        <Route
          path="/ppaas/registrar"
          element={
            <ProtectedRoute>
              <RegistrarPPAA />
            </ProtectedRoute>
          }
        />
        <Route
          path="/ppaas/carga-masiva"
          element={
            <ProtectedRoute>
              <CargaMasivaPPAA />
            </ProtectedRoute>
          }
        />
        <Route
          path="/cumpleanos"
          element={
            <ProtectedRoute>
              <Cumpleanos />
            </ProtectedRoute>
          }
        />
        <Route
          path="/kits/historial"
          element={
            <ProtectedRoute>
              <HistorialKits />
            </ProtectedRoute>
          }
        />
        <Route
          path="/historial"
          element={
            <ProtectedRoute>
              <AdminRoute>
                <Historial />
              </AdminRoute>
            </ProtectedRoute>
          }
        />
        <Route
          path="/conteos"
          element={
            <ProtectedRoute>
              <AdminRoute>
                <ConteosMensuales />
              </AdminRoute>
            </ProtectedRoute>
          }
        />
        <Route
          path="/personas/repetidas"
          element={
            <ProtectedRoute>
              <AdminRoute>
                <PersonasRepetidas />
              </AdminRoute>
            </ProtectedRoute>
          }
        />
        <Route
          path="/reportes/pdf"
          element={
            <ProtectedRoute>
              <AdminRoute>
                <ExportarPdf />
              </AdminRoute>
            </ProtectedRoute>
          }
        />
        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  );
}

export default App;
