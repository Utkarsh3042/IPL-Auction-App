import React, { useState, useEffect, forwardRef, useImperativeHandle, useCallback } from 'react';
import axios from 'axios';

const API_URL = process.env.REACT_APP_API_URL || 'http://127.0.0.1:5000';

const TeamSquad = forwardRef(({ gameData }, ref) => {
  const [teamPlayers, setTeamPlayers] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const fetchTeamPlayers = useCallback(async () => {
    if (!gameData?.gameCode || !gameData?.teamName) return;
    
    setLoading(true);
    setError(null);
    
    try {
      const response = await axios.get(
        `${API_URL}/game/${gameData.gameCode}/team/${encodeURIComponent(gameData.teamName)}/players`
      );
      setTeamPlayers(response.data);
    } catch (err) {
      console.error('Error fetching team players:', err);
      setError('Failed to load team players');
    } finally {
      setLoading(false);
    }
  }, [gameData?.gameCode, gameData?.teamName]);

  useEffect(() => {
    fetchTeamPlayers();
  }, [fetchTeamPlayers]);

  // Expose refresh function to parent component
  useImperativeHandle(ref, () => ({
    refresh: fetchTeamPlayers
  }));

  if (loading) {
    return (
      <div className="bg-white rounded-lg shadow-md p-4">
        <h3 className="text-lg font-semibold text-gray-800 mb-4">My Squad</h3>
        <div className="text-center py-4">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-500 mx-auto"></div>
          <p className="text-gray-500 mt-2">Loading squad...</p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-white rounded-lg shadow-md p-4">
        <h3 className="text-lg font-semibold text-gray-800 mb-4">My Squad</h3>
        <div className="text-center py-4">
          <p className="text-red-500">{error}</p>
          <button 
            onClick={fetchTeamPlayers}
            className="mt-2 px-4 py-2 bg-blue-500 text-white rounded-md hover:bg-blue-600"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (!teamPlayers) {
    return null;
  }

  return (
    <div className="bg-white rounded-lg shadow-md p-4">
      <div className="flex justify-between items-center mb-4">
        <h3 className="text-lg font-semibold text-gray-800">My Squad</h3>
        <button 
          onClick={fetchTeamPlayers}
          className="text-blue-500 hover:text-blue-700 text-sm"
          title="Refresh squad"
        >
          🔄 Refresh
        </button>
      </div>

      {/* Team Summary */}
      <div className="grid grid-cols-2 gap-4 mb-4 p-3 bg-gray-50 rounded-lg">
        <div className="text-center">
          <p className="text-2xl font-bold text-green-600">₹{teamPlayers.budget}</p>
          <p className="text-sm text-gray-600">Budget Left (Lakhs)</p>
        </div>
        <div className="text-center">
          <p className="text-2xl font-bold text-blue-600">{teamPlayers.players_count}</p>
          <p className="text-sm text-gray-600">Players Bought</p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 mb-4 p-3 bg-gray-50 rounded-lg">
        <div className="text-center">
          <p className="text-2xl font-bold text-red-600">₹{teamPlayers.total_spent}</p>
          <p className="text-sm text-gray-600">Total Spent (Lakhs)</p>
        </div>
        <div className="text-center">
          <p className="text-2xl font-bold text-purple-600">₹{8000 - teamPlayers.total_spent}</p>
          <p className="text-sm text-gray-600">Initial Budget (Lakhs)</p>
        </div>
      </div>

      {/* Players List */}
      {teamPlayers.players.length === 0 ? (
        <div className="text-center py-8">
          <div className="text-6xl mb-4">🏏</div>
          <p className="text-gray-500 text-lg">No players bought yet</p>
          <p className="text-gray-400 text-sm">Start bidding to build your squad!</p>
        </div>
      ) : (
        <div className="space-y-3">
          <h4 className="font-medium text-gray-700 text-sm uppercase tracking-wide">Squad Players</h4>
          {teamPlayers.players.map((player, index) => (
            <div key={index} className="flex justify-between items-center p-3 bg-gradient-to-r from-blue-50 to-indigo-50 rounded-lg border border-blue-100">
              <div className="flex-1">
                <div className="font-semibold text-gray-800">{player.name}</div>
                <div className="text-sm text-gray-600">{player.role}</div>
                <div className="text-xs text-gray-500">Base: ₹{player.base_price} Lakhs</div>
              </div>
              <div className="text-right">
                <div className="font-bold text-green-600">₹{player.sold_price}</div>
                <div className="text-xs text-gray-500">Lakhs</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
});

export default TeamSquad;

