# Relay Configuration
import os

# Computer 2 (Relay Server) Configuration
RELAY_SERVER_IP = os.getenv('RELAY_SERVER_IP', '192.168.7.195')
EXTERNAL_PORT = int(os.getenv('EXTERNAL_PORT', '10005'))
TUNNEL_PORT = int(os.getenv('TUNNEL_PORT', '10006'))

# Computer 1 (Client) Configuration  
LOCAL_SERVICE_HOST = os.getenv('LOCAL_SERVICE_HOST', '127.0.0.1')
LOCAL_SERVICE_PORT = int(os.getenv('LOCAL_SERVICE_PORT', '10007'))

# Connection Configuration
NUM_TUNNELS = int(os.getenv('NUM_TUNNELS', '5'))
MAX_TUNNEL_CONNECTIONS = int(os.getenv('MAX_TUNNEL_CONNECTIONS', '10'))
RECONNECT_DELAY = int(os.getenv('RECONNECT_DELAY', '3'))
MAX_RECONNECT_ATTEMPTS = int(os.getenv('MAX_RECONNECT_ATTEMPTS', '10'))

# Timeout Configuration (in seconds)
CONNECTION_TIMEOUT = int(os.getenv('CONNECTION_TIMEOUT', '30'))
CLIENT_TIMEOUT = int(os.getenv('CLIENT_TIMEOUT', '300'))          # 5 minutes
WEBSOCKET_TIMEOUT = int(os.getenv('WEBSOCKET_TIMEOUT', '3600'))   # 1 hour
TUNNEL_TIMEOUT = int(os.getenv('TUNNEL_TIMEOUT', '30'))

# Performance Configuration
BUFFER_SIZE = int(os.getenv('BUFFER_SIZE', '8192'))

# Keepalive Configuration
TCP_KEEPIDLE = int(os.getenv('TCP_KEEPIDLE', '60'))      # Start sending keepalives after 60 seconds
TCP_KEEPINTVL = int(os.getenv('TCP_KEEPINTVL', '30'))    # Send keepalive every 30 seconds
TCP_KEEPCNT = int(os.getenv('TCP_KEEPCNT', '3'))         # Drop after 3 failed keepalives

# Logging Configuration
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
LOG_FILE_COMPUTER1 = os.getenv('LOG_FILE_COMPUTER1', 'computer1_relay.log')
LOG_FILE_COMPUTER2 = os.getenv('LOG_FILE_COMPUTER2', 'computer2_relay.log')

# Monitoring Configuration
STATS_INTERVAL = int(os.getenv('STATS_INTERVAL', '60'))           # Log stats every 60 seconds
HEALTH_CHECK_INTERVAL = int(os.getenv('HEALTH_CHECK_INTERVAL', '120'))  # Check tunnel health every 2 minutes

def get_config_summary():
    """Return a summary of current configuration"""
    return {
        'relay_server': f"{RELAY_SERVER_IP}:{TUNNEL_PORT}",
        'external_port': EXTERNAL_PORT,
        'local_service': f"{LOCAL_SERVICE_HOST}:{LOCAL_SERVICE_PORT}",
        'num_tunnels': NUM_TUNNELS,
        'max_tunnels': MAX_TUNNEL_CONNECTIONS,
        'timeouts': {
            'connection': CONNECTION_TIMEOUT,
            'client': CLIENT_TIMEOUT,
            'websocket': WEBSOCKET_TIMEOUT,
            'tunnel': TUNNEL_TIMEOUT
        },
        'keepalive': {
            'idle': TCP_KEEPIDLE,
            'interval': TCP_KEEPINTVL,
            'count': TCP_KEEPCNT
        },
        'buffer_size': BUFFER_SIZE,
        'log_level': LOG_LEVEL
    }
