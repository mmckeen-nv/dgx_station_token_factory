"""Only model RPC and the authenticated native dashboard cross this private namespace."""
import asyncio
import sys
from pathlib import Path

def terminal_request(line):
    # The embedded dashboard creates a unique attach token per visit.
    # Use Hermes' native close-on-disconnect behavior for these PTYs.
    prefix = b'GET /api/pty?'
    if line.startswith(prefix):
        query, sep, version = line[len(prefix):].partition(b' ')
        if sep:
            query = b'&'.join(p for p in query.split(b'&') if p.partition(b'=')[0] != b'attach')
            return b'GET /api/pty' + (b'?' + query if query else b'') + sep + version
    return line

async def relay(reader, writer, connect, dashboard=False):
    try:
        other, out = await connect()
        if dashboard:
            out.write(terminal_request(await reader.readline()))
            await out.drain()
        async def copy(source, sink):
            while data := await source.read(65536):
                sink.write(data)
                await sink.drain()
            if sink.can_write_eof():
                sink.write_eof()
        try:
            await asyncio.gather(copy(reader,out),copy(other,writer))
        finally:
            out.close()
    except (ConnectionError,OSError):
        pass
    finally:
        writer.close()

async def main():
    if len(sys.argv)==1:
        path = Path('/state/dashboard.sock')
        path.unlink(missing_ok=True)
        a = await asyncio.start_unix_server(lambda r,w:relay(r,w,lambda:asyncio.open_connection('__DGX_LOOPBACK__',43206)),str(path))
        b = await asyncio.start_server(lambda r,w:relay(r,w,lambda:asyncio.open_unix_connection('/broker/model.sock')),'__DGX_LOOPBACK__',18111)
        await asyncio.gather(a.serve_forever(),b.serve_forever())
    else:
        b = await asyncio.start_server(lambda r,w:relay(r,w,lambda:asyncio.open_unix_connection(sys.argv[1]),dashboard=True),'__DGX_LOOPBACK__',43206)
        await b.serve_forever()

if __name__ == '__main__':
    asyncio.run(main())
