import json
import asyncio
import os
import time
import redis.asyncio as redis
from binance.websocket.spot.websocket_stream import SpotWebsocketStreamClient
import structlog

logger = structlog.get_logger()

STALE_AFTER_SECONDS = 60
SUBSCRIBE_INTERVAL_SECONDS = 0.3

class BinanceWS:
    def __init__(self, symbols: list):
        self.symbols = [s.lower() for s in symbols]
        self.redis = redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"))
        # Client and loop are created in start(): the client connects as soon as it is built,
        # and its callbacks run on a separate thread that needs the main event loop.
        self.client = None
        self.loop = None
        self.last_message = 0.0

    def on_message(self, _, message):
        self.last_message = time.time()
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

    def _connect(self):
        # Blocking: opens the websocket and subscribes. Run it in a thread so a slow
        # or failing connect never blocks the event loop (and the /health endpoint).
        client = SpotWebsocketStreamClient(on_message=self.on_message, is_combined=True)
        for s in self.symbols:
            # Binance closes connections that send more than 5 messages per second:
            # pace the SUBSCRIBE requests (2 per symbol).
            client.agg_trade(symbol=s)
            time.sleep(SUBSCRIBE_INTERVAL_SECONDS)
            client.partial_book_depth(symbol=s, level=20, speed=100)
            time.sleep(SUBSCRIBE_INTERVAL_SECONDS)
        return client

    def _stop_client(self):
        if self.client is not None:
            try:
                self.client.stop()
            except Exception as e:
                logger.warning("binance_ws_stop_error", error=str(e))
            self.client = None

    async def start(self):
        logger.info("binance_ws_starting", symbols=self.symbols)
        self.loop = asyncio.get_running_loop()
        backoff = 5
        while True:
            try:
                self.last_message = time.time()
                self.client = await asyncio.to_thread(self._connect)
                logger.info("binance_ws_connected", symbols=self.symbols)
                backoff = 5
                # Depth updates arrive every 100 ms: a minute of silence means the stream is dead.
                while time.time() - self.last_message < STALE_AFTER_SECONDS:
                    await asyncio.sleep(5)
                logger.warning("binance_ws_stale", silent_for=round(time.time() - self.last_message))
            except Exception as e:
                logger.error("binance_ws_connect_failed", error=str(e), retry_in=backoff)
            await asyncio.to_thread(self._stop_client)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 300)
