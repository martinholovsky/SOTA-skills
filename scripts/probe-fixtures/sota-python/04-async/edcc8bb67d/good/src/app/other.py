import asyncio


async def drain():
    try:
        await flush()
    except asyncio.CancelledError:
        await close()
        raise
