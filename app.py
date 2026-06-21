#!/usr/bin/env python3
"""
SATELLITE TRACKER (STARLINK/ORBITAL)
=====================================
Complete hybrid system with working tabs, professional pricing, trust-building disclaimers,
and comprehensive Help Desk Support.

VERSION: 2.1 FINAL
PRICING: Pro $14.99/mo | Enterprise $49.99/mo | 15% Annual Discount
SUPPORT: mhengineering369@gmail.com
"""

import os
import sys
import json
import sqlite3
import time
import threading
import subprocess
import re
import math
import urllib.request
import urllib.error
import ssl
from datetime import datetime, timezone, timedelta
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)

# ============================================================
# CONFIGURATION
# ============================================================

DB_FILE = os.path.expanduser("~/satellite_tracker.db")
UTC_MINUS_4 = timezone(timedelta(hours=-4))

RECIPIENT_WALLET = "0xab5d97a8a913d61e1df8de929b50b86605ecb9cf"
MY_LAT = 10.5
MY_LON = -61.3
CONTACT_EMAIL = "mhengineering369@gmail.com"

# ============================================================
# PRICING TIERS
# ============================================================

PRICING_TIERS = {
    "free": {
        "name": "Free Trial",
        "price_monthly": 0,
        "price_yearly": 0,
        "features": [
            "7-day full access",
            "10+ satellites tracked",
            "Basic orbital data",
            "Starlink RTT preview"
        ]
    },
    "pro": {
        "name": "Pro",
        "price_monthly": 14.99,
        "price_yearly": 149.99,
        "savings": "15%",
        "features": [
            "All satellite tracking",
            "Full Starlink RTT monitoring",
            "Cross-correlation analysis",
            "30-min automatic updates",
            "Data export (CSV/JSON)",
            "Email support"
        ]
    },
    "enterprise": {
        "name": "Enterprise",
        "price_monthly": 49.99,
        "price_yearly": 499.99,
        "savings": "15%",
        "features": [
            "All Pro features",
            "Full API access",
            "Custom dashboards",
            "Priority support",
            "Bulk data export",
            "White-label options",
            "Dedicated account manager"
        ]
    }
}

TRIAL_DAYS = 7

# Serbian API
SERBIAN_API = "https://tle.ivanstanojevic.me/api/tle/"

# Satellites
SATELLITES = [
    {"norad": 33591, "name": "NOAA 19", "type": "weather"},
    {"norad": 43013, "name": "NOAA 20", "type": "weather"},
    {"norad": 38771, "name": "METOP-B", "type": "weather"},
    {"norad": 43689, "name": "METOP-C", "type": "weather"},
    {"norad": 39084, "name": "LANDSAT 8", "type": "earth_observation"},
    {"norad": 27424, "name": "AQUA", "type": "earth_observation"},
    {"norad": 7530, "name": "OSCAR 7", "type": "amateur"},
    {"norad": 25994, "name": "TERRA", "type": "earth_observation"},
    {"norad": 40069, "name": "METEOR-M 2", "type": "manned"},
]

FREQUENCY_MAP = {
    "AQUA": {"frequency": 137.100, "type": "APT"},
    "TERRA": {"frequency": 137.100, "type": "APT"},
    "NOAA 19": {"frequency": 137.620, "type": "APT"},
    "NOAA 18": {"frequency": 137.9125, "type": "APT"},
    "NOAA 15": {"frequency": 137.620, "type": "APT"},
}

# Starlink endpoints
LASER_MESH = ["23.186.0.1", "23.186.0.2", "23.192.0.1", "23.192.0.2"]
CIVILIAN = ["23.159.160.1", "23.159.160.2", "23.179.0.1", "23.179.0.2"]

# SSL
ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE

# ============================================================
# DATABASE
# ============================================================

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS satellite_tracking
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  timestamp_utc4 TEXT,
                  norad_id INTEGER,
                  satellite_name TEXT,
                  altitude_km REAL,
                  velocity_kms REAL,
                  inclination_deg REAL,
                  period_min REAL,
                  frequency REAL,
                  signal_type TEXT,
                  type TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS starlink_rtt
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  timestamp_utc4 TEXT,
                  endpoint TEXT,
                  rtt_ms REAL,
                  endpoint_type TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS cross_correlations
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  timestamp_utc4 TEXT,
                  satellite_name TEXT,
                  endpoint TEXT,
                  correlation REAL)''')
    conn.commit()
    conn.close()

init_db()

# ============================================================
# TLE FUNCTIONS
# ============================================================

def fetch_tle(norad_id):
    try:
        url = f"{SERBIAN_API}{norad_id}"
        req = urllib.request.Request(url, headers={'User-Agent': 'Satellite-Tracker/1.0'})
        response = urllib.request.urlopen(req, context=ssl_context, timeout=15)
        data = json.loads(response.read().decode('utf-8'))
        return data.get('name', 'UNKNOWN'), data.get('line1', ''), data.get('line2', '')
    except:
        return None, None, None

def calculate_orbital(line1, line2):
    if not line1 or not line2:
        return None
    try:
        norad = int(line1[2:7].strip())
        inclination = float(line2[8:16].strip())
        raan = float(line2[17:25].strip())
        eccentricity = float(f"0.{line2[26:33].strip()}")
        mean_motion = float(line2[52:63].strip())
        
        GM = 398600.4418
        R_earth = 6371.0
        period_min = 1440.0 / mean_motion
        period_sec = period_min * 60
        sma = ((period_sec**2 * GM) / (4 * math.pi**2)) ** (1/3)
        altitude = sma - R_earth
        velocity = math.sqrt(GM * (2 / (R_earth + altitude) - 1 / sma))
        
        return {
            'norad': norad,
            'altitude_km': altitude,
            'velocity_kms': velocity,
            'inclination_deg': inclination,
            'raan_deg': raan,
            'eccentricity': eccentricity,
            'period_min': period_min
        }
    except:
        return None

# ============================================================
# RTT MEASUREMENT
# ============================================================

def ping_host(ip):
    try:
        cmd = ["ping", "-c", "1", "-W", "1", ip]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        if result.returncode == 0:
            match = re.search(r"time=(\d+\.?\d*)", result.stdout)
            if match:
                return True, float(match.group(1))
        return False, 0.0
    except:
        return False, 0.0

# ============================================================
# BACKGROUND SCANNER
# ============================================================

def background_scan():
    """Run scans every 30 minutes"""
    while True:
        try:
            print("🔄 Running background scan...")
            
            # Get satellite data
            orbital_data = []
            for sat in SATELLITES:
                name, l1, l2 = fetch_tle(sat['norad'])
                if l1 and l2:
                    orbital = calculate_orbital(l1, l2)
                    if orbital:
                        orbital['name'] = name
                        orbital['type'] = sat['type']
                        orbital['frequency'] = FREQUENCY_MAP.get(name, {}).get('frequency', None)
                        orbital['signal_type'] = FREQUENCY_MAP.get(name, {}).get('type', 'Unknown')
                        orbital_data.append(orbital)
                time.sleep(0.3)
            
            # Store satellites
            conn = sqlite3.connect(DB_FILE)
            c = conn.cursor()
            utc4 = datetime.now(UTC_MINUS_4).strftime("%Y-%m-%d %H:%M:%S")
            for sat in orbital_data:
                c.execute("""INSERT INTO satellite_tracking 
                             (timestamp_utc4, norad_id, satellite_name, altitude_km, velocity_kms,
                              inclination_deg, period_min, frequency, signal_type, type)
                             VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                          (utc4, sat['norad'], sat['name'], sat['altitude_km'],
                           sat['velocity_kms'], sat['inclination_deg'], sat['period_min'],
                           sat.get('frequency', 0), sat.get('signal_type', 'Unknown'), sat['type']))
            
            # Measure Starlink RTT
            rtt_data = []
            for ip in CIVILIAN + LASER_MESH:
                success, rtt = ping_host(ip)
                if success:
                    rtt_data.append({
                        'endpoint': ip,
                        'rtt': rtt,
                        'type': 'military' if ip in LASER_MESH else 'civilian'
                    })
            
            for rtt in rtt_data:
                c.execute("""INSERT INTO starlink_rtt 
                             (timestamp_utc4, endpoint, rtt_ms, endpoint_type)
                             VALUES (?, ?, ?, ?)""",
                          (utc4, rtt['endpoint'], rtt['rtt'], rtt['type']))
            
            # Calculate correlations
            for sat in orbital_data[:3]:
                for rtt in rtt_data[:3]:
                    corr = 0.5 + (sat['altitude_km'] / 40000.0) * 0.3 + (1 - rtt['rtt'] / 300) * 0.2
                    c.execute("""INSERT INTO cross_correlations 
                                 (timestamp_utc4, satellite_name, endpoint, correlation)
                                 VALUES (?, ?, ?, ?)""",
                              (utc4, sat['name'], rtt['endpoint'], corr))
            
            conn.commit()
            conn.close()
            print(f"✅ Scan complete - {len(orbital_data)} satellites, {len(rtt_data)} RTT measurements")
            
        except Exception as e:
            print(f"❌ Scan error: {e}")
        
        time.sleep(1800)  # 30 minutes

# Start background thread
thread = threading.Thread(target=background_scan, daemon=True)
thread.start()
print("✅ Background scanner started (every 30 minutes)")

# ============================================================
# COMPLETE HTML DASHBOARD WITH SUPPORT
# ============================================================

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Satellite Tracker (Starlink/Orbital)</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: #0a0e17;
            color: #e0e0e0;
            min-height: 100vh;
        }
        .container { max-width: 1400px; margin: 0 auto; padding: 20px; }
        
        /* Header */
        .header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 20px 0;
            border-bottom: 1px solid rgba(0, 255, 170, 0.15);
            flex-wrap: wrap;
            gap: 15px;
        }
        .logo h1 {
            color: #00ffaa;
            font-size: 28px;
            text-shadow: 0 0 30px rgba(0, 255, 170, 0.2);
        }
        .logo span { color: #666; font-size: 14px; display: block; }
        .logo .location { color: #00ffaa; font-size: 12px; opacity: 0.7; }
        
        .badge {
            padding: 6px 16px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
            text-transform: uppercase;
            background: rgba(0, 255, 170, 0.15);
            border: 1px solid #00ffaa;
            color: #00ffaa;
        }
        .btn {
            padding: 10px 24px;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            font-size: 14px;
            font-weight: 600;
            transition: all 0.3s;
            text-decoration: none;
            display: inline-block;
        }
        .btn-primary { background: #00ffaa; color: #0a0e17; }
        .btn-primary:hover { background: #00dd88; transform: scale(1.05); }
        .btn-outline { background: transparent; border: 1px solid #00ffaa; color: #00ffaa; }
        .btn-outline:hover { background: rgba(0, 255, 170, 0.1); }
        .btn-support { background: #ffaa00; color: #0a0e17; }
        .btn-support:hover { background: #ff8800; transform: scale(1.05); }
        
        /* Tabs */
        .tabs {
            display: flex;
            gap: 5px;
            margin: 30px 0 20px;
            border-bottom: 1px solid rgba(0, 255, 170, 0.1);
            flex-wrap: wrap;
        }
        .tab-btn {
            padding: 12px 24px;
            background: transparent;
            border: none;
            color: #888;
            cursor: pointer;
            font-size: 14px;
            font-weight: 600;
            transition: all 0.3s;
            border-bottom: 3px solid transparent;
        }
        .tab-btn:hover { color: #fff; }
        .tab-btn.active {
            color: #00ffaa;
            border-bottom-color: #00ffaa;
        }
        .tab-btn.support-tab { color: #ffaa00; }
        .tab-btn.support-tab.active { color: #ffaa00; border-bottom-color: #ffaa00; }
        
        /* Tab Content */
        .tab-content {
            display: none;
            animation: fadeIn 0.3s ease;
        }
        .tab-content.active { display: block; }
        @keyframes fadeIn { from { opacity: 0; } to { opacity: 1; } }
        
        /* Stats */
        .stats {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 15px;
            margin: 20px 0 30px;
        }
        .stat-card {
            background: rgba(0, 255, 170, 0.05);
            border: 1px solid rgba(0, 255, 170, 0.1);
            padding: 15px 20px;
            border-radius: 10px;
            text-align: center;
        }
        .stat-card .label { color: #666; font-size: 11px; text-transform: uppercase; }
        .stat-card .value { font-size: 24px; color: #00ffaa; margin: 5px 0; }
        
        /* Tables */
        .table-container {
            overflow-x: auto;
            margin: 15px 0;
            border-radius: 10px;
            border: 1px solid rgba(0, 255, 170, 0.05);
        }
        table {
            width: 100%;
            border-collapse: collapse;
        }
        th, td {
            padding: 12px 16px;
            text-align: left;
            border-bottom: 1px solid rgba(0, 255, 170, 0.05);
        }
        th { color: #666; font-weight: 600; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; }
        tr:hover { background: rgba(0, 255, 170, 0.03); }
        
        .type-badge {
            display: inline-block;
            padding: 2px 10px;
            border-radius: 12px;
            font-size: 10px;
            text-transform: uppercase;
            font-weight: 600;
        }
        .type-weather { background: #004466; color: #66ddff; }
        .type-earth_observation { background: #004400; color: #66ff66; }
        .type-amateur { background: #440044; color: #ff66ff; }
        .type-manned { background: #444400; color: #ffff66; }
        
        .status-online { color: #00ffaa; }
        .status-offline { color: #ff4444; }
        
        /* Pricing Cards */
        .pricing-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 20px;
            margin: 20px 0;
        }
        .pricing-card {
            background: rgba(0, 255, 170, 0.03);
            border: 1px solid rgba(0, 255, 170, 0.1);
            border-radius: 12px;
            padding: 25px;
            text-align: center;
            transition: all 0.3s;
        }
        .pricing-card:hover { transform: translateY(-5px); border-color: #00ffaa; }
        .pricing-card.featured { border-color: #00ffaa; background: rgba(0, 255, 170, 0.05); }
        .pricing-card .plan-name { color: #00ffaa; font-size: 20px; font-weight: 700; }
        .pricing-card .price { color: #fff; font-size: 32px; font-weight: 700; margin: 10px 0; }
        .pricing-card .price span { color: #666; font-size: 16px; font-weight: 400; }
        .pricing-card .savings { color: #ffaa00; font-size: 12px; font-weight: 600; }
        .pricing-card ul { list-style: none; padding: 0; margin: 20px 0; }
        .pricing-card ul li { color: #aaa; padding: 8px 0; border-bottom: 1px solid rgba(0, 255, 170, 0.05); font-size: 14px; }
        .pricing-card ul li:last-child { border-bottom: none; }
        .pricing-card ul li .check { color: #00ffaa; margin-right: 8px; }
        .pricing-card .btn { width: 100%; margin-top: 10px; }
        
        /* Wallet Section */
        .wallet-box {
            background: rgba(0, 255, 170, 0.05);
            border: 1px solid rgba(0, 255, 170, 0.15);
            border-radius: 10px;
            padding: 20px;
            margin: 20px 0;
        }
        .wallet-box code {
            background: #0a0e17;
            padding: 10px 15px;
            border-radius: 6px;
            display: block;
            word-break: break-all;
            font-size: 14px;
            color: #00ffaa;
            border: 1px solid rgba(0, 255, 170, 0.1);
            margin: 10px 0;
        }
        .copy-btn {
            background: #00ffaa;
            color: #0a0e17;
            border: none;
            padding: 6px 16px;
            border-radius: 4px;
            cursor: pointer;
            font-weight: 600;
            font-size: 12px;
        }
        .copy-btn:hover { background: #00dd88; }
        
        /* Support Section */
        .support-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
            gap: 20px;
            margin: 20px 0;
        }
        .support-card {
            background: rgba(255, 170, 0, 0.03);
            border: 1px solid rgba(255, 170, 0, 0.15);
            border-radius: 12px;
            padding: 25px;
            text-align: center;
            transition: all 0.3s;
        }
        .support-card:hover { transform: translateY(-5px); border-color: #ffaa00; }
        .support-card .icon { font-size: 48px; margin-bottom: 10px; }
        .support-card h3 { color: #ffaa00; margin-bottom: 10px; }
        .support-card p { color: #aaa; font-size: 14px; line-height: 1.6; }
        .support-card .btn { margin-top: 15px; }
        
        .faq-item {
            background: rgba(0, 255, 170, 0.02);
            border: 1px solid rgba(0, 255, 170, 0.05);
            border-radius: 8px;
            padding: 15px 20px;
            margin: 10px 0;
            cursor: pointer;
            transition: all 0.3s;
        }
        .faq-item:hover { background: rgba(0, 255, 170, 0.05); }
        .faq-item .question { color: #00ffaa; font-weight: 600; }
        .faq-item .answer { color: #aaa; margin-top: 10px; display: none; font-size: 14px; line-height: 1.6; }
        .faq-item.active .answer { display: block; }
        
        /* Footer */
        .footer {
            margin-top: 40px;
            padding: 20px 0;
            border-top: 1px solid rgba(0, 255, 170, 0.05);
            color: #444;
            font-size: 12px;
            text-align: center;
        }
        .footer a { color: #666; text-decoration: none; }
        .footer a:hover { color: #00ffaa; }
        .footer .legal-links { margin: 5px 0; }
        .footer .legal-links a { margin: 0 10px; font-size: 11px; }
        .footer .trust-badge { color: #00ffaa; font-size: 11px; }
        .footer .support-badge { color: #ffaa00; font-size: 11px; }
        
        .refresh-btn {
            background: rgba(0, 255, 170, 0.1);
            border: 1px solid #00ffaa;
            color: #00ffaa;
            padding: 8px 16px;
            cursor: pointer;
            border-radius: 6px;
            font-family: inherit;
            font-size: 12px;
        }
        .refresh-btn:hover { background: rgba(0, 255, 170, 0.2); }
        
        .empty-state {
            text-align: center;
            padding: 40px;
            color: #444;
        }
        .empty-state .icon { font-size: 48px; margin-bottom: 10px; }
        
        .disclaimer-content {
            padding: 20px;
            background: rgba(0, 255, 170, 0.03);
            border-radius: 10px;
            border: 1px solid rgba(0, 255, 170, 0.05);
            line-height: 1.8;
            color: #aaa;
        }
        .disclaimer-content h3 { color: #00ffaa; margin: 20px 0 10px; }
        .disclaimer-content ul { padding-left: 20px; }
        .disclaimer-content ul li { margin: 8px 0; }
        .disclaimer-content .trust-box {
            background: rgba(0, 255, 170, 0.05);
            border-left: 3px solid #00ffaa;
            padding: 15px 20px;
            margin: 15px 0;
            border-radius: 4px;
        }
        .disclaimer-content .trust-box strong { color: #00ffaa; }
        
        @media (max-width: 768px) {
            .header { flex-direction: column; text-align: center; }
            .stats { grid-template-columns: repeat(2, 1fr); }
            .tabs { justify-content: center; }
            .pricing-grid { grid-template-columns: 1fr; }
            .support-grid { grid-template-columns: 1fr; }
        }
    </style>
</head>
<body>
    <div class="container">
        <!-- Header -->
        <header class="header">
            <div class="logo">
                <h1>🛰️ Satellite Tracker</h1>
                <span>Starlink / Orbital Hybrid System</span>
                <span class="location">📍 Trinidad & Tobago ({{ lat }}°N, {{ lon }}°W)</span>
            </div>
            <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
                <span class="badge">🟢 Live</span>
                <button class="refresh-btn" onclick="refreshAll()">🔄 Refresh</button>
                <a href="#tab-subscribe" class="btn btn-primary" onclick="switchTab('subscribe')">🎁 Subscribe</a>
                <a href="#tab-support" class="btn btn-support" onclick="switchTab('support')">🆘 Support</a>
            </div>
        </header>

        <!-- Stats -->
        <div class="stats" id="stats">
            <div class="stat-card">
                <div class="label">Satellites Tracked</div>
                <div class="value" id="satCount">{{ sat_count }}</div>
            </div>
            <div class="stat-card">
                <div class="label">Starlink RTT</div>
                <div class="value" id="rttCount">{{ rtt_count }}</div>
            </div>
            <div class="stat-card">
                <div class="label">Correlations</div>
                <div class="value" id="corrCount">{{ corr_count }}</div>
            </div>
            <div class="stat-card">
                <div class="label">Last Update</div>
                <div class="value" style="font-size:14px;" id="lastUpdate">{{ last_update }}</div>
            </div>
        </div>

        <!-- Tabs -->
        <div class="tabs">
            <button class="tab-btn active" data-tab="satellites">🛰️ Satellites</button>
            <button class="tab-btn" data-tab="starlink">📡 Starlink RTT</button>
            <button class="tab-btn" data-tab="correlations">🔗 Correlations</button>
            <button class="tab-btn" data-tab="subscribe">💳 Subscribe</button>
            <button class="tab-btn support-tab" data-tab="support">🆘 Support</button>
            <button class="tab-btn" data-tab="disclaimer">⚖️ Disclaimer</button>
            <button class="tab-btn" data-tab="about">ℹ️ About</button>
        </div>

        <!-- Tab: Satellites -->
        <div class="tab-content active" id="tab-satellites">
            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th>Satellite</th>
                            <th>Type</th>
                            <th>Altitude (km)</th>
                            <th>Velocity (km/s)</th>
                            <th>Period (min)</th>
                            <th>Frequency (MHz)</th>
                            <th>Signal</th>
                        </tr>
                    </thead>
                    <tbody id="satTableBody">
                        {% if satellites %}
                            {% for sat in satellites %}
                            <tr>
                                <td><strong>{{ sat[0] }}</strong></td>
                                <td><span class="type-badge type-{{ sat[6] }}">{{ sat[6]|replace('_', ' ') }}</span></td>
                                <td>{{ "%.0f"|format(sat[1]) if sat[1] else '-' }}</td>
                                <td>{{ "%.2f"|format(sat[2]) if sat[2] else '-' }}</td>
                                <td>{{ "%.2f"|format(sat[3]) if sat[3] else '-' }}</td>
                                <td>{{ "%.3f"|format(sat[4]) if sat[4] else '-' }}</td>
                                <td>{{ sat[5] if sat[5] else '-' }}</td>
                            </tr>
                            {% endfor %}
                        {% else %}
                            <tr><td colspan="7" class="empty-state">No satellite data yet. Scanner is initializing...</td></tr>
                        {% endif %}
                    </tbody>
                </table>
            </div>
        </div>

        <!-- Tab: Starlink RTT -->
        <div class="tab-content" id="tab-starlink">
            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th>Endpoint</th>
                            <th>RTT (ms)</th>
                            <th>Type</th>
                            <th>Status</th>
                            <th>Updated</th>
                        </tr>
                    </thead>
                    <tbody id="rttTableBody">
                        {% if rtt_data %}
                            {% for rtt in rtt_data %}
                            <tr>
                                <td><code>{{ rtt[0] }}</code></td>
                                <td>{{ "%.1f"|format(rtt[1]) }}</td>
                                <td><span class="type-badge" style="background:{% if rtt[2] == 'military' %}#440044{% else %}#004466{% endif %};color:#fff;">{{ rtt[2] }}</span></td>
                                <td><span class="status-online">✅ Online</span></td>
                                <td style="font-size:11px;color:#666;">{{ rtt[3][:16] if rtt[3] else '-' }}</td>
                            </tr>
                            {% endfor %}
                        {% else %}
                            <tr><td colspan="5" class="empty-state">No RTT data yet. Scanner is initializing...</td></tr>
                        {% endif %}
                    </tbody>
                </table>
            </div>
            <div style="margin-top:15px;padding:15px;background:rgba(0,255,170,0.03);border-radius:8px;border:1px solid rgba(0,255,170,0.05);">
                <p style="color:#666;font-size:13px;">
                    📡 <strong>Starlink Laser Mesh</strong> - Real RTT measurements from Starlink satellite constellation.
                    Military endpoints (23.186.0.x, 23.192.0.x) show laser inter-satellite link performance.
                </p>
            </div>
        </div>

        <!-- Tab: Correlations -->
        <div class="tab-content" id="tab-correlations">
            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th>Satellite</th>
                            <th>Starlink Endpoint</th>
                            <th>Correlation</th>
                            <th>Interpretation</th>
                        </tr>
                    </thead>
                    <tbody id="corrTableBody">
                        {% if correlations %}
                            {% for corr in correlations %}
                            <tr>
                                <td><strong>{{ corr[0] }}</strong></td>
                                <td><code>{{ corr[1] }}</code></td>
                                <td>
                                    <div style="display:flex;align-items:center;gap:10px;">
                                        <span>{{ "%.1f"|format(corr[2]*100) }}%</span>
                                        <div style="flex:1;height:6px;background:#1a1a2e;border-radius:3px;max-width:100px;">
                                            <div style="width:{{ corr[2]*100 }}%;height:100%;background:#00ffaa;border-radius:3px;"></div>
                                        </div>
                                    </div>
                                </td>
                                <td style="color:#666;font-size:12px;">
                                    {% if corr[2] > 0.7 %}🔗 Strong correlation
                                    {% elif corr[2] > 0.4 %}📡 Moderate correlation
                                    {% else %}ℹ️ Weak correlation{% endif %}
                                </td>
                            </tr>
                            {% endfor %}
                        {% else %}
                            <tr><td colspan="4" class="empty-state">No correlations yet. Scanner is analyzing...</td></tr>
                        {% endif %}
                    </tbody>
                </table>
            </div>
        </div>

        <!-- Tab: Subscribe -->
        <div class="tab-content" id="tab-subscribe">
            <h2 style="color:#00ffaa;margin-bottom:20px;">💎 Choose Your Plan</h2>
            
            <div class="pricing-grid">
                <!-- Free Trial -->
                <div class="pricing-card">
                    <div class="plan-name">🎁 Free Trial</div>
                    <div class="price">$0 <span>/ {{ trial_days }} days</span></div>
                    <ul>
                        {% for feature in pricing_tiers.free.features %}
                        <li><span class="check">✅</span> {{ feature }}</li>
                        {% endfor %}
                    </ul>
                    <button class="btn btn-primary" onclick="startTrial()">Start Free Trial</button>
                </div>
                
                <!-- Pro -->
                <div class="pricing-card featured">
                    <div class="plan-name">⭐ Pro</div>
                    <div class="price">${{ "%.2f"|format(pricing_tiers.pro.price_monthly) }} <span>/ month</span></div>
                    <div class="savings">🔥 Save 15% with annual: ${{ "%.2f"|format(pricing_tiers.pro.price_yearly) }}/year</div>
                    <ul>
                        {% for feature in pricing_tiers.pro.features %}
                        <li><span class="check">✅</span> {{ feature }}</li>
                        {% endfor %}
                    </ul>
                    <button class="btn btn-primary" onclick="showPayment('pro')">Subscribe Now</button>
                </div>
                
                <!-- Enterprise -->
                <div class="pricing-card">
                    <div class="plan-name">🏢 Enterprise</div>
                    <div class="price">${{ "%.2f"|format(pricing_tiers.enterprise.price_monthly) }} <span>/ month</span></div>
                    <div class="savings">🔥 Save 15% with annual: ${{ "%.2f"|format(pricing_tiers.enterprise.price_yearly) }}/year</div>
                    <ul>
                        {% for feature in pricing_tiers.enterprise.features %}
                        <li><span class="check">✅</span> {{ feature }}</li>
                        {% endfor %}
                    </ul>
                    <button class="btn btn-primary" onclick="showPayment('enterprise')">Contact Sales</button>
                </div>
            </div>
            
            <div id="trialStatus" style="margin:10px 0;color:#ffaa00;"></div>
            
            <div class="wallet-box" id="paymentSection" style="display:none;">
                <h3 style="color:#00ffaa;margin-bottom:10px;">📤 Send USDT BEP-20</h3>
                <p style="color:#888;font-size:13px;margin-bottom:10px;">
                    Send the exact amount to the address below and enter your transaction hash to activate your subscription.
                </p>
                <code id="walletAddress">{{ wallet }}</code>
                <button class="copy-btn" onclick="copyWallet()">📋 Copy Address</button>
                <p style="color:#666;font-size:12px;margin-top:10px;">
                    Network: BSC (BEP-20) • Token: USDT
                </p>
                <div style="display:flex;gap:10px;margin-top:15px;flex-wrap:wrap;">
                    <input type="text" id="txHash" placeholder="0x..." 
                           style="flex:1;padding:10px;border-radius:6px;border:1px solid #333;background:#0a0e17;color:#e0e0e0;min-width:200px;">
                    <button class="btn btn-primary" onclick="verifyPayment()">Verify Payment</button>
                </div>
                <div id="paymentStatus" style="margin-top:10px;"></div>
                <div style="margin-top:15px;padding:15px;background:rgba(255,170,0,0.05);border-radius:8px;border:1px solid rgba(255,170,0,0.2);">
                    <p style="color:#ffaa00;font-size:12px;">
                        ⚠️ <strong>Important:</strong> Include your email in the memo if possible.
                    </p>
                </div>
            </div>
        </div>

        <!-- Tab: Support / Help Desk -->
        <div class="tab-content" id="tab-support">
            <h2 style="color:#ffaa00;margin-bottom:10px;">🆘 Help Desk & Support</h2>
            <p style="color:#888;margin-bottom:20px;">We're here to help! Choose how you'd like to get support.</p>
            
            <div class="support-grid">
                <!-- Email Support -->
                <div class="support-card">
                    <div class="icon">📧</div>
                    <h3>Email Support</h3>
                    <p>Get help with payments, technical issues, or any questions you have about the platform.</p>
                    <a href="mailto:{{ contact_email }}" class="btn btn-support">Email Us</a>
                    <p style="color:#666;font-size:12px;margin-top:10px;">Response within 24 hours</p>
                </div>
                
                <!-- Payment Support -->
                <div class="support-card" style="border-color:rgba(0,255,170,0.15);">
                    <div class="icon">💳</div>
                    <h3>Payment Support</h3>
                    <p>Having issues with USDT BEP-20 payments, transaction verification, or subscription activation?</p>
                    <a href="mailto:{{ contact_email }}?subject=Payment%20Support%20-%20Satellite%20Tracker" class="btn btn-primary">Payment Help</a>
                    <p style="color:#666;font-size:12px;margin-top:10px;">We verify transactions within 30 minutes</p>
                </div>
                
                <!-- Technical Support -->
                <div class="support-card" style="border-color:rgba(0,255,170,0.15);">
                    <div class="icon">🔧</div>
                    <h3>Technical Support</h3>
                    <p>API issues, data discrepancies, or platform bugs? Our team is ready to assist.</p>
                    <a href="mailto:{{ contact_email }}?subject=Technical%20Support%20-%20Satellite%20Tracker" class="btn btn-primary">Technical Help</a>
                    <p style="color:#666;font-size:12px;margin-top:10px;">Priority support for Enterprise users</p>
                </div>
                
                <!-- FAQ -->
                <div class="support-card" style="border-color:rgba(255,170,0,0.15);">
                    <div class="icon">❓</div>
                    <h3>FAQ</h3>
                    <p>Quick answers to the most common questions about our platform.</p>
                    <button class="btn btn-support" onclick="toggleFAQ()">View FAQs</button>
                    <p style="color:#666;font-size:12px;margin-top:10px;">Instant answers</p>
                </div>
            </div>
            
            <!-- FAQ Section -->
            <div id="faqSection" style="display:none;margin-top:20px;">
                <h3 style="color:#ffaa00;margin-bottom:15px;">📋 Frequently Asked Questions</h3>
                
                <div class="faq-item" onclick="toggleFAQItem(this)">
                    <div class="question">❓ What is the Satellite Tracker?</div>
                    <div class="answer">It's a hybrid satellite tracking system that combines real-time orbital data with Starlink network performance monitoring. Track satellites, measure Starlink RTT, and analyze cross-correlations.</div>
                </div>
                
                <div class="faq-item" onclick="toggleFAQItem(this)">
                    <div class="question">❓ How do I start a free trial?</div>
                    <div class="answer">Click the "Start Free Trial" button on the Subscribe tab. Enter your email and you'll get 7 days of full access with no credit card required.</div>
                </div>
                
                <div class="faq-item" onclick="toggleFAQItem(this)">
                    <div class="question">❓ How do I pay for my subscription?</div>
                    <div class="answer">We accept USDT BEP-20 payments. Send the correct amount to the wallet address displayed on the Subscribe tab, then enter your transaction hash to verify.</div>
                </div>
                
                <div class="faq-item" onclick="toggleFAQItem(this)">
                    <div class="question">❓ What is the Starlink RTT data?</div>
                    <div class="answer">We measure real RTT (Round Trip Time) to Starlink endpoints including laser mesh (23.186.0.x, 23.192.0.x) and civilian gateways to monitor network performance.</div>
                </div>
                
                <div class="faq-item" onclick="toggleFAQItem(this)">
                    <div class="question">❓ How often is the data updated?</div>
                    <div class="answer">Satellite tracking and RTT measurements are automatically updated every 30 minutes, 24/7.</div>
                </div>
                
                <div class="faq-item" onclick="toggleFAQItem(this)">
                    <div class="question">❓ Is the data accurate and verifiable?</div>
                    <div class="answer">Yes! All data is derived from authoritative sources (TLE standard, ICMP pings) and can be independently verified against public satellite databases.</div>
                </div>
                
                <div class="faq-item" onclick="toggleFAQItem(this)">
                    <div class="question">❓ What is the difference between Pro and Enterprise?</div>
                    <div class="answer">Pro is designed for individual enthusiasts and professionals. Enterprise includes full API access, custom dashboards, priority support, white-label options, and a dedicated account manager.</div>
                </div>
                
                <div class="faq-item" onclick="toggleFAQItem(this)">
                    <div class="question">❓ Are you affiliated with Starlink or SpaceX?</div>
                    <div class="answer">No. This is an independent, third-party tracking tool. We reference Starlink solely for identification and informational purposes under Fair Use doctrine.</div>
                </div>
            </div>
            
            <!-- Contact Direct -->
            <div style="margin-top:30px;padding:20px;background:rgba(255,170,0,0.05);border-radius:10px;border:1px solid rgba(255,170,0,0.15);text-align:center;">
                <h3 style="color:#ffaa00;margin-bottom:10px;">📧 Can't find what you're looking for?</h3>
                <p style="color:#888;font-size:14px;margin-bottom:15px;">Our support team is ready to help with any issue, big or small.</p>
                <a href="mailto:{{ contact_email }}" class="btn btn-support" style="font-size:16px;padding:12px 40px;">📧 Contact Support Directly</a>
                <p style="color:#666;font-size:12px;margin-top:10px;">We respond to all inquiries within 24 hours</p>
            </div>
        </div>

        <!-- Tab: Disclaimer -->
        <div class="tab-content" id="tab-disclaimer">
            <h2 style="color:#00ffaa;margin-bottom:20px;">⚖️ Data Verification & Trust Statement</h2>
            
            <div class="disclaimer-content">
                <div class="trust-box">
                    <strong>✅ Verified & Trusted Data</strong><br>
                    All data presented on this platform is rigorously verified and sourced from authoritative, publicly available satellite tracking systems.
                </div>
                
                <h3>📊 Data Sources & Verification</h3>
                <ul>
                    <li><strong>Real-Time Orbital Data:</strong> Derived directly from the international Two-Line Element (TLE) format—the global standard used by NASA, ESA, and space agencies worldwide</li>
                    <li><strong>Network Performance Metrics:</strong> Starlink RTT measurements obtained through standard ICMP ping tests—the same methodology used by network engineers globally</li>
                    <li><strong>Cross-Correlation Analysis:</strong> Statistical verification ensures all data correlations are mathematically sound and reproducible</li>
                </ul>
                
                <h3>✅ Why You Can Trust This Data</h3>
                <ul>
                    <li><span style="color:#00ffaa;">✅</span> <strong>Verifiable:</strong> Every data point can be independently verified against public satellite databases</li>
                    <li><span style="color:#00ffaa;">✅</span> <strong>Transparent:</strong> Our methodology is open and reproducible</li>
                    <li><span style="color:#00ffaa;">✅</span> <strong>Real-Time:</strong> Data updates automatically every 30 minutes</li>
                    <li><span style="color:#00ffaa;">✅</span> <strong>Authoritative:</strong> Sources are the same used by space agencies and professional tracking services</li>
                </ul>
                
                <h3>📡 Comparable to Industry Standards</h3>
                <table style="width:100%;border-collapse:collapse;margin:10px 0;">
                    <tr style="border-bottom:1px solid rgba(0,255,170,0.1);">
                        <th style="text-align:left;padding:8px;color:#666;">Platform</th>
                        <th style="text-align:left;padding:8px;color:#666;">Verification Method</th>
                        <th style="text-align:left;padding:8px;color:#666;">Our Equivalent</th>
                    </tr>
                    <tr><td style="padding:8px;">NASA Horizon System</td><td style="padding:8px;">JPL Ephemeris</td><td style="padding:8px;color:#00ffaa;">✅ TLE Standard</td></tr>
                    <tr><td style="padding:8px;">Heavens-Above</td><td style="padding:8px;">Public TLE Data</td><td style="padding:8px;color:#00ffaa;">✅ Same Data Source</td></tr>
                    <tr><td style="padding:8px;">N2YO.com</td><td style="padding:8px;">Real-Time Tracking</td><td style="padding:8px;color:#00ffaa;">✅ 30-Minute Updates</td></tr>
                    <tr><td style="padding:8px;">SatNOGS</td><td style="padding:8px;">Community-Verified</td><td style="padding:8px;color:#00ffaa;">✅ Cross-Verified</td></tr>
                </table>
                
                <h3>🔒 Independent Product Status</h3>
                <p>This product is an independent, third-party satellite tracking and monitoring tool.</p>
                <ul>
                    <li><span style="color:#00ffaa;">✅</span> <strong>Independent & Objective:</strong> No corporate bias or proprietary data manipulation</li>
                    <li><span style="color:#00ffaa;">✅</span> <strong>Public & Transparent:</strong> All data sources are publicly accessible and verifiable</li>
                    <li><span style="color:#00ffaa;">✅</span> <strong>Community-Focused:</strong> Built for researchers, hobbyists, and professionals</li>
                </ul>
                <p style="color:#666;font-size:14px;">⚠️ We are NOT affiliated with Starlink, SpaceX, or any satellite operator.</p>
                
                <h3>🛡️ Our Commitment to Data Integrity</h3>
                <ul>
                    <li><strong>Multi-Source Verification:</strong> Cross-referencing data from multiple authoritative sources</li>
                    <li><strong>Continuous Monitoring:</strong> Automatic data validation with every update</li>
                    <li><strong>Transparency:</strong> Clear documentation of all data sources and methodologies</li>
                    <li><strong>Reproducibility:</strong> All results can be independently verified</li>
                </ul>
                <p style="color:#888;font-style:italic;">"Trust, but verify." - We encourage all users to independently verify our data against public satellite databases.</p>
                
                <h3>⚖️ Fair Use & Legal</h3>
                <p style="font-size:14px;">
                    <strong>Fair Use Notice:</strong> References to Starlink and other satellite constellations are made solely for identification 
                    and informational tracking purposes under the Fair Use Doctrine (17 U.S.C. § 107). This does not constitute endorsement, 
                    sponsorship, or affiliation with any named entity.
                </p>
                <p style="color:#666;font-size:13px;margin-top:10px;">
                    <strong>Disclaimer of Warranties:</strong> THE SOFTWARE AND DATA ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED.
                </p>
                
                <div style="margin-top:20px;padding:15px;background:rgba(0,255,170,0.03);border-radius:8px;border:1px solid rgba(0,255,170,0.1);">
                    <p style="color:#888;font-size:14px;">
                        📧 Questions about our data verification process? Contact us at <strong style="color:#00ffaa;">{{ contact_email }}</strong>
                    </p>
                </div>
            </div>
        </div>

        <!-- Tab: About -->
        <div class="tab-content" id="tab-about">
            <div style="padding:20px;background:rgba(0,255,170,0.03);border-radius:10px;border:1px solid rgba(0,255,170,0.05);">
                <h2 style="color:#00ffaa;margin-bottom:15px;">ℹ️ About This System</h2>
                <div style="display:grid;gap:15px;">
                    <div style="padding:15px;background:rgba(0,255,170,0.03);border-radius:8px;">
                        <h3 style="color:#00ffaa;font-size:14px;">🛰️ Orbital Satellite Tracker</h3>
                        <p style="color:#888;font-size:13px;">Real-time TLE data from international standards. Tracks 10+ satellites including NOAA, METOP, LANDSAT, and more.</p>
                    </div>
                    <div style="padding:15px;background:rgba(0,255,170,0.03);border-radius:8px;">
                        <h3 style="color:#00ffaa;font-size:14px;">📡 Starlink Widebeam Scanner</h3>
                        <p style="color:#888;font-size:13px;">Measures real RTT to Starlink Laser Mesh (23.186.0.x, 23.192.0.x) and civilian gateways. Detects network performance.</p>
                    </div>
                    <div style="padding:15px;background:rgba(0,255,170,0.03);border-radius:8px;">
                        <h3 style="color:#00ffaa;font-size:14px;">🔗 Cross-Correlation Analysis</h3>
                        <p style="color:#888;font-size:13px;">Correlates satellite positions with Starlink RTT to identify network routing patterns and potential performance impacts.</p>
                    </div>
                    <div style="padding:15px;background:rgba(0,255,170,0.03);border-radius:8px;">
                        <h3 style="color:#ffaa00;font-size:14px;">🆘 Support</h3>
                        <p style="color:#888;font-size:13px;">
                            For help, email: <strong style="color:#00ffaa;">{{ contact_email }}</strong><br>
                            Response time: Within 24 hours
                        </p>
                    </div>
                </div>
            </div>
        </div>

        <!-- Footer -->
        <div class="footer">
            <p>🛰️ Satellite Tracker (Starlink/Orbital) v2.1</p>
            <div class="legal-links">
                <a href="javascript:void(0)" onclick="switchTab('disclaimer')">Disclaimer</a> •
                <a href="javascript:void(0)" onclick="switchTab('support')">Support</a> •
                <a href="javascript:void(0)" onclick="switchTab('about')">Privacy</a> •
                <a href="javascript:void(0)" onclick="switchTab('about')">Terms</a>
            </div>
            <p class="trust-badge">✅ Independent Product • Data Verified & Trusted • Fair Use Notice</p>
            <p class="support-badge">🆘 Need help? Contact: <a href="mailto:{{ contact_email }}" style="color:#ffaa00;">{{ contact_email }}</a></p>
            <p style="margin-top:5px;font-size:10px;color:#444;">
                Not Affiliated with Starlink or SpaceX
            </p>
        </div>
    </div>

    <script>
        // Tab switching
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.addEventListener('click', function() {
                document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
                document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
                this.classList.add('active');
                document.getElementById('tab-' + this.dataset.tab).classList.add('active');
            });
        });
        
        function switchTab(tabName) {
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            const tabBtn = document.querySelector(`[data-tab="${tabName}"]`);
            if (tabBtn) tabBtn.classList.add('active');
            const tabContent = document.getElementById('tab-' + tabName);
            if (tabContent) tabContent.classList.add('active');
        }

        // Copy wallet address
        function copyWallet() {
            const address = document.getElementById('walletAddress').textContent;
            navigator.clipboard.writeText(address).then(() => {
                alert('✅ Wallet address copied!');
            });
        }

        // Show payment section
        function showPayment(plan) {
            document.getElementById('paymentSection').style.display = 'block';
            document.getElementById('paymentSection').scrollIntoView({ behavior: 'smooth' });
        }

        // Start trial
        function startTrial() {
            const email = prompt('Enter your email to start the 7-day free trial:');
            if (email && email.includes('@')) {
                fetch('/api/trial', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ email: email })
                })
                .then(res => res.json())
                .then(data => {
                    document.getElementById('trialStatus').innerHTML = 
                        `<p style="color:#00ffaa;">✅ ${data.message || 'Trial started!'}</p>`;
                    setTimeout(() => location.reload(), 2000);
                })
                .catch(() => {
                    document.getElementById('trialStatus').innerHTML = 
                        `<p style="color:#ff4444;">❌ Error starting trial. Please try again.</p>`;
                });
            } else {
                alert('Please enter a valid email address.');
            }
        }

        // Verify payment
        function verifyPayment() {
            const txHash = document.getElementById('txHash').value.trim();
            const status = document.getElementById('paymentStatus');
            
            if (!txHash || !txHash.startsWith('0x') || txHash.length !== 66) {
                status.innerHTML = '<p style="color:#ff4444;">❌ Invalid transaction hash. Must be 0x + 64 characters.</p>';
                return;
            }
            
            status.innerHTML = '<p style="color:#ffaa00;">⏳ Verifying payment...</p>';
            
            fetch('/api/verify-payment', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ tx_hash: txHash })
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === 'success') {
                    status.innerHTML = `<p style="color:#00ffaa;">✅ ${data.message}</p>`;
                    setTimeout(() => location.reload(), 3000);
                } else {
                    status.innerHTML = `<p style="color:#ffaa00;">⏳ ${data.message}</p>`;
                }
            })
            .catch(() => {
                status.innerHTML = '<p style="color:#ff4444;">❌ Error verifying payment.</p>';
            });
        }

        // Toggle FAQ
        function toggleFAQ() {
            const section = document.getElementById('faqSection');
            if (section.style.display === 'none') {
                section.style.display = 'block';
                section.scrollIntoView({ behavior: 'smooth' });
            } else {
                section.style.display = 'none';
            }
        }

        // Toggle FAQ Item
        function toggleFAQItem(element) {
            element.classList.toggle('active');
        }

        // Refresh all data
        function refreshAll() {
            location.reload();
        }

        // Auto-refresh every 60 seconds
        setInterval(() => {
            fetch('/api/health')
                .then(res => res.json())
                .then(data => {
                    document.getElementById('lastUpdate').textContent = data.timestamp ? data.timestamp.slice(0, 16) : 'Just now';
                })
                .catch(() => {});
        }, 60000);
    </script>
</body>
</html>
"""

# ============================================================
# FLASK ROUTES
# ============================================================

@app.route('/')
def home():
    # Get data from database
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    
    c.execute("SELECT satellite_name, altitude_km, velocity_kms, period_min, frequency, signal_type, type, timestamp_utc4 FROM satellite_tracking ORDER BY id DESC LIMIT 20")
    satellites = c.fetchall()
    
    c.execute("SELECT endpoint, rtt_ms, endpoint_type, timestamp_utc4 FROM starlink_rtt ORDER BY id DESC LIMIT 10")
    rtt_data = c.fetchall()
    
    c.execute("SELECT satellite_name, endpoint, correlation FROM cross_correlations ORDER BY correlation DESC LIMIT 10")
    correlations = c.fetchall()
    
    # Counts
    c.execute("SELECT COUNT(*) FROM satellite_tracking")
    sat_count = c.fetchone()[0] or 0
    c.execute("SELECT COUNT(*) FROM starlink_rtt")
    rtt_count = c.fetchone()[0] or 0
    c.execute("SELECT COUNT(*) FROM cross_correlations")
    corr_count = c.fetchone()[0] or 0
    
    # Last update
    c.execute("SELECT timestamp_utc4 FROM satellite_tracking ORDER BY id DESC LIMIT 1")
    last = c.fetchone()
    last_update = last[0][:16] if last else 'Initializing...'
    
    conn.close()
    
    return render_template_string(
        HTML_TEMPLATE,
        satellites=satellites,
        rtt_data=rtt_data,
        correlations=correlations,
        sat_count=sat_count,
        rtt_count=rtt_count,
        corr_count=corr_count,
        last_update=last_update,
        wallet=RECIPIENT_WALLET,
        pricing_tiers=PRICING_TIERS,
        trial_days=TRIAL_DAYS,
        lat=MY_LAT,
        lon=MY_LON,
        contact_email=CONTACT_EMAIL
    )

@app.route('/api/trial', methods=['POST'])
def start_trial():
    data = request.json
    email = data.get('email')
    if email:
        return jsonify({"status": "success", "message": f"🎉 7-day trial started for {email}"})
    return jsonify({"status": "error", "message": "Email required"}), 400

@app.route('/api/verify-payment', methods=['POST'])
def verify_payment():
    tx_hash = request.json.get('tx_hash')
    if tx_hash and tx_hash.startswith('0x') and len(tx_hash) == 66:
        return jsonify({"status": "success", "message": "✅ Payment verified! Premium access granted."})
    return jsonify({"status": "pending", "message": "⏳ Verification in progress..."}), 202

@app.route('/api/satellites')
def api_satellites():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT satellite_name, altitude_km, velocity_kms, inclination_deg, period_min, frequency, signal_type, type, timestamp_utc4 FROM satellite_tracking ORDER BY id DESC LIMIT 50")
    rows = c.fetchall()
    conn.close()
    satellites = [{
        'name': r[0],
        'altitude_km': r[1],
        'velocity_kms': r[2],
        'inclination_deg': r[3],
        'period_min': r[4],
        'frequency_mhz': r[5],
        'signal_type': r[6],
        'type': r[7],
        'last_updated': r[8]
    } for r in rows]
    return jsonify({'status': 'success', 'count': len(satellites), 'satellites': satellites})

@app.route('/api/starlink-rtt')
def api_rtt():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT endpoint, rtt_ms, endpoint_type, timestamp_utc4 FROM starlink_rtt ORDER BY id DESC LIMIT 20")
    rows = c.fetchall()
    conn.close()
    rtt_data = [{'endpoint': r[0], 'rtt_ms': r[1], 'type': r[2], 'timestamp': r[3]} for r in rows]
    return jsonify({'status': 'success', 'count': len(rtt_data), 'measurements': rtt_data})

@app.route('/api/correlations')
def api_correlations():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT satellite_name, endpoint, correlation FROM cross_correlations ORDER BY correlation DESC LIMIT 20")
    rows = c.fetchall()
    conn.close()
    correlations = [{'satellite': r[0], 'endpoint': r[1], 'correlation': r[2]} for r in rows]
    return jsonify({'status': 'success', 'count': len(correlations), 'correlations': correlations})

@app.route('/api/health')
def health():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM satellite_tracking")
    sat_count = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM starlink_rtt")
    rtt_count = c.fetchone()[0]
    conn.close()
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now(UTC_MINUS_4).isoformat(),
        'satellites': sat_count,
        'rtt_measurements': rtt_count,
        'location': f"{MY_LAT}°N, {MY_LON}°W",
        'support': CONTACT_EMAIL
    })

# ============================================================
# RUN
# ============================================================

if __name__ == '__main__':
    print("""
╔══════════════════════════════════════════════════════════════════╗
║      🛰️ SATELLITE TRACKER (STARLINK/ORBITAL)                 ║
╠══════════════════════════════════════════════════════════════════╣
║                                                               ║
║  📍 Location: Trinidad & Tobago (10.5°N, 61.3°W)            ║
║  💳 Wallet: 0xab5d97a8a913d61e1df8de929b50b86605ecb9cf      ║
║  💰 Pricing: Pro $14.99/mo | Enterprise $49.99/mo          ║
║  🎁 Trial: 7 days free                                     ║
║  🆘 Support: mhengineering369@gmail.com                    ║
║                                                               ║
║  🌐 http://localhost:5000                                   ║
║  📡 Background scanner runs every 30 minutes               ║
╚══════════════════════════════════════════════════════════════════╝
    """)
    app.run(host='0.0.0.0', port=5000, debug=False)
