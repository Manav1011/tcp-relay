import socket
import threading
import queue
import time
import logging
import signal
import sys
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('computer2_relay.log')
    ]
)
logger = logging.getLogger(__name__)

# Listen port for external clients
EXTERNAL_PORT = 10005

# Listen port for tunnel client (Computer 1)
TUNNEL_PORT = 10006

# Configuration
MAX_TUNNEL_CONNECTIONS = 15  # Increased from 10
TUNNEL_TIMEOUT = 60  # Increased from 30 seconds  
CLIENT_TIMEOUT = 300  # Increased to 5 minutes for WebSocket connections
BUFFER_SIZE = 8192
WEBSOCKET_TIMEOUT = 3600  # 1 hour for WebSocket connections
MIN_TUNNEL_POOL_SIZE = 3  # Always try to keep at least 3 tunnels available

# Queue to hold available tunnel connections
tunnel_pool = queue.Queue(maxsize=MAX_TUNNEL_CONNECTIONS)
active_connections = {}  # Track active connections
connection_stats = {
    'total_clients': 0,
    'active_clients': 0,
    'total_tunnels': 0,
    'active_tunnels': 0,
    'websocket_connections': 0,
    'http_connections': 0,
    'bytes_transferred': 0,
    'start_time': datetime.now()
}

# Shutdown flag
shutdown_flag = threading.Event()

def detect_connection_type(data):
    """Detect if connection is HTTP or WebSocket based on first data packet"""
    try:
        if not data:
            return "unknown", False
            
        data_str = data.decode('utf-8', errors='ignore')
        
        # Check for WebSocket upgrade request (more comprehensive)
        websocket_indicators = [
            'Upgrade: websocket',
            'upgrade: websocket',
            'Connection: Upgrade',
            'connection: upgrade',
            'Sec-WebSocket-Key:',
            'sec-websocket-key:',
            'Sec-WebSocket-Version:',
            'sec-websocket-version:'
        ]
        
        if any(indicator in data_str for indicator in websocket_indicators):
            return "websocket", True
        
        # Check for standard HTTP methods
        if any(data_str.startswith(method) for method in 
               ['GET ', 'POST ', 'PUT ', 'DELETE ', 'HEAD ', 'OPTIONS ', 'PATCH ']):
            return "http", False
            
        return "tcp", False  # Generic TCP traffic
        
    except Exception:
        return "binary", False

def validate_tunnel_health(tunnel_sock):
    """Enhanced tunnel health check"""
    try:
        # Save original timeout
        original_timeout = tunnel_sock.gettimeout()
        tunnel_sock.settimeout(0.5)
        
        # Try to peek at the socket without consuming data
        try:
            tunnel_sock.recv(1, socket.MSG_PEEK)
            return True
        except socket.timeout:
            # Timeout is acceptable - socket is alive but no data
            return True
        except (socket.error, OSError, ConnectionResetError):
            # Connection is dead
            return False
    except Exception:
        return False
    finally:
        # Restore original timeout
        try:
            tunnel_sock.settimeout(original_timeout)
        except:
            pass

def handle_external_client(client_sock):
    client_addr = None
    connection_id = None
    connection_type = "unknown"
    is_websocket = False
    
    try:
        client_addr = client_sock.getpeername()
        connection_id = f"{client_addr[0]}:{client_addr[1]}_{int(time.time())}"
        
        # Set socket options for better performance
        client_sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        
        # Add more aggressive keepalive settings for better connection monitoring
        if hasattr(socket, 'TCP_KEEPIDLE'):
            client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 60)
        if hasattr(socket, 'TCP_KEEPINTVL'):
            client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 30)
        if hasattr(socket, 'TCP_KEEPCNT'):
            client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
            
        try:
            client_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # Disable Nagle's algorithm for real-time data
        except (AttributeError, OSError):
            # TCP_NODELAY not available on this platform, skip it
            pass
        client_sock.settimeout(CLIENT_TIMEOUT)
        
        logger.info(f"External client connected: {client_addr} (ID: {connection_id})")
        
        # Update statistics
        connection_stats['total_clients'] += 1
        connection_stats['active_clients'] += 1
        active_connections[connection_id] = {
            'type': 'client',
            'addr': client_addr,
            'start_time': datetime.now(),
            'connection_type': connection_type
        }
        
        tunnel_sock = None
        max_tunnel_retries = 3
        tunnel_retry = 0
        
        while tunnel_retry < max_tunnel_retries:
            try:
                # Try to get an available tunnel connection
                tunnel_sock = tunnel_pool.get(timeout=10)  # Increased timeout
                logger.debug(f"Got tunnel from pool for client {client_addr}")
                
                # Validate tunnel connection is still alive with better health check
                if not validate_tunnel_health(tunnel_sock):
                    logger.warning(f"Tunnel connection failed health check, discarding")
                    tunnel_sock.close()
                    connection_stats['active_tunnels'] -= 1
                    tunnel_retry += 1
                    continue
                
                # Configure tunnel socket
                tunnel_sock.settimeout(CLIENT_TIMEOUT)
                tunnel_sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                
                # Add keepalive settings for tunnel too
                if hasattr(socket, 'TCP_KEEPIDLE'):
                    tunnel_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 60)
                if hasattr(socket, 'TCP_KEEPINTVL'):
                    tunnel_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 30)
                if hasattr(socket, 'TCP_KEEPCNT'):
                    tunnel_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
                    
                try:
                    tunnel_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # Disable Nagle's algorithm
                except (AttributeError, OSError):
                    # TCP_NODELAY not available on this platform, skip it
                    pass
                
                logger.info(f"Assigned healthy tunnel to client {client_addr}")
                break
                
            except queue.Empty:
                logger.warning(f"No tunnel available for client {client_addr} (retry {tunnel_retry + 1})")
                tunnel_retry += 1
                if tunnel_retry < max_tunnel_retries:
                    time.sleep(1)  # Brief wait before retry
            except Exception as e:
                logger.error(f"Error getting tunnel for client {client_addr}: {e}")
                tunnel_retry += 1
                if tunnel_retry < max_tunnel_retries:
                    time.sleep(1)
        
        if tunnel_sock is None:
            logger.error(f"Failed to get healthy tunnel for client {client_addr} after {max_tunnel_retries} retries")
            client_sock.close()
            return
        
        # Pipe data between client and tunnel with improved error handling
        first_packet_analyzed = False
        pipe_error_count = 0
        max_pipe_errors = 5
        
        def pipe(src, dst, name, connection_id):
            nonlocal first_packet_analyzed, connection_type, is_websocket, pipe_error_count
            bytes_transferred = 0
            consecutive_errors = 0
            
            try:
                while not shutdown_flag.is_set():
                    try:
                        data = src.recv(BUFFER_SIZE)
                        if not data:
                            logger.debug(f"Pipe {name} - No data received, connection closed")
                            break
                        
                        # Analyze first packet for connection type detection
                        if not first_packet_analyzed and name == "client->tunnel":
                            connection_type, is_websocket = detect_connection_type(data)
                            first_packet_analyzed = True
                            
                            # Update statistics and connection info
                            if is_websocket:
                                connection_stats['websocket_connections'] += 1
                                # Extend timeout for WebSocket connections
                                client_sock.settimeout(WEBSOCKET_TIMEOUT)
                                tunnel_sock.settimeout(WEBSOCKET_TIMEOUT)
                                logger.info(f"WebSocket connection detected for {client_addr}")
                            elif connection_type == "http":
                                connection_stats['http_connections'] += 1
                                logger.debug(f"HTTP connection detected for {client_addr}")
                            else:
                                logger.debug(f"Generic TCP connection ({connection_type}) detected for {client_addr}")
                            
                            # Update connection info
                            if connection_id in active_connections:
                                active_connections[connection_id]['connection_type'] = connection_type
                                active_connections[connection_id]['is_websocket'] = is_websocket
                        
                        # Send data with retry logic
                        retry_count = 0
                        max_retries = 3
                        while retry_count < max_retries:
                            try:
                                dst.sendall(data)
                                break
                            except socket.error as e:
                                retry_count += 1
                                if retry_count >= max_retries:
                                    raise e
                                logger.debug(f"Pipe {name} send retry {retry_count}/{max_retries}")
                                time.sleep(0.1)
                        
                        bytes_transferred += len(data)
                        connection_stats['bytes_transferred'] += len(data)
                        consecutive_errors = 0  # Reset error count on successful transfer
                        
                    except socket.timeout:
                        # Handle timeouts more gracefully
                        if is_websocket:
                            # For WebSocket connections, send keepalive
                            try:
                                # Test connection by attempting to receive with MSG_PEEK
                                src.recv(1, socket.MSG_PEEK)
                                continue
                            except socket.timeout:
                                # Still alive, just no data
                                continue
                            except (socket.error, OSError):
                                logger.debug(f"WebSocket connection {connection_id} appears dead")
                                break
                        else:
                            # For HTTP connections, timeout usually means connection is dead
                            try:
                                src.recv(1, socket.MSG_PEEK)
                                continue
                            except:
                                logger.debug(f"HTTP connection {connection_id} timeout")
                                break
                                
                    except (ConnectionResetError, ConnectionAbortedError) as e:
                        logger.debug(f"Pipe {name} connection reset for {connection_id}: {e}")
                        break
                    except socket.error as e:
                        consecutive_errors += 1
                        pipe_error_count += 1
                        
                        # If we have too many consecutive errors, break
                        if consecutive_errors >= 3:
                            logger.warning(f"Pipe {name} too many consecutive errors for {connection_id}: {e}")
                            break
                        
                        # If total errors exceed threshold, break
                        if pipe_error_count >= max_pipe_errors:
                            logger.warning(f"Pipe {name} total error limit exceeded for {connection_id}")
                            break
                            
                        logger.debug(f"Pipe {name} error for {connection_id}: {e} (consecutive: {consecutive_errors})")
                        time.sleep(0.1)  # Brief pause on error
                        
                    except Exception as e:
                        logger.error(f"Pipe {name} unexpected error for {connection_id}: {e}")
                        break
                        
            except Exception as e:
                logger.error(f"Pipe {name} fatal error for {connection_id}: {e}")
            finally:
                logger.debug(f"Pipe {name} transferred {bytes_transferred:,} bytes for {connection_id}")
                try:
                    dst.shutdown(socket.SHUT_WR)
                except:
                    pass

        # Start bidirectional piping
        t1 = threading.Thread(
            target=pipe, 
            args=(client_sock, tunnel_sock, f"client->tunnel", connection_id),
            name=f"Pipe-C2T-{connection_id}"
        )
        t2 = threading.Thread(
            target=pipe, 
            args=(tunnel_sock, client_sock, f"tunnel->client", connection_id),
            name=f"Pipe-T2C-{connection_id}"
        )
        
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        
        logger.info(f"Client {client_addr} session completed ({connection_type})")
        
    except Exception as e:
        logger.error(f"Error handling client {client_addr}: {e}")
    finally:
        # Clean up connections
        connection_stats['active_clients'] -= 1
        if connection_id and connection_id in active_connections:
            del active_connections[connection_id]
            
        for sock in [client_sock, tunnel_sock]:
            if sock:
                try:
                    sock.close()
                except:
                    pass
        
        if client_addr:
            logger.info(f"Client {client_addr} disconnected ({connection_type})")

def tunnel_listener():
    """Listen for tunnel connections from Computer1"""
    server_sock = None
    try:
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        server_sock.bind(('', TUNNEL_PORT))
        server_sock.listen(MAX_TUNNEL_CONNECTIONS)
        server_sock.settimeout(5)  # Check shutdown flag every 5 seconds
        
        logger.info(f"Listening for tunnel connections on port {TUNNEL_PORT}")
        
        while not shutdown_flag.is_set():
            try:
                tunnel_sock, addr = server_sock.accept()
                
                # Set socket options for tunnel connection
                tunnel_sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                
                # Add keepalive settings for better connection monitoring
                if hasattr(socket, 'TCP_KEEPIDLE'):
                    tunnel_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 60)
                if hasattr(socket, 'TCP_KEEPINTVL'):
                    tunnel_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 30)
                if hasattr(socket, 'TCP_KEEPCNT'):
                    tunnel_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
                
                tunnel_sock.settimeout(TUNNEL_TIMEOUT)
                
                logger.info(f"Tunnel connected from {addr}")
                connection_stats['total_tunnels'] += 1
                connection_stats['active_tunnels'] += 1
                
                # Add to pool if there's space
                try:
                    tunnel_pool.put(tunnel_sock, block=False)
                    logger.debug(f"Added tunnel from {addr} to pool (pool size: {tunnel_pool.qsize()})")
                except queue.Full:
                    logger.warning(f"Tunnel pool full, rejecting connection from {addr}")
                    tunnel_sock.close()
                    connection_stats['active_tunnels'] -= 1
                    
            except socket.timeout:
                continue  # Check shutdown flag
            except Exception as e:
                if not shutdown_flag.is_set():
                    logger.error(f"Error accepting tunnel connection: {e}")
                    time.sleep(1)  # Brief pause on error
                    
    except Exception as e:
        logger.error(f"Fatal error in tunnel listener: {e}")
    finally:
        if server_sock:
            try:
                server_sock.close()
            except:
                pass
        logger.info("Tunnel listener stopped")

def external_listener():
    """Listen for external client connections"""
    server_sock = None
    try:
        server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind(('', EXTERNAL_PORT))
        server_sock.listen(20)  # Higher backlog for external clients
        server_sock.settimeout(5)  # Check shutdown flag every 5 seconds
        
        logger.info(f"Listening for external clients on port {EXTERNAL_PORT}")
        
        while not shutdown_flag.is_set():
            try:
                client_sock, addr = server_sock.accept()
                
                # Check if we have available tunnels - be less strict
                current_pool_size = tunnel_pool.qsize()
                if current_pool_size == 0:
                    logger.warning(f"No tunnels available, rejecting client {addr} (pool: {current_pool_size})")
                    client_sock.close()
                    continue
                elif current_pool_size < MIN_TUNNEL_POOL_SIZE:
                    logger.info(f"Low tunnel pool ({current_pool_size}), accepting client {addr} but may need more tunnels")
                
                # Handle client in separate thread
                thread = threading.Thread(
                    target=handle_external_client,
                    args=(client_sock,),
                    name=f"Client-{addr[0]}:{addr[1]}",
                    daemon=True
                )
                thread.start()
                
            except socket.timeout:
                continue  # Check shutdown flag
            except Exception as e:
                if not shutdown_flag.is_set():
                    logger.error(f"Error accepting external client: {e}")
                    time.sleep(1)  # Brief pause on error
                    
    except Exception as e:
        logger.error(f"Fatal error in external listener: {e}")
    finally:
        if server_sock:
            try:
                server_sock.close()
            except:
                pass
        logger.info("External listener stopped")

def stats_monitor():
    """Monitor and log connection statistics"""
    while not shutdown_flag.is_set():
        try:
            uptime = datetime.now() - connection_stats['start_time']
            
            # Count connection types
            websocket_count = sum(1 for conn in active_connections.values() 
                                if conn.get('is_websocket', False))
            http_count = sum(1 for conn in active_connections.values() 
                           if conn.get('connection_type') == 'http')
            
            logger.info(
                f"Stats - Uptime: {uptime}, "
                f"Active: {connection_stats['active_clients']} clients "
                f"({websocket_count} WebSocket, {http_count} HTTP) / "
                f"{connection_stats['active_tunnels']} tunnels, "
                f"Total: {connection_stats['total_clients']} clients "
                f"({connection_stats['websocket_connections']} WebSocket, "
                f"{connection_stats['http_connections']} HTTP) / "
                f"{connection_stats['total_tunnels']} tunnels, "
                f"Pool: {tunnel_pool.qsize()}, "
                f"Data: {connection_stats['bytes_transferred']:,} bytes"
            )
            
            # Clean up stale connections (extended timeout for WebSockets)
            current_time = datetime.now()
            stale_connections = []
            for conn_id, conn_info in active_connections.items():
                timeout_seconds = 3600 if conn_info.get('is_websocket', False) else 300  # 1 hour vs 5 minutes
                if (current_time - conn_info['start_time']).seconds > timeout_seconds:
                    stale_connections.append(conn_id)
            
            for conn_id in stale_connections:
                del active_connections[conn_id]
                logger.warning(f"Cleaned up stale connection: {conn_id}")
            
            shutdown_flag.wait(60)  # Log stats every 60 seconds
            
        except Exception as e:
            logger.error(f"Error in stats monitor: {e}")
            shutdown_flag.wait(60)

def tunnel_health_monitor():
    """Proactively monitor tunnel health and remove dead connections"""
    while not shutdown_flag.is_set():
        try:
            # Get current pool size
            current_pool_size = tunnel_pool.qsize()
            if current_pool_size == 0:
                shutdown_flag.wait(30)
                continue
            
            # Check each tunnel in the pool
            healthy_tunnels = []
            dead_count = 0
            
            # Extract all tunnels from pool
            tunnels_to_check = []
            while not tunnel_pool.empty():
                try:
                    tunnel = tunnel_pool.get_nowait()
                    tunnels_to_check.append(tunnel)
                except queue.Empty:
                    break
            
            # Check health of each tunnel
            for tunnel in tunnels_to_check:
                if validate_tunnel_health(tunnel):
                    healthy_tunnels.append(tunnel)
                else:
                    dead_count += 1
                    try:
                        tunnel.close()
                        connection_stats['active_tunnels'] -= 1
                    except:
                        pass
            
            # Put healthy tunnels back
            for tunnel in healthy_tunnels:
                try:
                    tunnel_pool.put_nowait(tunnel)
                except queue.Full:
                    # Pool is full, close extra tunnel
                    tunnel.close()
                    connection_stats['active_tunnels'] -= 1
            
            if dead_count > 0:
                logger.info(f"Tunnel health check: removed {dead_count} dead tunnels, {len(healthy_tunnels)} healthy")
            
            # Wait before next check
            shutdown_flag.wait(120)  # Check every 2 minutes
            
        except Exception as e:
            logger.error(f"Error in tunnel health monitor: {e}")
            shutdown_flag.wait(120)

def signal_handler(signum, frame):
    """Handle shutdown signals gracefully"""
    logger.info(f"Received signal {signum}, initiating graceful shutdown...")
    shutdown_flag.set()

def main():
    """Main function with proper startup and shutdown"""
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    logger.info("Starting Computer2 Relay Server")
    logger.info(f"External port: {EXTERNAL_PORT}, Tunnel port: {TUNNEL_PORT}")
    
    threads = []
    
    try:
        # Start tunnel listener
        tunnel_thread = threading.Thread(target=tunnel_listener, name="TunnelListener")
        tunnel_thread.start()
        threads.append(tunnel_thread)
        
        # Start stats monitor
        stats_thread = threading.Thread(target=stats_monitor, name="StatsMonitor", daemon=True)
        stats_thread.start()
        threads.append(stats_thread)
        
        # Start tunnel health monitor
        health_thread = threading.Thread(target=tunnel_health_monitor, name="TunnelHealthMonitor", daemon=True)
        health_thread.start()
        threads.append(health_thread)
        
        # Run external listener in main thread
        external_listener()
        
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    except Exception as e:
        logger.error(f"Fatal error in main: {e}")
    finally:
        logger.info("Shutting down...")
        shutdown_flag.set()
        
        # Wait for threads to finish
        for thread in threads:
            if thread.is_alive():
                thread.join(timeout=5)
        
        # Close all remaining connections
        while not tunnel_pool.empty():
            try:
                sock = tunnel_pool.get_nowait()
                sock.close()
            except:
                pass
        
        logger.info("Relay server stopped")

if __name__ == "__main__":
    main()
