import cv2
import numpy as np
import asyncio
import threading
import time
import os
import ssl
import customtkinter as ctk
from PIL import Image, ImageTk
from flask import Flask, Response
import pyperclip
from fractions import Fraction

# --- PARCHES DE SEGURIDAD M4 ---
os.environ['TK_SILENCE_DEPRECATION'] = '1'
try: _create_unverified_https_context = ssl._create_unverified_context
except AttributeError: pass
else: ssl._create_default_https_context = _create_unverified_https_context

try:
    import pydantic
    if hasattr(pydantic, 'BaseModel'): pydantic.BaseModel.model_config = {'extra': 'ignore'}
    if hasattr(pydantic, 'ConfigDict'): pydantic.ConfigDict(extra='ignore')
except: pass

import decart
from decart import models
from decart.realtime import RealtimeClient, RealtimeConnectOptions
from decart.types import ModelState, Prompt
from aiortc import VideoStreamTrack
import av

# --- CONFIGURACIÓN XPOTRONICA ---
API_KEY = "xpo_LRGwZaQapPeJhHnSwkWkyyAtICbmIvzPcbIZsuNlwdKJbJgGqpyrXAvfRanOwChX"
SKINS_FOLDER = os.path.expanduser("~/Desktop/XPO_LIVE/skins")

app = Flask(__name__)
GLOBAL_IA_ACTIVE = False
shared_frame = None

# --- MOTOR DE CÁMARA (Anti-Freeze Constante) ---
class HardwareCamera:
    def __init__(self):
        self.cap = cv2.VideoCapture(0) # Inicia en FaceTime M4
        if not self.cap.isOpened(): self.cap = cv2.VideoCapture(1)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.latest_frame = None
        self.running = True
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._update, daemon=True)
        self.thread.start()
    
    def _update(self):
        while self.running:
            if self.cap.isOpened():
                ret, frame = self.cap.read()
                if ret:
                    frame = cv2.flip(frame, 1)
                    with self.lock: self.latest_frame = frame
                else: time.sleep(0.01)
            time.sleep(0.005)
            
    def read(self):
        with self.lock:
            return self.latest_frame.copy() if self.latest_frame is not None else None

    def change_cam(self, index):
        self.cap.release()
        self.cap = cv2.VideoCapture(index)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

global_camera = HardwareCamera()

# --- TRANSMISOR DE VIDEO A LA NUBE ---
class SessionStreamTrack(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self._timestamp = 0

    async def recv(self):
        if not GLOBAL_IA_ACTIVE: return None
        await asyncio.sleep(1/30)
        
        frame = global_camera.read()
        if frame is None:
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        else:
            if frame.shape[1] != 1280: frame = cv2.resize(frame, (1280, 720))
            
        pts = self._timestamp
        self._timestamp += 3000
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        
        video_frame = av.VideoFrame.from_ndarray(frame_rgb, format="rgb24")
        video_frame.pts = pts
        video_frame.time_base = Fraction(1, 90000) 
        return video_frame

class XPOLiveApp:
    def __init__(self, root):
        self.root = root
        self.root.title("XPO LIVE - DELULU HOT-SWAP (M4)")
        self.root.geometry("1400x950")
        self.root.configure(fg_color="#0a0a0a")
        
        self.start_time = 0
        self.total_seconds = 0
        self.skin_buttons = []
        
        # El motor estrella para aislar el personaje
        self.current_model = "lucy_v2v_720p_rt" 
        self.realtime_client = None
        self.connection_lock = False
        self._is_reconnecting = False
        
        self.text_prompt_var = ctk.StringVar(value="Character replacement ONLY. Keep real-world background exactly as it is. Transform subject into a highly detailed futuristic character.")
        
        # --- EL DICCIONARIO DE ALMAS (TUS SKINS A TEXTO) ---
        self.skin_presets = {
            "AVATAR_1": "Character replacement ONLY. Keep background exactly as it is. Transform subject into a pale humanoid with glowing crystal glasses and pink hair. Photorealistic.",
            "AVATAR_2": "Character replacement ONLY. Keep background exactly as it is. Transform subject into a glowing neon blue futuristic skull wearing a dark cloak. Highly detailed.",
            "AVATAR_3": "Character replacement ONLY. Keep background exactly as it is. Transform subject into a beautiful redhead woman wearing a black top. Hyperrealistic."
        }

        self.setup_ui()
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.start_async_loop, daemon=True).start()
        self.update_gui_preview()

    def setup_ui(self):
        self.left_panel = ctk.CTkFrame(self.root, width=350, fg_color="#141414", corner_radius=0)
        self.left_panel.pack(side="left", fill="y", padx=0, pady=0)
        
        ctk.CTkLabel(self.left_panel, text="1. MOTOR IA", font=("Arial", 12, "bold"), text_color="#00ffcc").pack(pady=(20, 5))
        self.model_var = ctk.StringVar(value="lucy_v2v_720p_rt")
        
        self.model_selector = ctk.CTkSegmentedButton(self.left_panel, values=["lucy_v2v_720p_rt", "mirage_v2"], 
                                                     variable=self.model_var, command=self.change_model, selected_color="#ff0055")
        self.model_selector.pack(padx=20, pady=5, fill="x")

        ctk.CTkLabel(self.left_panel, text="2. DESCRIPCIÓN ACTIVA", font=("Arial", 12, "bold"), text_color="#00ffcc").pack(pady=(15, 5))
        
        self.prompt_entry = ctk.CTkEntry(self.left_panel, textvariable=self.text_prompt_var, font=("Arial", 12))
        self.prompt_entry.pack(padx=20, pady=5, fill="x")
        
        self.btn_update_prompt = ctk.CTkButton(self.left_panel, text="FORZAR REINICIO (NUEVO SKIN)", command=self.trigger_hot_swap, fg_color="#ff0055", hover_color="#cc0044", height=30, font=("Arial", 12, "bold"))
        self.btn_update_prompt.pack(padx=20, pady=10, fill="x")

        ctk.CTkLabel(self.left_panel, text="3. SELECTOR DE PERSONAJE", font=("Arial", 12, "bold"), text_color="#00ffcc").pack(pady=(10, 5))
        self.skin_bar = ctk.CTkScrollableFrame(self.left_panel, fg_color="transparent")
        self.skin_bar.pack(fill="both", expand=True, padx=10, pady=5)
        
        self.load_skins_with_previews()

        self.main_frame = ctk.CTkFrame(self.root, fg_color="transparent")
        self.main_frame.pack(side="right", expand=True, fill="both")

        self.label_vid = ctk.CTkLabel(self.main_frame, text="")
        self.label_vid.pack(pady=20)

        self.status_frame = ctk.CTkFrame(self.main_frame, fg_color="#1a1a1a", corner_radius=10)
        self.status_frame.pack(pady=5, padx=20, fill="x")
        
        self.log_label = ctk.CTkLabel(self.status_frame, text="DROP: 0.0s | SESIÓN: 0.0s", font=("Arial", 14, "bold"), text_color="#ff0055")
        self.log_label.pack(pady=5)

        self.url_label = ctk.CTkLabel(self.status_frame, text="URL OBS/WIRECAST: http://127.0.0.1:5001/stream", font=("Arial", 12), text_color="#00f3ff")
        self.url_label.pack(side="left", padx=15, pady=10)

        self.copy_btn = ctk.CTkButton(self.status_frame, text="COPIAR", command=self.copy_url, fg_color="#333333", width=80)
        self.copy_btn.pack(side="left", padx=10)

        self.control_frame = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.control_frame.pack(pady=20)
        
        cams = [f"Cámara {i}" for i in range(5)]
        self.cam_selector = ctk.CTkOptionMenu(self.control_frame, values=cams, command=self.change_camera, width=200)
        self.cam_selector.set("Cámara 0") 
        self.cam_selector.pack(side="left", padx=20)
        
        self.btn_drop = ctk.CTkButton(self.control_frame, text="🚀 GO LIVE", fg_color="#ff0055", 
                                      command=self.toggle_ia, height=50, font=("Arial", 16, "bold"))
        self.btn_drop.pack(side="left", padx=20)

    def load_skins_with_previews(self):
        if not os.path.exists(SKINS_FOLDER): os.makedirs(SKINS_FOLDER)
        for file in os.listdir(SKINS_FOLDER):
            if file.lower().endswith((".jpg", ".png", ".jpeg")):
                path = os.path.join(SKINS_FOLDER, file)
                name = file.split(".")[0].upper()
                try:
                    raw_img = Image.open(path)
                    ctk_img = ctk.CTkImage(light_image=raw_img, dark_image=raw_img, size=(260, 146))
                    btn = ctk.CTkButton(self.skin_bar, text=name, image=ctk_img, compound="top", 
                                        command=lambda n=name, p=path: self.select_skin(n, p), fg_color="#222222", corner_radius=8)
                    btn.pack(pady=10, padx=5, fill="x")
                    self.skin_buttons.append((btn, path))
                except: pass

    def select_skin(self, name, path):
        # 1. Cargamos el texto descriptivo del Skin
        preset_text = self.skin_presets.get(name, f"Character replacement ONLY. Keep background. Transform subject into a highly detailed {name} character.")
        self.text_prompt_var.set(preset_text)
        
        # 2. Resaltamos el botón
        for btn, b_path in self.skin_buttons:
            btn.configure(border_width=3 if b_path == path else 0, border_color="#00ffcc", fg_color="#2d2d2d" if b_path == path else "#222222")
        print(f"🎨 Skin seleccionado: {name}")
        
        # 3. Forzamos un reinicio seguro para que Lucy asimile el nuevo personaje
        self.trigger_hot_swap()

    def trigger_hot_swap(self):
        # El truco para vencer a Lucy: reconectar rápidamente con el nuevo prompt
        if GLOBAL_IA_ACTIVE:
            print("🔄 Iniciando Hot-Swap (Reconectando para asimilar nuevo Skin)...")
            asyncio.run_coroutine_threadsafe(self._safe_reconnect(), self.loop)

    def change_model(self, choice):
        self.current_model = choice
        print(f"🔄 Motor cambiado a: {choice}")
        if GLOBAL_IA_ACTIVE:
            asyncio.run_coroutine_threadsafe(self._safe_reconnect(), self.loop)

    async def _safe_reconnect(self):
        if getattr(self, '_is_reconnecting', False): return
        self._is_reconnecting = True
        
        # Pausamos el stream temporalmente (la pantalla mostrará tu cámara normal 1 segundo)
        global GLOBAL_IA_ACTIVE
        GLOBAL_IA_ACTIVE = False
        self.root.after(0, lambda: self.log_label.configure(text="🔄 CARGANDO NUEVO SKIN...", text_color="#ffff00"))
        
        # Desconectamos limpiamente para evitar el congelamiento
        if self.realtime_client:
            try: await asyncio.wait_for(self.realtime_client.disconnect(), timeout=2.0)
            except: pass
            self.realtime_client = None
            
        await asyncio.sleep(0.5)
        
        # Reconectamos. Ahora Lucy leerá el nuevo texto de la caja
        GLOBAL_IA_ACTIVE = True
        await self.connect_ia()
        self._is_reconnecting = False

    def change_camera(self, choice):
        idx = int(choice.split(" ")[1])
        global_camera.change_cam(idx)

    def toggle_ia(self):
        if self.connection_lock: return
        self.connection_lock = True
        
        global GLOBAL_IA_ACTIVE
        GLOBAL_IA_ACTIVE = not GLOBAL_IA_ACTIVE
        
        if GLOBAL_IA_ACTIVE:
            self.start_time = time.time()
            self.btn_drop.configure(text="🛑 STOP DROP", fg_color="green")
            asyncio.run_coroutine_threadsafe(self.connect_ia(), self.loop)
        else:
            elapsed = time.time() - self.start_time
            self.total_seconds += elapsed
            self.log_label.configure(text=f"DROP: {elapsed:.1f}s | SESIÓN: {self.total_seconds:.1f}s")
            self.btn_drop.configure(text="🚀 GO LIVE", fg_color="#ff0055")
            if self.realtime_client:
                asyncio.run_coroutine_threadsafe(self.realtime_client.disconnect(), self.loop)
                
        self.root.after(1500, lambda: setattr(self, 'connection_lock', False))

    def copy_url(self):
        pyperclip.copy("http://127.0.0.1:5001/stream")
        self.copy_btn.configure(text="¡COPIADO!", fg_color="green")
        self.root.after(2000, lambda: self.copy_btn.configure(text="COPIAR", fg_color="#333333"))

    def start_async_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    async def connect_ia(self):
        client = decart.DecartClient(api_key=API_KEY)
        model = models.realtime(self.current_model) 
        
        # El motor recibe el texto actual de la caja
        txt = self.text_prompt_var.get()
        safe_prompt = Prompt(text=txt)
        init_state = ModelState(prompt=safe_prompt)
        
        try:
            self.realtime_client = await asyncio.wait_for(
                RealtimeClient.connect(
                    base_url=client.base_url,
                    api_key=client.api_key,
                    local_track=SessionStreamTrack(),
                    options=RealtimeConnectOptions(
                        model=model,
                        on_remote_stream=lambda track: asyncio.create_task(self.handle_ia_stream(track)),
                        initial_state=init_state
                    )
                ),
                timeout=15.0
            )
            print(f"✅ Conectado a {self.current_model} con Skin activo")
            self.root.after(0, lambda: self.log_label.configure(text="DROP ACTIVO", text_color="#ff0055"))
        except Exception as e: 
            print(f"⚠️ Error conectando IA: {e}")
            self.root.after(0, self.toggle_ia)

    async def handle_ia_stream(self, track):
        global shared_frame
        while GLOBAL_IA_ACTIVE:
            try:
                frame = await track.recv()
                if frame:
                    img = frame.to_ndarray(format="rgb24")
                    shared_frame = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
            except: break

    def update_gui_preview(self):
        global shared_frame
        # Si la IA está apagada o reconectando, muestra tu cara limpia
        frame_to_show = shared_frame if (GLOBAL_IA_ACTIVE and shared_frame is not None) else global_camera.read()
        
        if frame_to_show is not None:
            img = Image.fromarray(cv2.cvtColor(frame_to_show, cv2.COLOR_BGR2RGB))
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(800, 450))
            self.label_vid.configure(image=ctk_img)
        self.root.after(30, self.update_gui_preview)

# --- SERVIDOR WEB ---
def gen_frames():
    global shared_frame
    while True:
        out_frame = shared_frame if (GLOBAL_IA_ACTIVE and shared_frame is not None) else global_camera.read()
        
        if out_frame is not None:
            frame_web = cv2.resize(out_frame, (1280, 720))
            ret, buffer = cv2.imencode('.jpg', frame_web, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ret:
                yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
        else:
            time.sleep(0.1)
        time.sleep(0.03)

@app.route('/stream')
def video_feed():
    return Response(gen_frames(), mimetype='multipart/x-mixed-replace; boundary=frame')

def run_flask():
    import logging
    logging.getLogger('werkzeug').setLevel(logging.ERROR) 
    app.run(host='0.0.0.0', port=5001, threaded=True, debug=False, use_reloader=False)

if __name__ == "__main__":
    threading.Thread(target=run_flask, daemon=True).start()
    root = ctk.CTk()
    app_gui = XPOLiveApp(root)
    root.mainloop()