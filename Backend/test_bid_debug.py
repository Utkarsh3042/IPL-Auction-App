#!/usr/bin/env python3
"""
Test script to debug bid amount issues
"""
import requests
import json

BASE_URL = "http://127.0.0.1:5000"

def test_bid_flow(game_code):
    """Test the complete bid flow"""
    print(f"Testing bid flow for game: {game_code}")
    
    # 1. Get current player
    print("\n1. Getting current player...")
    response = requests.get(f"{BASE_URL}/game/{game_code}/current_player")
    if response.status_code == 200:
        current_data = response.json()
        current_player = current_data.get("player")
        if current_player:
            print(f"   Current player: {current_player['name']}")
            print(f"   Current bid: {current_player['current_bid']}")
            print(f"   Current bidder: {current_player.get('current_bidder', 'None')}")
        else:
            print("   No current player found")
            return
    else:
        print(f"   Error: {response.status_code}")
        return
    
    # 2. Check debug auction players
    print("\n2. Checking auction players data...")
    response = requests.get(f"{BASE_URL}/debug/{game_code}/auction_players")
    if response.status_code == 200:
        debug_data = response.json()
        print(f"   Total players: {debug_data.get('total_players', 0)}")
        current_from_debug = debug_data.get('current_player')
        if current_from_debug:
            print(f"   Debug current player: {current_from_debug['name']}")
            print(f"   Debug current bid: {current_from_debug['current_bid']}")
        else:
            print("   No current player in debug data")
    else:
        print(f"   Debug endpoint error: {response.status_code}")
    
    # 3. Get teams
    print("\n3. Getting teams...")
    response = requests.get(f"{BASE_URL}/game/{game_code}/teams")
    if response.status_code == 200:
        teams = response.json()
        print(f"   Found {len(teams)} teams")
        for team in teams:
            print(f"   - {team['team_name']}: ₹{team['budget']} budget")
    else:
        print(f"   Teams error: {response.status_code}")

if __name__ == "__main__":
    game_code = input("Enter game code to test: ").strip().upper()
    if game_code:
        test_bid_flow(game_code)
    else:
        print("No game code provided")