#!/bin/bash

# Relay System Startup Script
# Usage: ./start_relay.sh [computer1|computer2|test]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="$SCRIPT_DIR"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored output
log() {
    echo -e "${2:-$GREEN}[$(date '+%Y-%m-%d %H:%M:%S')] $1${NC}"
}

error() {
    log "$1" "$RED" >&2
}

warn() {
    log "$1" "$YELLOW"
}

info() {
    log "$1" "$BLUE"
}

success() {
    log "$1" "$GREEN"
}

# Check if Python is available
check_python() {
    if ! command -v python3 &> /dev/null; then
        error "Python 3 is required but not installed"
        exit 1
    fi
    
    # Check if required modules are available
    python3 -c "import socket, threading, queue, time, logging, signal, sys" 2>/dev/null
    if [ $? -ne 0 ]; then
        error "Required Python modules are missing"
        exit 1
    fi
}

# Start Computer 1 (Client)
start_computer1() {
    info "Starting Computer 1 Relay Client..."
    
    # Check if local service is running (optional)
    if command -v netstat &> /dev/null; then
        if netstat -tuln | grep -q ":10007 "; then
            success "Local HTTP service detected on port 10007"
        else
            warn "No service detected on port 10007"
            warn "You may need to start your local HTTP server:"
            warn "  python3 -m http.server 10007"
        fi
    fi
    
    cd "$SCRIPT_DIR"
    exec python3 computer1_relay.py
}

# Start Computer 2 (Server)
start_computer2() {
    info "Starting Computer 2 Relay Server..."
    
    # Check if ports are available
    if command -v netstat &> /dev/null; then
        if netstat -tuln | grep -q ":10005 "; then
            error "Port 10005 is already in use"
            exit 1
        fi
        if netstat -tuln | grep -q ":10006 "; then
            error "Port 10006 is already in use"
            exit 1
        fi
    fi
    
    cd "$SCRIPT_DIR"
    exec python3 computer2_relay.py
}

# Run test
run_test() {
    info "Running relay system test..."
    
    # Check if requests module is available
    python3 -c "import requests" 2>/dev/null
    if [ $? -ne 0 ]; then
        warn "requests module not found, installing..."
        pip3 install requests --user
    fi
    
    cd "$SCRIPT_DIR"
    python3 test_relay.py
}

# Show help
show_help() {
    echo "Relay System Startup Script"
    echo ""
    echo "Usage: $0 [command]"
    echo ""
    echo "Commands:"
    echo "  computer1    Start Computer 1 relay client (connects to Computer 2)"
    echo "  computer2    Start Computer 2 relay server (listens for connections)"
    echo "  test         Run connectivity test against the relay system"
    echo "  help         Show this help message"
    echo ""
    echo "Configuration:"
    echo "  Edit config.py to customize settings"
    echo ""
    echo "Environment Variables:"
    echo "  RELAY_SERVER_IP     IP address of Computer 2 (default: 192.168.7.195)"
    echo "  LOCAL_SERVICE_PORT  Local service port on Computer 1 (default: 10007)"
    echo "  EXTERNAL_PORT       External port on Computer 2 (default: 10005)"
    echo "  NUM_TUNNELS         Number of tunnel connections (default: 5)"
    echo ""
    echo "Examples:"
    echo "  # On Computer 2 (server with open ports):"
    echo "  $0 computer2"
    echo ""
    echo "  # On Computer 1 (behind NAT/firewall):"
    echo "  $0 computer1"
    echo ""
    echo "  # Test the relay from any machine:"
    echo "  RELAY_SERVER_IP=192.168.7.195 $0 test"
}

# Show status
show_status() {
    info "Checking relay system status..."
    
    # Check if Python processes are running
    if pgrep -f "computer1_relay.py" > /dev/null; then
        success "Computer 1 relay client is running (PID: $(pgrep -f 'computer1_relay.py'))"
    else
        warn "Computer 1 relay client is not running"
    fi
    
    if pgrep -f "computer2_relay.py" > /dev/null; then
        success "Computer 2 relay server is running (PID: $(pgrep -f 'computer2_relay.py'))"
    else
        warn "Computer 2 relay server is not running"
    fi
    
    # Check log files
    if [ -f "$LOG_DIR/computer1_relay.log" ]; then
        info "Computer 1 log: $LOG_DIR/computer1_relay.log ($(wc -l < "$LOG_DIR/computer1_relay.log") lines)"
    fi
    
    if [ -f "$LOG_DIR/computer2_relay.log" ]; then
        info "Computer 2 log: $LOG_DIR/computer2_relay.log ($(wc -l < "$LOG_DIR/computer2_relay.log") lines)"
    fi
    
    # Check ports (if netstat is available)
    if command -v netstat &> /dev/null; then
        echo ""
        info "Network status:"
        
        if netstat -tuln | grep -q ":10005 "; then
            success "  External port 10005: LISTENING"
        else
            warn "  External port 10005: Not listening"
        fi
        
        if netstat -tuln | grep -q ":10006 "; then
            success "  Tunnel port 10006: LISTENING"
        else
            warn "  Tunnel port 10006: Not listening"
        fi
        
        if netstat -tuln | grep -q ":10007 "; then
            success "  Local service port 10007: Available"
        else
            warn "  Local service port 10007: Not available"
        fi
    fi
}

# Stop processes
stop_relay() {
    info "Stopping relay processes..."
    
    # Kill computer1 relay
    if pgrep -f "computer1_relay.py" > /dev/null; then
        pkill -f "computer1_relay.py"
        success "Stopped Computer 1 relay client"
    fi
    
    # Kill computer2 relay
    if pgrep -f "computer2_relay.py" > /dev/null; then
        pkill -f "computer2_relay.py"
        success "Stopped Computer 2 relay server"
    fi
    
    # Wait a moment for processes to terminate
    sleep 2
    
    # Force kill if still running
    if pgrep -f "computer.*_relay.py" > /dev/null; then
        warn "Force killing remaining processes..."
        pkill -9 -f "computer.*_relay.py"
    fi
}

# Main script
case "${1:-help}" in
    computer1|client)
        check_python
        start_computer1
        ;;
    computer2|server)
        check_python
        start_computer2
        ;;
    test)
        check_python
        run_test
        ;;
    status)
        show_status
        ;;
    stop)
        stop_relay
        ;;
    help|--help|-h)
        show_help
        ;;
    *)
        error "Unknown command: $1"
        echo ""
        show_help
        exit 1
        ;;
esac
