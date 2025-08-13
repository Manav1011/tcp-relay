# WebSocket & HTTP Relay System

This relay system now supports both HTTP and WebSocket connections transparently. The relay operates at the TCP socket level, so it can handle any TCP-based protocol including HTTP, WebSockets, and custom protocols.

## Features

✅ **HTTP Support** - Standard HTTP requests and responses  
✅ **WebSocket Support** - Real-time bidirectional communication  
✅ **Automatic Detection** - Identifies connection types (HTTP/WebSocket/TCP)  
✅ **Extended Timeouts** - WebSocket connections get longer timeouts (1 hour vs 5 minutes)  
✅ **Real-time Monitoring** - Connection type statistics and data transfer metrics  
✅ **Robust Error Handling** - Handles connection drops and network issues gracefully  

## Quick Start

### 1. Start the Relay System

**Computer2 (Relay Server):**
```bash
python computer2_relay.py
```

**Computer1 (Tunnel Client):**
```bash
python computer1_relay.py
```

### 2. Start Your Services

**HTTP Server:**
```bash
python -m http.server 10007
```

**WebSocket Server (optional):**
```bash
python websocket_server.py
```

### 3. Test Connections

**HTTP:** Open `http://localhost:10005` in your browser  
**WebSocket:** Open `websocket_test.html` in your browser  

## WebSocket Testing

### Option 1: Use the Test Page
1. Open `websocket_test.html` in your browser
2. Enter WebSocket URL: `ws://localhost:10005/ws`
3. Click "Connect" and send messages

### Option 2: Use the WebSocket Server
1. Run `python websocket_server.py` (listens on port 8765)
2. Connect to `ws://localhost:10005` (will route to port 8765 through relay)
3. Send messages and receive echoes

### Option 3: Command Line Testing
```bash
# Install wscat if you don't have it
npm install -g wscat

# Connect through the relay
wscat -c ws://localhost:10005/ws
```

## Architecture

```
Browser/Client
     ↓ HTTP/WebSocket
Computer2 (Relay Server) - Port 10005
     ↓ Tunnel Connection
Computer1 (Tunnel Client)
     ↓ Local Connection
Local Services (HTTP: 10007, WebSocket: 8765)
```

## Connection Types Detected

- **HTTP**: Standard web requests (GET, POST, etc.)
- **WebSocket**: Upgrade requests with `Upgrade: websocket` header
- **TCP**: Generic TCP connections
- **Binary**: Non-text protocols

## Timeouts & Configuration

- **HTTP Connections**: 5 minutes timeout
- **WebSocket Connections**: 1 hour timeout  
- **Tunnel Connections**: Auto-reconnect with exponential backoff
- **Buffer Size**: 8KB for optimal performance

## Monitoring

Both relay scripts provide detailed logging:

```
2025-08-12 10:30:15,123 [INFO] WebSocket connection detected for ('127.0.0.1', 54321)
2025-08-12 10:31:15,456 [INFO] Stats - Active: 3 clients (2 WebSocket, 1 HTTP) / 5 tunnels
```

## Troubleshooting

### WebSocket Connection Issues
1. Check if WebSocket server is running
2. Verify the WebSocket URL format: `ws://localhost:10005/path`
3. Check relay logs for connection type detection
4. Ensure firewall allows connections on port 10005

### Performance Tips
1. For high-frequency WebSocket messages, consider batching
2. Monitor the data transfer statistics
3. WebSocket connections are kept alive longer automatically
4. Use the heartbeat feature in WebSocket server to detect disconnections

## Protocol Support

The relay supports any TCP-based protocol:
- ✅ HTTP/1.1
- ✅ HTTP/2 (over TCP)
- ✅ WebSocket (RFC 6455)
- ✅ Custom TCP protocols
- ✅ Binary protocols
- ✅ Long-lived connections

The system is protocol-agnostic at the transport layer, making it suitable for various applications beyond just HTTP and WebSockets.
