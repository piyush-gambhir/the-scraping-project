import asyncio
import os
from concurrent.futures import ThreadPoolExecutor

from pytubefix import YouTube
from pytubefix.exceptions import VideoUnavailable
import yt_dlp
from app.models.response import ScriptResponseModel, ErrorResponse
from utils.logger import setup_logger

logger = setup_logger(__name__)

# One thread: pytubefix caches the player script in module globals, and two videos
# with the same title are written to the same file.
_pytube_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pytube")


async def download_youtube_video_pytube(
    url: str, output_path: str = "./tmp/youtube/videos"
) -> ScriptResponseModel:
    """Downloads a YouTube video using pytubefix, off the event loop."""
    return await asyncio.get_running_loop().run_in_executor(
        _pytube_executor, _download_youtube_video_pytube, url, output_path
    )


def _download_youtube_video_pytube(url: str, output_path: str) -> ScriptResponseModel:
    """Downloads a YouTube video using pytubefix."""
    try:
        os.makedirs(output_path, exist_ok=True)
        yt = YouTube(url)

        if not yt.streams:
            logger.error("No streams available for this video.")
            return ScriptResponseModel(
                success=False,
                error=ErrorResponse(
                    message="No streams available for this video.",
                    type="VALIDATION_ERROR",
                    code="NO_STREAMS_AVAILABLE",
                    param="url",
                ),
            )

        stream = (
            yt.streams.filter(progressive=True, file_extension="mp4")
            .order_by("resolution")
            .desc()
            .first()
        )
        if not stream:
            logger.warning(
                "No progressive streams available, falling back to adaptive."
            )
            stream = (
                yt.streams.filter(file_extension="mp4", adaptive=True)
                .order_by("resolution")
                .desc()
                .first()
            )

        if not stream:
            logger.error("No suitable stream found for download.")
            return ScriptResponseModel(
                success=False,
                error=ErrorResponse(
                    message="No suitable stream found for download.",
                    type="VALIDATION_ERROR",
                    code="NO_SUITABLE_STREAM",
                    param="url",
                ),
            )

        logger.info("Downloading: %s", yt.title)
        file_path = stream.download(output_path=output_path)
        logger.info("Download complete! Saved to: %s", file_path)

        return ScriptResponseModel(
            success=True,
            message="Video downloaded successfully",
            data={
                "title": yt.title,
                "file_path": file_path,
                "resolution": stream.resolution,
            },
        )

    except VideoUnavailable:
        logger.error("The video is unavailable")
        return ScriptResponseModel(
            success=False,
            error=ErrorResponse(
                message="The video is unavailable",
                type="VALIDATION_ERROR",
                code="VIDEO_UNAVAILABLE",
                param="url",
            ),
        )

    except Exception as e:
        logger.error("An error occurred: %s", e)
        return ScriptResponseModel(
            success=False,
            error=ErrorResponse(
                message=f"An error occurred: {str(e)}",
                type="INTERNAL_SERVER_ERROR",
                code="UNHANDLED_ERROR",
            ),
        )


def download_youtube_video_ytdlp(
    url: str, output_path: str = "./tmp/youtube/videos"
) -> ScriptResponseModel:
    """Downloads a YouTube video using yt-dlp."""
    try:
        os.makedirs(output_path, exist_ok=True)
        ydl_opts = {
            "format": "bestvideo+bestaudio/best",
            "outtmpl": f"{output_path}/%(title)s.mkv",
            "merge_output_format": "mkv",
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info_dict = ydl.extract_info(url, download=True)
            title = info_dict.get("title", "Unknown Title")
            file_path = ydl.prepare_filename(info_dict)
            logger.info("Downloaded video: %s", title)

        return ScriptResponseModel(
            success=True,
            message="Video downloaded successfully",
            data={
                "title": title,
                "file_path": file_path,
                "resolution": info_dict.get("format_note", "Unknown"),
            },
        )

    except Exception as e:
        logger.error("An error occurred with yt-dlp: %s", e)
        return ScriptResponseModel(
            success=False,
            error=ErrorResponse(
                message=f"An error occurred with yt-dlp: {str(e)}",
                type="INTERNAL_SERVER_ERROR",
                code="UNHANDLED_ERROR",
            ),
        )
