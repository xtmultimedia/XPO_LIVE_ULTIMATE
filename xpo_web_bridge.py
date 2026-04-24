import sys
import time
import threading
import numpy as np
import cv2
from PySide6.QtWidgets import (QApplication, QMainWindow, QVBoxLayout, QHBoxLayout, 
                             QWidget, QLineEdit, QPushButton, QLabel, QFrame)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtCore import QUrl, QTimer, Qt, QSize
from PySide6.QtGui import QImage, QIcon

try:
    import NDIlib as ndi
except ImportError:
    ndi = None

class XPOWebBridge(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("XPO WEB BRIDGE 🚀 (URL to NDI)")
        self.setMinimumSize(1200, 850)
        
        # Configuración NDI
        self.ndi_send = None
        self.video_frame_ndi = None
        self.init_ndi()
        
        # Estado
        self.is_streaming = False
        self.fps = 24
        
        self.setup_ui()
        
        # Timer para captura de frames (El motor del Bridge)
        self.capture_timer = QTimer()
        self.capture_timer.timeout.connect(self.capture_frame)

    def init_ndi(self):
        if ndi is None:
            print("⚠️ NDIlib no encontrado.")
            return
        try:
            if ndi.initialize():
                send_settings = ndi.SendCreate()
                send_settings.ndi_name = "XPO WEB BRIDGE"
                self.ndi_send = ndi.send_create(send_settings)
                if self.ndi_send:
                    self.video_frame_ndi = ndi.VideoFrameV2()
                    self.video_frame_ndi.xres, self.video_frame_ndi.yres = 1280, 720
                    self.video_frame_ndi.FourCC = ndi.FOURCC_VIDEO_TYPE_BGRX
                    print("✅ NDI Output iniciado")
        except Exception as e:
            print(f"⚠️ Error NDI: {e}")

    def setup_ui(self):
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.main_layout = QVBoxLayout(self.central_widget)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)
        
        # Estilo oscuro
        self.setStyleSheet("""
            QMainWindow { background-color: #0e0e10; }
            QWidget { background-color: #0e0e10; color: #e0e0e0; font-family: 'Helvetica'; }
            QLineEdit { 
                background-color: #1a1a1c; 
                border: 1px solid #333; 
                border-radius: 5px; 
                padding: 10px; 
                font-size: 14px;
                color: #00f3ff;
            }
            QPushButton { 
                background-color: #2b2b2b; 
                border-radius: 5px; 
                padding: 10px 20px; 
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton#btn_go { background-color: #ff0055; color: white; }
            QPushButton#btn_stop { background-color: #333; color: #888; }
            QFrame#status_bar { background-color: #18181c; border-top: 1px solid #333; }
        """)

        # Barra Superior (URL)
        self.top_bar = QWidget()
        self.top_layout = QHBoxLayout(self.top_bar)
        self.top_layout.setContentsMargins(15, 15, 15, 15)
        
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Pega aquí la URL de Delulu Stream o cualquier web...")
        self.url_input.setText("https://delulustream.com/control-panel")
        self.top_layout.addWidget(self.url_input)
        
        self.btn_load = QPushButton("CARGAR WEB")
        self.btn_load.clicked.connect(self.load_url)
        self.top_layout.addWidget(self.btn_load)
        
        self.btn_go = QPushButton("🚀 GO NDI")
        self.btn_go.setObjectName("btn_go")
        self.btn_go.clicked.connect(self.toggle_stream)
        self.top_layout.addWidget(self.btn_go)
        
        self.main_layout.addWidget(self.top_bar)

        # Contenedor del Navegador
        self.web_view = QWebEngineView()
        # Habilitar WebRTC y Hardware Acceleration (Importante para M4)
        settings = self.web_view.settings()
        settings.setAttribute(settings.WebAttribute.PluginsEnabled, True)
        settings.setAttribute(settings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(settings.WebAttribute.AllowRunningInsecureContent, True)
        
        self.main_layout.addWidget(self.web_view)

        # Barra Inferior (Status)
        self.status_bar = QFrame()
        self.status_bar.setObjectName("status_bar")
        self.status_bar.setFixedHeight(50)
        self.status_layout = QHBoxLayout(self.status_bar)
        
        self.lbl_status = QLabel("● BRIDGE LISTO")
        self.lbl_status.setStyleSheet("color: #00ff00; font-weight: bold;")
        self.status_layout.addWidget(self.lbl_status)
        
        self.lbl_info = QLabel("Resolución: 1280x720 | NDI: Inactivo")
        self.status_layout.addStretch()
        self.status_layout.addWidget(self.lbl_info)
        
        self.main_layout.addWidget(self.status_bar)

        # Carga inicial
        self.load_url()

    def load_url(self):
        url = self.url_input.text()
        if not url.startswith("http"): url = "https://" + url
        self.web_view.load(QUrl(url))
        print(f"🌐 Cargando: {url}")

    def toggle_stream(self):
        self.is_streaming = not self.is_streaming
        if self.is_streaming:
            self.btn_go.setText("🛑 STOP NDI")
            self.btn_go.setStyleSheet("background-color: #333; color: #ff0055;")
            self.lbl_status.setText("● EMITIENDO NDI")
            self.lbl_status.setStyleSheet("color: #ff0055; font-weight: bold;")
            self.lbl_info.setText("Resolución: 1280x720 | NDI: ACTIVO")
            self.capture_timer.start(1000 // self.fps)
        else:
            self.btn_go.setText("🚀 GO NDI")
            self.btn_go.setStyleSheet("background-color: #ff0055; color: white;")
            self.lbl_status.setText("● BRIDGE LISTO")
            self.lbl_status.setStyleSheet("color: #00ff00; font-weight: bold;")
            self.lbl_info.setText("Resolución: 1280x720 | NDI: Inactivo")
            self.capture_timer.stop()

    def capture_frame(self):
        if not self.is_streaming or self.ndi_send is None:
            return
            
        # Captura el contenido visual del navegador
        # Optimizamos capturando a una resolución fija de 1280x720
        size = QSize(1280, 720)
        image = QImage(size, QImage.Format_ARGB32)
        self.web_view.render(image)
        
        # Convertir QImage a formato que NDI entienda (BGRX)
        ptr = image.bits()
        arr = np.array(ptr).reshape(720, 1280, 4)
        
        # Enviar vía NDI
        try:
            self.video_frame_ndi.data = arr
            ndi.send_send_video_v2(self.ndi_send, self.video_frame_ndi)
        except Exception as e:
            print(f"❌ Error enviando frame: {e}")

    def closeEvent(self, event):
        self.capture_timer.stop()
        if self.ndi_send:
            ndi.send_destroy(self.ndi_send)
            ndi.destroy()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = XPOWebBridge()
    window.show()
    sys.exit(app.exec())
