import socket
import threading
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
        logging.FileHandler('computer1_relay.log')
    ]
)
logger = logging.getLogger(__name__)

RELAY_SERVER_IP = "192.168.7.195"  # Replace with Computer 2's IP
RELAY_SERVER_TUNNEL_PORT = 10006

LOCAL_SERVICE_HOST = "127.0.0.1"
LOCAL_SERVICE_PORT = 10007

# Configuration
NUM_TUNNELS = 10  # Increased from 5 to better serve demand
RECONNECT_DELAY = 2  # Reduced from 3 seconds for faster recovery
MAX_RECONNECT_ATTEMPTS = 10
CONNECTION_TIMEOUT = 30  # seconds
WEBSOCKET_TIMEOUT = 3600  # 1 hour for WebSocket connections
BUFFER_SIZE = 8192

# Global state
connection_stats = {
    'total_connections': 0,
    'active_connections': 0,
    'failed_connections': 0,
    'websocket_connections': 0,
    'http_connections': 0,
    'bytes_transferred': 0,
    'start_time': datetime.now()
}

# Shutdown flag
shutdown_flag = threading.Event()

def detect_websocket_upgrade(data):
    """Detect WebSocket upgrade response from server"""
    try:
        if not data:
            return False
        data_str = data.decode('utf-8', errors='ignore')
        return ('HTTP/1.1 101' in data_str and 
                'Upgrade: websocket' in data_str)
    except Exception:
        return False

def test_local_service():
    """Test if local HTTP service is available"""
    try:
        test_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        test_sock.settimeout(5)
        test_sock.connect((LOCAL_SERVICE_HOST, LOCAL_SERVICE_PORT))
        test_sock.close()
        return True
    except Exception:
        return False

def handle_tunnel_connection(tunnel_id):
    """Handle a single tunnel connection with robust error handling"""
    reconnect_attempts = 0
    consecutive_quick_failures = 0  # Track rapid failures
    last_connection_time = 0
    first_connection = True
    
    logger.info(f"[{tunnel_id}] Starting tunnel connection handler")
    
    while not shutdown_flag.is_set() and reconnect_attempts < MAX_RECONNECT_ATTEMPTS:
        relay_sock = None
        local_sock = None
        connection_id = f"tunnel-{tunnel_id}-{int(time.time())}"
        connection_start_time = time.time()
        
        try:
            # Check if local service is available before connecting
            if not test_local_service():
                logger.error(f"Local service not available at {LOCAL_SERVICE_HOST}:{LOCAL_SERVICE_PORT}")
                shutdown_flag.wait(RECONNECT_DELAY * 2)
                continue
            
            if first_connection:
                logger.info(f"[{tunnel_id}] Connecting to relay {RELAY_SERVER_IP}:{RELAY_SERVER_TUNNEL_PORT}")
                first_connection = False
            else:
                logger.debug(f"[{tunnel_id}] Reconnecting to relay {RELAY_SERVER_IP}:{RELAY_SERVER_TUNNEL_PORT}")
            
            # Connect to relay server with better socket configuration
            relay_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            relay_sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            
            # Add more aggressive keepalive settings
            if hasattr(socket, 'TCP_KEEPIDLE'):
                relay_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 60)
            if hasattr(socket, 'TCP_KEEPINTVL'):
                relay_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 30)
            if hasattr(socket, 'TCP_KEEPCNT'):
                relay_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
                
            try:
                relay_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # Disable Nagle's algorithm for real-time data
            except (AttributeError, OSError):
                # TCP_NODELAY not available on this platform, skip it
                pass
            relay_sock.settimeout(CONNECTION_TIMEOUT)
            relay_sock.connect((RELAY_SERVER_IP, RELAY_SERVER_TUNNEL_PORT))
            
            # Check for rapid connection failures
            connection_duration = time.time() - connection_start_time
            if connection_duration < 1.0:  # Connection lasted less than 1 second
                consecutive_quick_failures += 1
                if consecutive_quick_failures >= 3:
                    logger.warning(f"[{tunnel_id}] Detected {consecutive_quick_failures} quick failures, extending delay")
                    # Don't make delay too long as we need to recover quickly
                    shutdown_flag.wait(5)  # Reduced from 10 seconds
            else:
                consecutive_quick_failures = 0  # Reset on successful longer connection
            
            logger.debug(f"[{tunnel_id}] Connected to relay, waiting for traffic...")
            reconnect_attempts = 0  # Reset on successful connection
            last_connection_time = time.time()
            
            # Wait for data from relay with better timeout handling
            relay_sock.settimeout(60)  # 1-minute timeout for waiting for first data
            first_data = relay_sock.recv(BUFFER_SIZE)
            if not first_data:
                logger.debug(f"[{tunnel_id}] Relay closed connection gracefully")
                relay_sock.close()
                shutdown_flag.wait(0.5)  # Reduced delay for faster reconnection
                continue
            
            logger.info(f"[{tunnel_id}] Traffic received ({len(first_data)} bytes), connecting to local service...")
            
            # Connect to local HTTP server with retries
            local_connect_retries = 3
            local_sock = None
            
            for retry in range(local_connect_retries):
                try:
                    local_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    local_sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                    
                    # Add keepalive settings for local connection too
                    if hasattr(socket, 'TCP_KEEPIDLE'):
                        local_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 60)
                    if hasattr(socket, 'TCP_KEEPINTVL'):
                        local_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 30)
                    if hasattr(socket, 'TCP_KEEPCNT'):
                        local_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
                        
                    try:
                        local_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # Disable Nagle's algorithm
                    except (AttributeError, OSError):
                        # TCP_NODELAY not available on this platform, skip it
                        pass
                    local_sock.settimeout(CONNECTION_TIMEOUT)
                    local_sock.connect((LOCAL_SERVICE_HOST, LOCAL_SERVICE_PORT))
                    break
                except Exception as e:
                    if local_sock:
                        local_sock.close()
                        local_sock = None
                    if retry == local_connect_retries - 1:
                        raise e
                    logger.warning(f"[{tunnel_id}] Local connection attempt {retry + 1} failed: {e}")
                    time.sleep(0.5)
            
            if local_sock is None:
                logger.error(f"[{tunnel_id}] Could not connect to local service after {local_connect_retries} retries")
                relay_sock.close()
                connection_stats['failed_connections'] += 1
                continue

            logger.debug(f"[{tunnel_id}] Connected to local service")

            # Forward the first data we received
            local_sock.sendall(first_data)
            connection_stats['bytes_transferred'] += len(first_data)
            connection_stats['total_connections'] += 1
            connection_stats['active_connections'] += 1

            # Pipe data bidirectionally with robust error handling
            is_websocket = False
            first_response_checked = False
            
            def pipe(src, dst, name):
                nonlocal is_websocket, first_response_checked
                bytes_transferred = 0
                consecutive_errors = 0
                
                try:
                    while not shutdown_flag.is_set():
                        try:
                            data = src.recv(BUFFER_SIZE)
                            if not data:
                                logger.debug(f"[{tunnel_id}] {name} - No more data")
                                break
                            
                            # Check for WebSocket upgrade response from local server
                            if (name == "local->relay" and not first_response_checked):
                                if detect_websocket_upgrade(data):
                                    is_websocket = True
                                    connection_stats['websocket_connections'] += 1
                                    # Extend timeouts for WebSocket connection
                                    relay_sock.settimeout(WEBSOCKET_TIMEOUT)
                                    local_sock.settimeout(WEBSOCKET_TIMEOUT)
                                    logger.info(f"[{tunnel_id}] WebSocket connection established")
                                else:
                                    connection_stats['http_connections'] += 1
                                    logger.debug(f"[{tunnel_id}] HTTP connection established")
                                first_response_checked = True
                            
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
                                    logger.debug(f"[{tunnel_id}] {name} send retry {retry_count}/{max_retries}")
                                    time.sleep(0.1)
                            
                            bytes_transferred += len(data)
                            connection_stats['bytes_transferred'] += len(data)
                            consecutive_errors = 0  # Reset error count on successful transfer
                            
                        except socket.timeout:
                            # Handle timeouts more gracefully
                            if is_websocket:
                                # For WebSocket connections, test if connection is alive
                                try:
                                    src.recv(1, socket.MSG_PEEK)
                                    continue
                                except socket.timeout:
                                    # Still alive, just no data
                                    continue
                                except (socket.error, OSError):
                                    logger.debug(f"[{tunnel_id}] {name} - WebSocket connection appears dead")
                                    break
                            else:
                                # For HTTP connections, timeout usually means connection is dead
                                try:
                                    src.recv(1, socket.MSG_PEEK)
                                    continue
                                except:
                                    logger.debug(f"[{tunnel_id}] {name} - Connection timeout/dead")
                                    break
                                    
                        except (ConnectionResetError, ConnectionAbortedError) as e:
                            logger.debug(f"[{tunnel_id}] {name} - Connection reset: {e}")
                            break
                        except socket.error as e:
                            consecutive_errors += 1
                            
                            # If we have too many consecutive errors, break
                            if consecutive_errors >= 3:
                                logger.warning(f"[{tunnel_id}] {name} - Too many consecutive errors: {e}")
                                break
                                
                            logger.debug(f"[{tunnel_id}] {name} - Pipe error: {e} (consecutive: {consecutive_errors})")
                            time.sleep(0.1)  # Brief pause on error
                            
                        except Exception as e:
                            logger.error(f"[{tunnel_id}] {name} - Unexpected error: {e}")
                            break
                            
                except Exception as e:
                    logger.error(f"[{tunnel_id}] {name} - Fatal pipe error: {e}")
                finally:
                    logger.debug(f"[{tunnel_id}] {name} transferred {bytes_transferred:,} bytes")
                    try:
                        dst.shutdown(socket.SHUT_WR)
                    except:
                        pass

            # Start bidirectional piping
            t1 = threading.Thread(
                target=pipe, 
                args=(relay_sock, local_sock, "relay->local"),
                name=f"Pipe-R2L-{connection_id}"
            )
            t2 = threading.Thread(
                target=pipe, 
                args=(local_sock, relay_sock, "local->relay"),
                name=f"Pipe-L2R-{connection_id}"
            )
            
            t1.start()
            t2.start()
            t1.join()
            t2.join()
            
            connection_type = "WebSocket" if is_websocket else "HTTP"
            logger.info(f"[{tunnel_id}] Finished proxied connection ({connection_type})")
            
        except socket.timeout:
            logger.warning(f"[{tunnel_id}] Connection timeout")
            reconnect_attempts += 1
        except ConnectionRefusedError:
            logger.error(f"[{tunnel_id}] Connection refused by relay server")
            reconnect_attempts += 1
        except ConnectionResetError:
            logger.warning(f"[{tunnel_id}] Connection reset by relay server")
            reconnect_attempts += 1
        except Exception as e:
            logger.error(f"[{tunnel_id}] Error: {e}")
            reconnect_attempts += 1
        finally:
            # Clean up connections
            connection_stats['active_connections'] -= 1
            
            for sock in [local_sock, relay_sock]:
                if sock:
                    try:
                        sock.close()
                    except:
                        pass
        
        # Wait before reconnecting (unless shutting down)
        if not shutdown_flag.is_set() and reconnect_attempts < MAX_RECONNECT_ATTEMPTS:
            # Use faster reconnection with exponential backoff
            base_delay = max(RECONNECT_DELAY, 1)  # Minimum 1 second
            delay = min(base_delay * (1.5 ** min(reconnect_attempts, 4)), 30)  # Exponential backoff, max 30s
            logger.info(f"[{tunnel_id}] Reconnecting in {delay:.1f}s (attempt {reconnect_attempts + 1}/{MAX_RECONNECT_ATTEMPTS})")
            shutdown_flag.wait(delay)
    
    if reconnect_attempts >= MAX_RECONNECT_ATTEMPTS:
        logger.error(f"[{tunnel_id}] Max reconnection attempts reached, tunnel terminated")
    else:
        logger.info(f"[{tunnel_id}] Tunnel shutdown")

def stats_monitor():
    """Monitor and log connection statistics"""
    last_bytes = 0
    
    while not shutdown_flag.is_set():
        try:
            uptime = datetime.now() - connection_stats['start_time']
            current_bytes = connection_stats['bytes_transferred']
            bytes_diff = current_bytes - last_bytes
            last_bytes = current_bytes
            
            logger.info(
                f"Stats - Uptime: {uptime}, "
                f"Connections: {connection_stats['active_connections']} active / "
                f"{connection_stats['total_connections']} total / "
                f"{connection_stats['failed_connections']} failed, "
                f"Types: {connection_stats['websocket_connections']} WebSocket / "
                f"{connection_stats['http_connections']} HTTP, "
                f"Data: {current_bytes:,} bytes total, {bytes_diff:,} bytes/min"
            )
            
            shutdown_flag.wait(60)  # Log stats every 60 seconds
            
        except Exception as e:
            logger.error(f"Error in stats monitor: {e}")
            shutdown_flag.wait(60)

def signal_handler(signum, frame):
    """Handle shutdown signals gracefully"""
    logger.info(f"Received signal {signum}, initiating graceful shutdown...")
    shutdown_flag.set()

def main():
    """Main function with proper startup and shutdown"""
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    logger.info("Starting Computer1 Relay Client")
    logger.info(f"Relay server: {RELAY_SERVER_IP}:{RELAY_SERVER_TUNNEL_PORT}")
    logger.info(f"Local service: {LOCAL_SERVICE_HOST}:{LOCAL_SERVICE_PORT}")
    logger.info(f"Tunnel connections: {NUM_TUNNELS}")
    
    # Test local service availability
    if not test_local_service():
        logger.error(f"Local service not available at {LOCAL_SERVICE_HOST}:{LOCAL_SERVICE_PORT}")
        logger.error("Please make sure your HTTP server is running: python -m http.server 10007")
        return 1
    
    logger.info("Local service is available")
    
    threads = []
    
    try:
        # Start stats monitor
        stats_thread = threading.Thread(target=stats_monitor, name="StatsMonitor", daemon=True)
        stats_thread.start()
        threads.append(stats_thread)
        
        # Create multiple tunnel connections
        logger.info(f"Starting {NUM_TUNNELS} tunnel connections...")
        for i in range(NUM_TUNNELS):
            thread = threading.Thread(
                target=handle_tunnel_connection,
                args=(i + 1,),
                name=f"Tunnel-{i + 1}",
                daemon=False
            )
            thread.start()
            threads.append(thread)
            time.sleep(0.1)  # Small delay between connections
        
        # Wait for shutdown signal or all tunnels to terminate
        while not shutdown_flag.is_set():
            alive_tunnels = [t for t in threads if t.is_alive() and t.name.startswith("Tunnel-")]
            if not alive_tunnels:
                logger.warning("All tunnel connections terminated")
                break
            shutdown_flag.wait(5)
    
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
                thread.join(timeout=10)
        
        logger.info("Relay client stopped")
        return 0

if __name__ == "__main__":
    sys.exit(main())
