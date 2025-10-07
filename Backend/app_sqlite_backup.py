from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_socketio import SocketIO, emit, join_room, leave_room
import sqlite3
import csv
import random
import string
from datetime import datetime

app = Flask(__name__)
CORS(app)
socketio = SocketIO(app, cors_allowed_origins="*")

DB_NAME = "auction.db"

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

# ---------- DB Helpers ----------
def get_db_connection():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def generate_game_code():
    """Generate a unique 6-character game code"""
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

def init_db():
    conn = get_db_connection()
    cur = conn.cursor()
    
    # Games table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS games (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_code TEXT UNIQUE,
            status TEXT DEFAULT 'waiting',
            current_player_index INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Check if creator_name column exists in games table and add it if missing
    try:
        cur.execute("SELECT creator_name FROM games LIMIT 1")
    except sqlite3.OperationalError:
        # Column doesn't exist, add it
        cur.execute("ALTER TABLE games ADD COLUMN creator_name TEXT")
    
    # Game Players (users in a game with their selected teams)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS game_players (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id INTEGER,
            player_name TEXT,
            team_name TEXT,
            budget INTEGER DEFAULT 8000,
            FOREIGN KEY (game_id) REFERENCES games (id),
            UNIQUE(game_id, team_name)
        )
    """)
    
    # Game Player Data (players available for auction in each game)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS game_player_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id INTEGER,
            name TEXT,
            role TEXT,
            base_price INTEGER,
            current_bid INTEGER,
            current_bidder TEXT,
            sold_to TEXT,
            sold_price INTEGER,
            is_active BOOLEAN DEFAULT 0,
            FOREIGN KEY (game_id) REFERENCES games (id)
        )
    """)
    
    # Bid History
    cur.execute("""
        CREATE TABLE IF NOT EXISTS bid_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id INTEGER,
            player_name TEXT,
            bidder_team TEXT,
            bid_amount INTEGER,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (game_id) REFERENCES games (id)
        )
    """)
    
    # Active Bidders (tracks who is still actively bidding on current player)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS active_bidders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game_id INTEGER,
            player_name TEXT,
            team_name TEXT,
            is_active BOOLEAN DEFAULT 1,
            FOREIGN KEY (game_id) REFERENCES games (id),
            UNIQUE(game_id, player_name, team_name)
        )
    """)
    
    conn.commit()
    conn.close()

# Initialize DB
init_db()

# ---------- Game Management APIs ----------

@app.route("/create_game", methods=["POST"])
def create_game():
    """Create a new game and return game code"""
    data = request.json or {}
    creator_name = data.get("creator_name", "Anonymous")
    
    conn = get_db_connection()
    cur = conn.cursor()
    
    game_code = generate_game_code()
    
    # Ensure unique game code
    while cur.execute("SELECT id FROM games WHERE game_code = ?", (game_code,)).fetchone():
        game_code = generate_game_code()
    
    try:
        # Try to insert with creator_name
        cur.execute("INSERT INTO games (game_code, creator_name) VALUES (?, ?)", (game_code, creator_name))
    except sqlite3.OperationalError:
        # Fallback: insert without creator_name if column doesn't exist
        cur.execute("INSERT INTO games (game_code) VALUES (?)", (game_code,))
        # Try to update with creator_name if possible
        try:
            cur.execute("UPDATE games SET creator_name = ? WHERE game_code = ?", (creator_name, game_code))
        except sqlite3.OperationalError:
            pass  # Column still doesn't exist, continue without it
    
    game_id = cur.lastrowid
    
    # Load players from CSV into this game
    with open("players.csv", "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            name = row["name"]
            base_price = int(row["base_price"])
            role = row["role"]
            cur.execute(
                "INSERT INTO game_player_data (game_id, name, role, base_price, current_bid) VALUES (?, ?, ?, ?, ?)",
                (game_id, name, role, base_price, base_price)
            )
    
    conn.commit()
    conn.close()
    
    return jsonify({
        "message": "Game created successfully",
        "game_code": game_code,
        "game_id": game_id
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
    
    conn = get_db_connection()
    cur = conn.cursor()
    
    # Check if game exists
    game = cur.execute("SELECT id, status FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    if game['status'] != 'waiting':
        conn.close()
        return jsonify({"error": "Game has already started"}), 400
    
    # Check if team is already taken
    existing_team = cur.execute(
        "SELECT id FROM game_players WHERE game_id = ? AND team_name = ?", 
        (game['id'], team_name)
    ).fetchone()
    
    if existing_team:
        conn.close()
        return jsonify({"error": "Team already selected"}), 400
    
    # Check if game is full (max 10 players)
    player_count = cur.execute(
        "SELECT COUNT(*) as count FROM game_players WHERE game_id = ?", 
        (game['id'],)
    ).fetchone()['count']
    
    if player_count >= 10:
        conn.close()
        return jsonify({"error": "Game is full"}), 400
    
    # Add player to game
    cur.execute(
        "INSERT INTO game_players (game_id, player_name, team_name, budget) VALUES (?, ?, ?, ?)",
        (game['id'], player_name, team_name, 8000)
    )
    
    conn.commit()
    conn.close()
    
    return jsonify({
        "message": "Successfully joined game",
        "game_id": game['id'],
        "team": team_name,
        "budget": 8000
    })

@app.route("/game/<game_code>/status", methods=["GET"])
def get_game_status(game_code):
    """Get game status and players"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    game = cur.execute("SELECT * FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    players = cur.execute(
        "SELECT * FROM game_players WHERE game_id = ?", 
        (game['id'],)
    ).fetchall()
    
    conn.close()
    
    return jsonify({
        "game": dict(game),
        "players": [dict(player) for player in players],
        "available_teams": [team for team in IPL_TEAMS if team not in [p['team_name'] for p in players]]
    })

@app.route("/game/<game_code>/is_creator", methods=["POST"])
def check_creator(game_code):
    """Check if a player is the game creator"""
    data = request.json
    player_name = data.get("player_name")
    
    if not player_name:
        return jsonify({"error": "Player name required"}), 400
    
    conn = get_db_connection()
    cur = conn.cursor()
    
    try:
        game = cur.execute("SELECT creator_name FROM games WHERE game_code = ?", (game_code,)).fetchone()
        if not game:
            conn.close()
            return jsonify({"error": "Game not found"}), 404
        
        # If creator_name exists and matches, return true
        is_creator = game['creator_name'] == player_name if game['creator_name'] else False
    except sqlite3.OperationalError:
        # creator_name column doesn't exist, assume not creator
        is_creator = False
    
    conn.close()
    
    return jsonify({
        "is_creator": is_creator
    })

@app.route("/game/<game_code>/start", methods=["POST"])
def start_game(game_code):
    """Start the auction"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    game = cur.execute("SELECT id, status FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    if game['status'] != 'waiting':
        conn.close()
        return jsonify({"error": "Game already started"}), 400
    
    # Check minimum players (at least 2)
    player_count = cur.execute(
        "SELECT COUNT(*) as count FROM game_players WHERE game_id = ?", 
        (game['id'],)
    ).fetchone()['count']
    
    if player_count < 2:
        conn.close()
        return jsonify({"error": "Need at least 2 players to start"}), 400
    
    # Update game status and set first player as active
    cur.execute("UPDATE games SET status = 'active' WHERE id = ?", (game['id'],))
    cur.execute(
        "UPDATE game_player_data SET is_active = 1 WHERE game_id = ? AND id = (SELECT MIN(id) FROM game_player_data WHERE game_id = ?)",
        (game['id'], game['id'])
    )
    
    conn.commit()
    conn.close()
    
    # Broadcast to all players that the game has started
    print(f"Broadcasting game_started event to room {game_code}")
    socketio.emit('game_started', {
        'game_code': game_code,
        'message': '🚀 Auction has started!'
    }, room=game_code)
    
    print(f"Game {game_code} started successfully")
    return jsonify({"message": "Game started successfully"})

@app.route("/game/<game_code>/current_player", methods=["GET"])
def get_current_player(game_code):
    """Get the current player being auctioned"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    game = cur.execute("SELECT id, status FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    # If game is not active, return empty response
    if game['status'] != 'active':
        conn.close()
        return jsonify({"player": None, "bid_history": []})
    
    current_player = cur.execute(
        "SELECT * FROM game_player_data WHERE game_id = ? AND is_active = 1 AND sold_to IS NULL",
        (game['id'],)
    ).fetchone()
    
    if not current_player:
        conn.close()
        return jsonify({"player": None, "bid_history": []})
    
    # Get bid history for this player
    bid_history = cur.execute(
        "SELECT * FROM bid_history WHERE game_id = ? AND player_name = ? ORDER BY timestamp DESC",
        (game['id'], current_player['name'])
    ).fetchall()
    
    conn.close()
    
    return jsonify({
        "player": dict(current_player),
        "bid_history": [dict(bid) for bid in bid_history]
    })

@app.route("/game/<game_code>/teams", methods=["GET"])
def get_game_teams(game_code):
    """Get all teams in the game with their budgets"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    game = cur.execute("SELECT id FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    teams = cur.execute(
        "SELECT * FROM game_players WHERE game_id = ?", 
        (game['id'],)
    ).fetchall()
    
    conn.close()
    
    return jsonify([dict(team) for team in teams])

@app.route("/game/<game_code>/team/<team_name>/players", methods=["GET"])
def get_team_players(game_code, team_name):
    """Get all players bought by a specific team"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    game = cur.execute("SELECT id FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    # Check if team exists in this game
    team = cur.execute(
        "SELECT * FROM game_players WHERE game_id = ? AND team_name = ?",
        (game['id'], team_name)
    ).fetchone()
    
    if not team:
        conn.close()
        return jsonify({"error": "Team not found in game"}), 404
    
    # Get all players bought by this team
    bought_players = cur.execute(
        "SELECT name, role, base_price, sold_price FROM game_player_data WHERE game_id = ? AND sold_to = ? ORDER BY sold_price DESC",
        (game['id'], team_name)
    ).fetchall()
    
    conn.close()
    
    return jsonify({
        "team_name": team_name,
        "budget": team['budget'],
        "players": [dict(player) for player in bought_players],
        "total_spent": sum(player['sold_price'] for player in bought_players),
        "players_count": len(bought_players)
    })

@app.route("/game/<game_code>/team/<team_name>/status", methods=["GET"])
def get_team_player_status(game_code, team_name):
    """Get team's status for current player (whether they've backed off)"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    game = cur.execute("SELECT id FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    # Get current active player
    current_player = cur.execute(
        "SELECT name FROM game_player_data WHERE game_id = ? AND is_active = 1 AND sold_to IS NULL",
        (game['id'],)
    ).fetchone()
    
    if not current_player:
        conn.close()
        return jsonify({"has_backed_off": False, "current_player": None})
    
    # Check if this team has backed off for current player
    backed_off = cur.execute(
        "SELECT COUNT(*) as count FROM active_bidders WHERE game_id = ? AND player_name = ? AND team_name = ? AND is_active = 0",
        (game['id'], current_player['name'], team_name)
    ).fetchone()['count'] > 0
    
    conn.close()
    
    return jsonify({
        "has_backed_off": backed_off,
        "current_player": current_player['name']
    })

# ---------- Bidding APIs ----------

@app.route("/game/<game_code>/bid", methods=["POST"])
def place_bid(game_code):
    """Place a bid on the current player"""
    data = request.json
    team_name = data.get("team_name")
    bid_amount = data.get("bid_amount")
    
    if not all([team_name, bid_amount]):
        return jsonify({"error": "Missing required fields"}), 400
    
    conn = get_db_connection()
    cur = conn.cursor()
    
    # Get game and current player
    game = cur.execute("SELECT id FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    current_player = cur.execute(
        "SELECT * FROM game_player_data WHERE game_id = ? AND is_active = 1 AND sold_to IS NULL",
        (game['id'],)
    ).fetchone()
    
    if not current_player:
        conn.close()
        return jsonify({"error": "No active player"}), 404
    
    # Check if team exists in game and has sufficient budget
    team = cur.execute(
        "SELECT * FROM game_players WHERE game_id = ? AND team_name = ?",
        (game['id'], team_name)
    ).fetchone()
    
    if not team:
        conn.close()
        return jsonify({"error": "Team not found in game"}), 404
    
    if team['budget'] < bid_amount:
        conn.close()
        return jsonify({"error": "Insufficient budget"}), 400
    
    # Check if bid is higher than current bid
    if bid_amount <= current_player['current_bid']:
        conn.close()
        return jsonify({"error": "Bid must be higher than current bid"}), 400
    
    # Update current bid
    cur.execute(
        "UPDATE game_player_data SET current_bid = ?, current_bidder = ? WHERE id = ?",
        (bid_amount, team_name, current_player['id'])
    )
    
    # Add to bid history
    cur.execute(
        "INSERT INTO bid_history (game_id, player_name, bidder_team, bid_amount) VALUES (?, ?, ?, ?)",
        (game['id'], current_player['name'], team_name, bid_amount)
    )
    
    conn.commit()
    conn.close()
    
    # Emit real-time update
    socketio.emit('new_bid', {
        'game_code': game_code,
        'player_name': current_player['name'],
        'bidder': team_name,
        'bid_amount': bid_amount
    }, room=game_code)
    
    return jsonify({"message": "Bid placed successfully"})

@app.route("/game/<game_code>/sell_player", methods=["POST"])
def sell_player(game_code):
    """Sell current player to highest bidder and move to next"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    game = cur.execute("SELECT id FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    current_player = cur.execute(
        "SELECT * FROM game_player_data WHERE game_id = ? AND is_active = 1 AND sold_to IS NULL",
        (game['id'],)
    ).fetchone()
    
    if not current_player:
        conn.close()
        return jsonify({"error": "No active player"}), 404
    
    if not current_player['current_bidder']:
        conn.close()
        return jsonify({"error": "No bids placed"}), 400
    
    # Sell player to current bidder
    cur.execute(
        "UPDATE game_player_data SET sold_to = ?, sold_price = ?, is_active = 0 WHERE id = ?",
        (current_player['current_bidder'], current_player['current_bid'], current_player['id'])
    )
    
    # Deduct budget from winning team
    cur.execute(
        "UPDATE game_players SET budget = budget - ? WHERE game_id = ? AND team_name = ?",
        (current_player['current_bid'], game['id'], current_player['current_bidder'])
    )
    
    # Activate next player
    next_player = cur.execute(
        "SELECT id FROM game_player_data WHERE game_id = ? AND sold_to IS NULL ORDER BY id LIMIT 1",
        (game['id'],)
    ).fetchone()
    
    if next_player:
        cur.execute(
            "UPDATE game_player_data SET is_active = 1 WHERE id = ?",
            (next_player['id'],)
        )
    else:
        # Game finished
        cur.execute("UPDATE games SET status = 'finished' WHERE id = ?", (game['id'],))
    
    conn.commit()
    conn.close()
    
    # Emit real-time update
    socketio.emit('player_sold', {
        'game_code': game_code,
        'player_name': current_player['name'],
        'sold_to': current_player['current_bidder'],
        'sold_price': current_player['current_bid'],
        'game_finished': next_player is None
    }, room=game_code)
    
    return jsonify({
        "message": "Player sold successfully",
        "game_finished": next_player is None
    })

@app.route("/game/<game_code>/skip_player", methods=["POST"])
def skip_player(game_code):
    """Skip current player (no bids) and move to next"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    game = cur.execute("SELECT id FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return jsonify({"error": "Game not found"}), 404
    
    current_player = cur.execute(
        "SELECT * FROM game_player_data WHERE game_id = ? AND is_active = 1 AND sold_to IS NULL",
        (game['id'],)
    ).fetchone()
    
    if not current_player:
        conn.close()
        return jsonify({"error": "No active player"}), 404
    
    # Mark as inactive
    cur.execute(
        "UPDATE game_player_data SET is_active = 0 WHERE id = ?",
        (current_player['id'],)
    )
    
    # Activate next player
    next_player = cur.execute(
        "SELECT id FROM game_player_data WHERE game_id = ? AND sold_to IS NULL ORDER BY id LIMIT 1",
        (game['id'],)
    ).fetchone()
    
    if next_player:
        cur.execute(
            "UPDATE game_player_data SET is_active = 1 WHERE id = ?",
            (next_player['id'],)
        )
    else:
        # Game finished
        cur.execute("UPDATE games SET status = 'finished' WHERE id = ?", (game['id'],))
    
    conn.commit()
    conn.close()
    
    # Emit real-time update
    socketio.emit('player_skipped', {
        'game_code': game_code,
        'player_name': current_player['name'],
        'game_finished': next_player is None
    }, room=game_code)
    
    return jsonify({
        "message": "Player skipped",
        "game_finished": next_player is None
    })

# ---------- Socket Events ----------

@socketio.on('join_game_room')
def handle_join_game_room(data):
    try:
        game_code = data.get('game_code')
        team_name = data.get('team_name')
        
        if not game_code or not team_name:
            print(f"Missing data: game_code={game_code}, team_name={team_name}")
            return
        
        join_room(game_code)
        print(f"Player {team_name} joined room {game_code}")
        
        # Get the player name for this team and check game status
        conn = get_db_connection()
        cur = conn.cursor()
        
        game = cur.execute("SELECT id, status FROM games WHERE game_code = ?", (game_code,)).fetchone()
        if game:
            player = cur.execute(
                "SELECT player_name FROM game_players WHERE game_id = ? AND team_name = ?",
                (game['id'], team_name)
            ).fetchone()
            
            if player:
                print(f"Broadcasting player_joined for {player['player_name']} as {team_name}")
                # Broadcast that this player joined the auction room
                socketio.emit('player_joined', {
                    'game_code': game_code,
                    'team_name': team_name,
                    'player_name': player['player_name']
                }, room=game_code)
                
                # If game is already active, inform this player immediately
                if game['status'] == 'active':
                    print(f"Game already active, informing {team_name}")
                    emit('game_started', {
                        'game_code': game_code,
                        'message': '🚀 Auction is already in progress!'
                    })
            else:
                print(f"No player found for team {team_name} in game {game_code}")
        else:
            print(f"No game found with code {game_code}")
        
        conn.close()
        
        # Also emit a simple message to test if room broadcasting works
        emit('message', {
            'msg': f"{team_name} joined the auction room"
        }, room=game_code)
        print(f"Emitted join message for {team_name}")
        
    except Exception as e:
        print(f"Error in join_game_room: {e}")
        try:
            conn.close()
        except:
            pass

@socketio.on('leave_game_room')
def handle_leave_game_room(data):
    try:
        game_code = data.get('game_code')
        team_name = data.get('team_name')
        
        if not game_code or not team_name:
            return
            
        leave_room(game_code)
        emit('message', {
            'msg': f"{team_name} left the auction room"
        }, room=game_code)
    except Exception as e:
        print(f"Error in leave_game_room: {e}")

@socketio.on('back_off')
def handle_back_off(data):
    game_code = data.get('game_code')
    team_name = data.get('team_name')
    
    if not all([game_code, team_name]):
        return
    
    conn = get_db_connection()
    cur = conn.cursor()
    
    # Get game and current player
    game = cur.execute("SELECT id FROM games WHERE game_code = ?", (game_code,)).fetchone()
    if not game:
        conn.close()
        return
    
    current_player = cur.execute(
        "SELECT * FROM game_player_data WHERE game_id = ? AND is_active = 1 AND sold_to IS NULL",
        (game['id'],)
    ).fetchone()
    
    if not current_player:
        conn.close()
        return
    
    # Mark this team as inactive for the current player
    cur.execute("""
        INSERT OR REPLACE INTO active_bidders (game_id, player_name, team_name, is_active)
        VALUES (?, ?, ?, 0)
    """, (game['id'], current_player['name'], team_name))
    
    # Check how many teams are still actively bidding
    total_teams = cur.execute(
        "SELECT COUNT(*) as count FROM game_players WHERE game_id = ?",
        (game['id'],)
    ).fetchone()['count']
    
    # Get teams that have backed off for this specific player
    backed_off_teams = cur.execute(
        "SELECT COUNT(*) as count FROM active_bidders WHERE game_id = ? AND player_name = ? AND is_active = 0",
        (game['id'], current_player['name'])
    ).fetchone()['count']
    
    # Active bidders = total teams - teams that have backed off
    active_bidders_count = total_teams - backed_off_teams
    
    print(f"Debug: Total teams: {total_teams}, Backed off teams: {backed_off_teams}, Active bidders: {active_bidders_count}")
    print(f"Debug: Current bidder: {current_player['current_bidder']}")
    
    conn.commit()
    
    # Emit back off message
    emit('back_off_event', {
        'team_name': team_name,
        'message': f"{team_name} backed off from bidding"
    }, room=game_code)
    
    # Check if everyone has backed off and no bids were placed (auto-skip scenario)
    if backed_off_teams == total_teams and not current_player['current_bidder']:
        print(f"Auto-skipping {current_player['name']} - everyone backed off, no bids placed")
        # Auto-skip the player since no one bid and everyone backed off
        cur.execute(
            "UPDATE game_player_data SET is_active = 0 WHERE id = ?",
            (current_player['id'],)
        )
        
        # Clear active bidders for this player
        cur.execute(
            "DELETE FROM active_bidders WHERE game_id = ? AND player_name = ?",
            (game['id'], current_player['name'])
        )
        
        # Activate next player
        next_player = cur.execute(
            "SELECT id FROM game_player_data WHERE game_id = ? AND sold_to IS NULL ORDER BY id LIMIT 1",
            (game['id'],)
        ).fetchone()
        
        if next_player:
            cur.execute(
                "UPDATE game_player_data SET is_active = 1 WHERE id = ?",
                (next_player['id'],)
            )
            print(f"Activated next player with id: {next_player['id']}")
        else:
            # Game finished
            cur.execute("UPDATE games SET status = 'finished' WHERE id = ?", (game['id'],))
            print("No more players available - game finished")
        
        conn.commit()
        
        # Emit player skipped event
        emit('player_skipped', {
            'game_code': game_code,
            'player_name': current_player['name'],
            'game_finished': next_player is None,
            'auto_skipped': True
        }, room=game_code)
        
    # Check if only one bidder remains (auto-sell condition)
    elif active_bidders_count <= 1 and current_player['current_bidder']:
        # Auto-sell to the current highest bidder
        cur.execute(
            "UPDATE game_player_data SET sold_to = ?, sold_price = ?, is_active = 0 WHERE id = ?",
            (current_player['current_bidder'], current_player['current_bid'], current_player['id'])
        )
        
        # Deduct budget from winning team
        cur.execute(
            "UPDATE game_players SET budget = budget - ? WHERE game_id = ? AND team_name = ?",
            (current_player['current_bid'], game['id'], current_player['current_bidder'])
        )
        
        # Clear active bidders for this player
        cur.execute(
            "DELETE FROM active_bidders WHERE game_id = ? AND player_name = ?",
            (game['id'], current_player['name'])
        )
        
        # Activate next player
        next_player = cur.execute(
            "SELECT id FROM game_player_data WHERE game_id = ? AND sold_to IS NULL ORDER BY id LIMIT 1",
            (game['id'],)
        ).fetchone()
        
        if next_player:
            cur.execute(
                "UPDATE game_player_data SET is_active = 1 WHERE id = ?",
                (next_player['id'],)
            )
        else:
            # Game finished
            cur.execute("UPDATE games SET status = 'finished' WHERE id = ?", (game['id'],))
        
        conn.commit()
        
        # Emit player sold event
        emit('player_sold', {
            'game_code': game_code,
            'player_name': current_player['name'],
            'sold_to': current_player['current_bidder'],
            'sold_price': current_player['current_bid'],
            'game_finished': next_player is None,
            'auto_sold': True
        }, room=game_code)
    
    conn.close()

# ---------- Utility APIs ----------

@app.route("/available_teams", methods=["GET"])
def get_available_teams():
    """Get list of all IPL teams"""
    return jsonify(IPL_TEAMS)

# ---------- Run ----------
if __name__ == "__main__":
    socketio.run(app, host="0.0.0.0", port=5000, debug=True)
