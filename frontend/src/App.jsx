import { lazy, Suspense, useCallback, useEffect, useState } from 'react'
import './App.css'
import DatasetUpload from "./components/DatasetUpload";
import DatasetList from "./components/DatasetList";
import DashboardList from './components/DashboardList';

import Login from './components/Login';
import { BRANDING } from "./config/branding";
import { AuthProvider } from './context/AuthContext';
import { useAuth } from './context/useAuth';
import api from "./services/api";

const DatasetProfile = lazy(() => import("./components/DatasetProfile"));
const Dashboard = lazy(() => import("./components/Dashboard"));
const DataPreparation = lazy(() => import("./components/DataPreparation"));
const MeasureBuilder = lazy(() => import("./components/MeasureBuilder"));
const ReportBuilder = lazy(() => import("./components/ReportBuilder"));

function MainApp() {
  const { user, logout } = useAuth();
  const [datasetId, setDatasetId] = useState(null);
  const [datasets, setDatasets] = useState([]);
  const [datasetsLoading, setDatasetsLoading] = useState(false);
  const [datasetsError, setDatasetsError] = useState("");
  const [currentView, setCurrentView] = useState("data"); // 'data', 'prep', 'modeling', 'dashboard', 'analytics'
  const [selectedDashboard, setSelectedDashboard] = useState(null);
  const [openDashboardWizard, setOpenDashboardWizard] = useState(false);
  const [wizardDatasetId, setWizardDatasetId] = useState(null);

  const refreshDatasets = useCallback(async () => {
    setDatasetsLoading(true);
    setDatasetsError("");
    try {
      const response = await api.get("/datasets/");
      setDatasets(Array.isArray(response.data) ? response.data : []);
    } catch (error) {
      setDatasetsError(error.response?.data?.detail || "Your authorized datasets could not be loaded.");
    } finally {
      setDatasetsLoading(false);
    }
  }, []);

  useEffect(() => { if (user?.id) void refreshDatasets(); }, [user?.id, refreshDatasets]);

  const handleUploadSuccess = (id) => {
    void refreshDatasets();
    setSelectedDashboard(null);
    setDatasetId(id);
    setCurrentView("data");
    setOpenDashboardWizard(false);
  };

  const handleDashboardSelect = (dashboardId, dashboardData) => {
    setSelectedDashboard(dashboardData);
    setDatasetId(dashboardData.dataset_id); // If dashboard has a dataset
    setCurrentView("dashboard");
    setOpenDashboardWizard(false);
  };

  const handleDatasetChange = (id) => {
    setSelectedDashboard(null);
    setDatasetId(id || null);
    setCurrentView("data");
  };

  const startGuidedDashboard = () => {
    setWizardDatasetId(datasetId);
    setSelectedDashboard(null);
    setDatasetId(null);
    setCurrentView("data");
    setOpenDashboardWizard(true);
  };

  const selectedDatasetName = datasets.find(item => item.id === datasetId)?.name || "";

  // If not logged in, show Login screen
  if (!user) {
    return <Login />;
  }

  // Modern BI Layout
  return (
    <div className="app-container" style={{ "--color-tertiary-blue": BRANDING.primaryColor, "--color-primary-amber": BRANDING.accentColor }}>
      {/* Top Header */}
      <header className="app-header" style={{ justifyContent: 'space-between' }}>
        <div style={{ display: 'flex', alignItems: 'center' }}>
          {BRANDING.logoUrl ? <img src={BRANDING.logoUrl} alt={`${BRANDING.companyName} logo`} className="header-logo" /> : <span className="brand-monogram" aria-hidden="true">{BRANDING.companyName.slice(0, 2).toUpperCase()}</span>}
          <h1 className="header-title">{BRANDING.applicationName}</h1>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--spacing-lg)' }}>
          <label className="app-dataset-picker">Selected dataset
            <select aria-label="Selected dataset" value={datasetId || ""} onChange={event => handleDatasetChange(event.target.value)} disabled={datasetsLoading}>
              <option value="">Choose a dataset</option>
              {datasets.map(dataset => <option key={dataset.id} value={dataset.id}>{dataset.name}</option>)}
            </select>
          </label>
          {datasetsError && <button className="app-dataset-retry" onClick={refreshDatasets} title={datasetsError}>Retry datasets</button>}
          <span style={{ color: 'var(--color-text-muted)', fontSize: '0.9rem' }}>Welcome, <strong>{user.username || user.email}</strong></span>
          <button onClick={() => setCurrentView("reports")} className="btn btn-secondary" style={{ padding: '0.4rem 0.8rem', fontSize: '0.85rem' }}>Reports</button>
          <button onClick={logout} className="btn btn-secondary" style={{ padding: '0.4rem 0.8rem', fontSize: '0.85rem' }}>Logout</button>
        </div>
      </header>

      {/* Main Container */}
      <div className="app-body">
        {/* Sidebar Navigation - Left Rail */}
        {(datasetId || currentView === "reports") && (
          <nav className="app-sidebar">
            <div className="nav-section">
              <NavButton
                active={false}
                onClick={() => { setDatasetId(null); setSelectedDashboard(null); setCurrentView("data"); }}
                icon="🏠"
                label="Home"
              />
              <div style={{ margin: 'var(--spacing-md) 0', borderBottom: '1px solid rgba(255,255,255,0.1)' }}></div>
              <NavButton
                active={currentView === "dashboard"}
                onClick={() => setCurrentView("dashboard")}
                icon="📊"
                label="Report View"
              />
              <NavButton active={currentView === "reports"} onClick={() => setCurrentView("reports")} icon="📄" label="Reports" />
              <NavButton
                active={currentView === "data"}
                onClick={() => setCurrentView("data")}
                icon="🔢"
                label="Data View"
              />

              <div style={{ margin: 'var(--spacing-md) 0', borderBottom: '1px solid rgba(255,255,255,0.1)' }}></div>
              <NavButton
                active={currentView === "prep"}
                onClick={() => setCurrentView("prep")}
                icon="🛠️"
                label="Prepare Data"
              />
              <NavButton
                active={currentView === "modeling"}
                onClick={() => setCurrentView("modeling")}
                icon="📐"
                label="Data Modeling"
              />
            </div>
          </nav>
        )}

        {/* Content Area */}
        <main className="main-content">
          <div className="page-container">
            {currentView === "reports" ? (
              <Suspense fallback={<div className="card" style={{ padding: "2rem", textAlign: "center" }}>Loading report workspace…</div>}><ReportBuilder initialDashboardId={selectedDashboard?.id} initialDatasetId={datasetId} /></Suspense>
            ) : !datasetId ? (
              <div className="welcome-section">
                <div className="card" style={{ maxWidth: '900px', margin: '0 auto', textAlign: 'center', padding: '4rem var(--spacing-lg)' }}>
                  <h1 style={{ fontSize: '2.5rem', color: 'var(--color-secondary-maroon)', marginBottom: 'var(--spacing-md)' }}>{BRANDING.companyName}</h1>
                  <p style={{ color: 'var(--color-text-muted)', fontSize: '1.15rem', marginBottom: '3rem', maxWidth: '600px', margin: '0 auto 3rem' }}>
                    Explore your data, understand its quality, and build business dashboards from the datasets your team uploads.
                  </p>

                  <div style={{ textAlign: 'left', marginBottom: 'var(--spacing-xl)' }}>
                    <DatasetUpload onUploadSuccess={handleUploadSuccess} />
                  </div>

                  <div style={{ textAlign: 'left', borderTop: '1px solid var(--color-border-light)', paddingTop: 'var(--spacing-xl)' }}>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 'var(--spacing-xl)' }}>
                      <div>
                        <h3 style={{ marginBottom: 'var(--spacing-lg)', display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)' }}>
                          <span>📄</span> Your Datasets
                        </h3>
                        <DatasetList onSelect={handleUploadSuccess} onChanged={refreshDatasets} />
                      </div>
                      <div>
                        <h3 style={{ marginBottom: 'var(--spacing-lg)', display: 'flex', alignItems: 'center', gap: 'var(--spacing-sm)' }}>
                          <span>📂</span> Your Dashboards
                        </h3>
                        <DashboardList onSelect={handleDashboardSelect} openCreate={openDashboardWizard} preferredDatasetId={wizardDatasetId} onCreateHandled={() => setOpenDashboardWizard(false)} />
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <>
                <Suspense fallback={<div className="card" style={{ padding: "2rem", textAlign: "center" }}>Loading workspace…</div>}>
                {currentView === "data" && (
                  <div className="fade-in">
                    <DatasetProfile datasetId={datasetId} />
                  </div>
                )}

                {currentView === "dashboard" && (
                  <div className="fade-in">
                    <Dashboard key={`${datasetId}-${selectedDashboard?.id || "new"}`} datasetId={datasetId} datasetName={selectedDatasetName} initialData={selectedDashboard} onStartGuided={startGuidedDashboard} onCreateReport={() => setCurrentView("reports")} />
                  </div>
                )}



                {currentView === "prep" && (
                  <div className="fade-in">
                    <DataPreparation datasetId={datasetId} datasetName={selectedDatasetName} />
                  </div>
                )}

                {currentView === "modeling" && (
                  <div className="fade-in">
                    <MeasureBuilder datasetId={datasetId} datasetName={selectedDatasetName} />
                  </div>
                )}
                </Suspense>
              </>
            )}
          </div>
        </main>
      </div>
    </div>
  )
}

function NavButton({ active, onClick, icon, label }) {
  return (
    <button
      className={`nav-button ${active ? 'active' : ''}`}
      onClick={onClick}
      title={label}
    >
      <span className="nav-icon">{icon}</span>
      <span className="nav-label">{label}</span>
    </button>
  )
}

function App() {
  return (
    <AuthProvider>
      <MainApp />
    </AuthProvider>
  );
}

export default App
