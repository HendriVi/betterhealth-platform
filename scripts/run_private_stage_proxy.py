"""Owner preview forwarding to the verified local synthetic runtime; never a public hoster.

Cloud terminates owner HTTPS on its configured HTTP portal. This forwarder verifies
TLS to the local Docker test runtime; loopback TLS tests can use opaque passthrough.
No headers, bodies, query strings or identifiers are logged.
"""

import argparse
import asyncio
import ipaddress
import ssl


async def serve(args):
    address = ipaddress.ip_address(args.upstream)
    if (
        not address.is_private
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
    ):
        raise ValueError("An explicitly verified local private runtime address is required")
    if args.passthrough and args.bind != "127.0.0.1":
        raise ValueError("Opaque TLS test forwarding is loopback-only")
    context = ssl.create_default_context(cafile=args.ca)
    slots = asyncio.Semaphore(64)

    async def copy(reader, writer):
        while block := await reader.read(65536):
            writer.write(block)
            await writer.drain()

    async def forward(reader, writer):
        upstream = None
        try:
            async with slots:
                peer_reader, upstream = await asyncio.wait_for(
                    asyncio.open_connection(
                        args.upstream,
                        args.upstream_port,
                        ssl=None if args.passthrough else context,
                        server_hostname=None if args.passthrough else "localhost",
                    ),
                    10,
                )
                tasks = [
                    asyncio.create_task(copy(reader, upstream)),
                    asyncio.create_task(copy(peer_reader, writer)),
                ]
                try:
                    await asyncio.wait(tasks, timeout=120, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        except (OSError, TimeoutError, ssl.SSLError):
            if not args.passthrough and upstream is None:
                payload = b"Synthetic staging runtime unavailable"
                writer.write(
                    b"HTTP/1.1 502 Bad Gateway\r\nContent-Type: text/plain\r\nConnection: close\r\nContent-Length: "
                    + str(len(payload)).encode()
                    + b"\r\n\r\n"
                    + payload
                )
                try:
                    await writer.drain()
                except OSError:
                    pass
        finally:
            for stream in [upstream, writer]:
                if stream:
                    stream.close()
                    try:
                        await stream.wait_closed()
                    except (OSError, ssl.SSLError):
                        pass

    server = await asyncio.start_server(forward, args.bind, args.port)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", required=True)
    parser.add_argument("--upstream-port", type=int, default=3443)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--ca", required=True)
    parser.add_argument("--passthrough", action="store_true")
    asyncio.run(serve(parser.parse_args()))
