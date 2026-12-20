# Pay-Per-View (PPV)

Video-on-demand interface for FieldStation42. Browse movies with the remote's navigation keys, hit confirm to play. Shows a slideshow with posters, titles, and descriptions.

Metadata handling: checks for local NFO files first, falls back to TMDB API if missing. You can manually curate some content and automate the rest. Optimized for CRT displays.

## Setup

Create a station config file like `confs/ppv_movies.json`:

```json
{
  "station_conf": {
    "network_name": "Movie Library",
    "channel_number": 42,
    "network_type": "web",
    "content_dir": "catalog/ppv",
    "web_url": "/static/ppv/ppv.html"
  }
}
```

Drop your movie files in `catalog/ppv/`. Supported: `.mp4`, `.avi`, `.mkv`, `.mov`, `.wmv`, `.flv`, `.webm`, `.m4v`

For TMDB matching, put the year in the filename: `The Matrix (1999).mp4`

### TMDB Setup (optional)

Get a free API key at https://www.themoviedb.org/signup (Settings → API → Request an API Key)

Add it to `confs/main_config.json`:
```json
{
  "tmdb_api_key": "your_api_key_here"
}
```

Without TMDB, you'll need to create NFO files manually.

For testing, you can access at `http://localhost:4242/static/ppv/ppv.html?channel=42`

## Controls

PPV ignores the keyboard directly. Keys arrive through `POST /player/web/key/{PageUp|PageDown|Enter}` (the older `POST /ppv/{channel}/key/{key}` still works), sent by the remote controller (`navigation_up`, `navigation_down`, `confirm` in `fs42/pi/remote_controller.py`) or the web remote's nav pad.

- **navigation_up / navigation_down** (PageUp / PageDown) - Navigate movies
- **confirm** (Enter) - Play selected movie, or open the selected category

## Categories (optional)

Subfolders of `content_dir` become categories, one level deep:

```
catalog/ppv/
  The Matrix (1999).mp4
  Horror/
    Alien (1979).mp4
  Comedy/
    Airplane! (1980).mp4
```

Movies in the top folder work as usual. Paging past either end of them lands on a card for each category; keep paging and you wrap back to the movies. Confirm on a category card to browse its movies. Inside a category, a **Back** card sits where the list wraps around; confirm on it to return to the top level. Posters and NFO files live next to the videos in each subfolder.

Folders with no videos are not listed. Without subfolders, PPV behaves as a flat list. The slideshow timer only cycles movies; it steps through the category cards only when the top folder has no movies of its own.

## Manual Metadata

NFO files are just ascii text files - FS42 will parse them looking for the first 3 lines to be:
1. Title
2. Info line (year, artist, etc)
3. Description

Example `The_Big_City.nfo`:
```
The Big City
Unknown Artist
In this feature, they talk about the big city and what that means.
```

Poster images: same base filename as video (`movie.mp4` → `movie.jpg` or `.png`)

## Metadata Priority

1. Local NFO → use it (skip TMDB)
2. Local image → use it (skip TMDB)
3. No NFO → fetch from TMDB
4. No image → use TMDB poster

Mix and match as needed. TMDB data gets cached in `catalog/.tmdb_cache/`

## URL Parameters

- `channel` (required) - channel number
- `duration` - slideshow duration in ms (default: 10000)
- `variation` - theme: `modern`, `retro`, `terminal`
- `css` - custom CSS file
- `bg` - background image
- `bg_color` - background color
- `music` - path (relative to the project root) to a folder of audio files to use as this channel's background music, e.g. `runtime/ppv_music/my_folder`
- `random_music` - `true` (default) plays the playlist in random order; `false` plays it in the order the files are listed

Example: `?channel=42&duration=15000&variation=retro`

## Background Music

Each PPV channel can have its own playlist by adding `&music=<path>` to its `web_url`, e.g.:

```
/static/ppv/ppv.html?channel=42&music=runtime/ppv_music/my_folder
```

Any audio files (`.mp3`, `.ogg`, `.wav`, `.flac`, `.aac`, `.m4a`, `.opus`) placed in that folder are picked up automatically.

If `music` isn't set, the channel falls back to the shared playlist defined in `fs42/fs42_server/static/ppv/music_playlist.json`:

```json
{
  "music_files": [
    "music/track1.mp3",
    "music/track2.mp3"
  ]
}
```

Loops at 30% volume, stops when you play a video.

## API Endpoints

- `GET /ppv/{channel_number}` - list videos with metadata
- `GET /ppv/image/{channel_number}/{filename}` - serve poster images
- `POST /ppv/{channel_number}/play_file` - send play command to player queue

Example play request:
```json
{
  "file_path": "catalog/ppv/The_Matrix_(1999).mp4"
}
```

## Troubleshooting

**Movies not showing?** Check file extensions, verify `content_dir` path, check server logs.

**TMDB not working?** Verify API key in `confs/main_config.json`, include year in filenames. Rate limit is 40 req/10s.

**Posters not loading?** Check filename matches video, browser console for errors.
