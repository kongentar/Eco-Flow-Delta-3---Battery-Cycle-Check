"""
EcoFlow Delta 3 Battery Cycle Monitor

Requirements:
    pip install paho-mqtt requests
"""

import base64
import json
import ssl
import sys
import uuid
import requests
import paho.mqtt.client as mqtt

API_HOST = "https://api.ecoflow.com"


def get_mqtt_credentials(email, password):
    encoded_pw = base64.b64encode(password.encode()).decode()
    login_resp = requests.post(
        f"{API_HOST}/auth/login",
        headers={"lang": "en_US", "content-type": "application/json"},
        json={"email": email, "password": encoded_pw, "scene": "IOT_APP", "userType": "ECOFLOW"},
        timeout=10,
    )
    login_resp.raise_for_status()
    login_data = login_resp.json()

    if login_data.get("code") != "0":
        print(f"Login failed: {login_data.get('message', 'unknown error')}")
        sys.exit(1)

    token   = login_data["data"]["token"]
    user_id = login_data["data"]["user"]["userId"]

    cert_resp = requests.get(
        f"{API_HOST}/iot-auth/app/certification",
        headers={"authorization": f"Bearer {token}"},
        timeout=10,
    )
    cert_resp.raise_for_status()
    cert_data = cert_resp.json()

    if cert_data.get("code") != "0":
        print(f"Certification failed: {cert_data.get('message', 'unknown error')}")
        sys.exit(1)

    return {
        "url":      cert_data["data"]["url"],
        "port":     int(cert_data["data"]["port"]),
        "username": cert_data["data"]["certificateAccount"],
        "password": cert_data["data"]["certificatePassword"],
        "user_id":  user_id,
    }


def on_connect(client, userdata, flags, rc):
    if rc != 0:
        print(f"Connection failed with code {rc}")
        return

    sn      = userdata["device_sn"]
    user_id = userdata["user_id"]

    # Subscribe to live property updates
    live_topic = f"/app/device/property/{sn}"
    client.subscribe(live_topic)

    # Subscribe to get_reply (full data dump response)
    reply_topic = f"/app/{user_id}/{sn}/thing/property/get_reply"
    client.subscribe(reply_topic)

    print(f"\nConnected.")
    print(f"  Live updates : {live_topic}")
    print(f"  Full dump    : {reply_topic}")

    # Request a full data dump
    get_topic   = f"/app/{user_id}/{sn}/thing/property/get"
    get_payload = json.dumps({
        "id":          "1",
        "version":     "1.0",
        "moduleType":  0,
        "operateType": "latestQuotas",
        "params":      {}
    })
    client.publish(get_topic, get_payload)
    print(f"  Requested full data dump on: {get_topic}")
    print("\nWaiting for data... (Ctrl+C to stop)\n")


def print_params(params, label=""):
    if not params:
        return
    if label:
        print(f"=== {label} ===")
    print("-" * 40)
    for k, v in sorted(params.items()):
        highlight = " <--- BATTERY CYCLES" if "cycle" in k.lower() else ""
        print(f"  {k}: {v}{highlight}")


def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return

    topic = msg.topic

    # Full data dump response (quotaMap structure)
    if "get_reply" in topic:
        data = payload.get("data", {})
        quota_map = data.get("quotaMap", {})
        if quota_map:
            print_params(quota_map, "FULL DATA DUMP")
            return
        # Fallback: might be flat params
        params = payload.get("params", {})
        if params:
            print_params(params, "FULL DATA DUMP")
        return

    # Live partial updates
    params = payload.get("params", {})
    if params:
        print_params(params)


def main():
    print("=== EcoFlow Battery Monitor ===\n")
    email     = input("EcoFlow Email: ").strip()
    password  = input("EcoFlow password: ").strip()
    device_sn = input("Device serial number: ").strip().upper()

    print("\nFetching MQTT credentials...")
    creds = get_mqtt_credentials(email, password)

    userdata  = {"device_sn": device_sn, "user_id": creds["user_id"]}
    client_id = f"ANDROID_{uuid.uuid4()}_{creds['user_id']}"
    client    = mqtt.Client(client_id=client_id, userdata=userdata)

    client.username_pw_set(creds["username"], creds["password"])
    client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
    client.tls_insecure_set(False)

    client.on_connect = on_connect
    client.on_message = on_message

    print(f"Connecting to {creds['url']}:{creds['port']} ...")
    client.connect(creds["url"], creds["port"], keepalive=60)

    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        client.disconnect()


if __name__ == "__main__":
    main()
