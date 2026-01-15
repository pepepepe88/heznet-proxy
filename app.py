"""
Crypto Exchange Proxy Server - COMPLETE VERSION
Handles Bybit V5 and Binance Futures API requests with correct signature generation
"""

import os
import time
import hmac
import hashlib
import json
import requests
import uuid
from urllib.parse import urlencode
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)  # Enable CORS for all routes

# Webshare Proxy Configuration for Binance (Static IP for API whitelisting)
WEBSHARE_PROXY = {
    'http': 'http://vatruips:0dg2aot3stam@64.137.96.74:6641',
    'https': 'http://vatruips:0dg2aot3stam@64.137.96.74:6641'
}

# Helper function to make requests through proxy (for Binance authenticated calls)
def binance_request_get(url, params=None, headers=None, timeout=15, use_proxy=False):
    """Make GET request, optionally through Webshare proxy for Binance"""
    proxies = WEBSHARE_PROXY if use_proxy else None
    return requests.get(url, params=params, headers=headers, timeout=timeout, proxies=proxies)

def binance_request_post(url, data=None, headers=None, timeout=15, use_proxy=False):
    """Make POST request, optionally through Webshare proxy for Binance"""
    proxies = WEBSHARE_PROXY if use_proxy else None
    return requests.post(url, data=data, headers=headers, timeout=timeout, proxies=proxies)


def generate_bybit_v5_signature(timestamp, api_key, params_dict, api_secret):
    """
    Generate HMAC SHA256 signature for Bybit V5 API (POST requests)
    
    Bybit V5 signature format for POST:
    timestamp + api_key + recv_window + JSON_body
    
    Args:
        timestamp: Request timestamp in milliseconds
        api_key: API key
        params_dict: Dictionary of request parameters (will be JSON stringified)
        api_secret: API secret key
        
    Returns:
        HMAC SHA256 signature as hex string
    """
    # For POST requests, the param_str is the JSON stringified parameters
    param_str = json.dumps(params_dict) if params_dict else ''
    
    # Signature payload: timestamp + api_key + recv_window + param_str
    recv_window = '5000'
    payload = f'{timestamp}{api_key}{recv_window}{param_str}'
    
    # Generate HMAC signature
    signature = hmac.new(
        api_secret.encode('utf-8'),
        payload.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    
    return signature


def generate_bybit_v5_get_signature(timestamp, api_key, query_string, api_secret):
    """
    Generate HMAC SHA256 signature for Bybit V5 API (GET requests)
    
    Bybit V5 signature format for GET:
    timestamp + api_key + recv_window + queryString
    
    Args:
        timestamp: Request timestamp in milliseconds
        api_key: API key
        query_string: URL-encoded query string (e.g., "accountType=CONTRACT")
        api_secret: API secret key
        
    Returns:
        HMAC SHA256 signature as hex string
    """
    recv_window = '5000'
    payload = f'{timestamp}{api_key}{recv_window}{query_string}'
    
    # Generate HMAC signature
    signature = hmac.new(
        api_secret.encode('utf-8'),
        payload.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    
    return signature


def generate_binance_signature(query_string, api_secret):
    """
    Generate HMAC SHA256 signature for Binance Futures API
    
    Binance signature format:
    HMAC_SHA256(api_secret, query_string)
    
    Args:
        query_string: URL-encoded query string (e.g., "symbol=BTCUSDT&timestamp=1234567890")
        api_secret: API secret key
        
    Returns:
        HMAC SHA256 signature as hex string
    """
    return hmac.new(
        api_secret.encode('utf-8'),
        query_string.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'ok',
        'service': 'crypto-exchange-proxy',
        'version': '5.0.0',
        'supported_exchanges': ['bybit', 'binance'],
        'binance_actions': [
            'get_exchange_info', 'get_market_data', 'wallet_balance',
            'get_open_positions', 'create_order', 'close_position',
            'set_leverage', 'set_trading_stop', 'cancel_order',
            'get_open_orders', 'get_funding_rate', 'get_open_interest', 'get_closed_pnl'
        ]
    })


@app.route('/bybit', methods=['POST'])
def bybit_proxy():
    """
    Main proxy endpoint for Bybit API requests
    
    Expected request format:
    {
        "action": "get_market_data" | "create_order" | "close_all_positions",
        "api_key": "your_api_key",
        "api_secret": "your_api_secret",
        "is_demo": true | false,
        "params": { ... }
    }
    """
    try:
        data = request.json
        
        if not data:
            return jsonify({
                'success': False,
                'error': 'No JSON data provided'
            }), 400
        
        action = data.get('action')
        api_key = data.get('api_key')
        api_secret = data.get('api_secret')
        
        # CRITICAL FIX: Convert is_demo to boolean explicitly
        # Node.js might send: false/true (boolean), 0/1 (number), or "false"/"true" (string)
        # Python truthiness: 0, False, None, "" are falsy; everything else is truthy
        # So we need explicit conversion to handle all cases correctly
        raw_is_demo = data.get('is_demo', False)
        
        # Convert to boolean: handle bool, int, string
        if isinstance(raw_is_demo, bool):
            is_demo = raw_is_demo
        elif isinstance(raw_is_demo, int):
            is_demo = raw_is_demo != 0  # 0 = False (mainnet), 1 = True (demo)
        elif isinstance(raw_is_demo, str):
            is_demo = raw_is_demo.lower() in ('true', '1', 'yes')
        else:
            is_demo = bool(raw_is_demo)  # Fallback to Python truthiness
        
        params = data.get('params', {})
        
        # DEBUG: Log is_demo value with conversion details
        print(f"[bybit_proxy] 🔍 RAW is_demo: {raw_is_demo} (type: {type(raw_is_demo).__name__})")
        print(f"[bybit_proxy] ✅ CONVERTED is_demo: {is_demo} (type: {type(is_demo).__name__})")
        print(f"[bybit_proxy] 🎯 Will use: {'DEMO API (api-demo.bybit.com)' if is_demo else 'MAINNET API (api.bybit.com)'}")
        print(f"[bybit_proxy] 🔍 Action: {action}")
        
        # Validate required fields
        if not action:
            return jsonify({
                'success': False,
                'error': 'Missing required field: action'
            }), 400
        
        # Determine base URL
        base_url = 'https://api-demo.bybit.com' if is_demo else 'https://api.bybit.com'
        
        # ===== GET INSTRUMENTS (Available Trading Pairs) =====
        if action == 'get_instruments':
            try:
                category = params.get('category', 'linear')
                
                print(f"[get_instruments] Fetching available instruments for category: {category}")
                
                response = requests.get(
                    f'{base_url}/v5/market/instruments-info',
                    params={
                        'category': category,
                        'limit': 1000
                    },
                    timeout=15
                )
                
                instruments_data = response.json()
                
                if instruments_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': instruments_data.get('retMsg', 'Failed to fetch instruments')
                    }), 400
                
                instruments_list = instruments_data.get('result', {}).get('list', [])
                print(f"[get_instruments] Found {len(instruments_list)} instruments")
                
                return jsonify({
                    'success': True,
                    'data': {
                        'list': instruments_list
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET KLINE (Historical Candle Data) =====
        elif action == 'get_kline':
            try:
                symbol = params.get('symbol')
                interval = params.get('interval', '60')
                start = params.get('start')
                limit = params.get('limit', 200)
                category = params.get('category', 'linear')
                
                if not symbol:
                    return jsonify({
                        'success': False,
                        'error': 'Missing required parameter: symbol'
                    }), 400
                
                print(f"[get_kline] Fetching klines for {symbol}, interval={interval}, start={start}, limit={limit}")
                
                kline_params = {
                    'category': category,
                    'symbol': symbol,
                    'interval': interval,
                    'limit': limit
                }
                
                if start:
                    kline_params['start'] = start
                
                response = requests.get(
                    f'{base_url}/v5/market/kline',
                    params=kline_params,
                    timeout=15
                )
                
                kline_data = response.json()
                
                if kline_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': kline_data.get('retMsg', 'Failed to fetch kline data')
                    }), 400
                
                klines = kline_data.get('result', {}).get('list', [])
                print(f"[get_kline] Fetched {len(klines)} candles")
                
                return jsonify({
                    'success': True,
                    'data': {
                        'list': klines
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET MARKET DATA =====
        elif action == 'get_market_data':
            symbol = params.get('symbol')
            
            if not symbol:
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameter: symbol'
                }), 400
            
            try:
                # 1. Get ticker data (current price, volume, high/low 24h)
                ticker_response = requests.get(
                    f'{base_url}/v5/market/tickers',
                    params={
                        'category': 'linear',
                        'symbol': symbol
                    },
                    timeout=10
                )
                ticker_data = ticker_response.json()
                
                if ticker_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': ticker_data.get('retMsg', 'Failed to fetch ticker data')
                    }), 400
                
                if not ticker_data.get('result', {}).get('list'):
                    return jsonify({
                        'success': False,
                        'error': f'No ticker data found for symbol: {symbol}'
                    }), 404
                
                ticker = ticker_data['result']['list'][0]
                
                # 2. Get kline data (historical price data)
                # Support dynamic interval from request, default to 60 (1h)
                # Bybit intervals: 1, 3, 5, 15, 30, 60, 120, 240, 360, 720, D, W, M
                interval = params.get('interval', '60')
                # Calculate appropriate limit based on interval for ~50 candles
                interval_limits = {
                    '1': 50,      # 1 minute - last 50 minutes
                    '5': 50,      # 5 minutes - last ~4 hours
                    '60': 50,     # 1 hour - last ~2 days
                    '240': 50,    # 4 hours - last ~8 days
                    'D': 50,      # Daily - last ~2 months
                }
                limit = interval_limits.get(interval, 50)
                
                kline_response = requests.get(
                    f'{base_url}/v5/market/kline',
                    params={
                        'category': 'linear',
                        'symbol': symbol,
                        'interval': interval,
                        'limit': limit
                    },
                    timeout=10
                )
                kline_data = kline_response.json()
                
                if kline_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': kline_data.get('retMsg', 'Failed to fetch kline data')
                    }), 400
                
                klines = kline_data.get('result', {}).get('list', [])
                
                # Extract price history (close prices from klines)
                # Bybit returns klines in descending order (newest first), so reverse them
                price_history = [float(k[4]) for k in reversed(klines)] if klines else []
                
                # Calculate 24h price change percentage
                last_price = float(ticker['lastPrice'])
                price_24h_ago = price_history[0] if price_history else last_price
                change_24h = ((last_price - price_24h_ago) / price_24h_ago) * 100 if price_24h_ago > 0 else 0
                
                return jsonify({
                    'success': True,
                    'data': {
                        'price': last_price,
                        'change24h': round(change_24h, 2),
                        'volume24h': float(ticker['volume24h']),
                        'high24h': float(ticker['highPrice24h']),
                        'low24h': float(ticker['lowPrice24h']),
                        'priceHistory': price_history
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== CREATE ORDER =====
        elif action == 'create_order':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for create_order'
                }), 400
            
            symbol = params.get('symbol')
            side = params.get('side')
            order_type = params.get('type', 'Market')
            qty = params.get('qty')
            price = params.get('price')
            take_profit = params.get('takeProfit')
            stop_loss = params.get('stopLoss')
            
            if not all([symbol, side, qty]):
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameters: symbol, side, qty'
                }), 400
            
            try:
                timestamp = str(int(time.time() * 1000))
                
                # Build order parameters (for JSON body)
                # positionIdx: 0 = One-Way Mode, 1 = Hedge Mode Buy (LONG), 2 = Hedge Mode Sell (SHORT)
                position_idx = 1 if side == 'Buy' else 2  # Hedge Mode
                
                # Generate unique orderLinkId to allow multiple positions with same positionIdx
                order_link_id = f"order_{int(time.time() * 1000)}_{str(uuid.uuid4())[:8]}"
                
                order_body = {
                    'category': 'linear',
                    'symbol': symbol,
                    'side': side,
                    'orderType': order_type,
                    'qty': str(qty),
                    'positionIdx': position_idx,
                    'orderLinkId': order_link_id,
                }
                
                if price:
                    order_body['price'] = str(price)
                if take_profit:
                    order_body['takeProfit'] = str(take_profit)
                if stop_loss:
                    order_body['stopLoss'] = str(stop_loss)
                
                # Generate signature for V5 API
                signature = generate_bybit_v5_signature(timestamp, api_key, order_body, api_secret)
                
                # Make request to Bybit
                response = requests.post(
                    f'{base_url}/v5/order/create',
                    json=order_body,
                    headers={
                        'X-BAPI-API-KEY': api_key,
                        'X-BAPI-TIMESTAMP': timestamp,
                        'X-BAPI-SIGN': signature,
                        'X-BAPI-RECV-WINDOW': '5000',
                        'Content-Type': 'application/json'
                    },
                    timeout=10
                )
                
                result = response.json()
                
                if result.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': result.get('retMsg', 'Order creation failed'),
                        'debug': {
                            'timestamp': timestamp,
                            'body': order_body
                        }
                    }), 400
                
                return jsonify({
                    'success': True,
                    'data': result.get('result', {})
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== CLOSE ALL POSITIONS =====
        elif action == 'close_all_positions':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for close_all_positions'
                }), 400
            
            symbol = params.get('symbol')
            
            if not symbol:
                return jsonify({
                    'success': False,
                    'error': 'symbol is required'
                }), 400
            
            try:
                # Bybit V5 Close All Positions endpoint
                base_url = 'https://api-demo.bybit.com' if is_demo else 'https://api.bybit.com'
                url = f'{base_url}/v5/position/close-pnl'
                
                timestamp = str(int(time.time() * 1000))
                
                # Request body for closing all positions
                body_params = {
                    'category': 'linear',  # USDT Perpetual
                    'symbol': symbol.replace('/', '')  # Remove slash (e.g., BTC/USDT -> BTCUSDT)
                }
                
                # Generate signature
                signature = generate_bybit_v5_signature(
                    timestamp,
                    api_key,
                    body_params,
                    api_secret
                )
                
                headers = {
                    'X-BAPI-API-KEY': api_key,
                    'X-BAPI-SIGN': signature,
                    'X-BAPI-TIMESTAMP': timestamp,
                    'X-BAPI-RECV-WINDOW': '5000',
                    'Content-Type': 'application/json'
                }
                
                print(f"[close_all_positions] Closing all positions for {symbol}")
                print(f"[close_all_positions] URL: {url}")
                print(f"[close_all_positions] Body: {json.dumps(body_params)}")
                
                response = requests.post(
                    url,
                    headers=headers,
                    json=body_params,
                    timeout=10
                )
                
                close_data = response.json()
                print(f"[close_all_positions] Response: {json.dumps(close_data)}")
                
                if close_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': close_data.get('retMsg', 'Failed to close all positions')
                    }), 400
                
                return jsonify({
                    'success': True,
                    'data': close_data.get('result', {})
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET OPEN POSITIONS =====
        elif action == 'get_open_positions' or action == 'get_positions':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for get_open_positions'
                }), 400
            
            symbol = params.get('symbol')  # Optional - if not provided, returns all positions
            
            try:
                # Bybit V5 Position List endpoint
                base_url = 'https://api-demo.bybit.com' if is_demo else 'https://api.bybit.com'
                url = f'{base_url}/v5/position/list'
                
                timestamp = str(int(time.time() * 1000))
                
                # Build query string for GET request (URL-encoded format)
                query_string = 'category=linear'
                if symbol:
                    query_string += f'&symbol={symbol.replace("/", "")}'
                
                # Generate signature for GET request (uses query string, not JSON)
                signature = generate_bybit_v5_get_signature(
                    timestamp,
                    api_key,
                    query_string,
                    api_secret
                )
                
                headers = {
                    'X-BAPI-API-KEY': api_key,
                    'X-BAPI-SIGN': signature,
                    'X-BAPI-TIMESTAMP': timestamp,
                    'X-BAPI-RECV-WINDOW': '5000'
                }
                
                # Build final URL with query params
                final_url = f'{url}?{query_string}'
                
                print(f"[get_open_positions] Fetching positions for {symbol if symbol else 'all symbols'}")
                print(f"[get_open_positions] URL: {final_url}")
                
                response = requests.get(
                    final_url,
                    headers=headers,
                    timeout=10
                )
                
                positions_data = response.json()
                print(f"[get_open_positions] Response: {json.dumps(positions_data)}")
                
                if positions_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': positions_data.get('retMsg', 'Failed to fetch positions')
                    }), 400
                
                # Filter out positions with size = 0 (no active position)
                all_positions = positions_data.get('result', {}).get('list', [])
                active_positions = [p for p in all_positions if float(p.get('size', 0)) != 0]
                
                return jsonify({
                    'success': True,
                    'data': {
                        'positions': active_positions
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== WALLET BALANCE =====
        elif action == 'wallet_balance' or action == 'get_wallet_balance':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for wallet_balance'
                }), 400
            
            try:
                # Bybit V5 Wallet Balance endpoint
                base_url = 'https://api-demo.bybit.com' if is_demo else 'https://api.bybit.com'
                url = f'{base_url}/v5/account/wallet-balance'
                
                timestamp = str(int(time.time() * 1000))
                
                # Query string for GET request (URL-encoded format)
                # Try UNIFIED first (new Bybit accounts), fallback to CONTRACT for older accounts
                query_string = 'accountType=UNIFIED'
                
                # Generate signature for GET request (uses query string, not JSON)
                signature = generate_bybit_v5_get_signature(
                    timestamp,
                    api_key,
                    query_string,
                    api_secret
                )
                
                headers = {
                    'X-BAPI-API-KEY': api_key,
                    'X-BAPI-SIGN': signature,
                    'X-BAPI-TIMESTAMP': timestamp,
                    'X-BAPI-RECV-WINDOW': '5000'
                }
                
                # Make GET request with accountType in query string
                response = requests.get(
                    f'{url}?{query_string}',
                    headers=headers,
                    timeout=10
                )
                
                wallet_data = response.json()
                
                if wallet_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': wallet_data.get('retMsg', 'Failed to fetch wallet balance')
                    }), 400
                
                # Extract USDT balance from result
                wallet_list = wallet_data.get('result', {}).get('list', [])
                usdt_balance = 0
                
                if wallet_list:
                    coins = wallet_list[0].get('coin', [])
                    for coin_data in coins:
                        if coin_data.get('coin') == 'USDT':
                            # Use walletBalance (total balance)
                            usdt_balance = float(coin_data.get('walletBalance', 0))
                            break
                
                return jsonify({
                    'success': True,
                    'data': {
                        'balance': usdt_balance
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== CLOSE POSITION =====
        elif action == 'close_position':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for close_position'
                }), 400
            
            symbol = params.get('symbol')
            side = params.get('side')  # 'Buy' or 'Sell' (position side)
            qty = params.get('qty')  # Quantity to close
            order_type = params.get('orderType', 'Market')  # 'Market' or 'Limit' (default: Market)
            limit_price = params.get('limitPrice')  # Required if orderType is 'Limit'
            
            if not symbol or not side or not qty:
                return jsonify({
                    'success': False,
                    'error': 'symbol, side, and qty are required'
                }), 400
            
            # Validate limit order has price
            if order_type == 'Limit' and not limit_price:
                return jsonify({
                    'success': False,
                    'error': 'limitPrice is required for Limit orders'
                }), 400
            
            try:
                # Bybit V5 Create Order endpoint (with reduceOnly=True to close position)
                base_url = 'https://api-demo.bybit.com' if is_demo else 'https://api.bybit.com'
                url = f'{base_url}/v5/order/create'
                
                timestamp = str(int(time.time() * 1000))
                
                # Node.js already sends the correct close side (long→Sell, short→Buy)
                # So we use it directly without inverting
                
                # Get positionIdx from params (CRITICAL for Hedge Mode)
                position_idx = params.get('positionIdx', 0)  # Default to 0 (One-Way Mode) if not provided
                
                # Request body for closing position
                body_params = {
                    'category': 'linear',  # USDT Perpetual
                    'symbol': symbol.replace('/', ''),  # Remove slash
                    'side': side,  # Use side directly (already correct from Node.js)
                    'orderType': order_type,  # 'Market' or 'Limit'
                    'qty': str(qty),
                    'positionIdx': position_idx,  # CRITICAL: Must match position mode
                    'reduceOnly': True  # Important: this ensures we're closing, not opening
                }
                
                # Add price for Limit orders
                if order_type == 'Limit' and limit_price:
                    body_params['price'] = str(limit_price)
                    body_params['timeInForce'] = 'GTC'  # Good Till Cancelled
                
                # Generate signature
                signature = generate_bybit_v5_signature(
                    timestamp,
                    api_key,
                    body_params,
                    api_secret
                )
                
                headers = {
                    'X-BAPI-API-KEY': api_key,
                    'X-BAPI-SIGN': signature,
                    'X-BAPI-TIMESTAMP': timestamp,
                    'X-BAPI-RECV-WINDOW': '5000',
                    'Content-Type': 'application/json'
                }
                
                print(f"[close_position] Closing {qty} {symbol} ({side} position)")
                print(f"[close_position] URL: {url}")
                print(f"[close_position] Body: {json.dumps(body_params)}")
                
                response = requests.post(
                    url,
                    headers=headers,
                    json=body_params,
                    timeout=10
                )
                
                close_data = response.json()
                print(f"[close_position] Response: {json.dumps(close_data)}")
                
                if close_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': close_data.get('retMsg', 'Failed to close position')
                    }), 400
                
                return jsonify({
                    'success': True,
                    'data': close_data.get('result', {})
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== SET LEVERAGE =====
        elif action == 'set_leverage':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for set_leverage'
                }), 400
            
            symbol = params.get('symbol')
            buy_leverage = params.get('buyLeverage')
            sell_leverage = params.get('sellLeverage')
            
            if not symbol or not buy_leverage or not sell_leverage:
                return jsonify({
                    'success': False,
                    'error': 'symbol and leverage are required'
                }), 400
            
            try:
                # Bybit V5 Set Leverage endpoint
                # Use demo URL if is_demo is True
                base_url = 'https://api-demo.bybit.com' if is_demo else 'https://api.bybit.com'
                url = f'{base_url}/v5/position/set-leverage'
                
                timestamp = str(int(time.time() * 1000))
                
                # Request body for setting leverage
                body_params = {
                    'category': 'linear',  # USDT Perpetual
                    'symbol': symbol.replace('/', ''),  # Remove slash (e.g., BTC/USDT -> BTCUSDT)
                    'buyLeverage': str(buy_leverage),
                    'sellLeverage': str(sell_leverage)
                }
                
                # Generate signature
                signature = generate_bybit_v5_signature(
                    timestamp,
                    api_key,
                    body_params,
                    api_secret
                )
                
                headers = {
                    'X-BAPI-API-KEY': api_key,
                    'X-BAPI-SIGN': signature,
                    'X-BAPI-TIMESTAMP': timestamp,
                    'X-BAPI-RECV-WINDOW': '5000',
                    'Content-Type': 'application/json'
                }
                
                print(f"[set_leverage] Setting leverage {buy_leverage}x for {symbol}")
                print(f"[set_leverage] URL: {url}")
                print(f"[set_leverage] Body: {json.dumps(body_params)}")
                
                response = requests.post(
                    url,
                    headers=headers,
                    json=body_params,
                    timeout=10
                )
                
                leverage_data = response.json()
                print(f"[set_leverage] Response: {json.dumps(leverage_data)}")
                
                if leverage_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': leverage_data.get('retMsg', 'Failed to set leverage')
                    }), 400
                
                return jsonify({
                    'success': True,
                    'data': leverage_data.get('result', {})
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== SET TRADING STOP (TP/SL) =====
        elif action == 'set_trading_stop':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for set_trading_stop'
                }), 400
            
            symbol = params.get('symbol')
            take_profit = params.get('takeProfit')
            stop_loss = params.get('stopLoss')
            position_idx = params.get('positionIdx', 0)
            tp_order_type = params.get('tpOrderType', 'Market')  # Market or Limit
            sl_order_type = params.get('slOrderType', 'Market')  # Market or Limit
            tp_limit_price = params.get('tpLimitPrice')
            sl_limit_price = params.get('slLimitPrice')
            
            if not symbol:
                return jsonify({
                    'success': False,
                    'error': 'symbol is required'
                }), 400
            
            if not take_profit and not stop_loss:
                return jsonify({
                    'success': False,
                    'error': 'At least one of takeProfit or stopLoss is required'
                }), 400
            
            try:
                # Bybit V5 Set Trading Stop endpoint
                base_url = 'https://api-demo.bybit.com' if is_demo else 'https://api.bybit.com'
                url = f'{base_url}/v5/position/trading-stop'
                
                timestamp = str(int(time.time() * 1000))
                
                # Request body for setting TP/SL
                body_params = {
                    'category': 'linear',
                    'symbol': symbol.replace('/', ''),
                    'positionIdx': position_idx,
                    'tpslMode': 'Full'  # Required when using slOrderType/tpOrderType
                }
                
                if take_profit:
                    body_params['takeProfit'] = str(take_profit)
                    body_params['tpOrderType'] = tp_order_type
                    if tp_order_type == 'Limit' and tp_limit_price:
                        body_params['tpLimitPrice'] = str(tp_limit_price)
                if stop_loss:
                    body_params['stopLoss'] = str(stop_loss)
                    body_params['slOrderType'] = sl_order_type
                    if sl_order_type == 'Limit' and sl_limit_price:
                        body_params['slLimitPrice'] = str(sl_limit_price)
                
                # Generate signature
                signature = generate_bybit_v5_signature(
                    timestamp,
                    api_key,
                    body_params,
                    api_secret
                )
                
                headers = {
                    'X-BAPI-API-KEY': api_key,
                    'X-BAPI-SIGN': signature,
                    'X-BAPI-TIMESTAMP': timestamp,
                    'X-BAPI-RECV-WINDOW': '5000',
                    'Content-Type': 'application/json'
                }
                
                print(f"[set_trading_stop] Setting TP/SL for {symbol}")
                print(f"[set_trading_stop] URL: {url}")
                print(f"[set_trading_stop] Body: {json.dumps(body_params)}")
                
                response = requests.post(
                    url,
                    headers=headers,
                    json=body_params,
                    timeout=10
                )
                
                result_data = response.json()
                print(f"[set_trading_stop] Response: {json.dumps(result_data)}")
                
                if result_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': result_data.get('retMsg', 'Failed to set trading stop')
                    }), 400
                
                return jsonify({
                    'success': True,
                    'data': result_data.get('result', {})
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET CLOSED PNL (Trade History) =====
        elif action == 'get_closed_pnl':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for get_closed_pnl'
                }), 400
            
            symbol = params.get('symbol')  # Optional - filter by symbol
            start_time = params.get('startTime')  # Optional - start timestamp (ms)
            end_time = params.get('endTime')  # Optional - end timestamp (ms)
            limit = params.get('limit', 100)  # Default 100, max 200
            
            try:
                # Bybit V5 Closed PnL endpoint
                url = f'{base_url}/v5/position/closed-pnl'
                
                timestamp = str(int(time.time() * 1000))
                
                # Build query string for GET request
                query_parts = [f'category=linear']
                if symbol:
                    query_parts.append(f'symbol={symbol.replace("/", "")}')
                if start_time:
                    query_parts.append(f'startTime={start_time}')
                if end_time:
                    query_parts.append(f'endTime={end_time}')
                query_parts.append(f'limit={min(int(limit), 200)}')  # Max 200 per request
                
                query_string = '&'.join(query_parts)
                
                # Generate signature for GET request
                signature = generate_bybit_v5_get_signature(
                    timestamp,
                    api_key,
                    query_string,
                    api_secret
                )
                
                headers = {
                    'X-BAPI-API-KEY': api_key,
                    'X-BAPI-SIGN': signature,
                    'X-BAPI-TIMESTAMP': timestamp,
                    'X-BAPI-RECV-WINDOW': '5000'
                }
                
                final_url = f'{url}?{query_string}'
                
                print(f"[get_closed_pnl] Fetching closed PnL for {symbol if symbol else 'all symbols'}")
                print(f"[get_closed_pnl] URL: {final_url}")
                
                response = requests.get(
                    final_url,
                    headers=headers,
                    timeout=15
                )
                
                pnl_data = response.json()
                print(f"[get_closed_pnl] Response: retCode={pnl_data.get('retCode')}, items={len(pnl_data.get('result', {}).get('list', []))}")
                
                if pnl_data.get('retCode') != 0:
                    return jsonify({
                        'success': False,
                        'error': pnl_data.get('retMsg', 'Failed to fetch closed PnL')
                    }), 400
                
                trades_list = pnl_data.get('result', {}).get('list', [])
                next_cursor = pnl_data.get('result', {}).get('nextPageCursor', '')
                
                return jsonify({
                    'success': True,
                    'data': {
                        'list': trades_list,
                        'nextPageCursor': next_cursor
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== UNKNOWN ACTION =====
        else:
            return jsonify({
                'success': False,
                'error': f'Unknown action: {action}'
            }), 400
            
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Internal server error: {str(e)}'
        }), 500



@app.route('/binance', methods=['POST'])
def binance_proxy():
    """
    Proxy endpoint for Binance Futures API requests
    
    Expected request format:
    {
        "action": "get_market_data" | "wallet_balance" | "get_open_positions" | "create_order" | "close_position" | "set_leverage",
        "api_key": "your_api_key",
        "api_secret": "your_api_secret",
        "is_demo": true | false,
        "params": { ... }
    }
    """
    try:
        data = request.json
        
        if not data:
            return jsonify({
                'success': False,
                'error': 'No JSON data provided'
            }), 400
        
        action = data.get('action')
        api_key = data.get('api_key')
        api_secret = data.get('api_secret')
        is_demo = data.get('is_demo', False)
        params = data.get('params', {})
        
        if not action:
            return jsonify({
                'success': False,
                'error': 'Missing required field: action'
            }), 400
        
        # Get market type from params (futures or spot)
        market_type = params.get('market_type', 'futures')
        
        # Determine base URL based on market type
        # Futures: fapi.binance.com, Spot: api.binance.com
        if market_type == 'spot':
            base_url = 'https://demo-api.binance.com/api' if is_demo else 'https://api.binance.com/api'
            print(f"[binance_proxy] Using SPOT API: {base_url}")
        else:
            # Demo uses demo-fapi.binance.com (NOT testnet which has synthetic data)
            base_url = 'https://demo-fapi.binance.com/fapi' if is_demo else 'https://fapi.binance.com/fapi'
            print(f"[binance_proxy] Using FUTURES API: {base_url}")
        
        # ===== GET EXCHANGE INFO (available trading pairs) =====
        if action == 'get_exchange_info':
            market_type = params.get('market_type', 'spot')
            
            try:
                # Determine API endpoint based on market type
                if market_type == 'spot':
                    exchange_info_url = 'https://api.binance.com/api/v3/exchangeInfo'
                elif market_type == 'futures' or market_type == 'usdt_m':
                    exchange_info_url = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
                elif market_type == 'coin_m':
                    exchange_info_url = 'https://dapi.binance.com/dapi/v1/exchangeInfo'
                else:
                    exchange_info_url = 'https://api.binance.com/api/v3/exchangeInfo'
                
                print(f"[binance_proxy] get_exchange_info: market_type={market_type}, url={exchange_info_url}")
                
                response = requests.get(exchange_info_url, timeout=15)
                
                if response.status_code == 200:
                    data = response.json()
                    return jsonify({
                        'success': True,
                        'data': data
                    })
                else:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error: {response.status_code} - {response.text}'
                    }), response.status_code
                    
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET MARKET DATA =====
        elif action == 'get_market_data':
            symbol = params.get('symbol')
            interval = params.get('interval', '1h')  # Default 1h interval
            limit = params.get('limit', 100)  # Default 100 candles
            market_type = params.get('market_type', 'futures')  # futures or spot
            
            if not symbol:
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameter: symbol'
                }), 400
            
            try:
                clean_symbol = symbol.replace('/', '')
                
                # Determine API endpoints based on market type
                if market_type == 'spot':
                    # Spot API endpoints
                    ticker_url = 'https://api.binance.com/api/v3/ticker/24hr'
                    klines_url = 'https://api.binance.com/api/v3/klines'
                else:
                    # Futures API endpoints (default)
                    # Demo uses demo-fapi.binance.com (NOT testnet which has synthetic data)
                    futures_base = 'https://demo-fapi.binance.com' if is_demo else 'https://fapi.binance.com'
                    ticker_url = f'{futures_base}/fapi/v1/ticker/24hr'
                    klines_url = f'{futures_base}/fapi/v1/klines'
                
                print(f"[binance_proxy] get_market_data: symbol={clean_symbol}, interval={interval}, limit={limit}, market_type={market_type}")
                print(f"[binance_proxy] ticker_url: {ticker_url}")
                print(f"[binance_proxy] klines_url: {klines_url}")
                
                # 1. Get 24hr ticker data (current price, volume, high/low 24h)
                ticker_response = requests.get(
                    ticker_url,
                    params={'symbol': clean_symbol},
                    timeout=10
                )
                
                if ticker_response.status_code != 200:
                    error_text = ticker_response.text
                    return jsonify({
                        'success': False,
                        'error': f'Binance ticker API error ({ticker_response.status_code}): {error_text}'
                    }), ticker_response.status_code
                
                ticker = ticker_response.json()
                
                # 2. Get klines (candlestick) data for technical analysis
                klines_response = requests.get(
                    klines_url,
                    params={
                        'symbol': clean_symbol,
                        'interval': interval,
                        'limit': limit
                    },
                    timeout=10
                )
                
                price_history = []
                if klines_response.status_code == 200:
                    klines = klines_response.json()
                    # Binance klines format: [openTime, open, high, low, close, volume, closeTime, ...]
                    # Extract close prices for technical analysis (index 4 is close price)
                    price_history = [float(k[4]) for k in klines] if klines else []
                    print(f"[binance_proxy] Fetched {len(price_history)} klines for {clean_symbol}")
                else:
                    print(f"[binance_proxy] Warning: Failed to fetch klines: {klines_response.text}")
                
                return jsonify({
                    'success': True,
                    'data': {
                        'symbol': ticker['symbol'],
                        'price': float(ticker['lastPrice']),
                        'change24h': float(ticker['priceChangePercent']),
                        'volume24h': float(ticker['volume']),
                        'high24h': float(ticker['highPrice']),
                        'low24h': float(ticker['lowPrice']),
                        'priceHistory': price_history
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== WALLET BALANCE =====
        elif action == 'wallet_balance':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for wallet_balance'
                }), 400
            
            try:
                timestamp = int(time.time() * 1000)
                
                # Build query string for signature
                query_params = {
                    'timestamp': timestamp,
                    'recvWindow': 5000
                }
                query_string = urlencode(query_params)
                
                # Generate signature
                signature = generate_binance_signature(query_string, api_secret)
                
                # Add signature to query string
                final_query = f'{query_string}&signature={signature}'
                
                # Make request (use proxy for authenticated Binance calls)
                response = binance_request_get(
                    f'{base_url}/v3/balance?{final_query}',
                    headers={
                        'X-MBX-APIKEY': api_key
                    },
                    timeout=10,
                    use_proxy=True
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                balances = response.json()
                
                # Calculate total portfolio value in USD
                total_balance_usd = 0.0
                stablecoins = ['USDT', 'USDC', 'BUSD', 'DAI', 'TUSD', 'USDP', 'FDUSD']
                
                # First pass: add stablecoins directly (1:1 USD value)
                non_stable_assets = []
                for balance_item in balances:
                    asset = balance_item.get('asset', '')
                    balance = float(balance_item.get('balance', 0)) + float(balance_item.get('crossWalletBalance', 0))
                    
                    if balance <= 0:
                        continue
                    
                    if asset in stablecoins:
                        total_balance_usd += balance
                        print(f"[binance_proxy] {asset}: {balance} (stablecoin, 1:1 USD)")
                    else:
                        non_stable_assets.append({'asset': asset, 'balance': balance})
                
                # Second pass: convert non-stablecoins to USD using current prices
                for item in non_stable_assets:
                    asset = item['asset']
                    balance = item['balance']
                    
                    try:
                        # Try ASSET/USDT pair first
                        price_response = requests.get(
                            f'{base_url}/v1/ticker/price?symbol={asset}USDT',
                            timeout=5
                        )
                        
                        if price_response.status_code == 200:
                            price_data = price_response.json()
                            price = float(price_data.get('price', 0))
                            usd_value = balance * price
                            total_balance_usd += usd_value
                            print(f"[binance_proxy] {asset}: {balance} x ${price:.4f} = ${usd_value:.2f}")
                        else:
                            # If no USDT pair, try BUSD
                            price_response = requests.get(
                                f'{base_url}/v1/ticker/price?symbol={asset}BUSD',
                                timeout=5
                            )
                            if price_response.status_code == 200:
                                price_data = price_response.json()
                                price = float(price_data.get('price', 0))
                                usd_value = balance * price
                                total_balance_usd += usd_value
                                print(f"[binance_proxy] {asset}: {balance} x ${price:.4f} = ${usd_value:.2f} (via BUSD)")
                            else:
                                print(f"[binance_proxy] {asset}: {balance} - no USD pair found, skipping")
                    except Exception as e:
                        print(f"[binance_proxy] {asset}: error getting price - {str(e)}")
                
                print(f"[binance_proxy] Total wallet balance: ${total_balance_usd:.2f}")
                
                return jsonify({
                    'success': True,
                    'data': {
                        'balance': round(total_balance_usd, 2)
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET OPEN POSITIONS =====
        elif action == 'get_open_positions':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for get_open_positions'
                }), 400
            
            symbol = params.get('symbol')  # Optional
            
            try:
                timestamp = int(time.time() * 1000)
                
                # Build query params
                query_params = {
                    'timestamp': timestamp,
                    'recvWindow': 5000
                }
                
                if symbol:
                    query_params['symbol'] = symbol.replace('/', '')
                
                query_string = urlencode(query_params)
                signature = generate_binance_signature(query_string, api_secret)
                final_query = f'{query_string}&signature={signature}'
                
                # Make request to positionRisk endpoint (use proxy for authenticated calls)
                response = binance_request_get(
                    f'{base_url}/v3/positionRisk?{final_query}',
                    headers={
                        'X-MBX-APIKEY': api_key
                    },
                    timeout=10,
                    use_proxy=True
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                all_positions = response.json()
                
                # Filter only positions with positionAmt != 0
                active_positions = [
                    p for p in all_positions 
                    if float(p.get('positionAmt', 0)) != 0
                ]
                
                return jsonify({
                    'success': True,
                    'data': {
                        'positions': active_positions
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== CREATE ORDER =====
        elif action == 'create_order':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for create_order'
                }), 400
            
            symbol = params.get('symbol')
            side = params.get('side')  # BUY or SELL
            order_type = params.get('type', 'MARKET')
            qty = params.get('qty')
            price = params.get('price')
            position_side = params.get('positionSide', 'BOTH')  # BOTH, LONG, or SHORT (Futures only)
            
            if not all([symbol, side, qty]):
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameters: symbol, side, qty'
                }), 400
            
            try:
                timestamp = int(time.time() * 1000)
                clean_symbol = symbol.replace('/', '')
                
                # Build order parameters - different for Spot vs Futures
                if market_type == 'spot':
                    # SPOT order parameters (simpler, no positionSide)
                    order_params = {
                        'symbol': clean_symbol,
                        'side': side.upper(),
                        'type': order_type.upper(),
                        'quantity': str(qty),
                        'timestamp': timestamp,
                        'recvWindow': 5000
                    }
                    order_endpoint = f'{base_url}/v3/order'
                    print(f"[binance_proxy] SPOT order: {clean_symbol} {side} {qty}")
                else:
                    # FUTURES order parameters (includes positionSide)
                    order_params = {
                        'symbol': clean_symbol,
                        'side': side.upper(),
                        'type': order_type.upper(),
                        'quantity': str(qty),
                        'positionSide': position_side.upper(),
                        'timestamp': timestamp,
                        'recvWindow': 5000
                    }
                    order_endpoint = f'{base_url}/v1/order'
                    print(f"[binance_proxy] FUTURES order: {clean_symbol} {side} {qty}")
                
                # Add price for LIMIT orders
                if order_type.upper() == 'LIMIT' and price:
                    order_params['price'] = str(price)
                    order_params['timeInForce'] = 'GTC'
                
                # Generate signature
                query_string = urlencode(order_params)
                signature = generate_binance_signature(query_string, api_secret)
                
                # Add signature to params
                order_params['signature'] = signature
                
                print(f"[binance_proxy] Order endpoint: {order_endpoint}")
                
                # Make POST request
                response = binance_request_post(
                    order_endpoint,
                    headers={
                        'X-MBX-APIKEY': api_key,
                        'Content-Type': 'application/x-www-form-urlencoded'
                    },
                    data=urlencode(order_params),
                    timeout=10,
                    use_proxy=True
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                result = response.json()
                
                return jsonify({
                    'success': True,
                    'data': result
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== CLOSE POSITION =====
        elif action == 'close_position':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for close_position'
                }), 400
            
            symbol = params.get('symbol')
            side = params.get('side')  # BUY or SELL (opposite of position)
            qty = params.get('qty')
            position_side = params.get('positionSide', 'BOTH')
            
            if not all([symbol, side, qty]):
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameters: symbol, side, qty'
                }), 400
            
            try:
                timestamp = int(time.time() * 1000)
                
                # Build close order parameters (MARKET order with reduceOnly)
                close_params = {
                    'symbol': symbol.replace('/', ''),
                    'side': side.upper(),
                    'type': 'MARKET',
                    'quantity': str(qty),
                    'positionSide': position_side.upper(),
                    'reduceOnly': 'true',  # CRITICAL: This makes it a close order
                    'timestamp': timestamp,
                    'recvWindow': 5000
                }
                
                # Generate signature
                query_string = urlencode(close_params)
                signature = generate_binance_signature(query_string, api_secret)
                close_params['signature'] = signature
                
                # Make POST request
                response = binance_request_post(
                    f'{base_url}/v1/order',
                    headers={
                        'X-MBX-APIKEY': api_key,
                        'Content-Type': 'application/x-www-form-urlencoded'
                    },
                    data=urlencode(close_params),
                    timeout=10,
                    use_proxy=True
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                result = response.json()
                
                return jsonify({
                    'success': True,
                    'data': result
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== SET LEVERAGE =====
        elif action == 'set_leverage':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for set_leverage'
                }), 400
            
            symbol = params.get('symbol')
            leverage = params.get('leverage')
            
            if not symbol or not leverage:
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameters: symbol, leverage'
                }), 400
            
            try:
                timestamp = int(time.time() * 1000)
                
                # Build leverage parameters
                leverage_params = {
                    'symbol': symbol.replace('/', ''),
                    'leverage': int(leverage),
                    'timestamp': timestamp,
                    'recvWindow': 5000
                }
                
                # Generate signature
                query_string = urlencode(leverage_params)
                signature = generate_binance_signature(query_string, api_secret)
                leverage_params['signature'] = signature
                
                # Make POST request
                response = binance_request_post(
                    f'{base_url}/v1/leverage',
                    headers={
                        'X-MBX-APIKEY': api_key,
                        'Content-Type': 'application/x-www-form-urlencoded'
                    },
                    data=urlencode(leverage_params),
                    timeout=10,
                    use_proxy=True
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                result = response.json()
                
                return jsonify({
                    'success': True,
                    'data': result
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== SET TRADING STOP (TP/SL) =====
        elif action == 'set_trading_stop':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for set_trading_stop'
                }), 400
            
            symbol = params.get('symbol')
            take_profit = params.get('takeProfit')
            stop_loss = params.get('stopLoss')
            
            if not symbol:
                return jsonify({
                    'success': False,
                    'error': 'symbol is required'
                }), 400
            
            if not take_profit and not stop_loss:
                return jsonify({
                    'success': False,
                    'error': 'At least one of takeProfit or stopLoss is required'
                }), 400
            
            try:
                # Binance doesn't support modifying TP/SL on open positions directly
                # We need to cancel existing orders and create new TP/SL orders
                # Demo uses demo-fapi.binance.com (NOT testnet which has synthetic data)
                base_url = 'https://demo-fapi.binance.com/fapi' if is_demo else 'https://fapi.binance.com/fapi'
                
                # Step 1: Cancel all existing TP/SL orders for this symbol
                timestamp = int(time.time() * 1000)
                cancel_params = {
                    'symbol': symbol.replace('/', ''),
                    'timestamp': timestamp
                }
                
                query_string = urlencode(cancel_params)
                signature = generate_binance_signature(query_string, api_secret)
                cancel_params['signature'] = signature
                
                # Cancel all open orders (including TP/SL)
                requests.delete(
                    f'{base_url}/v1/allOpenOrders',
                    headers={'X-MBX-APIKEY': api_key},
                    params=cancel_params,
                    timeout=10
                )
                
                # Step 2: Get current position to determine side
                timestamp = int(time.time() * 1000)
                position_params: dict[str, str | int] = {
                    'timestamp': timestamp
                }
                
                query_string = urlencode(position_params)
                signature = generate_binance_signature(query_string, api_secret)
                position_params['signature'] = signature
                
                position_response = binance_request_get(
                    f'{base_url}/v2/positionRisk',
                    headers={'X-MBX-APIKEY': api_key},
                    params=position_params,
                    timeout=10,
                    use_proxy=True
                )
                
                positions = position_response.json()
                current_position = None
                
                for pos in positions:
                    if pos['symbol'] == symbol.replace('/', '') and float(pos['positionAmt']) != 0:
                        current_position = pos
                        break
                
                if not current_position:
                    return jsonify({
                        'success': False,
                        'error': 'No open position found for this symbol'
                    }), 400
                
                position_amt = float(current_position['positionAmt'])
                
                # Step 3: Create new TP/SL orders
                results = []
                
                if take_profit:
                    timestamp = int(time.time() * 1000)
                    tp_params = {
                        'symbol': symbol.replace('/', ''),
                        'side': 'SELL' if position_amt > 0 else 'BUY',
                        'type': 'TAKE_PROFIT_MARKET',
                        'stopPrice': str(take_profit),
                        'closePosition': 'true',
                        'timestamp': timestamp
                    }
                    
                    query_string = urlencode(tp_params)
                    signature = generate_binance_signature(query_string, api_secret)
                    tp_params['signature'] = signature
                    
                    tp_response = binance_request_post(
                        f'{base_url}/v1/order',
                        headers={'X-MBX-APIKEY': api_key},
                        data=urlencode(tp_params),
                        timeout=10,
                        use_proxy=True
                    )
                    
                    results.append({'takeProfit': tp_response.json()})
                
                if stop_loss:
                    timestamp = int(time.time() * 1000)
                    sl_params = {
                        'symbol': symbol.replace('/', ''),
                        'side': 'SELL' if position_amt > 0 else 'BUY',
                        'type': 'STOP_MARKET',
                        'stopPrice': str(stop_loss),
                        'closePosition': 'true',
                        'timestamp': timestamp
                    }
                    
                    query_string = urlencode(sl_params)
                    signature = generate_binance_signature(query_string, api_secret)
                    sl_params['signature'] = signature
                    
                    sl_response = binance_request_post(
                        f'{base_url}/v1/order',
                        headers={'X-MBX-APIKEY': api_key},
                        data=urlencode(sl_params),
                        timeout=10,
                        use_proxy=True
                    )
                    
                    results.append({'stopLoss': sl_response.json()})
                
                return jsonify({
                    'success': True,
                    'data': results
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== CANCEL ORDER =====
        elif action == 'cancel_order':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for cancel_order'
                }), 400
            
            symbol = params.get('symbol')
            order_id = params.get('orderId')
            
            if not symbol or not order_id:
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameters: symbol, orderId'
                }), 400
            
            try:
                timestamp = int(time.time() * 1000)
                
                cancel_params = {
                    'symbol': symbol.replace('/', ''),
                    'orderId': order_id,
                    'timestamp': timestamp,
                    'recvWindow': 5000
                }
                
                query_string = urlencode(cancel_params)
                signature = generate_binance_signature(query_string, api_secret)
                cancel_params['signature'] = signature
                
                print(f"[binance_proxy] Cancelling order {order_id} for {symbol}")
                
                response = requests.delete(
                    f'{base_url}/v1/order',
                    headers={'X-MBX-APIKEY': api_key},
                    params=cancel_params,
                    timeout=10
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                result = response.json()
                print(f"[binance_proxy] Order {order_id} cancelled successfully")
                
                return jsonify({
                    'success': True,
                    'data': result
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET OPEN ORDERS =====
        elif action == 'get_open_orders':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for get_open_orders'
                }), 400
            
            symbol = params.get('symbol')
            
            try:
                timestamp = int(time.time() * 1000)
                
                query_params = {
                    'timestamp': timestamp,
                    'recvWindow': 5000
                }
                
                if symbol:
                    query_params['symbol'] = symbol.replace('/', '')
                
                query_string = urlencode(query_params)
                signature = generate_binance_signature(query_string, api_secret)
                
                print(f"[binance_proxy] Getting open orders for {symbol if symbol else 'all symbols'}")
                
                response = binance_request_get(
                    f'{base_url}/v1/openOrders?{query_string}&signature={signature}',
                    headers={'X-MBX-APIKEY': api_key},
                    timeout=10,
                    use_proxy=True
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                orders = response.json()
                print(f"[binance_proxy] Found {len(orders)} open orders")
                
                return jsonify({
                    'success': True,
                    'data': {
                        'orders': orders
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET FUNDING RATE =====
        elif action == 'get_funding_rate':
            symbol = params.get('symbol')
            
            if not symbol:
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameter: symbol'
                }), 400
            
            try:
                clean_symbol = symbol.replace('/', '')
                
                # Use public endpoint (no auth required)
                futures_base = 'https://demo-fapi.binance.com' if is_demo else 'https://fapi.binance.com'
                
                print(f"[binance_proxy] Getting funding rate for {clean_symbol}")
                
                response = requests.get(
                    f'{futures_base}/fapi/v1/fundingRate',
                    params={
                        'symbol': clean_symbol,
                        'limit': 1
                    },
                    timeout=10
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                data = response.json()
                
                if data and len(data) > 0:
                    funding_rate = float(data[0].get('fundingRate', 0))
                    print(f"[binance_proxy] Funding rate for {clean_symbol}: {funding_rate}")
                    
                    return jsonify({
                        'success': True,
                        'data': {
                            'fundingRate': funding_rate,
                            'symbol': clean_symbol,
                            'fundingTime': data[0].get('fundingTime')
                        }
                    })
                else:
                    return jsonify({
                        'success': False,
                        'error': f'No funding rate data found for {clean_symbol}'
                    }), 404
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET OPEN INTEREST =====
        elif action == 'get_open_interest':
            symbol = params.get('symbol')
            
            if not symbol:
                return jsonify({
                    'success': False,
                    'error': 'Missing required parameter: symbol'
                }), 400
            
            try:
                clean_symbol = symbol.replace('/', '')
                
                # Use public endpoint (no auth required)
                futures_base = 'https://demo-fapi.binance.com' if is_demo else 'https://fapi.binance.com'
                
                print(f"[binance_proxy] Getting open interest for {clean_symbol}")
                
                response = requests.get(
                    f'{futures_base}/fapi/v1/openInterest',
                    params={'symbol': clean_symbol},
                    timeout=10
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                data = response.json()
                open_interest = float(data.get('openInterest', 0))
                
                print(f"[binance_proxy] Open interest for {clean_symbol}: {open_interest}")
                
                return jsonify({
                    'success': True,
                    'data': {
                        'openInterest': open_interest,
                        'symbol': clean_symbol,
                        'time': data.get('time')
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== GET CLOSED PNL =====
        elif action == 'get_closed_pnl':
            if not api_key or not api_secret:
                return jsonify({
                    'success': False,
                    'error': 'API key and secret required for get_closed_pnl'
                }), 400
            
            symbol = params.get('symbol')
            start_time = params.get('startTime')
            end_time = params.get('endTime')
            limit = params.get('limit', 100)
            
            try:
                timestamp = int(time.time() * 1000)
                
                query_params = {
                    'timestamp': timestamp,
                    'recvWindow': 5000,
                    'limit': min(int(limit), 1000)
                }
                
                if symbol:
                    query_params['symbol'] = symbol.replace('/', '')
                if start_time:
                    query_params['startTime'] = start_time
                if end_time:
                    query_params['endTime'] = end_time
                
                query_string = urlencode(query_params)
                signature = generate_binance_signature(query_string, api_secret)
                
                print(f"[binance_proxy] Getting closed PnL for {symbol if symbol else 'all symbols'}")
                
                # Use userTrades endpoint for trade history
                response = binance_request_get(
                    f'{base_url}/v1/userTrades?{query_string}&signature={signature}',
                    headers={'X-MBX-APIKEY': api_key},
                    timeout=15,
                    use_proxy=True
                )
                
                if response.status_code != 200:
                    return jsonify({
                        'success': False,
                        'error': f'Binance API error ({response.status_code}): {response.text}'
                    }), response.status_code
                
                trades = response.json()
                print(f"[binance_proxy] Found {len(trades)} closed trades")
                
                return jsonify({
                    'success': True,
                    'data': {
                        'trades': trades
                    }
                })
                
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'error': f'Network error: {str(e)}'
                }), 500
        
        # ===== UNKNOWN ACTION =====
        else:
            return jsonify({
                'success': False,
                'error': f'Unknown action: {action}'
            }), 400
            
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f'Internal server error: {str(e)}'
        }), 500



if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
