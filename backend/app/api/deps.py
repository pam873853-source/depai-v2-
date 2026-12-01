from fastapi import Depends, Request

from app.security.auth import current_user


async def get_user(request: Request) -> dict:
    return await current_user(request)


CurrentUser = Depends(get_user)
