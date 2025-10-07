#!/usr/bin/env python3
"""
Test script for auto-skip functionality
"""
import json
import time
from redis_manager import RedisGameManager

def test_auto_skip():
    """Test auto-skip functionality directly with Redis"""
    print("🧪 Testing Auto-Skip with Redis Manager")
    print("=" * 50)
    
    # Initialize
    game_manager = RedisGameManager()
    game_code = input("Enter active game code: ").strip().upper()
    if not game_code:
        print("No game code provided")
        return
    
    # Check if game exists
    game_status = game_manager.get_game_status(game_code)
    if "error" in game_status:
        print(f"❌ Game {game_code} not found.")
        return
    
    print(f"✅ Game found: {game_code}")
    
    # Get current player
    current_player_data = game_manager.get_current_player(game_code)
    if "error" in current_player_data:
        print(f"❌ Error getting current player: {current_player_data}")
        return
    
    current_player = current_player_data.get("player")
    if not current_player:
        print("❌ No active player")
        return
    
    print(f"🎯 Current player: {current_player['name']} (Base: ₹{current_player['base_price']})")
    
    # Get all teams
    teams_data = game_manager.get_teams(game_code)
    teams = teams_data.get("teams", [])
    print(f"👥 Teams in game: {len(teams)}")
    for team in teams:
        print(f"   - {team['name']} (Budget: ₹{team['budget']})")
    
    print(f"\n🔄 Simulating all teams backing off from {current_player['name']}...")
    
    # Simulate all teams backing off
    for i, team in enumerate(teams):
        team_name = team['name']
        print(f"\n📤 {team_name} backing off...")
        
        result = game_manager.back_off(game_code, team_name)
        print(f"   Result: {json.dumps(result, indent=2)}")
        
        if "player_skipped" in result:
            print(f"✅ AUTO-SKIP TRIGGERED! Player {result['player_skipped']} was skipped")
            if "next_player" in result:
                next_player = result["next_player"]
                print(f"🎯 Next player activated: {next_player['name']}")
            elif result.get("game_finished"):
                print("🏁 Game finished - no more players")
            break
        
        time.sleep(0.5)
    
    # Check final state
    print(f"\n=== Final State ===")
    final_player_data = game_manager.get_current_player(game_code)
    if "error" not in final_player_data and final_player_data.get("player"):
        final_player = final_player_data["player"]
        print(f"Current active player: {final_player['name']}")
    else:
        print("No active player (game may be finished)")

if __name__ == "__main__":
    test_auto_skip()