from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import binascii
import requests
from flask import Flask, jsonify, request, render_template_string, redirect, session, url_for
from data_pb2 import AccountPersonalShowInfo
from google.protobuf.json_format import MessageToDict
import uid_generator_pb2
import threading
import time

app = Flask(__name__)
app.secret_key = "super_secret_key_for_session" # সেশন সিকিউরিটির জন্য

# --- কনফিগারেশন এবং গ্লোবাল ভেরিয়েবল ---
ADMIN_PASSWORD = "qwe345nurrosul"
jwt_token = None
jwt_lock = threading.Lock()

config = {
    "key": "Yg&tc%DEuh6%Zc^8",
    "iv": "6oyZDr22E3ychjM%",
    "region_endpoints": {
        "IND": "https://client.ind.freefiremobile.com/GetPlayerPersonalShow",
        "BR": "https://client.us.freefiremobile.com/GetPlayerPersonalShow",
        "US": "https://client.us.freefiremobile.com/GetPlayerPersonalShow",
        "SAC": "https://client.us.freefiremobile.com/GetPlayerPersonalShow",
        "NA": "https://client.us.freefiremobile.com/GetPlayerPersonalShow",
        "default": "https://clientbp.ggblueshark.com/GetPlayerPersonalShow"
    }
}

# --- এডমিন প্যানেল HTML টেমপ্লেট ---
ADMIN_HTML = """
<!DOCTYPE html>
<html>
<head>
    <title>Admin Panel</title>
    <style>
        body { font-family: sans-serif; margin: 50px; background: #f4f4f4; }
        .container { background: white; padding: 20px; border-radius: 8px; box-shadow: 0 0 10px rgba(0,0,0,0.1); }
        input, button { padding: 10px; margin: 5px 0; width: 100%; box-sizing: border-box; }
        button { background: #28a745; color: white; border: none; cursor: pointer; }
        .token-box { background: #eee; padding: 10px; word-break: break-all; border-left: 5px solid #007bff; }
    </style>
</head>
<body>
    <div class="container">
        <h2>Admin Dashboard</h2>
        <p><strong>Current JWT Token:</strong></p>
        <div class="token-box">{{ token if token else 'No Token Active' }}</div>
        
        <form method="POST" action="/admin/update">
            <h3>Update Keys</h3>
            <label>AES Key:</label>
            <input type="text" name="key" value="{{ config.key }}">
            <label>AES IV:</label>
            <input type="text" name="iv" value="{{ config.iv }}">
            <button type="submit">Update Settings</button>
        </form>
        <br>
        <a href="/logout"><button style="background:#dc3545;">Logout</button></a>
    </div>
</body>
</html>
"""

LOGIN_HTML = """
<div style="text-align:center; margin-top:100px;">
    <form method="POST">
        <h2>Admin Login</h2>
        <input type="password" name="password" placeholder="Enter Admin Password" style="padding:10px; width:250px;"><br><br>
        <button type="submit" style="padding:10px 20px;">Login</button>
    </form>
</div>
"""

# --- হেল্পার ফাংশনসমূহ ---

def extract_token_from_response(data, region):
    if region == "IND":
        if data.get('status') in ['success', 'live']:
            return data.get('token')
    elif region in ["BR", "US", "SAC", "NA"]:
        if isinstance(data, dict) and 'token' in data:
            return data['token']
    else: 
        if data.get('status') == 'success':
            return data.get('token')
    return None

def get_jwt_token_sync(region):
    global jwt_token
    # আপনি চাইলে এগুলোও এডমিন প্যানেল থেকে কন্ট্রোল করার ব্যবস্থা করতে পারেন
    url = "https://jwt-token-api-by-ajay-seven.vercel.app/token?uid=4422013059&password=9A14867BBA0091781F5BBAC54DDC945B7C3B317B5C35E01AA62BC67DD910F22F"
    
    with jwt_lock:
        try:
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                data = response.json()
                token = extract_token_from_response(data, region)
                if token:
                    jwt_token = token
                    return jwt_token
        except Exception as e:
            print(f"Token Error: {e}")
    return None

def ensure_jwt_token_sync(region):
    global jwt_token
    if not jwt_token:
        return get_jwt_token_sync(region)
    return jwt_token

def encrypt_aes(hex_data, key, iv):
    key_bytes = key.encode()[:16]
    iv_bytes = iv.encode()[:16]
    cipher = AES.new(key_bytes, AES.MODE_CBC, iv_bytes)
    padded_data = pad(bytes.fromhex(hex_data), AES.block_size)
    encrypted_data = cipher.encrypt(padded_data)
    return binascii.hexlify(encrypted_data).decode()

# --- এডমিন রাউটস (Admin Routes) ---

@app.route('/admin', methods=['GET', 'POST'])
def admin_panel():
    if request.method == 'POST':
        if request.form.get('password') == ADMIN_PASSWORD:
            session['logged_in'] = True
            return redirect(url_for('admin_panel'))
        return "Wrong Password!", 403
    
    if not session.get('logged_in'):
        return render_template_string(LOGIN_HTML)
    
    return render_template_string(ADMIN_HTML, token=jwt_token, config=config)

@app.route('/admin/update', methods=['POST'])
def update_config():
    if not session.get('logged_in'):
        return redirect(url_for('admin_panel'))
    
    config['key'] = request.form.get('key')
    config['iv'] = request.form.get('iv')
    return redirect(url_for('admin_panel'))

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('admin_panel'))

# --- মেইন এপিআই রাউটস ---

@app.route('/accinfo', methods=['GET'])
def get_player_info():
    try:
        uid = request.args.get('uid')
        region = request.args.get('region', 'DEFAULT').upper()
        
        if not uid:
            return jsonify({"error": "UID parameter is required"}), 400

        token = ensure_jwt_token_sync(region)
        if not token:
            return jsonify({"error": "Failed to get JWT token"}), 500

        endpoint = config['region_endpoints'].get(region, config['region_endpoints']['default'])
        
        # Protobuf processing
        message = uid_generator_pb2.uid_generator()
        message.saturn_ = int(uid)
        message.garena = 1
        hex_data = binascii.hexlify(message.SerializeToString()).decode()
        
        encrypted_hex = encrypt_aes(hex_data, config['key'], config['iv'])
        
        headers = {
            'User-Agent': 'Dalvik/2.1.0 (Linux; U; Android 9; ASUS_Z01QD Build/PI)',
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/x-www-form-urlencoded',
        }
        
        api_res = requests.post(endpoint, headers=headers, data=bytes.fromhex(encrypted_hex), timeout=10)
        api_res.raise_for_status()
        
        resp_msg = AccountPersonalShowInfo()
        resp_msg.ParseFromString(api_res.content)
        result = MessageToDict(resp_msg)
        result['Owners'] = ['agajayofficial']
        
        return jsonify(result)

    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5552)
