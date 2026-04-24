import cv2
import numpy as np
import asyncio
import threading
import time
import os
import ssl
import sys
import gc
import random
import customtkinter as ctk
from PIL import Image, ImageTk
from flask import Flask, Response
import pyperclip
from fractions import Fraction
import requests
from datetime import datetime

# --- ASSETS AND CONFIG ---
BASE_PATH = os.path.dirname(os.path.abspath(__file__))
SKINS_FOLDER = os.path.join(BASE_PATH, "skins")
API_KEY = "xpo_LRGwZaQapPeJhHnSwkWkyyAtICbmIvzPcbIZsuNlwdKJbJgGqpyrXAvfRanOwChX"
NDI_SOURCE_NAME = "XPO LIVE ULTIMATE"

# --- SECURITY & COMPATIBILITY PATCHES (M4/MacOS) ---
os.environ['TK_SILENCE_DEPRECATION'] = '1'
try:
    _create_unverified_https_context = ssl._create_unverified_context
except AttributeError: pass
else: ssl._create_default_https_context = _create_unverified_https_context

try:
    import pydantic
    if hasattr(pydantic, 'BaseModel'): pydantic.BaseModel.model_config = {'extra': 'ignore'}
    if hasattr(pydantic, 'ConfigDict'): pydantic.ConfigDict(extra='ignore')
except: pass

# --- EXTERNAL LIBRARIES ---
try:
    import NDIlib as ndi
    import decart
    from decart import models
    from decart.realtime import RealtimeClient, RealtimeConnectOptions
    from decart.types import ModelState, Prompt
    from aiortc import VideoStreamTrack
    import av
    from pythonosc import osc_server, dispatcher, udp_client
except ImportError as e:
    print(f"❌ Error: {e}. Asegúrate de instalar dependencias.")

# --- SHARED STATE ---
GLOBAL_IA_ACTIVE = False
shared_frame = None

# --- ENGINE: HARDWARE CAMERA ---
class HardwareCamera:
    def __init__(self):
        self.cap = cv2.VideoCapture(0)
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

# --- ENGINE: VIDEO STREAM TRACK ---
class SessionStreamTrack(VideoStreamTrack):
    def __init__(self, w=1280, h=720):
        super().__init__()
        self.w = w
        self.h = h
        self._timestamp = 0

    async def recv(self):
        if not GLOBAL_IA_ACTIVE: return None
        await asyncio.sleep(1/30)
        
        frame = global_camera.read()
        if frame is None:
            frame = np.zeros((self.h, self.w, 3), dtype=np.uint8)
        else:
            if frame.shape[1] != self.w: frame = cv2.resize(frame, (self.w, self.h))
            
        pts = self._timestamp
        self._timestamp += 3000
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        
        video_frame = av.VideoFrame.from_ndarray(frame_rgb, format="rgb24")
        video_frame.pts = pts
        video_frame.time_base = Fraction(1, 90000) 
        return video_frame

# --- APP: XPO LIVE ULTIMATE ---
class XPOLiveUltimate:
    def __init__(self, root):
        self.root = root
        self.root.title("XPO LIVE ULTIMATE v1.0 (M4 Pro)")
        self.root.geometry("1450x950")
        self.root.configure(fg_color="#080808")
        
        # Logic State
        self.current_model = "lucy_v2v_720p_rt"
        self.realtime_client = None
        self._is_reconnecting = False
        self.connection_lock = False
        self.frames_processed = 0
        self.last_frame_time = time.time()
        
        # NDI Setup
        self.ndi_send = None
        self.init_ndi()
        
        # OSC Setup (Resolume / Controller)
        self.osc_client = udp_client.SimpleUDPClient("127.0.0.1", 7000) # Resolume default
        
        # Prompts & Skins
        self.prompt_var = ctk.StringVar(value="Transform subject into a highly detailed futuristic character. Keep background.")
        self.skin_presets = {
            "AVATAR_1": "Character replacement ONLY. Transform subject into a pale humanoid with glowing crystal glasses and pink hair.",
            "AVATAR_2": "Character replacement ONLY. Transform subject into a glowing neon blue futuristic skull wearing a dark cloak.",
            "AVATAR_3": "Character replacement ONLY. Transform subject into a beautiful redhead woman wearing a black top."
        }
        
        self.setup_ui()
        
        # Async Loop for Decart/OSC
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.start_async_loop, daemon=True).start()
        
        # Watchdogs & Previews
        self.update_gui_preview()
        self.root.after(2000, self.watchdog_check)

    def init_ndi(self):
        try:
            if ndi.initialize():
                send_settings = ndi.SendCreate()
                send_settings.ndi_name = NDI_SOURCE_NAME
                self.ndi_send = ndi.send_create(send_settings)
                if self.ndi_send:
                    self.video_frame_ndi = ndi.VideoFrameV2()
                    self.video_frame_ndi.xres, self.video_frame_ndi.yres = 1280, 720
                    self.video_frame_ndi.FourCC = ndi.FOURCC_VIDEO_TYPE_BGRX
                    print("✅ NDI Output iniciado con éxito")
        except Exception as e: print(f"⚠️ Error NDI: {e}")

    def setup_ui(self):
        # Left Panel (Controls)
        self.left_panel = ctk.CTkFrame(self.root, width=380, fg_color="#111111", corner_radius=0)
        self.left_panel.pack(side="left", fill="y")
        
        ctk.CTkLabel(self.left_panel, text="XPO LIVE ULTIMATE", font=("Orbitron", 22, "bold"), text_color="#00ffcc").pack(pady=25)
        
        # Model Selection
        ctk.CTkLabel(self.left_panel, text="MOTOR IA", font=("Arial", 12, "bold"), text_color="#888").pack(pady=(10, 5))
        self.model_selector = ctk.CTkSegmentedButton(self.left_panel, values=["lucy_v2v_720p_rt", "mirage_v2"], 
                                                      command=self.change_model, selected_color="#ff0055")
        self.model_selector.set("lucy_v2v_720p_rt")
        self.model_selector.pack(padx=20, pady=5, fill="x")

        # Prompt Studio
        ctk.CTkLabel(self.left_panel, text="PROMPT STUDIO", font=("Arial", 12, "bold"), text_color="#888").pack(pady=(15, 5))
        self.prompt_entry = ctk.CTkTextbox(self.left_panel, height=80, font=("Arial", 13))
        self.prompt_entry.insert("1.0", self.prompt_var.get())
        self.prompt_entry.pack(padx=20, pady=5, fill="x")
        
        self.btn_update = ctk.CTkButton(self.left_panel, text="ACTUALIZAR PROMPT", command=self.update_prompt_live, 
                                        fg_color="#333", hover_color="#444")
        self.btn_update.pack(padx=20, pady=5, fill="x")

        # Skins Grid
        ctk.CTkLabel(self.left_panel, text="BIBLIOTECA DE SKINS", font=("Arial", 12, "bold"), text_color="#888").pack(pady=(15, 5))
        self.skin_bar = ctk.CTkScrollableFrame(self.left_panel, fg_color="transparent", height=400)
        self.skin_bar.pack(fill="both", expand=True, padx=15, pady=5)
        self.load_skins()

        # Status Bar
        self.status_panel = ctk.CTkFrame(self.left_panel, fg_color="#1a1a1a", height=100)
        self.status_panel.pack(side="bottom", fill="x", padx=10, pady=10)
        self.log_label = ctk.CTkLabel(self.status_panel, text="SISTEMA LISTO", font=("Arial", 12, "bold"), text_color="#00ff00")
        self.log_label.pack(pady=10)

        # Right Panel (Video)
        self.main_frame = ctk.CTkFrame(self.root, fg_color="transparent")
        self.main_frame.pack(side="right", expand=True, fill="both")

        self.label_vid = ctk.CTkLabel(self.main_frame, text="")
        self.label_vid.pack(pady=20, expand=True)

        self.bottom_ctrl = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.bottom_ctrl.pack(side="bottom", fill="x", pady=30)
        
        self.btn_drop = ctk.CTkButton(self.bottom_ctrl, text="🚀 GO LIVE (NDI + AI)", fg_color="#ff0055", 
                                      command=self.toggle_ia, height=60, font=("Arial", 20, "bold"), corner_radius=10)
        self.btn_drop.pack(padx=100, fill="x")

    def load_skins(self):
        if not os.path.exists(SKINS_FOLDER): os.makedirs(SKINS_FOLDER)
        for file in os.listdir(SKINS_FOLDER):
            if file.lower().endswith((".jpg", ".png", ".jpeg")):
                path = os.path.join(SKINS_FOLDER, file)
                name = file.split(".")[0].upper()
                try:
                    raw_img = Image.open(path)
                    ctk_img = ctk.CTkImage(light_image=raw_img, dark_image=raw_img, size=(300, 168))
                    btn = ctk.CTkButton(self.skin_bar, text=name, image=ctk_img, compound="top", 
                                        command=lambda n=name: self.select_skin(n), fg_color="#1a1a1a", hover_color="#222")
                    btn.pack(pady=8, padx=5, fill="x")
                except: pass

    def select_skin(self, name):
        preset = self.skin_presets.get(name, f"Transform subject into {name} character.")
        self.prompt_entry.delete("1.0", "end")
        self.prompt_entry.insert("1.0", preset)
        self.log(f"🎨 Skin: {name}")
        if GLOBAL_IA_ACTIVE: self.trigger_hot_swap()

    def log(self, msg, color="#fff"):
        self.log_label.configure(text=msg.upper(), text_color=color)

    def trigger_hot_swap(self):
        asyncio.run_coroutine_threadsafe(self._safe_reconnect(), self.loop)

    async def _safe_reconnect(self):
        if self._is_reconnecting: return
        self._is_reconnecting = True
        global GLOBAL_IA_ACTIVE
        GLOBAL_IA_ACTIVE = False
        self.log("🔄 HOT-SWAP RECONECTANDO...", "#ffff00")
        
        if self.realtime_client:
            try: await asyncio.wait_for(self.realtime_client.disconnect(), timeout=1.0)
            except: pass
            self.realtime_client = None
            
        await asyncio.sleep(0.3)
        GLOBAL_IA_ACTIVE = True
        await self.connect_ia()
        self._is_reconnecting = False

    def change_model(self, choice):
        self.current_model = choice
        if GLOBAL_IA_ACTIVE: self.trigger_hot_swap()

    def update_prompt_live(self):
        new_txt = self.prompt_entry.get("1.0", "end-1c")
        if GLOBAL_IA_ACTIVE and self.realtime_client:
            asyncio.run_coroutine_threadsafe(self.realtime_client.set_prompt(new_txt), self.loop)
            self.log("⚡ PROMPT ACTUALIZADO", "#00ffcc")

    def toggle_ia(self):
        if self.connection_lock: return
        self.connection_lock = True
        
        global GLOBAL_IA_ACTIVE
        GLOBAL_IA_ACTIVE = not GLOBAL_IA_ACTIVE
        
        if GLOBAL_IA_ACTIVE:
            self.btn_drop.configure(text="🛑 STOP SESSION", fg_color="green")
            asyncio.run_coroutine_threadsafe(self.connect_ia(), self.loop)
        else:
            self.btn_drop.configure(text="🚀 GO LIVE (NDI + AI)", fg_color="#ff0055")
            self.log("SISTEMA LISTO", "#00ff00")
            if self.realtime_client:
                asyncio.run_coroutine_threadsafe(self.realtime_client.disconnect(), self.loop)
        
        self.root.after(1500, lambda: setattr(self, 'connection_lock', False))

    async def connect_ia(self):
        client = decart.DecartClient(api_key=API_KEY)
        model = models.realtime(self.current_model) 
        txt = self.prompt_entry.get("1.0", "end-1c")
        
        try:
            self.realtime_client = await asyncio.wait_for(
                RealtimeClient.connect(
                    base_url=client.base_url,
                    api_key=client.api_key,
                    local_track=SessionStreamTrack(),
                    options=RealtimeConnectOptions(
                        model=model,
                        on_remote_stream=lambda track: asyncio.create_task(self.handle_ia_stream(track)),
                        initial_state=ModelState(prompt=Prompt(text=txt))
                    )
                ),
                timeout=15.0
            )
            self.log("✅ EN VIVO (NDI ACTIVO)", "#ff0055")
        except Exception as e:
            self.log(f"⚠️ ERROR: {e}", "#ff3333")
            self.root.after(0, self.toggle_ia)

    async def handle_ia_stream(self, track):
        global shared_frame
        while GLOBAL_IA_ACTIVE:
            try:
                frame = await track.recv()
                if frame:
                    img = frame.to_ndarray(format="rgb24")
                    shared_frame = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
                    self.frames_processed += 1
                    self.last_frame_time = time.time()
                    
                    # Send to NDI
                    if self.ndi_send:
                        bgrx = cv2.cvtColor(shared_frame, cv2.COLOR_BGR2BGRA)
                        self.video_frame_ndi.data = bgrx
                        ndi.send_send_video_v2(self.ndi_send, self.video_frame_ndi)
            except: break

    def watchdog_check(self):
        if GLOBAL_IA_ACTIVE and not self._is_reconnecting:
            if time.time() - self.last_frame_time > 8.0:
                self.log("🚨 FREEZE DETECTADO - REINICIANDO", "#ff9900")
                self.trigger_hot_swap()
        self.root.after(2000, self.watchdog_check)

    def update_gui_preview(self):
        global shared_frame
        frame_to_show = shared_frame if (GLOBAL_IA_ACTIVE and shared_frame is not None) else global_camera.read()
        
        if frame_to_show is not None:
            img = Image.fromarray(cv2.cvtColor(frame_to_show, cv2.COLOR_BGR2RGB))
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(960, 540))
            self.label_vid.configure(image=ctk_img)
            
            # If IA is OFF, we still send camera to NDI as preview
            if not GLOBAL_IA_ACTIVE and self.ndi_send:
                bgrx = cv2.cvtColor(frame_to_show, cv2.COLOR_BGR2BGRA)
                if bgrx.shape[1] != 1280: bgrx = cv2.resize(bgrx, (1280, 720))
                self.video_frame_ndi.data = bgrx
                ndi.send_send_video_v2(self.ndi_send, self.video_frame_ndi)

        self.root.after(30, self.update_gui_preview)

    def start_async_loop(self):
        asyncio.set_event_loop(self.loop)
        # OSC Server listener (Example: change skin from Resolume)
        disp = dispatcher.Dispatcher()
        disp.map("/xpo/skin", lambda addr, val: self.root.after(0, lambda: self.select_skin(val)))
        disp.map("/xpo/live", lambda addr, val: self.root.after(0, self.toggle_ia))
        
        try:
            server = osc_server.AsyncIOOSCUDPServer(("127.0.0.1", 7500), disp, self.loop)
            self.loop.run_until_complete(server.create_serve_endpoint())
        except: pass
        
        self.loop.run_forever()

if __name__ == "__main__":
    app = ctk.CTk()
    gui = XPOLiveUltimate(app)
    app.mainloop()
