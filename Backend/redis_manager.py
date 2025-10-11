import os
import redis
from redis.connection import ConnectionPool
import json
import csv
import time
import random
from datetime import datetime
from typing import Dict, List, Optional, Any

class RedisGameManager:
    def __init__(self, redis_url=None):
        redis_url = redis_url or os.environ.get('REDIS_URL', 'redis://localhost:6379')
        
        # Use connection pooling for better performance
        if 'localhost' in redis_url:
            self.pool = ConnectionPool(host='127.0.0.1', port=6379, db=0, max_connections=10)
        else:
            self.pool = ConnectionPool.from_url(
                redis_url, 
                max_connections=10,
                retry_on_timeout=True,
                socket_timeout=5,
                socket_connect_timeout=5
            )
        
        self.redis = redis.Redis(connection_pool=self.pool, decode_responses=True)
        self.default_ttl = 86400  # 1 day game expiry
        
        # Test connection on initialization
        try:
            self.redis.ping()
            print("✅ Redis connection with pooling successful")
        except Exception as e:
            print(f"❌ Redis connection failed: {e}")
            raise e
        
    def _safe_redis_operation(self, operation_func, *args, **kwargs):
        """Wrapper for Redis operations with retry logic"""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                return operation_func(*args, **kwargs)
            except redis.ConnectionError as e:
                print(f"Redis connection error (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt == max_retries - 1:
                    raise
                time.sleep(0.1 * (attempt + 1))  # Exponential backoff
            except Exception as e:
                print(f"Redis operation error: {e}")
                raise
        
    def create_game(self, game_code: str, creator_name: str) -> Dict:
        """Create a new game with Redis"""
        game_data = {
            "game_code": game_code,
            "creator_name": creator_name,
            "status": "waiting",
            "current_player_index": 0,
            "created_at": datetime.now().isoformat()
        }
        
        # Store game with TTL
        self.redis.setex(f"game:{game_code}", self.default_ttl, json.dumps(game_data))
        
        # Load auction players from CSV
        self._load_auction_players(game_code)
        
        return {"game_code": game_code, "message": "Game created successfully"}
    
    def _load_auction_players(self, game_code: str):
        """Load players from CSV into Redis with randomized order"""
        players = []
        try:
            with open("players.csv", "r") as f:
                reader = csv.DictReader(f)
                for i, row in enumerate(reader):
                    player_data = {
                        "id": i + 1,
                        "name": row["name"],
                        "role": row["role"],
                        "base_price": int(row["base_price"]),
                        "current_bid": int(row["base_price"]),
                        "current_bidder": None,
                        "sold_to": None,
                        "sold_price": None,
                        "is_active": False  # Will activate first player after shuffling
                    }
                    players.append(player_data)
            
            # Randomize the player order for each new auction
            random.shuffle(players)
            print(f"🎲 Player list randomized for game {game_code}")
            
            # Activate the first player in the randomized list
            if players:
                players[0]["is_active"] = True
                print(f"First player activated: {players[0]['name']}")
            
            # Store all players as JSON list
            self.redis.setex(f"game:{game_code}:auction_players", self.default_ttl, json.dumps(players))
        except FileNotFoundError:
            print("players.csv not found, creating empty player list")
            self.redis.setex(f"game:{game_code}:auction_players", self.default_ttl, json.dumps([]))
    
    def join_game(self, game_code: str, player_name: str, team_name: str) -> Dict:
        """Add a player to game"""
        # Check if game exists
        game_data = self.redis.get(f"game:{game_code}")
        if not game_data:
            return {"error": "Game not found"}
        
        game = json.loads(game_data)
        
        if game["status"] != "waiting":
            return {"error": "Game has already started"}
        
        # Check if team already taken
        if self.redis.hexists(f"game:{game_code}:players", team_name):
            return {"error": "Team already selected"}
        
        # Check max players
        player_count = self.redis.hlen(f"game:{game_code}:players")
        if player_count >= 10:
            return {"error": "Game is full"}
        
        # Add player
        player_data = {
            "player_name": player_name,
            "team_name": team_name,
            "budget": 8000,
            "joined_at": datetime.now().isoformat()
        }
        
        self.redis.hset(f"game:{game_code}:players", team_name, json.dumps(player_data))
        self.redis.expire(f"game:{game_code}:players", self.default_ttl)
        
        return {
            "message": "Successfully joined game", 
            "team": team_name, 
            "budget": 8000,
            "game_id": game_code  # For compatibility
        }
    
    def get_game_status(self, game_code: str) -> Dict:
        """Get game status and players"""
        game_data = self.redis.get(f"game:{game_code}")
        if not game_data:
            return {"error": "Game not found"}
        
        game = json.loads(game_data)
        
        # Get all players
        players_data = self.redis.hgetall(f"game:{game_code}:players")
        players = [json.loads(data) for data in players_data.values()]
        
        # Get available teams (hardcoded IPL teams)
        IPL_TEAMS = [
            "Mumbai Indians", "Chennai Super Kings", "Royal Challengers Bangalore",
            "Kolkata Knight Riders", "Delhi Capitals", "Punjab Kings",
            "Rajasthan Royals", "Sunrisers Hyderabad", "Gujarat Titans", "Lucknow Super Giants"
        ]
        
        taken_teams = list(players_data.keys())
        available_teams = [team for team in IPL_TEAMS if team not in taken_teams]
        
        return {
            "game": game,
            "players": players,
            "available_teams": available_teams
        }
    
    def is_creator(self, game_code: str, player_name: str) -> bool:
        """Check if player is game creator"""
        game_data = self.redis.get(f"game:{game_code}")
        if not game_data:
            return False
        
        game = json.loads(game_data)
        return game.get("creator_name") == player_name
    
    def start_game(self, game_code: str) -> Dict:
        """Start the auction"""
        game_data = self.redis.get(f"game:{game_code}")
        if not game_data:
            return {"error": "Game not found"}
        
        game = json.loads(game_data)
        
        if game["status"] != "waiting":
            return {"error": "Game already started"}
        
        # Check minimum players
        player_count = self.redis.hlen(f"game:{game_code}:players")
        if player_count < 2:
            return {"error": "Need at least 2 players to start"}
        
        # Update game status
        game["status"] = "active"
        self.redis.setex(f"game:{game_code}", self.default_ttl, json.dumps(game))
        
        # Ensure first player is active (double-check)
        auction_players_data = self.redis.get(f"game:{game_code}:auction_players")
        if auction_players_data:
            auction_players = json.loads(auction_players_data)
            # Make sure at least one player is active
            active_players = [p for p in auction_players if p["is_active"]]
            if not active_players and auction_players:
                # Activate first player if none are active
                auction_players[0]["is_active"] = True
                self.redis.setex(f"game:{game_code}:auction_players", self.default_ttl, json.dumps(auction_players))
                print(f"Activated first player: {auction_players[0]['name']}")
            
            # Log the randomized player order for this auction
            first_5_players = [p['name'] for p in auction_players[:5]]
            print(f"🎲 Auction starting with randomized player order:")
            print(f"   First 5 players: {', '.join(first_5_players)}")
            print(f"   Total players in auction: {len(auction_players)}")
        
        return {"message": "Game started successfully"}
    
    def get_current_player(self, game_code: str) -> Dict:
        """Get current active player"""
        game_data = self.redis.get(f"game:{game_code}")
        if not game_data:
            return {"player": None, "bid_history": []}
        
        game = json.loads(game_data)
        if game["status"] != "active":
            return {"player": None, "bid_history": []}
        
        # Get auction players
        auction_players_data = self.redis.get(f"game:{game_code}:auction_players")
        if not auction_players_data:
            return {"player": None, "bid_history": []}
        
        auction_players = json.loads(auction_players_data)
        current_player = next((p for p in auction_players if p["is_active"] and not p["sold_to"]), None)
        
        if not current_player:
            print(f"No current player found in game {game_code}")
            return {"player": None, "bid_history": []}
        
        print(f"Current player: {current_player['name']}, bid: {current_player['current_bid']}, bidder: {current_player.get('current_bidder', 'None')}")
        
        # Get bid history
        bid_history_data = self.redis.lrange(f"game:{game_code}:bid_history:{current_player['name']}", 0, -1)
        bid_history = [json.loads(bid) for bid in reversed(bid_history_data)]  # Most recent first
        
        return {"player": current_player, "bid_history": bid_history}
    
    def get_teams(self, game_code: str) -> List[Dict]:
        """Get all teams with budgets"""
        players_data = self.redis.hgetall(f"game:{game_code}:players")
        return [json.loads(data) for data in players_data.values()]
    
    def get_team_players(self, game_code: str, team_name: str) -> Dict:
        """Get all players bought by a specific team"""
        # Check if team exists
        team_data = self.redis.hget(f"game:{game_code}:players", team_name)
        if not team_data:
            return {"error": "Team not found in game"}
        
        team = json.loads(team_data)
        
        # Get auction players and filter by sold_to
        auction_players_data = self.redis.get(f"game:{game_code}:auction_players")
        if not auction_players_data:
            return {
                "team_name": team_name,
                "budget": team["budget"],
                "players": [],
                "total_spent": 0,
                "players_count": 0
            }
        
        auction_players = json.loads(auction_players_data)
        bought_players = [p for p in auction_players if p["sold_to"] == team_name]
        
        # Sort by sold price descending
        bought_players.sort(key=lambda x: x["sold_price"] or 0, reverse=True)
        
        total_spent = sum(p["sold_price"] for p in bought_players if p["sold_price"])
        
        return {
            "team_name": team_name,
            "budget": team["budget"],
            "players": bought_players,
            "total_spent": total_spent,
            "players_count": len(bought_players)
        }
    
    def get_team_status(self, game_code: str, team_name: str) -> Dict:
        """Check if team has backed off for current player"""
        current_player_data = self.get_current_player(game_code)
        current_player = current_player_data.get("player")
        
        if not current_player:
            return {"has_backed_off": False, "current_player": None}
        
        # Check if team is in backed off set
        has_backed_off = self.redis.sismember(
            f"game:{game_code}:backed_off:{current_player['name']}", 
            team_name
        )
        
        return {
            "has_backed_off": has_backed_off,
            "current_player": current_player['name']
        }
    
    def calculate_next_bid_amount(self, current_bid: int) -> int:
        """Calculate the next bid amount based on increment rules"""
        if current_bid < 100:  # Below 100 lakhs
            increment = 5
        elif current_bid < 200:  # 100-200 lakhs
            increment = 10
        elif current_bid < 500:  # 200-500 lakhs
            increment = 20
        else:  # 500+ lakhs
            increment = 25
        
        return current_bid + increment
    
    def get_bid_increment(self, current_bid: int) -> int:
        """Get the increment amount for the current bid level"""
        if current_bid < 100:  # Below 100 lakhs
            return 5
        elif current_bid < 200:  # 100-200 lakhs
            return 10
        elif current_bid < 500:  # 200-500 lakhs
            return 20
        else:  # 500+ lakhs
            return 25
    
    def place_bid(self, game_code: str, team_name: str, bid_amount: int = None) -> Dict:
        """Place a bid on current player with automatic increment"""
        try:
            print(f"Placing bid: game={game_code}, team={team_name}")
            
            # Get current player
            current_player_data = self.get_current_player(game_code)
            current_player = current_player_data.get("player")
            
            if not current_player:
                return {"error": "No active player"}
            
            current_bid = current_player['current_bid']
            # Calculate next bid amount automatically
            next_bid_amount = self.calculate_next_bid_amount(current_bid)
            
            print(f"Current player: {current_player['name']}, current bid: {current_bid}, next bid: {next_bid_amount}")
            
            # Check team budget
            team_data = self.redis.hget(f"game:{game_code}:players", team_name)
            if not team_data:
                return {"error": "Team not found"}
            
            team = json.loads(team_data)
            if team["budget"] < next_bid_amount:
                return {"error": f"Insufficient budget. Required: ₹{next_bid_amount} Lakhs, Available: ₹{team['budget']} Lakhs"}
            
            # Update auction players
            auction_players_data = self.redis.get(f"game:{game_code}:auction_players")
            if not auction_players_data:
                return {"error": "No auction data found"}
            
            auction_players = json.loads(auction_players_data)
            player_updated = False
            
            for i, player in enumerate(auction_players):
                if player["name"] == current_player["name"]:
                    print(f"Found player {player['name']}, updating bid from {player['current_bid']} to {next_bid_amount}")
                    auction_players[i]["current_bid"] = next_bid_amount
                    auction_players[i]["current_bidder"] = team_name
                    player_updated = True
                    print(f"Updated player: {auction_players[i]}")
                    break
            
            if not player_updated:
                return {"error": f"Could not find player {current_player['name']} to update bid"}
            
            # Save back to Redis - CRITICAL: Make sure this saves
            def save_operation():
                return self.redis.setex(
                    f"game:{game_code}:auction_players", 
                    self.default_ttl, 
                    json.dumps(auction_players)
                )
            
            save_result = self._safe_redis_operation(save_operation)
            print(f"Redis save result: {save_result}")
            
            # Verify the save worked by reading it back
            def verify_operation():
                return self.redis.get(f"game:{game_code}:auction_players")
            
            verification_data = self._safe_redis_operation(verify_operation)
            if verification_data:
                verification_players = json.loads(verification_data)
                current_verified = next((p for p in verification_players if p["name"] == current_player["name"]), None)
                if current_verified:
                    print(f"Verification: Player {current_verified['name']} now has bid {current_verified['current_bid']} from {current_verified['current_bidder']}")
                else:
                    print("Verification failed: Could not find player after save")
            else:
                print("Verification failed: No data found after save")
            
            # Add to bid history
            bid_data = {
                "bidder_team": team_name,
                "bid_amount": next_bid_amount,
                "timestamp": datetime.now().isoformat()
            }
            
            self.redis.lpush(f"game:{game_code}:bid_history:{current_player['name']}", json.dumps(bid_data))
            self.redis.expire(f"game:{game_code}:bid_history:{current_player['name']}", self.default_ttl)
            
            # Remove team from backed off list if they were backed off
            self.redis.srem(f"game:{game_code}:backed_off:{current_player['name']}", team_name)
            
            print(f"Bid placed successfully: {team_name} bid ₹{next_bid_amount} on {current_player['name']}")
            return {
                "message": "Bid placed successfully",
                "bid_amount": next_bid_amount,
                "next_increment": self.get_bid_increment(next_bid_amount)
            }
            
        except Exception as e:
            print(f"Error in place_bid: {e}")
            import traceback
            traceback.print_exc()
            return {"error": str(e)}
    
    def back_off(self, game_code: str, team_name: str) -> Dict:
        """Handle team backing off from current player"""
        current_player_data = self.get_current_player(game_code)
        current_player = current_player_data.get("player")
        
        if not current_player:
            return {"error": "No active player"}
        
        # Add team to backed off set for this player
        self.redis.sadd(f"game:{game_code}:backed_off:{current_player['name']}", team_name)
        self.redis.expire(f"game:{game_code}:backed_off:{current_player['name']}", self.default_ttl)
        
        # Check total teams and backed off teams
        total_teams = self.redis.hlen(f"game:{game_code}:players")
        backed_off_teams = self.redis.scard(f"game:{game_code}:backed_off:{current_player['name']}")
        
        result = {"message": f"{team_name} backed off from bidding"}
        
        print(f"Back off status: {backed_off_teams}/{total_teams} teams backed off for {current_player['name']}")
        print(f"Current bidder: {current_player.get('current_bidder', 'None')}")
        
        # Check if everyone backed off - AUTO-SKIP regardless of whether there were bids
        if backed_off_teams == total_teams:
            print(f"🔄 All teams backed off from {current_player['name']} - AUTO-SKIPPING")
            skip_result = self._skip_player(game_code, auto_skip=True)
            result.update(skip_result)
        # Check if only one bidder remains and there are bids (auto-sell)
        elif (total_teams - backed_off_teams) <= 1 and current_player['current_bidder']:
            print(f"💰 Only one bidder remains for {current_player['name']} - AUTO-SELLING")
            sell_result = self._sell_player(game_code, auto_sell=True)
            result.update(sell_result)
        else:
            print(f"⏳ Auction continues: {total_teams - backed_off_teams} teams still active for {current_player['name']}")
        
        return result
    
    def _skip_player(self, game_code: str, auto_skip: bool = False) -> Dict:
        """Skip current player and move to next"""
        auction_players_data = self.redis.get(f"game:{game_code}:auction_players")
        if not auction_players_data:
            return {"error": "No auction data found"}
            
        auction_players = json.loads(auction_players_data)
        
        # Find current player and deactivate
        current_player = None
        current_index = -1
        for i, player in enumerate(auction_players):
            if player["is_active"] and not player["sold_to"]:
                player["is_active"] = False
                current_player = player
                current_index = i
                break
        
        if not current_player:
            return {"error": "No active player"}

        print(f"🔄 Skipping player: {current_player['name']} at index {current_index}")
        
        # Find next player - look for the NEXT unsold player in the list
        next_player = None
        for i in range(current_index + 1, len(auction_players)):
            player = auction_players[i]
            if not player["sold_to"]:  # Only check if not sold, don't check is_active
                player["is_active"] = True
                next_player = player
                print(f"✅ Activated next player: {player['name']} at index {i}")
                break
        
        # If we didn't find a player after current index, check from beginning
        if not next_player:
            for i in range(0, current_index):
                player = auction_players[i]
                if not player["sold_to"]:  # Only check if not sold
                    player["is_active"] = True
                    next_player = player
                    print(f"✅ Activated next player: {player['name']} at index {i} (wrapped around)")
                    break
        
        if not next_player:
            print("🏁 No more players - game finished")
        
        # Update game status if no more players
        if not next_player:
            game_data = self.redis.get(f"game:{game_code}")
            if game_data:
                game = json.loads(game_data)
                game["status"] = "finished"
                self.redis.setex(f"game:{game_code}", self.default_ttl, json.dumps(game))
        
        # Save updated players
        self.redis.setex(f"game:{game_code}:auction_players", self.default_ttl, json.dumps(auction_players))
        
        # Clear backed off set for the skipped player
        self.redis.delete(f"game:{game_code}:backed_off:{current_player['name']}")
        
        result = {
            "player_skipped": current_player["name"],
            "game_finished": next_player is None,
            "auto_skipped": auto_skip
        }
        
        # Include next player info if available
        if next_player:
            result["next_player"] = {
                "name": next_player["name"],
                "role": next_player["role"],
                "base_price": next_player["base_price"],
                "current_bid": next_player["current_bid"]
            }
            print(f"📤 Returning next player info: {next_player['name']}")
        
        return result
        
        return result
    
    def _sell_player(self, game_code: str, auto_sell: bool = False) -> Dict:
        """Sell current player to highest bidder"""
        auction_players_data = self.redis.get(f"game:{game_code}:auction_players")
        auction_players = json.loads(auction_players_data)
        
        # Find current player
        current_player = None
        for player in auction_players:
            if player["is_active"] and not player["sold_to"]:
                current_player = player
                break
        
        if not current_player or not current_player["current_bidder"]:
            return {"error": "No bidder found"}
        
        # Sell player
        current_player["sold_to"] = current_player["current_bidder"]
        current_player["sold_price"] = current_player["current_bid"]
        current_player["is_active"] = False
        
        # Update team budget
        team_data = self.redis.hget(f"game:{game_code}:players", current_player["sold_to"])
        team = json.loads(team_data)
        team["budget"] -= current_player["sold_price"]
        self.redis.hset(f"game:{game_code}:players", current_player["sold_to"], json.dumps(team))
        
        # Find next player
        next_player = None
        for player in auction_players:
            if not player["sold_to"] and not player["is_active"]:
                player["is_active"] = True
                next_player = player
                break
        
        # Update game status if no more players
        if not next_player:
            game_data = self.redis.get(f"game:{game_code}")
            game = json.loads(game_data)
            game["status"] = "finished"
            self.redis.setex(f"game:{game_code}", self.default_ttl, json.dumps(game))
        
        # Save updated players
        self.redis.setex(f"game:{game_code}:auction_players", self.default_ttl, json.dumps(auction_players))
        
        # Clear backed off set
        self.redis.delete(f"game:{game_code}:backed_off:{current_player['name']}")
        
        return {
            "player_sold": current_player["name"],
            "sold_to": current_player["sold_to"],
            "sold_price": current_player["sold_price"],
            "game_finished": next_player is None,
            "auto_sold": auto_sell
        }