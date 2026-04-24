# XPO LIVE ULTIMATE 🚀

**XPO LIVE ULTIMATE** is a high-performance real-time video-to-video avatar generation application powered by **DECART AI**. Designed for live broadcast, it integrates **NDI**, **OSC**, and a premium UI for seamless character swapping.

## ✨ Features
- **Real-time Avatar Generation**: Powered by Decart's Lucy and Mirage models.
- **NDI Output**: Send high-quality video directly to OBS, Resolume, or vMix.
- **OSC Control**: Trigger skin changes and session controls from external controllers.
- **Hot-Swap & Watchdog**: Smart reconnection and freeze detection for 24/7 reliability.
- **Skin Library**: Dynamic visual preset management with live previews.

## 🛠 Setup
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Run the application:
   ```bash
   python3 xpo_live_ultimate.py
   ```

## 🎮 Controls
- **GO LIVE**: Starts the AI session and NDI broadcast.
- **SKINS**: Click any skin to instantly morph into that character.
- **OSC**: 
  - `/xpo/skin [name]` -> Changes character.
  - `/xpo/live [1/0]` -> Toggles session.

---
Developed by **Xpotronica** for **M4 Silicon Architecture**.
