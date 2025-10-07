#!/usr/bin/env python3
"""
Real-time monitoring script for auction app
"""
import requests
import time
import json
from datetime import datetime

def monitor_health(base_url="http://127.0.0.1:5000"):
    """Monitor the health of the auction application"""
    print("🔍 Starting Auction App Monitor...")
    print("=" * 50)
    
    consecutive_failures = 0
    
    while True:
        try:
            # Check health endpoint
            response = requests.get(f"{base_url}/health", timeout=5)
            
            if response.status_code == 200:
                health_data = response.json()
                status = health_data.get('status', 'unknown')
                redis_status = health_data.get('redis', 'unknown')
                
                if status == 'healthy':
                    print(f"✅ {datetime.now().strftime('%H:%M:%S')} - Status: {status}, Redis: {redis_status}")
                    consecutive_failures = 0
                else:
                    print(f"⚠️ {datetime.now().strftime('%H:%M:%S')} - Status: {status}, Redis: {redis_status}")
                    consecutive_failures += 1
            else:
                print(f"❌ {datetime.now().strftime('%H:%M:%S')} - HTTP {response.status_code}")
                consecutive_failures += 1
                
        except requests.exceptions.ConnectionError:
            print(f"🔌 {datetime.now().strftime('%H:%M:%S')} - Connection refused (server down?)")
            consecutive_failures += 1
        except requests.exceptions.Timeout:
            print(f"⏱️ {datetime.now().strftime('%H:%M:%S')} - Request timeout")
            consecutive_failures += 1
        except Exception as e:
            print(f"💥 {datetime.now().strftime('%H:%M:%S')} - Unexpected error: {e}")
            consecutive_failures += 1
        
        # Alert on multiple consecutive failures
        if consecutive_failures >= 3:
            print(f"🚨 ALERT: {consecutive_failures} consecutive failures detected!")
        
        time.sleep(5)  # Check every 5 seconds

def test_game_flow(base_url="http://127.0.0.1:5000", game_code=None):
    """Test a complete game flow"""
    if not game_code:
        game_code = input("Enter game code to test (or press Enter to skip): ").strip()
        if not game_code:
            return
    
    print(f"\n🎮 Testing game flow for: {game_code}")
    print("-" * 30)
    
    endpoints = [
        f"/game/{game_code}/status",
        f"/game/{game_code}/current_player",
        f"/game/{game_code}/teams",
        f"/debug/{game_code}/full_state"
    ]
    
    for endpoint in endpoints:
        try:
            response = requests.get(f"{base_url}{endpoint}", timeout=5)
            if response.status_code == 200:
                print(f"✅ {endpoint} - OK")
            else:
                print(f"❌ {endpoint} - HTTP {response.status_code}")
        except Exception as e:
            print(f"💥 {endpoint} - Error: {e}")

if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        if sys.argv[1] == "test":
            test_game_flow()
        else:
            print("Usage: python monitor.py [test]")
    else:
        try:
            monitor_health()
        except KeyboardInterrupt:
            print("\n👋 Monitor stopped by user")