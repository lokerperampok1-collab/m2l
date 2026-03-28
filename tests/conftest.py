import asyncio

import pytest_asyncio


@pytest_asyncio.fixture(autouse=True)
async def settle_async_teardown():
    yield
    await asyncio.sleep(0.05)
