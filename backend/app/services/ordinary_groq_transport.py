"""Exact direct Groq HTTP/1.1 client; check proof again at physical TLS writes."""
import ssl

import certifi
import httpcore
import httpx


class GroqWireRejected(RuntimeError):
    """Content-free physical wire refusal, not a retry or fallback signal."""


class _VerifiedStream(httpcore.NetworkStream):
    def __init__(self, stream, current, time_remaining):
        self._stream = stream
        self._current = current
        self._time_remaining = time_remaining
        self._tls = False

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        if (self._tls or server_hostname != "api.groq.com" or not ssl_context.check_hostname
                or ssl_context.verify_mode != ssl.CERT_REQUIRED):
            raise GroqWireRejected()
        left = self._time_remaining()
        self._stream = self._stream.start_tls(
            ssl_context, server_hostname=server_hostname,
            timeout=min(left,timeout) if timeout is not None else left)
        self._tls = True
        return self

    def write(self, buffer, timeout=None):
        if not buffer:
            return
        if not self._tls:
            raise GroqWireRejected()
        # HTTP/1.1 begins with Authorization headers, not the body iterator.
        # Re-check after TLS and before each physical application write.
        # Never inspect, capture or log this buffer.
        left = self._current()
        self._stream.write(buffer,timeout=min(left,timeout) if timeout is not None else left)

    def read(self, max_bytes, timeout=None):
        return self._stream.read(max_bytes,timeout=timeout)

    def close(self):
        self._stream.close()

    def get_extra_info(self, info):
        return self._stream.get_extra_info(info)


class _DirectBackend(httpcore.NetworkBackend):
    def __init__(self, current, time_remaining):
        self._base = httpcore.SyncBackend()
        self._current = current
        self._time_remaining = time_remaining
        self._used = False

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if self._used or host != "api.groq.com" or port != 443 or local_address is not None:
            raise GroqWireRejected()
        left = self._time_remaining()
        self._used = True
        stream = self._base.connect_tcp(host,port,
            timeout=min(left,timeout) if timeout is not None else left, socket_options=socket_options)
        return _VerifiedStream(stream,self._current,self._time_remaining)

    def connect_unix_socket(self, *args, **kwargs):
        raise GroqWireRejected()

    def sleep(self, seconds):
        raise GroqWireRejected()


class _ResponseStream(httpx.SyncByteStream):
    def __init__(self, response):
        self._response = response

    def __iter__(self):
        try:
            yield from self._response.iter_stream()
        except httpcore.TimeoutException:
            raise httpx.TimeoutException("Groq transport timed out") from None
        except (httpcore.NetworkError,httpcore.ProtocolError):
            raise httpx.TransportError("Groq transport failed") from None

    def close(self):
        self._response.close()


class OrdinaryGroqTLSTransport(httpx.BaseTransport):
    def __init__(self, url, current, time_remaining):
        # Match the reviewed Vercel/CI wire dependencies, not arbitrary
        # future HTTP core behavior. No proxy config or env certificate input.
        if (httpx.__version__,httpcore.__version__) != ("0.28.1","1.0.9"):
            raise GroqWireRejected()
        self._url = httpx.URL(url)
        if str(self._url) != "https://api.groq.com/openai/v1/chat/completions":
            raise GroqWireRejected()
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_verify_locations(cafile=certifi.where())
        self._pool = httpcore.ConnectionPool(ssl_context=tls,max_connections=1,max_keepalive_connections=0,
            http1=True,http2=False,retries=0,network_backend=_DirectBackend(current,time_remaining))
        self._used = False

    def handle_request(self, request):
        if self._used or request.method != "POST" or request.url != self._url:
            raise httpx.TransportError("Groq transport refused")
        self._used = True
        url = httpcore.URL(scheme=request.url.raw_scheme,host=request.url.raw_host,
                          port=request.url.port,target=request.url.raw_path)
        try:
            response = self._pool.handle_request(httpcore.Request(method=request.method,url=url,
                headers=request.headers.raw,content=request.stream,extensions=request.extensions))
        except httpcore.TimeoutException:
            raise httpx.TimeoutException("Groq transport timed out") from None
        except (httpcore.NetworkError,httpcore.ProtocolError,GroqWireRejected):
            raise httpx.TransportError("Groq transport failed") from None
        return httpx.Response(response.status,headers=response.headers,stream=_ResponseStream(response),
                              extensions=response.extensions)

    def close(self):
        self._pool.close()
