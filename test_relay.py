#!/usr/bin/env python3
"""
Simple test script to verify relay functionality
"""
import socket
import time
import threading
import requests
import json
from datetime import datetime

# Test configuration
RELAY_HOST = "192.168.7.195"  # Computer 2 IP
RELAY_PORT = 10005            # External port on Computer 2
TEST_DURATION = 30            # seconds
CONCURRENT_CONNECTIONS = 5

def test_http_connection(test_id, results):
    """Test a simple HTTP connection through the relay"""
    start_time = time.time()
    success = False
    error_msg = None
    
    try:
        # Test basic HTTP GET request
        url = f"http://{RELAY_HOST}:{RELAY_PORT}/"
        response = requests.get(url, timeout=10)
        
        if response.status_code == 200:
            success = True
            results[test_id] = {
                'success': True,
                'response_time': time.time() - start_time,
                'status_code': response.status_code,
                'content_length': len(response.content)
            }
        else:
            error_msg = f"HTTP {response.status_code}"
            
    except requests.exceptions.RequestException as e:
        error_msg = str(e)
    except Exception as e:
        error_msg = f"Unexpected error: {e}"
    
    if not success:
        results[test_id] = {
            'success': False,
            'error': error_msg,
            'response_time': time.time() - start_time
        }

def test_websocket_connection(test_id, results):
    """Test a WebSocket connection through the relay"""
    start_time = time.time()
    success = False
    error_msg = None
    
    try:
        # Create a raw socket connection and attempt WebSocket upgrade
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(10)
        sock.connect((RELAY_HOST, RELAY_PORT))
        
        # Send WebSocket upgrade request
        upgrade_request = (
            f"GET / HTTP/1.1\r\n"
            f"Host: {RELAY_HOST}:{RELAY_PORT}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"\r\n"
        ).encode()
        
        sock.sendall(upgrade_request)
        
        # Read response
        response = sock.recv(1024).decode()
        
        if "101 Switching Protocols" in response:
            success = True
            results[test_id] = {
                'success': True,
                'response_time': time.time() - start_time,
                'upgrade_successful': True
            }
        else:
            error_msg = "WebSocket upgrade failed"
            
        sock.close()
        
    except socket.timeout:
        error_msg = "Connection timeout"
    except Exception as e:
        error_msg = f"Connection error: {e}"
    
    if not success:
        results[test_id] = {
            'success': False,
            'error': error_msg,
            'response_time': time.time() - start_time
        }

def test_connection_persistence(test_id, results):
    """Test connection persistence and data transfer"""
    start_time = time.time()
    success = False
    error_msg = None
    bytes_transferred = 0
    
    try:
        # Create persistent connection
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(10)
        sock.connect((RELAY_HOST, RELAY_PORT))
        
        # Send HTTP request
        request = (
            f"GET / HTTP/1.1\r\n"
            f"Host: {RELAY_HOST}:{RELAY_PORT}\r\n"
            f"Connection: keep-alive\r\n"
            f"\r\n"
        ).encode()
        
        sock.sendall(request)
        bytes_transferred += len(request)
        
        # Read response
        response = b""
        while True:
            chunk = sock.recv(1024)
            if not chunk:
                break
            response += chunk
            bytes_transferred += len(chunk)
            
            # Check if we have a complete HTTP response
            if b"\r\n\r\n" in response:
                # Look for Content-Length or end of chunked response
                if b"Content-Length:" in response:
                    # Parse content length and read that many bytes
                    headers, body = response.split(b"\r\n\r\n", 1)
                    for line in headers.split(b"\r\n"):
                        if line.lower().startswith(b"content-length:"):
                            content_length = int(line.split(b":")[1].strip())
                            while len(body) < content_length:
                                chunk = sock.recv(min(1024, content_length - len(body)))
                                if not chunk:
                                    break
                                body += chunk
                                bytes_transferred += len(chunk)
                            break
                break
        
        sock.close()
        
        if b"200 OK" in response or b"HTTP/1.1 200" in response:
            success = True
            results[test_id] = {
                'success': True,
                'response_time': time.time() - start_time,
                'bytes_transferred': bytes_transferred,
                'response_size': len(response)
            }
        else:
            error_msg = "Invalid HTTP response"
            
    except Exception as e:
        error_msg = f"Connection error: {e}"
    
    if not success:
        results[test_id] = {
            'success': False,
            'error': error_msg,
            'response_time': time.time() - start_time,
            'bytes_transferred': bytes_transferred
        }

def main():
    print("🔧 Relay System Test")
    print(f"Target: {RELAY_HOST}:{RELAY_PORT}")
    print(f"Duration: {TEST_DURATION}s")
    print(f"Concurrent connections: {CONCURRENT_CONNECTIONS}")
    print("-" * 50)
    
    # Test results storage
    results = {}
    
    # Test 1: Basic HTTP connectivity
    print("📡 Testing basic HTTP connectivity...")
    threads = []
    for i in range(CONCURRENT_CONNECTIONS):
        thread = threading.Thread(
            target=test_http_connection,
            args=(f"http_{i}", results)
        )
        threads.append(thread)
        thread.start()
    
    for thread in threads:
        thread.join()
    
    http_tests = [r for k, r in results.items() if k.startswith("http_")]
    http_success_rate = sum(1 for r in http_tests if r['success']) / len(http_tests) * 100
    avg_response_time = sum(r['response_time'] for r in http_tests if r['success']) / max(1, sum(1 for r in http_tests if r['success']))
    
    print(f"✅ HTTP Tests: {http_success_rate:.1f}% success rate, avg {avg_response_time:.3f}s response time")
    
    # Test 2: WebSocket connectivity
    print("🔌 Testing WebSocket connectivity...")
    threads = []
    for i in range(min(3, CONCURRENT_CONNECTIONS)):  # Fewer WebSocket tests
        thread = threading.Thread(
            target=test_websocket_connection,
            args=(f"ws_{i}", results)
        )
        threads.append(thread)
        thread.start()
    
    for thread in threads:
        thread.join()
    
    ws_tests = [r for k, r in results.items() if k.startswith("ws_")]
    if ws_tests:
        ws_success_rate = sum(1 for r in ws_tests if r['success']) / len(ws_tests) * 100
        ws_avg_response_time = sum(r['response_time'] for r in ws_tests if r['success']) / max(1, sum(1 for r in ws_tests if r['success']))
        print(f"🔌 WebSocket Tests: {ws_success_rate:.1f}% success rate, avg {ws_avg_response_time:.3f}s response time")
    
    # Test 3: Connection persistence
    print("🔄 Testing connection persistence...")
    threads = []
    for i in range(min(2, CONCURRENT_CONNECTIONS)):  # Fewer persistence tests
        thread = threading.Thread(
            target=test_connection_persistence,
            args=(f"persist_{i}", results)
        )
        threads.append(thread)
        thread.start()
    
    for thread in threads:
        thread.join()
    
    persist_tests = [r for k, r in results.items() if k.startswith("persist_")]
    if persist_tests:
        persist_success_rate = sum(1 for r in persist_tests if r['success']) / len(persist_tests) * 100
        persist_avg_bytes = sum(r.get('bytes_transferred', 0) for r in persist_tests if r['success']) / max(1, sum(1 for r in persist_tests if r['success']))
        print(f"🔄 Persistence Tests: {persist_success_rate:.1f}% success rate, avg {persist_avg_bytes:.0f} bytes transferred")
    
    # Summary
    print("-" * 50)
    total_tests = len(results)
    total_success = sum(1 for r in results.values() if r['success'])
    overall_success_rate = total_success / total_tests * 100 if total_tests > 0 else 0
    
    print(f"📊 Overall Results:")
    print(f"   Total tests: {total_tests}")
    print(f"   Successful: {total_success}")
    print(f"   Success rate: {overall_success_rate:.1f}%")
    
    # Show failures
    failures = [(k, r) for k, r in results.items() if not r['success']]
    if failures:
        print(f"\n❌ Failures ({len(failures)}):")
        for test_name, result in failures:
            print(f"   {test_name}: {result.get('error', 'Unknown error')}")
    
    # Detailed results (optional)
    if len(results) <= 10:  # Only show details for small test runs
        print(f"\n📋 Detailed Results:")
        for test_name, result in sorted(results.items()):
            status = "✅" if result['success'] else "❌"
            time_str = f"{result['response_time']:.3f}s"
            if result['success']:
                extra_info = ""
                if 'bytes_transferred' in result:
                    extra_info += f", {result['bytes_transferred']} bytes"
                if 'status_code' in result:
                    extra_info += f", HTTP {result['status_code']}"
                print(f"   {status} {test_name}: {time_str}{extra_info}")
            else:
                print(f"   {status} {test_name}: {time_str}, {result.get('error', 'Unknown error')}")
    
    return 0 if overall_success_rate >= 80 else 1

if __name__ == "__main__":
    exit(main())
