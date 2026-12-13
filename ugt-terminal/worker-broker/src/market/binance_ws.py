import json
import asyncio
import os
import time
import redis.asyncio as redis
from binance.websocket.spot.websocket_stream import SpotWebsocketStreamClient
import structlog

logger = structlog.get_logger()

class BinanceWS:
    def __init__(self, symbols: list):
        self.symbols = [s.lower() for s in symbols]
        self.redis = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"))
        # Client and loop are created in start(): the client connects as soon as it is built,
        # and its callbacks run on a separate thread that needs the main event loop.
        self.client = None
        self.loop = None

    def on_message(self, _, message):
        try:
            msg = json.loads(message)
            # Combined streams wrap each event as {"stream": "<symbol>@<type>", "data": {...}}
            stream = msg.get("stream", "")
            data = msg.get("data")
            if not stream or data is None:
                return  # subscription acks and other control messages

            if "@aggTrade" in stream:
                asyncio.run_coroutine_threadsafe(self.process_trade(data), self.loop)
            elif "@depth" in stream:
                asyncio.run_coroutine_threadsafe(self.process_depth(data, stream.split('@')[0]), self.loop)
        except Exception as e:
            logger.error("binance_ws_msg_error", error=str(e))

    async def process_trade(self, data):
        tick = {
            "time": time.time() * 1000,
            "venue": "binance",
            "symbol": data['s'],
            "price": float(data['p']),
            "volume": float(data['q']),
            "side": "buy" if not data['m'] else "sell"
        }
        await self.redis.xadd("stream:prices", {"channel": "prices", "data": json.dumps(tick)}, maxlen=10000)

    async def process_depth(self, data, symbol):
        snapshot = {
            "time": time.time() * 1000,
            "venue": "binance",
            "symbol": symbol.upper(),
            "bids": data['bids'][:5],
            "asks": data['asks'][:5]
        }
        await self.redis.xadd("stream:prices", {"channel": "book", "data": json.dumps(snapshot)}, maxlen=1000)

    async def start(self):
        logger.info("binance_ws_starting", symbols=self.symbols)
        self.loop = asyncio.get_running_loop()
        self.client = SpotWebsocketStreamClient(on_message=self.on_message, is_combined=True)
        for s in self.symbols:
            self.client.agg_trade(symbol=s)
            self.client.partial_book_depth(symbol=s, level=20, speed=100)
        
        while True:
            await asyncio.sleep(1)
