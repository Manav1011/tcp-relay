#!/usr/bin/env python3
"""
Simple WebSocket Echo Server for testing the relay
Run this alongside the HTTP server to test WebSocket functionality
"""

import asyncio
import websockets
import logging
import signal

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)

connected_clients = set()

async def handle_client(websocket, path):
    """Handle WebSocket client connections"""
    client_addr = websocket.remote_address
    logger.info(f"WebSocket client connected: {client_addr}")
    connected_clients.add(websocket)
    
    try:
        async for message in websocket:
            logger.info(f"Received from {client_addr}: {message}")
            
            # Echo the message back
            if message.startswith("ping"):
                response = f"pong-{message.split('-', 1)[1] if '-' in message else 'unknown'}"
                await websocket.send(response)
                logger.info(f"Sent pong to {client_addr}: {response}")
            elif message.startswith("echo"):
                response = f"Echo: {message}"
                await websocket.send(response)
                logger.info(f"Sent echo to {client_addr}: {response}")
            else:
                # Just echo back the message
                response = f"Server received: {message}"
                await websocket.send(response)
                logger.info(f"Echoed to {client_addr}: {response}")
                
    except websockets.exceptions.ConnectionClosed:
        logger.info(f"WebSocket client {client_addr} disconnected gracefully")
    except Exception as e:
        logger.error(f"Error handling client {client_addr}: {e}")
    finally:
        connected_clients.discard(websocket)
        logger.info(f"Cleaned up connection for {client_addr}")

async def broadcast_heartbeat():
    """Send periodic heartbeat to all connected clients"""
    while True:
        await asyncio.sleep(30)  # Send heartbeat every 30 seconds
        if connected_clients:
            logger.info(f"Sending heartbeat to {len(connected_clients)} clients")
            disconnected = []
            for client in connected_clients.copy():
                try:
                    await client.send("heartbeat")
                except:
                    disconnected.append(client)
            
            # Remove disconnected clients
            for client in disconnected:
                connected_clients.discard(client)

def signal_handler():
    """Handle shutdown signal"""
    logger.info("Shutdown signal received, closing WebSocket server...")

async def main():
    """Main function"""
    host = "127.0.0.1"
    port = 8765  # Different port from HTTP server
    
    logger.info(f"Starting WebSocket server on {host}:{port}")
    logger.info("WebSocket endpoints:")
    logger.info(f"  ws://{host}:{port}/ws")
    logger.info(f"  (Through relay: ws://localhost:10005/ws)")
    
    # Start heartbeat task
    heartbeat_task = asyncio.create_task(broadcast_heartbeat())
    
    try:
        # Start WebSocket server
        async with websockets.serve(handle_client, host, port):
            logger.info("WebSocket server started successfully")
            logger.info("Press Ctrl+C to stop")
            
            # Wait for shutdown signal
            await asyncio.Future()  # Run forever
            
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    except Exception as e:
        logger.error(f"Error in WebSocket server: {e}")
    finally:
        heartbeat_task.cancel()
        logger.info("WebSocket server stopped")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
