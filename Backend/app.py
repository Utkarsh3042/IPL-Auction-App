import eventlet
eventlet.monkey_patch()

import os
import random
import string
import json
from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_socketio import SocketIO, emit, join_room, leave_room
from datetime import datetime
from redis_manager import RedisGameManager

app = Flask(__name__)

# CORS Configuration
cors_origins = os.environ.get('CORS_ORIGINS', '*').split(',')
CORS(app, 
     origins=cors_origins,
     methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
     allow_headers=['Content-Type', 'Authorization'],
     supports_credentials=True)

# SocketIO Configuration  
socketio = SocketIO(
    app, 
    cors_allowed_origins=cors_origins,
    logger=False,
    engineio_logger=False,
    ping_timeout=30,
    ping_interval=10,
    async_mode='eventlet',
    transports = ['websocket','polling'],
    upgrade_timeout=10,
    max_http_buffer_size=1000000
)

# Initialize Redis Game Manager
redis_url = os.environ.get('REDIS_URL', 'redis://localhost:6379')
game_manager = RedisGameManager(redis_url=redis_url)

# IPL Teams
IPL_TEAMS = [
    "Mumbai Indians",
    "Chennai Super Kings", 
    "Royal Challengers Bangalore",
    "Kolkata Knight Riders",
    "Delhi Capitals",
    "Punjab Kings",
    "Rajasthan Royals",
    "Sunrisers Hyderabad",
    "Gujarat Titans",
    "Lucknow Super Giants"
]

def generate_game_code():
    """Generate a unique 6-character game code"""
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

# ---------- Game Management APIs ----------

@app.route("/create_game", methods=["POST"])
def create_game():
    """Create a new game and return game code"""
    data = request.json or {}
    creator_name = data.get("creator_name", "Anonymous")
    
    game_code = generate_game_code()
    
    # Ensure unique game code
    while game_manager.redis.exists(f"game:{game_code}"):
        game_code = generate_game_code()
    
    result = game_manager.create_game(game_code, creator_name)
    
    print(f"🎮 New game created: {game_code} by {creator_name}")
    print(f"🎲 Players have been randomized for this auction")
    
    return jsonify({
        "message": "Game created successfully",
        "game_code": game_code,
        "game_id": game_code  # For compatibility with frontend
    })

@app.route("/join_game", methods=["POST"])
def join_game():
    """Join a game with a game code and select a team"""
    data = request.json
    game_code = data.get("game_code")
    player_name = data.get("player_name")
    team_name = data.get("team_name")
    
    if not all([game_code, player_name, team_name]):
        return jsonify({"error": "Missing required fields"}), 400
    
    if team_name not in IPL_TEAMS:
        return jsonify({"error": "Invalid team name"}), 400
    
    result = game_manager.join_game(game_code, player_name, team_name)
    
    if "error" in result:
        return jsonify(result), 400
    
    return jsonify(result)

@app.route("/game/<game_code>/status", methods=["GET"])
def get_game_status(game_code):
    """Get game status and players"""
    result = game_manager.get_game_status(game_code)
    
    if "error" in result:
        return jsonify(result), 404
    
    return jsonify(result)

@app.route("/game/<game_code>/is_creator", methods=["POST"])
def check_creator(game_code):
    """Check if a player is the game creator"""
    data = request.json
    player_name = data.get("player_name")
    
    if not player_name:
        return jsonify({"error": "Player name required"}), 400
    
    is_creator = game_manager.is_creator(game_code, player_name)
    
    return jsonify({"is_creator": is_creator})

@app.route("/game/<game_code>/start", methods=["POST"])
def start_game(game_code):
    """Start the auction"""
    result = game_manager.start_game(game_code)
    
    if "error" in result:
        return jsonify(result), 400
    
    # Broadcast to all players that the game has started
    print(f"Broadcasting game_started event to room {game_code}")
    socketio.emit('game_started', {
        'game_code': game_code,
        'message': '🚀 Auction has started!'
    }, room=game_code)
    
    print(f"Game {game_code} started successfully")
    return jsonify(result)

@app.route("/game/<game_code>/current_player", methods=["GET"])
def get_current_player(game_code):
    """Get the current player being auctioned with bid increment info"""
    result = game_manager.get_current_player(game_code)
    
    # Add bid increment information if there's an active player
    if "player" in result and result["player"]:
        current_bid = result["player"]["current_bid"]
        next_increment = game_manager.get_bid_increment(current_bid)
        next_bid_amount = game_manager.calculate_next_bid_amount(current_bid)
        
        result["bid_info"] = {
            "current_increment": next_increment,
            "next_bid_amount": next_bid_amount,
            "increment_rules": {
                "0-100L": "₹5L increment",
                "100-200L": "₹10L increment", 
                "200-500L": "₹20L increment",
                "500L+": "₹25L increment"
            }
        }
    
    return jsonify(result)

@app.route("/game/<game_code>/teams", methods=["GET"])
def get_game_teams(game_code):
    """Get all teams in the game with their budgets"""
    teams = game_manager.get_teams(game_code)
    return jsonify(teams)

@app.route("/game/<game_code>/team/<team_name>/players", methods=["GET"])
def get_team_players(game_code, team_name):
    """Get all players bought by a specific team"""
    result = game_manager.get_team_players(game_code, team_name)
    
    if "error" in result:
        return jsonify(result), 404
    
    return jsonify(result)

@app.route("/game/<game_code>/team/<team_name>/status", methods=["GET"])
def get_team_player_status(game_code, team_name):
    """Get team's status for current player (whether they've backed off)"""
    result = game_manager.get_team_status(game_code, team_name)
    return jsonify(result)

# ---------- Bidding APIs ----------

@app.route("/game/<game_code>/bid", methods=["POST"])
def place_bid(game_code):
    """Place a bid on the current player with automatic increment"""
    data = request.json
    team_name = data.get("team_name")
    
    print(f"=== BID ENDPOINT CALLED ===")
    print(f"Game: {game_code}, Team: {team_name}")
    
    if not team_name:
        return jsonify({"error": "Team name required"}), 400
    
    # Place the bid (amount is calculated automatically)
    result = game_manager.place_bid(game_code, team_name)
    
    if "error" in result:
        print(f"Bid failed: {result['error']}")
        return jsonify(result), 400
    
    print("Bid placed successfully, getting fresh current player data...")
    
    # Get FRESH current player data after the bid
    current_player_data = game_manager.get_current_player(game_code)
    current_player = current_player_data.get("player")
    
    if current_player:
        print(f"Broadcasting new_bid: player={current_player['name']}, bidder={team_name}")
        print(f"Updated current_bid in data: {current_player['current_bid']}")
        print(f"Updated current_bidder in data: {current_player['current_bidder']}")
        
        # Calculate next increment for display
        next_increment = game_manager.get_bid_increment(current_player['current_bid'])
        
        # Emit real-time update with the LATEST data
        socketio.emit('new_bid', {
            'game_code': game_code,
            'player_name': current_player['name'],
            'bidder': team_name,
            'bid_amount': current_player['current_bid'],  # Use the updated amount from Redis
            'current_bidder': current_player['current_bidder'],
            'next_increment': next_increment
        }, room=game_code)
        
        print("new_bid event emitted successfully")
    else:
        print("ERROR: No current player found after bid placement")
    
    return jsonify(result)

@app.route("/game/<game_code>/sell_player", methods=["POST"])
def sell_player(game_code):
    """Sell current player to highest bidder and move to next"""
    result = game_manager._sell_player(game_code, auto_sell=False)
    
    if "error" in result:
        return jsonify(result), 400
    
    # Emit real-time update
    socketio.emit('player_sold', {
        'game_code': game_code,
        'player_name': result['player_sold'],
        'sold_to': result['sold_to'],
        'sold_price': result['sold_price'],
        'game_finished': result['game_finished'],
        'auto_sold': result.get('auto_sold', False)
    }, room=game_code)
    
    return jsonify({
        "message": "Player sold successfully",
        "game_finished": result['game_finished']
    })

@app.route("/game/<game_code>/skip_player", methods=["POST"])
def skip_player(game_code):
    """Skip current player (no bids) and move to next"""
    result = game_manager._skip_player(game_code, auto_skip=False)
    
    if "error" in result:
        return jsonify(result), 400
    
    # Emit real-time update
    socketio.emit('player_skipped', {
        'game_code': game_code,
        'player_name': result['player_skipped'],
        'game_finished': result['game_finished'],
        'auto_skipped': result.get('auto_skipped', False)
    }, room=game_code)
    
    return jsonify({
        "message": "Player skipped",
        "game_finished": result['game_finished']
    })

@app.route("/game/<game_code>/back_off", methods=["POST", "OPTIONS"])
def back_off_from_bidding(game_code):
    """Allow a team to back off from bidding on current player"""
    if request.method == 'OPTIONS':
        return '', 200
    
    data = request.json
    team_name = data.get("team_name")
    
    if not team_name:
        return jsonify({"error": "Team name required"}), 400
    
    result = game_manager.back_off(game_code, team_name)
    
    if "error" in result:
        return jsonify(result), 400
    
    # Emit real-time updates via socket as well
    socketio.emit('back_off_event', {
        'team_name': team_name,
        'message': result["message"]
    }, room=game_code)
    
    # Check for auto-skip or auto-sell (same logic as socket handler)
    if "player_skipped" in result:
        skip_event = {
            'game_code': game_code,
            'player_name': result['player_skipped'],
            'game_finished': result['game_finished'],
            'auto_skipped': result.get('auto_skipped', False)
        }
        
        if result.get('next_player'):
            skip_event['next_player'] = result['next_player']
        
        socketio.emit('player_skipped', skip_event, room=game_code)
        
    elif "player_sold" in result:
        socketio.emit('player_sold', {
            'game_code': game_code,
            'player_name': result['player_sold'],
            'sold_to': result['sold_to'],
            'sold_price': result['sold_price'],
            'game_finished': result['game_finished'],
            'auto_sold': result.get('auto_sold', False)
        }, room=game_code)
    
    return jsonify(result)

# ---------- Socket Events ----------

@socketio.on('connect')
def handle_connect():
    print(f"Client connected: {request.sid}")
    # Send welcome message to confirm connection
    emit('connection_confirmed', {
        'status': 'connected',
        'message': 'Successfully connected to auction server'
    })

@socketio.on('disconnect')
def handle_disconnect():
    print(f"Client disconnected: {request.sid}")

@socketio.on_error_default
def default_error_handler(e):
    print(f"Socket error: {e}")
    print(f"Request: {request}")
    import traceback
    traceback.print_exc()

@socketio.on('join_game_room')
def handle_join_game_room(data):
    try:
        game_code = data.get('game_code')
        team_name = data.get('team_name')
        
        if not game_code or not team_name:
            print(f"Missing data: game_code={game_code}, team_name={team_name}")
            return
        
        join_room(game_code)
        print(f"Player {team_name} (session {request.sid}) joined room {game_code}")
        
        # Check if game exists and get player info
        game_status = game_manager.get_game_status(game_code)
        if "error" not in game_status:
            # Find player name for this team
            player_name = None
            for player in game_status["players"]:
                if player["team_name"] == team_name:
                    player_name = player["player_name"]
                    break
            
            if player_name:
                print(f"Broadcasting player_joined for {player_name} as {team_name} to room {game_code}")
                # Broadcast that this player joined the auction room
                socketio.emit('player_joined', {
                    'game_code': game_code,
                    'team_name': team_name,
                    'player_name': player_name
                }, room=game_code)
                
                # If game is already active, inform this player immediately
                if game_status["game"]["status"] == "active":
                    print(f"Game already active, informing {team_name} directly")
                    socketio.emit('game_started', {
                        'game_code': game_code,
                        'message': '🚀 Auction is already in progress!'
                    }, room=request.sid)  # Send only to this specific player
            else:
                print(f"No player found for team {team_name} in game {game_code}")
        else:
            print(f"No game found with code {game_code}: {game_status}")
        
        # Also emit a simple message to test if room broadcasting works
        print(f"Broadcasting join message to room {game_code}")
        # Only broadcast join message if it's meaningful (don't spam the feed)
        # socketio.emit('message', {
        #     'msg': f"{team_name} joined the auction room"
        # }, room=game_code)
        print(f"Team {team_name} joined room {game_code} (join message suppressed to reduce feed noise)")
        
    except Exception as e:
        print(f"Error in join_game_room: {e}")
        import traceback
        traceback.print_exc()

@socketio.on('leave_game_room')
def handle_leave_game_room(data):
    try:
        game_code = data.get('game_code')
        team_name = data.get('team_name')
        
        if not game_code or not team_name:
            return
            
        leave_room(game_code)
        # Suppress leave messages to reduce noise in live feed
        # socketio.emit('message', {
        #     'msg': f"{team_name} left the auction room"
        # }, room=game_code)
        print(f"Team {team_name} left room {game_code} (leave message suppressed)")
    except Exception as e:
        print(f"Error in leave_game_room: {e}")

@socketio.on('back_off')
def handle_back_off(data):
    try:
        game_code = data.get('game_code')
        team_name = data.get('team_name')
        
        if not all([game_code, team_name]):
            return
        
        print(f"Team {team_name} backing off in game {game_code}")
        
        result = game_manager.back_off(game_code, team_name)
        
        # Emit back off message
        socketio.emit('back_off_event', {
            'team_name': team_name,
            'message': result["message"]
        }, room=game_code)
        
        # Check for auto-skip or auto-sell
        if "player_skipped" in result:
            print(f"Broadcasting player_skipped for {result['player_skipped']}")
            skip_event = {
                'game_code': game_code,
                'player_name': result['player_skipped'],
                'game_finished': result['game_finished'],
                'auto_skipped': result.get('auto_skipped', False)
            }
            
            # Include next player info if available
            if result.get('next_player'):
                skip_event['next_player'] = result['next_player']
                print(f"Next player: {result['next_player']['name']}")
            
            socketio.emit('player_skipped', skip_event, room=game_code)
            
        elif "player_sold" in result:
            socketio.emit('player_sold', {
                'game_code': game_code,
                'player_name': result['player_sold'],
                'sold_to': result['sold_to'],
                'sold_price': result['sold_price'],
                'game_finished': result['game_finished'],
                'auto_sold': result.get('auto_sold', False)
            }, room=game_code)
            
    except Exception as e:
        print(f"Error in back_off: {e}")

# ---------- Utility APIs ----------

@app.route("/available_teams", methods=["GET"])
def get_available_teams():
    """Get list of all IPL teams"""
    return jsonify(IPL_TEAMS)

@app.route("/test_broadcast/<game_code>", methods=["POST"])
def test_broadcast(game_code):
    """Test broadcasting to a game room"""
    data = request.json or {}
    message = data.get("message", "Test broadcast message")
    
    print(f"Broadcasting test message to room {game_code}: {message}")
    socketio.emit('message', {
        'msg': message,
        'type': 'test'
    }, room=game_code)
    
    return jsonify({"message": "Broadcast sent", "game_code": game_code})

@app.route("/debug/<game_code>/auction_players", methods=["GET"])
def debug_auction_players(game_code):
    """Debug endpoint to see all auction players data"""
    try:
        auction_players_data = game_manager.redis.get(f"game:{game_code}:auction_players")
        if not auction_players_data:
            return jsonify({"error": "No auction players found"})
        
        auction_players = json.loads(auction_players_data)
        return jsonify({
            "game_code": game_code,
            "total_players": len(auction_players),
            "current_player": next((p for p in auction_players if p["is_active"] and not p["sold_to"]), None),
            "first_10_players": [{"name": p["name"], "role": p["role"], "base_price": p["base_price"]} 
                               for p in auction_players[:10]],
            "randomization_note": "Players are randomized for each new game",
            "all_players": auction_players
        })
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route("/debug/<game_code>/player_order", methods=["GET"])
def debug_player_order(game_code):
    """Debug endpoint to see just the player order"""
    try:
        auction_players_data = game_manager.redis.get(f"game:{game_code}:auction_players")
        if not auction_players_data:
            return jsonify({"error": "No auction players found"})
        
        auction_players = json.loads(auction_players_data)
        player_order = []
        for i, player in enumerate(auction_players):
            status = "SOLD" if player["sold_to"] else ("ACTIVE" if player["is_active"] else "PENDING")
            player_order.append({
                "position": i + 1,
                "name": player["name"],
                "role": player["role"],
                "base_price": player["base_price"],
                "status": status,
                "sold_to": player["sold_to"] if player["sold_to"] else None
            })
        
        return jsonify({
            "game_code": game_code,
            "total_players": len(auction_players),
            "randomization_note": "Player order is randomized for each new game",
            "player_order": player_order
        })
    except Exception as e:
        return jsonify({"error": str(e)})

# ---------- Health Check ----------

@app.route("/health", methods=["GET"])
def health_check():
    """Health check endpoint"""
    try:
        game_manager.redis.ping()
        return jsonify({
            "status": "healthy",
            "redis": "connected",
            "timestamp": datetime.now().isoformat()
        }), 200
    except Exception as e:
        return jsonify({
            "status": "unhealthy", 
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        }), 503

@app.route("/debug/<game_code>/full_state", methods=["GET"])
def debug_full_state(game_code):
    """Debug endpoint to see complete game state"""
    try:
        game_status = game_manager.get_game_status(game_code)
        current_player = game_manager.get_current_player(game_code)
        teams = game_manager.get_teams(game_code)
        
        return jsonify({
            "game_code": game_code,
            "game_status": game_status,
            "current_player": current_player,
            "teams": teams,
            "timestamp": datetime.now().isoformat()
        })
    except Exception as e:
        return jsonify({"error": str(e), "timestamp": datetime.now().isoformat()})

# ---------- Run ----------
if __name__ == "__main__":
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_ENV') != 'production'
    
    if os.environ.get('FLASK_ENV') == 'production':
        # Production mode - let Gunicorn handle it
        print("Production mode: Use Gunicorn to start the app")
    else:
        # Development mode
        socketio.run(app, host="0.0.0.0", port=port, debug=debug)