import requests
import json

# TU API KEY
API_KEY = "crazy_fcOPtQJlBCzKdmDMVSQiUHAuolznftexFFfrXrjxOucCFoxMDODehQqpAsZYcyRg"

# LISTA DE MODELOS SOSPECHOSOS A PROBAR
# Estos son los nombres comunes que usan las APIs de IA para avatares
candidate_models = [
    "avatar-live",
    "avatar",
    "avatar_v1",
    "lucy-avatar",
    "live-portrait",
    "talking-head",
    "mirage_v2",       # Control (Sabemos que este funciona)
    "lucy_v1_rt"       # Control
]

print("🔍 INICIANDO ESCANEO DE MODELOS DECART...\n")

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json"
}

# URL base para verificar modelos (Endpoint estándar de listado)
# Si este endpoint funciona, nos dirá la lista exacta.
list_url = "https://api.decart.ai/v1/models"

try:
    print(f"📡 Probando listado general en: {list_url}")
    response = requests.get(list_url, headers=headers)
    
    if response.status_code == 200:
        print("✅ ¡ÉXITO! Acceso concedido al listado de modelos.")
        models_data = response.json()
        print("\n📜 MODELOS DISPONIBLES EN TU CUENTA:")
        for m in models_data.get('data', []):
            print(f"   - {m.get('id')} ({m.get('object', 'model')})")
    else:
        print(f"⚠️ No se pudo listar modelos ({response.status_code}). Probando fuerza bruta...\n")
        
        # SI FALLA EL LISTADO, PROBAMOS UNO POR UNO SIMULANDO UNA CONEXIÓN
        # Nota: Esto es una simulación HTTP, el WebSocket real podría variar,
        # pero si el HTTP 404/403 falla, el WS también fallará.
        
        for model_id in candidate_models:
            print(f"👉 Probando ID: '{model_id}'...", end=" ")
            
            # Intentamos iniciar una sesión (endpoint de generación)
            gen_url = "https://api.decart.ai/v1/realtime/sessions" # Endpoint hipotético de sesiones
            payload = {
                "model": model_id,
                "input": "test"
            }
            
            # Nota: Usamos un endpoint genérico para ver si el error es "Modelo no encontrado" (404)
            # o "Autorizado pero faltan datos" (400/422 - ESTO ES LO QUE BUSCAMOS)
            # Si da 403, es prohibido.
            
            # Como no conocemos el endpoint REST exacto para realtime, probaremos
            # simplemente verificando si el modelo es rechazado de plano.
            # En Decart, a veces se usa /v1/chat/completions para probar acceso.
            
            test_url = "https://api.decart.ai/v1/chat/completions" # Test genérico
            payload_test = {
                "model": model_id,
                "messages": [{"role": "user", "content": "test"}]
            }
            
            resp = requests.post(test_url, headers=headers, json=payload_test)
            
            if resp.status_code == 404:
                print("❌ No existe (404)")
            elif resp.status_code == 403:
                print("⛔ Prohibido (403) - Falta permiso")
            elif resp.status_code == 401:
                print("🔒 API Key inválida (401)")
            elif resp.status_code == 400 or resp.status_code == 422:
                print("✅ EXISTE (Error 400/422 significa que el modelo es válido pero faltan parámetros)")
            elif resp.status_code == 200:
                print("🎉 ¡FUNCIONA! (200)")
            else:
                print(f"❓ Estado {resp.status_code}")

except Exception as e:
    print(f"\n❌ Error de conexión: {e}")

print("\n🏁 Escaneo finalizado.")