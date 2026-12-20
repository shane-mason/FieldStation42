from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional
import os
import logging
import mimetypes
from urllib.parse import quote
from fs42.station_manager import StationManager
from fs42.nfo_agent import NFOAgent
from .tmdb_helper import get_tmdb_helper
from .player import connected_command_queue, send_web_key

router = APIRouter(prefix="/ppv", tags=["ppv"])

class NFOData(BaseModel):
    title: str
    info: str
    description: str

class PPVContent(BaseModel):
    filename: str
    video_path: str
    nfo: Optional[NFOData] = None
    has_nfo: bool
    has_image: bool
    image_url: Optional[str] = None

class PPVCategory(BaseModel):
    """A subfolder of content_dir"""
    name: str
    content_count: int

class PPVContentListResponse(BaseModel):
    channel_number: int
    network_name: str
    content_dir: str
    content_count: int
    contents: List[PPVContent]
    categories: List[PPVCategory] = []

class ErrorResponse(BaseModel):
    success: bool = False
    error: str
    details: Optional[str] = None

class PlayFileRequest(BaseModel):
    file_path: str

class PlayFileResponse(BaseModel):
    success: bool
    message: str

VIDEO_EXTENSIONS = {'.mp4', '.avi', '.mkv', '.mov', '.wmv', '.flv', '.webm', '.m4v'}
IMAGE_EXTENSIONS = ['.jpg', '.jpeg', '.png']


def _is_video(filename):
    return os.path.splitext(filename)[1].lower() in VIDEO_EXTENSIONS


def _station_content_dir(channel_number):
    station = StationManager().station_by_channel(channel_number)
    if station is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Channel {channel_number} not found"
        )
    content_dir = station.get("content_dir")
    if not content_dir:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Channel {channel_number} does not have a content_dir configured"
        )
    return station, content_dir


def _resolve_category(content_dir, category):
    if not category or category in (".", "..") or "/" in category or "\\" in category:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
    path = os.path.join(content_dir, category)
    if not os.path.isdir(path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
    return path


def _list_categories(content_dir):
    categories = []
    for name in sorted(os.listdir(content_dir)):
        path = os.path.join(content_dir, name)
        if not os.path.isdir(path):
            continue
        count = sum(1 for f in os.listdir(path) if _is_video(f) and os.path.isfile(os.path.join(path, f)))
        if count:
            categories.append(PPVCategory(name=name, content_count=count))
    return categories


def _scan_videos(dir_path, channel_number, category=None):
    logger = logging.getLogger("PPV_API")
    image_query = f"?category={quote(category)}" if category else ""
    contents = []

    for filename in sorted(os.listdir(dir_path)):
        file_path = os.path.join(dir_path, filename)
        if os.path.isdir(file_path) or not _is_video(filename):
            continue

        base_path, _ = os.path.splitext(file_path)
        base_name, _ = os.path.splitext(filename)

        nfo_data = None
        has_nfo = False
        file_meta = NFOAgent.read_metadata_from_disk(file_path)
        if file_meta:
            fields = NFOAgent.display_fields(file_meta)
            nfo_data = NFOData(
                title=fields["title"],
                info=fields["info"],
                description=fields["description"],
            )
            has_nfo = True

        image_url = None
        has_image = False
        for img_ext in IMAGE_EXTENSIONS:
            if os.path.exists(base_path + img_ext):
                image_url = f"/ppv/image/{channel_number}/{quote(base_name + img_ext)}{image_query}"
                has_image = True
                break

        tmdb_data = None
        if not has_nfo or not has_image:
            tmdb_helper = get_tmdb_helper()
            if tmdb_helper.is_configured():
                tmdb_data = tmdb_helper.search_movie(base_name)

        if not has_nfo:
            if tmdb_data:
                nfo_data = NFOData(
                    title=tmdb_data.get("title", base_name),
                    info=tmdb_data.get("release_date", "")[:4] if tmdb_data.get("release_date") else "",
                    description=tmdb_data.get("overview", "")
                )
                logger.info(f"Using TMDB metadata for {base_name}")
            else:
                nfo_data = NFOData(title=base_name, info="", description="")

        if not has_image and tmdb_data and tmdb_data.get("poster_url"):
            image_url = tmdb_data["poster_url"]
            has_image = True
            logger.info(f"Using TMDB poster for {base_name}")

        contents.append(PPVContent(
            filename=filename,
            video_path=file_path,
            nfo=nfo_data,
            has_nfo=has_nfo,
            has_image=has_image,
            image_url=image_url
        ))

    return contents


@router.get("/{channel_number}", response_model=PPVContentListResponse)
async def get_ppv_content(channel_number: int, variation: Optional[str] = None, category: Optional[str] = None):
    """Top-level videos plus subfolder categories, or one category's videos when category is given."""
    logger = logging.getLogger("PPV_API")
    station, content_dir = _station_content_dir(channel_number)

    if not os.path.exists(content_dir):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Content directory '{content_dir}' not found"
        )

    if not os.path.isdir(content_dir):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Content path '{content_dir}' is not a directory"
        )

    scan_dir = _resolve_category(content_dir, category) if category is not None else content_dir

    try:
        contents = _scan_videos(scan_dir, channel_number, category)
        categories = [] if category is not None else _list_categories(content_dir)
    except Exception as e:
        logger.error(f"Error reading content directory {scan_dir}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read content directory: {str(e)}"
        )

    return PPVContentListResponse(
        channel_number=channel_number,
        network_name=station.get("network_name", "Unknown"),
        content_dir=content_dir,
        content_count=len(contents),
        contents=contents,
        categories=categories,
    )


@router.get("/image/{channel_number}/{filename}")
async def get_ppv_image(channel_number: int, filename: str, category: Optional[str] = None):
    _, content_dir = _station_content_dir(channel_number)

    allowed_extensions = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
    _, ext = os.path.splitext(filename)
    if ext.lower() not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only image files are allowed"
        )

    if '..' in filename or '/' in filename or '\\' in filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename"
        )

    image_dir = _resolve_category(content_dir, category) if category is not None else content_dir
    image_path = os.path.join(image_dir, filename)

    if not os.path.exists(image_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Image '{filename}' not found"
        )

    if not os.path.isfile(image_path):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path is not a file"
        )

    media_type, _ = mimetypes.guess_type(image_path)
    if media_type is None:
        media_type = "application/octet-stream"

    return FileResponse(
        image_path,
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=3600"
        }
    )


@router.post("/{channel_number}/play_file", response_model=PlayFileResponse)
async def play_file(channel_number: int, play_request: PlayFileRequest, request: Request):
    logger = logging.getLogger("PPV_API")

    station_manager = StationManager()
    station = station_manager.station_by_channel(channel_number)

    if station is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Channel {channel_number} not found"
        )

    if not os.path.exists(play_request.file_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"File not found: {play_request.file_path}"
        )

    command_queue = connected_command_queue(request)

    command = {
        "command": "play_file",
        "file_path": play_request.file_path
    }

    try:
        logger.info(f"Sending play command for file: {play_request.file_path}")

        command_queue.put(command)

        logger.info(f"Successfully queued play command for: {play_request.file_path}")

        return PlayFileResponse(
            success=True,
            message=f"Play command sent for: {os.path.basename(play_request.file_path)}"
        )

    except Exception as e:
        logger.error(f"Error sending play command: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send play command: {str(e)}"
        )

@router.post("/{channel_number}/key/{key_name}", deprecated=True)
async def send_key(channel_number: int, key_name: str, request: Request):
    """Deprecated alias for POST /player/web/key/{key_name}."""
    return await send_web_key(key_name, request)
