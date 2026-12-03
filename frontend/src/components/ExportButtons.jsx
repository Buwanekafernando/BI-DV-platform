import api from "../services/api";
import { exportAsImage } from "../utils/exportImage";

function ExportButtons({ dashboardId }) {
  const exportPDF = async () => {
    try {
      const response = await api.get(`/export/dashboard/${dashboardId}/pdf`, { responseType: "blob" });
      const url = URL.createObjectURL(response.data);
      const link = document.createElement("a");
      link.href = url;
      link.download = `dashboard-${dashboardId}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      window.alert(error.response?.data?.detail || "Dashboard PDF export failed. Open the Reports workspace for details.");
    }
  };

  return (
    <div style={{ display: 'flex', gap: '10px' }}>
      <button onClick={exportPDF} className="btn btn-secondary">📄 Export PDF</button>
      <button onClick={() => exportAsImage("dashboard-canvas")} className="btn btn-secondary">
        🖼 Export Image
      </button>
    </div>
  );
}

export default ExportButtons;
