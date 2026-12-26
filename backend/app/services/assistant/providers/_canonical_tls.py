"""Phase 2: exact Cloudflare TLS application-write fence (no proxies/retries)."""
import asyncio
import ssl

import certifi
import httpcore
import httpx


class NoCanonicalWire(Exception):
    """An expired/unproven physical request, never a retry signal."""


class CanonicalWriteFence(httpcore.AsyncNetworkStream):
    def __init__(self, stream, allowed, deadline_alive):
        self._stream = stream
        self._allowed = allowed
        self._deadline_alive = deadline_alive
        self._tls = False

    async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        if (self._tls or server_hostname != "api.cloudflare.com"
                or not ssl_context.check_hostname or ssl_context.verify_mode != ssl.CERT_REQUIRED
                or not self._deadline_alive()):
            raise NoCanonicalWire()
        self._stream = await self._stream.start_tls(
            ssl_context, server_hostname=server_hostname, timeout=timeout,
        )
        self._tls = True
        return self

    async def write(self, buffer, timeout=None):
        # HTTP/1.1 emits Authorization and other headers before the payload.
        # Check the live canonical marker before *each* TLS application write.
        # Never parse, retain or log network bytes from this seam.
        if buffer:
            if (not self._tls or not self._deadline_alive()
                    or await asyncio.to_thread(self._allowed) is not True
                    or not self._deadline_alive()):
                raise NoCanonicalWire()
            await self._stream.write(buffer, timeout=timeout)

    async def read(self, max_bytes, timeout=None):
        return await self._stream.read(max_bytes, timeout=timeout)

    async def aclose(self):
        await self._stream.aclose()

    def get_extra_info(self, info):
        return self._stream.get_extra_info(info)


class _Backend(httpcore.AsyncNetworkBackend):
    def __init__(self, allowed, deadline_alive):
        self._base = httpcore.AnyIOBackend()
        self._allowed, self._deadline_alive = allowed, deadline_alive
        self._used = False

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if (self._used or host != "api.cloudflare.com" or port != 443
                or local_address is not None or not self._deadline_alive()):
            raise NoCanonicalWire()
        self._used = True
        stream = await self._base.connect_tcp(host, port, timeout=timeout, socket_options=socket_options)
        return CanonicalWriteFence(stream, self._allowed, self._deadline_alive)

    async def connect_unix_socket(self, *args, **kwargs):
        raise NoCanonicalWire()

    async def sleep(self, seconds):
        raise NoCanonicalWire()


class _ResponseStream(httpx.AsyncByteStream):
    def __init__(self, stream):
        self._stream = stream

    async def __aiter__(self):
        async for part in self._stream.aiter_stream():
            yield part

    async def aclose(self):
        await self._stream.aclose()


class CanonicalCloudflareTransport(httpx.AsyncBaseTransport):
    def __init__(self, url, allowed, deadline_alive):
        # Preserve the reviewed async provider wire contract across builds.
        if (httpx.__version__, httpcore.__version__) != ("0.28.1", "1.0.9"):
            raise NoCanonicalWire()
        self._url = httpx.URL(url)
        if self._url.scheme != "https" or self._url.host != "api.cloudflare.com":
            raise NoCanonicalWire()
        ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2
        ssl_context.load_verify_locations(cafile=certifi.where())
        self._pool = httpcore.AsyncConnectionPool(ssl_context=ssl_context, max_connections=1,
            max_keepalive_connections=0, http1=True, http2=False, retries=0,
            network_backend=_Backend(allowed, deadline_alive))
        self._used = False

    async def handle_async_request(self, request):
        if self._used or request.method != "POST" or request.url != self._url:
            raise NoCanonicalWire()
        self._used = True
        url = httpcore.URL(scheme=request.url.raw_scheme, host=request.url.raw_host,
                          port=request.url.port, target=request.url.raw_path)
        response = await self._pool.handle_async_request(httpcore.Request(method=request.method,url=url,
            headers=request.headers.raw,content=request.stream,extensions=request.extensions))
        return httpx.Response(response.status,headers=response.headers,stream=_ResponseStream(response),
                              extensions=response.extensions)

    async def aclose(self):
        await self._pool.aclose()
