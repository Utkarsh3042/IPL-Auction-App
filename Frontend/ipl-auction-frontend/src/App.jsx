import React, { useState } from "react";
import TeamLogin from "./components/TeamLogin";
import AuctionRoom from "./components/AuctionRoom";
import "./App.css";

function App() {
  const [gameData, setGameData] = useState(null);

  const handleLeaveGame = () => {
    setGameData(null);
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100">
      {!gameData ? (
        <div className="min-h-screen flex items-center justify-center">
          <TeamLogin setGameData={setGameData} />
        </div>
      ) : (
        <div>
          {/* Header with leave game option */}
          <div className="bg-white shadow-sm border-b">
            <div className="max-w-6xl mx-auto px-4 py-3 flex justify-between items-center">
              <div className="flex items-center space-x-4">
                <h1 className="text-xl font-bold text-blue-600">IPL Auction</h1>
                <span className="text-gray-500">|</span>
                <span className="text-gray-700">Game: {gameData.gameCode}</span>
              </div>
              <button
                onClick={handleLeaveGame}
                className="text-red-600 hover:text-red-800 font-medium text-sm"
              >
                Leave Game
              </button>
            </div>
          </div>
          <AuctionRoom gameData={gameData} />
        </div>
      )}
    </div>
  );
}

export default App;
