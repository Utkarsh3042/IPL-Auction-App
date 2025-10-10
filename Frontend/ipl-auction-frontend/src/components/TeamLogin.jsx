import React, { useState, useEffect } from "react";
import axios from "axios";

const API_URL = process.env.REACT_APP_API_URL || 'http://127.0.0.1:5000';

function TeamLogin({ setGameData }) {
  const [mode, setMode] = useState("join"); // "create" or "join"
  const [gameCode, setGameCode] = useState("");
  const [playerName, setPlayerName] = useState("");
  const [selectedTeam, setSelectedTeam] = useState("");
  const [availableTeams, setAvailableTeams] = useState([]);
  const [loading, setLoading] = useState(false);
  const [gameStatus, setGameStatus] = useState(null);

  // IPL Teams
  const iplTeams = [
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
  ];

  useEffect(() => {
    setAvailableTeams(iplTeams);
  }, []);

  useEffect(() => {
    if (mode === "join" && gameCode.length === 6) {
      fetchGameStatus();
    }
  }, [gameCode, mode]);

  const fetchGameStatus = async () => {
    try {
      const response = await axios.get(`${API_URL}/game/${gameCode}/status`);
      setGameStatus(response.data);
      setAvailableTeams(response.data.available_teams);
    } catch (err) {
      setGameStatus(null);
      setAvailableTeams(iplTeams);
    }
  };

  const handleCreateGame = async (e) => {
    e.preventDefault();
    if (!playerName || !selectedTeam) {
      alert("Please fill in all fields");
      return;
    }

    setLoading(true);
    try {
      // Create new game
      const gameResponse = await axios.post(`${API_URL}/create_game`, {
        creator_name: playerName
      });
      const newGameCode = gameResponse.data.game_code;

      // Join the created game
      await axios.post(`${API_URL}/join_game`, {
        game_code: newGameCode,
        player_name: playerName,
        team_name: selectedTeam
      });

      setGameData({
        gameCode: newGameCode,
        playerName,
        teamName: selectedTeam,
        budget: 8000,
        gameId: gameResponse.data.game_id,
        isCreator: true
      });
    } catch (err) {
      alert(err.response?.data?.error || "Failed to create game");
    }
    setLoading(false);
  };

  const handleJoinGame = async (e) => {
    e.preventDefault();
    if (!gameCode || !playerName || !selectedTeam) {
      alert("Please fill in all fields");
      return;
    }

    setLoading(true);
    try {
      const response = await axios.post(`${API_URL}/join_game`, {
        game_code: gameCode,
        player_name: playerName,
        team_name: selectedTeam
      });

      // Check if this player is the creator
      const creatorCheck = await axios.post(`${API_URL}/game/${gameCode}/is_creator`, {
        player_name: playerName
      });

      setGameData({
        gameCode,
        playerName,
        teamName: selectedTeam,
        budget: response.data.budget,
        gameId: response.data.game_id,
        isCreator: creatorCheck.data.is_creator
      });
    } catch (err) {
      alert(err.response?.data?.error || "Failed to join game");
    }
    setLoading(false);
  };

  return (
    <div className="p-8 bg-white rounded-xl shadow-lg w-96 mx-auto">
      <h2 className="text-2xl font-bold mb-6 text-center text-blue-600">IPL Auction</h2>
      
      {/* Mode Selection */}
      <div className="flex mb-6 bg-gray-100 rounded-lg p-1">
        <button
          onClick={() => setMode("create")}
          className={`flex-1 py-2 px-4 rounded-md font-medium transition-colors ${
            mode === "create" 
              ? "bg-blue-500 text-white" 
              : "text-gray-600 hover:text-blue-500"
          }`}
        >
          Create Game
        </button>
        <button
          onClick={() => setMode("join")}
          className={`flex-1 py-2 px-4 rounded-md font-medium transition-colors ${
            mode === "join" 
              ? "bg-blue-500 text-white" 
              : "text-gray-600 hover:text-blue-500"
          }`}
        >
          Join Game
        </button>
      </div>

      <form onSubmit={mode === "create" ? handleCreateGame : handleJoinGame}>
        {/* Game Code Input (only for join mode) */}
        {mode === "join" && (
          <div className="mb-4">
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Game Code
            </label>
            <input
              type="text"
              placeholder="Enter 6-character code"
              value={gameCode}
              onChange={(e) => setGameCode(e.target.value.toUpperCase())}
              className="border border-gray-300 w-full p-3 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
              maxLength={6}
              required
            />
            {gameStatus && (
              <p className="text-sm text-green-600 mt-1">
                Game found! {gameStatus.players.length}/10 players joined
              </p>
            )}
          </div>
        )}

        {/* Player Name */}
        <div className="mb-4">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Your Name
          </label>
          <input
            type="text"
            placeholder="Enter your name"
            value={playerName}
            onChange={(e) => setPlayerName(e.target.value)}
            className="border border-gray-300 w-full p-3 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            required
          />
        </div>

        {/* Team Selection */}
        <div className="mb-6">
          <label className="block text-sm font-medium text-gray-700 mb-2">
            Select IPL Team
          </label>
          <select
            value={selectedTeam}
            onChange={(e) => setSelectedTeam(e.target.value)}
            className="border border-gray-300 w-full p-3 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
            required
          >
            <option value="">Choose a team...</option>
            {availableTeams.map((team) => (
              <option key={team} value={team}>
                {team}
              </option>
            ))}
          </select>
          {mode === "join" && gameStatus && availableTeams.length < iplTeams.length && (
            <p className="text-sm text-gray-500 mt-1">
              {iplTeams.length - availableTeams.length} teams already taken
            </p>
          )}
        </div>

        <button
          type="submit"
          disabled={loading}
          className="w-full bg-blue-500 hover:bg-blue-600 disabled:bg-gray-400 text-white py-3 rounded-lg font-medium transition-colors"
        >
          {loading ? "Processing..." : mode === "create" ? "Create & Join Game" : "Join Game"}
        </button>
      </form>

      {mode === "create" && (
        <div className="mt-4 p-3 bg-blue-50 rounded-lg">
          <p className="text-sm text-blue-700">
            💡 After creating, share the game code with friends to join!
          </p>
        </div>
      )}
    </div>
  );
}

export default TeamLogin;
