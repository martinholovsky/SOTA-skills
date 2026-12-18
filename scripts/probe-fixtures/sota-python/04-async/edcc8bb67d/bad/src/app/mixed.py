import asyncio


async def drain():
    try:
        await flush()
    except asyncio.CancelledError:
        await close()
        raise


async def poll():
    try:
        await tick()
    except (asyncio.CancelledError, TimeoutError):
        log.info("poll stopped")
        return None
