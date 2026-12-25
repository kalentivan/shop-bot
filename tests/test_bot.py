import asyncio
from unittest.mock import AsyncMock

from bot import greet


def test_greet():
    message = AsyncMock()
    asyncio.run(greet(message))
    message.answer.assert_awaited_once()
