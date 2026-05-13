"""Media Player extension — HTTP streaming for video and audio files."""

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from auth import UserCtx, _decode_token
from database import get_db
from extensions import Extension, ExtensionRegistry
from paths import safe_path
from permissions import Perm, require, resolve_space

router = APIRouter(prefix="/api/ext/mediaplayer", tags=["ext:mediaplayer"])


@router.get("/stream/{path:path}")
async def stream(
    path: str,
    token: str = Query(...),
    share_id: int | None = None,
    db=Depends(get_db),
):
    payload = _decode_token(token, "access")
    user = UserCtx(id=payload["uid"], username=payload["sub"])

    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_READ)

    target = safe_path(path, space.root)
    if not target.is_file():
        raise HTTPException(404, "File not found")

    return FileResponse(target, headers={"Accept-Ranges": "bytes"})


ExtensionRegistry.register(
    Extension(
        name="mediaplayer",
        version="1.0.0",
        router=router,
        handles=["video/*", "audio/*"],
        ui_component="MediaPlayer",
    )
)
