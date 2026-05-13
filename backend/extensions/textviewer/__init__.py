"""Text Viewer extension — renders plain text and source code files in the browser."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from auth import UserCtx, require_auth
from database import get_db
from extensions import Extension, ExtensionRegistry
from paths import safe_path
from permissions import Perm, require, resolve_space

router = APIRouter(
    prefix="/api/ext/textviewer",
    tags=["ext:textviewer"],
    dependencies=[Depends(require_auth)],
)


@router.get("/content/{path:path}", response_class=PlainTextResponse)
async def get_content(
    path: str,
    share_id: int | None = None,
    user: UserCtx = Depends(require_auth),
    db=Depends(get_db),
):
    space = await resolve_space(db, user, share_id)
    await require(db, user=user, space=space, rel_path=path, action=Perm.FILES_READ)

    target = safe_path(path, space.root)
    if not target.is_file():
        raise HTTPException(404, "File not found")
    if target.stat().st_size > 2 * 1024 * 1024:
        raise HTTPException(413, "File too large to preview")
    return target.read_text(errors="replace")


ExtensionRegistry.register(
    Extension(
        name="textviewer",
        version="1.0.0",
        router=router,
        handles=["text/*", "application/json", "application/xml",
                 "application/javascript", "application/x-yaml"],
        ui_component="TextViewer",
    )
)
