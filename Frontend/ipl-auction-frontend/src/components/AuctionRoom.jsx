import React, { useEffect, useState, useCallback, useRef } from "react";
import { io } from "socket.io-client";
import axios from "axios";
import TeamSquad from "./TeamSquad";

const API_URL = process.env.REACT_APP_API_URL || 'http://127.0.0.1:5000';

// Create socket connection with better configuration
const socket = io(API_URL, {
  autoConnect: true,
  reconnection: true,
  reconnectionAttempts: 3,
  reconnectionDelay: 500,
  timeout: 3000,
  forceNew: false,
  transports: ['websocket','polling'],
  upgrade: true
});

// Helper functions for bid increment calculation
const getBidIncrement = (currentBid) => {
  if (currentBid < 100) return 5;
  if (currentBid < 200) return 10;
  if (currentBid < 500) return 20;
  return 25;
};

const calculateNextBidAmount = (currentBid) => {
  return currentBid + getBidIncrement(currentBid);
};

function AuctionRoom({ gameData }) {
  const [gameStatus, setGameStatus] = useState("waiting");
  const [currentPlayer, setCurrentPlayer] = useState(null);
  const [teams, setTeams] = useState([]);
  const [bidAmount, setBidAmount] = useState("");
  const [nextBidAmount, setNextBidAmount] = useState(0);
  const [currentIncrement, setCurrentIncrement] = useState(5);
  const [messages, setMessages] = useState([]);
  const [bidHistory, setBidHistory] = useState([]);
  const [loading, setLoading] = useState(false);
  const [hasBackedOff, setHasBackedOff] = useState(false);
  const [currentPlayerName, setCurrentPlayerName] = useState(null);
  const [connectionStatus, setConnectionStatus] = useState('connecting');
  const [hasJoinedRoom, setHasJoinedRoom] = useState(false);
  const teamSquadRef = useRef(null);
  const fetchTimeoutRef = useRef(null);

  // Debounced fetch functions to prevent race conditions
  const debouncedFetch = useCallback((fetchFunc, delay = 500) => {
    if (fetchTimeoutRef.current) {
      clearTimeout(fetchTimeoutRef.current);
    }
    
    fetchTimeoutRef.current = setTimeout(() => {
      fetchFunc();
    }, delay);
  }, []);

  // Simple helper function to add message without complex deduplication
  const addMessage = (messageData) => {
    setMessages(prev => {
      // Simple deduplication: check if the same message was added in the last 1 second
      const now = Date.now();
      const recentMessages = prev.filter(msg => now - msg.timestamp.getTime() < 1000);
      const isDuplicate = recentMessages.some(msg => 
        msg.type === messageData.type && msg.message === messageData.message
      );
      
      if (isDuplicate) {
        return prev; // Don't add duplicate
      }
      
      return [...prev, messageData];
    });
  };

  // Update the fetchGameStatus function
  const fetchGameStatus = useCallback(async () => {
    try {
      const response = await axios.get(`${API_URL}/game/${gameData.gameCode}/status`);
      setGameStatus(response.data.game.status);
    } catch (err) {
      console.error('Error fetching game status:', err);
    }
  }, [gameData.gameCode]);

  // Update the fetchCurrentPlayer function
  const fetchCurrentPlayer = useCallback(async () => {
    try {
      const response = await axios.get(`${API_URL}/game/${gameData.gameCode}/current_player`);
      setCurrentPlayer(response.data.player);
      setBidHistory(response.data.bid_history);
      
      if (response.data.player) {
        // Set bid information from automatic increment system
        if (response.data.bid_info) {
          setNextBidAmount(response.data.bid_info.next_bid_amount);
          setCurrentIncrement(response.data.bid_info.current_increment);
          setBidAmount(response.data.bid_info.next_bid_amount.toString());
        } else {
          // Fallback for old system
          setBidAmount((response.data.player.current_bid + 10).toString());
        }
        
        // Check if current player changed, reset back off status
        if (currentPlayerName !== response.data.player.name) {
          setCurrentPlayerName(response.data.player.name);
          setHasBackedOff(false);
          // Check team status for new player
          try {
            const statusResponse = await axios.get(`${API_URL}/game/${gameData.gameCode}/team/${encodeURIComponent(gameData.teamName)}/status`);
            setHasBackedOff(statusResponse.data.has_backed_off);
          } catch (err) {
            console.error('Error checking team status:', err);
          }
        }
      } else {
        setCurrentPlayerName(null);
        setHasBackedOff(false);
      }
    } catch (err) {
      setCurrentPlayer(null);
      setBidHistory([]);
      setCurrentPlayerName(null);
      setHasBackedOff(false);
    }
  }, [gameData.gameCode, gameData.teamName, currentPlayerName]);

  // Update the fetchTeams function
  const fetchTeams = useCallback(async () => {
    try {
      const response = await axios.get(`${API_URL}/game/${gameData.gameCode}/teams`);
      setTeams(response.data);
    } catch (err) {
      console.error('Error fetching teams:', err);
    }
  }, [gameData.gameCode]);

  useEffect(() => {
    console.log('Setting up socket for game:', gameData.gameCode, 'team:', gameData.teamName);
    
    // Function to join the room
    const joinRoom = () => {
      if (!hasJoinedRoom && gameData.gameCode && gameData.teamName) {
        console.log('Emitting join_game_room event');
        socket.emit('join_game_room', {
          game_code: gameData.gameCode,
          team_name: gameData.teamName
        });
        setHasJoinedRoom(true);
      }
    };

    // Join the game room - check if already connected or wait for connection
    if (socket.connected) {
      joinRoom();
    } else {
      const handleConnect = () => {
        console.log('Socket connected, now joining room');
        joinRoom();
      };
      socket.on('connect', handleConnect);
    }

    // Socket event listeners with named functions for easier cleanup
    const handleNewBid = (data) => {
      try {
        console.log('Received new_bid event:', data);
        
        if (data.game_code === gameData.gameCode) {
          // Update current player immediately from the event data
          setCurrentPlayer(prevPlayer => {
            if (prevPlayer && prevPlayer.name === data.player_name) {
              console.log(`Updating current player bid from ${prevPlayer.current_bid} to ${data.bid_amount}`);
              const updatedPlayer = {
                ...prevPlayer,
                current_bid: data.bid_amount,
                current_bidder: data.current_bidder || data.bidder
              };
              console.log('Updated player state:', updatedPlayer);
              return updatedPlayer;
            }
            return prevPlayer;
          });
          
          // Update bid increment information
          if (data.next_increment) {
            setCurrentIncrement(data.next_increment);
            const nextBid = data.bid_amount + data.next_increment;
            setNextBidAmount(nextBid);
            setBidAmount(nextBid.toString());
          } else {
            // Fallback calculation
            setBidAmount((data.bid_amount + 10).toString());
          }
          
          addMessage({
            type: 'bid',
            message: `${data.bidder} bid ₹${data.bid_amount} Lakhs for ${data.player_name}`,
            timestamp: new Date()
          });
          
          // Still fetch fresh data but don't rely on it for immediate updates
          debouncedFetch(() => {
            fetchCurrentPlayer();
            fetchTeams();
          }, 300);
        }
      } catch (err) {
        console.error('Error handling new_bid:', err);
      }
    };

    const handlePlayerSold = (data) => {
      try {
        if (data.game_code === gameData.gameCode) {
          const message = data.auto_sold 
            ? `${data.player_name} AUTO-SOLD to ${data.sold_to} for ₹${data.sold_price} Lakhs! (Last bidder remaining)`
            : `${data.player_name} SOLD to ${data.sold_to} for ₹${data.sold_price} Lakhs!`;
          
          addMessage({
            type: 'sold',
            message: message,
            timestamp: new Date()
          });
          
          if (data.game_finished) {
            setGameStatus('finished');
            addMessage({
              type: 'info',
              message: '🎉 Auction completed! All players have been sold.',
              timestamp: new Date()
            });
          }
          fetchCurrentPlayer();
          fetchTeams();
          
          // Refresh team squad if the current team bought this player
          if (data.sold_to === gameData.teamName && teamSquadRef.current) {
            teamSquadRef.current.refresh();
          }
        }
      } catch (err) {
        console.error('Error handling player_sold:', err);
      }
    };

    const handlePlayerSkipped = (data) => {
      try {
        if (data.game_code === gameData.gameCode) {
          const message = data.auto_skipped 
            ? `${data.player_name} was auto-skipped UNSOLD (all teams backed off)`
            : `${data.player_name} was skipped (no bids)`;
            
          addMessage({
            type: 'skip',
            message: message,
            timestamp: new Date()
          });
          
          // Reset back-off state for new player
          setHasBackedOff(false);
          
          // If next player info is provided, update immediately
          if (data.next_player) {
            console.log('Setting next player from skip event:', data.next_player);
            setCurrentPlayer(data.next_player);
            setCurrentPlayerName(data.next_player.name);
            // Calculate next bid amount using increment system
            const nextBid = calculateNextBidAmount(data.next_player.current_bid);
            setNextBidAmount(nextBid);
            setBidAmount(nextBid.toString());
            setCurrentIncrement(getBidIncrement(data.next_player.current_bid));
          }
          
          if (data.game_finished) {
            setGameStatus('finished');
            addMessage({
              type: 'info',
              message: '🎉 Auction completed! All players have been auctioned.',
              timestamp: new Date()
            });
          }
          
          // Still fetch fresh data for consistency
          debouncedFetch(() => {
            fetchCurrentPlayer();
            fetchTeams();
          }, 300);
        }
      } catch (err) {
        console.error('Error handling player_skipped:', err);
      }
    };

    const handleBackOff = (data) => {
      try {
        addMessage({
          type: 'backoff',
          message: data.message,
          timestamp: new Date()
        });
        
        // If this team backed off, update local state
        if (data.team_name === gameData.teamName) {
          setHasBackedOff(true);
        }
      } catch (err) {
        console.error('Error handling back_off_event:', err);
      }
    };

    const handleMessage = (data) => {
      try {
        console.log('Received message event:', data);
        
        // Filter out noisy join/leave messages
        if (data.msg && (
          data.msg.includes('joined the auction room') || 
          data.msg.includes('left the auction room')
        )) {
          console.log('Filtered out join/leave message:', data.msg);
          return; // Don't add to live feed
        }
        
        addMessage({
          type: 'info',
          message: data.msg,
          timestamp: new Date()
        });
      } catch (err) {
        console.error('Error handling message:', err);
      }
    };

    const handlePlayerJoined = (data) => {
      try {
        console.log('Received player_joined event:', data);
        // Don't show notification for the current player
        // Only show join message for other players, and only during waiting status
        if (data.team_name !== gameData.teamName && gameStatus === 'waiting') {
          addMessage({
            type: 'info',
            message: `${data.player_name} joined as ${data.team_name}`,
            timestamp: new Date()
          });
        }
        fetchTeams(); // Refresh teams list for everyone
      } catch (err) {
        console.error('Error handling player_joined:', err);
      }
    };

    const handleGameStarted = (data) => {
      try {
        if (data.game_code === gameData.gameCode) {
          console.log('Game started event received:', data);
          setGameStatus('active');
          addMessage({
            type: 'info',
            message: data.message,
            timestamp: new Date()
          });
          // Fetch both game status and current player to ensure sync
          fetchGameStatus();
          fetchCurrentPlayer();
        }
      } catch (err) {
        console.error('Error handling game_started:', err);
      }
    };

    // Add event listeners
    socket.on('new_bid', handleNewBid);
    socket.on('player_sold', handlePlayerSold);
    socket.on('player_skipped', handlePlayerSkipped);
    socket.on('back_off_event', handleBackOff);
    socket.on('message', handleMessage);
    socket.on('player_joined', handlePlayerJoined);
    socket.on('game_started', handleGameStarted);

    // Add disconnect and error handlers with reconnection logic
    socket.on('connect', () => {
      console.log('Socket connected');
      setConnectionStatus('connected');
      
      // Only re-join room if we were previously connected and lost connection
      if (!hasJoinedRoom && gameData.gameCode && gameData.teamName) {
        socket.emit('join_game_room', {
          game_code: gameData.gameCode,
          team_name: gameData.teamName
        });
        setHasJoinedRoom(true);
      }
    });

    socket.on('disconnect', (reason) => {
      console.log('Socket disconnected:', reason);
      setConnectionStatus('disconnected');
      setHasJoinedRoom(false); // Reset join flag on disconnect
      
      // Auto-reconnect for certain disconnect reasons
      if (reason === 'io server disconnect') {
        socket.connect();
      }
    });

    socket.on('connect_error', (error) => {
      console.error('Socket connection error:', error);
      setConnectionStatus('error');
    });

    socket.on('reconnect', (attemptNumber) => {
      console.log('Socket reconnected after', attemptNumber, 'attempts');
      setConnectionStatus('connected');
    });

    socket.on('reconnecting', (attemptNumber) => {
      console.log('Socket reconnecting, attempt', attemptNumber);
      setConnectionStatus('reconnecting');
    });

    // Initial data fetch
    fetchGameStatus();
    fetchCurrentPlayer();
    fetchTeams();

    return () => {
      // Clear any pending timeouts
      if (fetchTimeoutRef.current) {
        clearTimeout(fetchTimeoutRef.current);
      }
      
      // Leave room gracefully only if we joined
      if (hasJoinedRoom) {
        socket.emit('leave_game_room', {
          game_code: gameData.gameCode,
          team_name: gameData.teamName
        });
        setHasJoinedRoom(false);
      }
      
      // Clean up specific event listeners with their handlers
      socket.off('new_bid', handleNewBid);
      socket.off('player_sold', handlePlayerSold);
      socket.off('player_skipped', handlePlayerSkipped);
      socket.off('back_off_event', handleBackOff);
      socket.off('message', handleMessage);
      socket.off('player_joined', handlePlayerJoined);
      socket.off('game_started', handleGameStarted);
      socket.off('connect');
      socket.off('disconnect');
      socket.off('connect_error');
      socket.off('reconnect');
      socket.off('reconnecting');
    };
  }, [gameData.gameCode, gameData.teamName, hasJoinedRoom, gameStatus, fetchGameStatus, fetchCurrentPlayer, fetchTeams, debouncedFetch]);

  const startGame = async () => {
    setLoading(true);
    try {
      await axios.post(`${API_URL}/game/${gameData.gameCode}/start`);
      setGameStatus('active');
      addMessage({
        type: 'info',
        message: '🚀 Auction has started!',
        timestamp: new Date()
      });
      fetchCurrentPlayer();
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to start game');
    }
    setLoading(false);
  };

  const placeBid = async () => {
    if (!currentPlayer) return;

    setLoading(true);
    try {
      await axios.post(`${API_URL}/game/${gameData.gameCode}/bid`, {
        team_name: gameData.teamName
      });
      // Bid amount will be updated automatically via socket events
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to place bid');
    }
    setLoading(false);
  };

  const skipPlayer = async () => {
    setLoading(true);
    try {
      await axios.post(`${API_URL}/game/${gameData.gameCode}/skip_player`);
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to skip player');
    }
    setLoading(false);
  };

  const backOffFromBidding = () => {
    setLoading(true);
    try {
      // Use socket event instead of API call (matches backend implementation)
      socket.emit('back_off', {
        game_code: gameData.gameCode,
        team_name: gameData.teamName
      });
      
      setHasBackedOff(true);
      
      addMessage({
        type: 'info',
        message: `${gameData.teamName} backed off from bidding`,
        timestamp: new Date()
      });
    } catch (err) {
      alert('Failed to back off');
    }
    setLoading(false);
  };

  const sellPlayer = async () => {
    setLoading(true);
    try {
      await axios.post(`${API_URL}/game/${gameData.gameCode}/sell_player`);
    } catch (err) {
      alert(err.response?.data?.error || 'Failed to sell player');
    }
    setLoading(false);
  };

  const currentTeam = teams.find(team => team.team_name === gameData.teamName);

  return (
    <div className="min-h-screen bg-gray-100 p-4">
      <div className="max-w-6xl mx-auto">
        {/* Header */}
        <div className="bg-white rounded-lg shadow-md p-6 mb-6">
          <div className="flex justify-between items-center">
            <div>
              <h1 className="text-3xl font-bold text-blue-600">IPL Auction Room</h1>
              <div className="flex items-center gap-3">
                <p className="text-gray-600">
                  Game Code: <span className="font-mono font-bold">{gameData.gameCode}</span>
                  {gameData.isCreator && <span className="ml-2 px-2 py-1 bg-yellow-100 text-yellow-800 text-xs rounded-full">Creator</span>}
                </p>
                {/* Connection Status Indicator */}
                <div className={`flex items-center gap-1 px-2 py-1 rounded-full text-xs ${
                  connectionStatus === 'connected' ? 'bg-green-100 text-green-700' :
                  connectionStatus === 'reconnecting' ? 'bg-yellow-100 text-yellow-700' :
                  connectionStatus === 'disconnected' || connectionStatus === 'error' ? 'bg-red-100 text-red-700' :
                  'bg-gray-100 text-gray-700'
                }`}>
                  <div className={`w-2 h-2 rounded-full ${
                    connectionStatus === 'connected' ? 'bg-green-500' :
                    connectionStatus === 'reconnecting' ? 'bg-yellow-500 animate-pulse' :
                    connectionStatus === 'disconnected' || connectionStatus === 'error' ? 'bg-red-500' :
                    'bg-gray-500'
                  }`}></div>
                  {connectionStatus}
                </div>
              </div>
            </div>
            <div className="text-right">
              <p className="text-lg font-semibold">{gameData.teamName}</p>
              <p className="text-xl font-bold text-green-600">₹{currentTeam?.budget || 8000} Lakhs</p>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Current Player Section */}
          <div className="lg:col-span-2">
            <div className="bg-white rounded-lg shadow-md p-6 mb-6">
              <h2 className="text-2xl font-bold mb-4">Current Player</h2>
              
              {gameStatus === 'waiting' ? (
                <div className="text-center py-8">
                  <p className="text-gray-600 mb-4">Waiting for auction to start...</p>
                  <p className="text-sm text-gray-500 mb-4">Players joined: {teams.length}/10</p>
                  {gameData.isCreator && teams.length >= 2 && gameStatus === 'waiting' && (
                    <button
                      onClick={startGame}
                      disabled={loading}
                      className="bg-green-500 hover:bg-green-600 disabled:bg-gray-400 text-white px-6 py-2 rounded-lg font-medium"
                    >
                      {loading ? 'Starting...' : 'Start Auction'}
                    </button>
                  )}
                  {!gameData.isCreator && (
                    <p className="text-sm text-blue-600">Waiting for game creator to start the auction...</p>
                  )}
                  {gameData.isCreator && teams.length < 2 && (
                    <p className="text-sm text-orange-600">Need at least 2 players to start</p>
                  )}
                </div>
              ) : gameStatus === 'finished' ? (
                <div className="text-center py-8">
                  <p className="text-2xl font-bold text-green-600">🎉 Auction Completed!</p>
                  <p className="text-gray-600">All players have been sold.</p>
                </div>
              ) : currentPlayer ? (
                <div>
                  <div className="grid grid-cols-2 gap-4 mb-6">
                    <div>
                      <h3 className="text-xl font-bold">{currentPlayer.name}</h3>
                      <p className="text-gray-600">Role: {currentPlayer.role}</p>
                      <p className="text-gray-600">Base Price: ₹{currentPlayer.base_price} Lakhs</p>
                    </div>
                    <div className="text-right">
                      <p className="text-sm text-gray-600">Current Bid</p>
                      <p className="text-3xl font-bold text-blue-600">₹{currentPlayer.current_bid} Lakhs</p>
                      {currentPlayer.current_bidder && (
                        <p className="text-sm text-gray-600">by {currentPlayer.current_bidder}</p>
                      )}
                    </div>
                  </div>

                  {/* Bidding Controls */}
                  <div className="bg-gray-50 p-4 rounded-lg mb-4">
                    <div className="flex items-center justify-between mb-3">
                      <div>
                        <p className="text-sm text-gray-600">Next Bid Amount</p>
                        <p className="text-2xl font-bold text-green-600">₹{nextBidAmount || bidAmount} Lakhs</p>
                      </div>
                      <div className="text-right">
                        <p className="text-sm text-gray-600">Increment</p>
                        <p className="text-lg font-semibold text-blue-600">+₹{currentIncrement}L</p>
                      </div>
                    </div>
                    <div className="text-xs text-gray-500 mb-3">
                      <div className="grid grid-cols-2 gap-2">
                        <span>₹0-100L: +₹5L</span>
                        <span>₹100-200L: +₹10L</span>
                        <span>₹200-500L: +₹20L</span>
                        <span>₹500L+: +₹25L</span>
                      </div>
                    </div>
                  </div>
                  
                  <div className="flex gap-3 mb-4">
                    <button
                      onClick={placeBid}
                      disabled={loading || hasBackedOff || (currentPlayer.current_bidder === gameData.teamName)}
                      className={`flex-1 px-6 py-3 rounded-lg font-medium text-lg ${
                        currentPlayer.current_bidder === gameData.teamName
                          ? 'bg-green-500 text-white cursor-not-allowed'
                          : hasBackedOff
                          ? 'bg-gray-400 text-white cursor-not-allowed'
                          : 'bg-blue-500 hover:bg-blue-600 disabled:bg-gray-400 text-white'
                      }`}
                    >
                      {currentPlayer.current_bidder === gameData.teamName 
                        ? 'Highest Bid' 
                        : `Bid ₹${nextBidAmount || bidAmount}L`}
                    </button>
                    <button
                      onClick={backOffFromBidding}
                      disabled={hasBackedOff}
                      className={`px-4 py-2 rounded-lg font-medium ${
                        hasBackedOff
                          ? 'bg-gray-400 text-white cursor-not-allowed'
                          : 'bg-red-500 hover:bg-red-600 text-white'
                      }`}
                    >
                      {hasBackedOff ? 'Backed Off' : 'Back Off'}
                    </button>
                  </div>
                </div>
              ) : (
                <div className="text-center py-8">
                  <p className="text-gray-600">No active player</p>
                </div>
              )}
            </div>

            {/* Bid History */}
            {bidHistory.length > 0 && (
              <div className="bg-white rounded-lg shadow-md p-6">
                <h3 className="text-lg font-bold mb-4">Bid History</h3>
                <div className="space-y-2 max-h-40 overflow-y-auto">
                  {bidHistory.map((bid, idx) => (
                    <div key={idx} className="flex justify-between text-sm">
                      <span>{bid.bidder_team}</span>
                      <span className="font-medium">₹{bid.bid_amount} Lakhs</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Sidebar */}
          <div className="space-y-6">
            {/* My Squad */}
            <TeamSquad gameData={gameData} ref={teamSquadRef} />

            {/* Teams */}
            <div className="bg-white rounded-lg shadow-md p-6">
              <h3 className="text-lg font-bold mb-4">Teams ({teams.length}/10)</h3>
              <div className="space-y-3 max-h-64 overflow-y-auto">
                {teams.map((team, idx) => (
                  <div key={idx} className={`p-3 rounded-lg border ${
                    team.team_name === gameData.teamName ? 'bg-blue-50 border-blue-200' : 'bg-gray-50 border-gray-200'
                  }`}>
                    <div className="flex justify-between">
                      <span className="font-medium text-sm">{team.team_name}</span>
                      <span className="text-sm font-bold text-green-600">₹{team.budget} Lakhs</span>
                    </div>
                    <p className="text-xs text-gray-600">{team.player_name}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* Live Feed */}
            <div className="bg-white rounded-lg shadow-md p-6">
              <h3 className="text-lg font-bold mb-4">Live Feed</h3>
              <div className="space-y-2 max-h-80 overflow-y-auto">
                {messages.slice(-20).reverse().map((msg, idx) => (
                  <div key={idx} className={`text-sm p-2 rounded ${
                    msg.type === 'bid' ? 'bg-blue-50 text-blue-700' :
                    msg.type === 'sold' ? 'bg-green-50 text-green-700' :
                    msg.type === 'skip' ? 'bg-yellow-50 text-yellow-700' :
                    msg.type === 'backoff' ? 'bg-red-50 text-red-700' :
                    'bg-gray-50 text-gray-700'
                  }`}>
                    {msg.message}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default AuctionRoom;
