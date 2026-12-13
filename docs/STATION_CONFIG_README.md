# FieldStation42 Station Configuration Reference

This document describes the configuration format for FieldStation42 station/channel configurations.

## Table of Contents
- [Overview](#overview)
- [Required Properties](#required-properties)
- [Network Types](#network-types)
- [Top-Level Properties](#top-level-properties)
- [Day Scheduling](#day-scheduling)
- [Time Slot Configuration](#time-slot-configuration)
- [Advanced Features](#advanced-features)
- [Examples](#examples)

## Overview

Each station is configured via a JSON file in the `confs/` directory. The configuration file must contain a top-level `station_conf` object with the station's settings.

### Minimal Configuration

```json
{
  "station_conf": {
    "network_name": "MyChannel",
    "channel_number": 5
  }
}
```

All other properties have sensible defaults applied by the system.

### Default Values

If not specified, the following defaults are automatically applied:

| Property | Default Value |
|----------|---------------|
| `network_type` | `"standard"` |
| `schedule_increment` | `30` |
| `break_strategy` | `"standard"` |
| `commercial_free` | `false` |
| `clip_shows` | `[]` |
| `break_duration` | `120` |
| `hidden` | `false` |

## Required Properties

Only two properties are **strictly required**:

| Property | Type | Description |
|----------|------|-------------|
| `network_name` | string | Display name of the network/channel |
| `channel_number` | integer | Channel number for tuning |

## Network Types

The `network_type` property determines how the station operates:

| Type | Description | Common Use Case |
|------|-------------|-----------------|
| `standard` | Traditional TV station with scheduled programming | Broadcast channels with hourly schedules |
| `web` | Embeds a web page as the channel | Diagnostic pages, web content |
| `guide` | Interactive program guide display | Channel 0 / EPG |
| `loop` | Continuously loops content | Simple playlist channels |
| `streaming` | Plays external streaming sources | Live streams, HLS/m3u8 feeds |

## Top-Level Properties

### General Properties

| Property | Type | Description | Valid Values |
|----------|------|-------------|--------------|
| `network_name` | string | **Required.** Name of the network | Any string |
| `network_long_name` | string | Extended/full network name | Any string |
| `channel_number` | integer | **Required.** Channel number | Any positive integer |
| `network_type` | string | Type of network operation | `"standard"`, `"web"`, `"guide"`, `"loop"`, `"streaming"` |
| `hidden` | boolean | Hide channel from guide listings | `true`, `false` |
| `active_rules` | object | Availability rules for when this config should be active | See [Active Rules](#active-rules) below |

### Scheduling Properties (Standard Networks)

| Property | Type | Description | Valid Values |
|----------|------|-------------|--------------|
| `schedule_increment` | integer | Time slot increment in minutes | `0` (continuous), `30`, `60`, etc. |
| `schedule_offset` | integer | Offset in minutes from start of hour for showtimes | `5` (shows at :05, :35), `15` (shows at :15, :45), etc. |
| `break_strategy` | string | When to insert commercial breaks | `"standard"` (interspersed), `"end"` (end of program), `"center"` (single break in middle) |
| `commercial_free` | boolean | Whether channel has commercials | `true`, `false` |
| `break_duration` | integer | Duration of commercial breaks in seconds | Any positive integer (default: `120`) |
| `fallback_tag` | string | Tag/folder used when no content is found for a scheduled slot | A valid tag |

### Directory Paths

| Property | Type | Description |
|----------|------|-------------|
| `content_dir` | string | Directory containing video content files |
| `bump_dir` | string | Directory containing bump/interstitial videos. Optional for stations with commercials |
| `commercial_dir` | string | Directory containing commercial videos |
| `runtime_dir` | string | Directory for runtime data (schedules, catalogs) |

For stations with commercials, `bump_dir` can be omitted. Their breaks then play commercials without automatically selected bump clips, and explicit `start_bump` and `end_bump` settings still play when configured. Commercial-free stations with `schedule_increment` set to `0` have no breaks and need no bump media. Other commercial-free breaks need bump media from `bump_dir`, unless `autobump` with `fill_break` selects an autobump fill for that break.

### Media Files

| Property | Type | Description |
|----------|------|-------------|
| `standby_image` | string | Image shown when channel is on standby |
| `be_right_back_media` | string | Image/video shown during brief interruptions |
| `sign_off_video` | string | Video played during sign-off event |
| `off_air_video` | string | Video/pattern shown when off-air |

### Data Files

| Property | Type | Description |
|----------|------|-------------|
| `catalog_path` | string | Path to binary catalog file (`.bin`) |
| `schedule_path` | string | Path to binary schedule file (`.bin`) |

### Clip Shows

| Property | Type | Description |
|----------|------|-------------|
| `clip_shows` | array | List of clip show configurations |

Clip shows can be specified as:
- **Simple string**: `"show_tag"` (defaults to 60-minute duration)
- **Object**: `{"tags": "show_tag", "duration": 30}` (duration in minutes)

Example:
```json
"clip_shows": [
  "quickstop",
  {"tags": "variety", "duration": 30}
]
```

The system automatically adjusts durations based on `break_strategy` to account for commercial time.

### Active Rules

| Property | Type | Description |
|----------|------|-------------|
| `active_rules` | object | Rules that determine when this configuration should be active |

Active rules allow you to conditionally load a station configuration based on date ranges. If the active rules are not met, the configuration file will not be loaded on startup.

**Supported Rules:**

| Rule Property | Type | Description |
|---------------|------|-------------|
| `date_range` | string | Date range in the format: "Month Day - Month Day" (e.g., "December 1 - January 2") |

When `date_range` is specified, the configuration will only be loaded if the current date falls within the specified range (inclusive). The format uses full month names (capitalized) followed by the day of month, separated by a space-hyphen-space sequence.

Example:
```json
"active_rules": {
  "date_range": "December 1 - January 2"
}
```

This would make the configuration active only during the holiday season from December 1st through January 2nd.

**Note:** If the date range does not parse correctly, a warning will be logged and the configuration will still be loaded.

### Fallback Content

| Property | Type | Description |
|----------|------|-------------|
| `fallback_tag` | string | Tag/folder to use when no matching content is found |

When the scheduler cannot find content matching the scheduled tags (e.g., due to filtering or empty catalog), it will attempt to use content from the `fallback_tag` directory instead. This is useful for generic content that should only play when all other scheduled content has been filtered out.

Example:
```json
"fallback_tag": "generic-content"
```

If no `fallback_tag` is specified and content is not found, the scheduler will generate an error and stop.

### Display Properties

| Property | Type | Description |
|----------|------|-------------|
| `video_keepaspect` | boolean | Maintain video aspect ratio (default: `true`) |
| `panscan` | number | MPV panscan value (e.g., `1.0`) to fill screen by cropping top/bottom and left/right edges |
| `fullscreen` | boolean | Display in fullscreen mode |
| `width` | integer | Window width (pixels) (Guide only) |
| `height` | integer | Window height (pixels) (Guide only)|
| `window_decorations` | boolean | Show window decorations (Guide only)|

### Video Effects

| Property | Type | Description |
|----------|------|-------------|
| `video_scramble_fx` | string | Apply preset scrambling effect (see values below) |
| `station_fx` | string | Custom FFMPEG video filter string (ignored if `video_scramble_fx` is set) |

**Available `video_scramble_fx` values:**
- `horizontal_line` - Classic cable horizontal line scrambling
- `diagonal_lines` - Deep scrambling with diagonal patterns
- `static_overlay` - Static distortion overlay with rapid effects
- `pixel_block` - Heavy pixelation with random blocks
- `color_inversion` - Horizontal bars with inverted colors
- `severe_noise` - Intense noise effect
- `wavy` - Wavy distortion pattern
- `random_block` - Random block replacement distortion
- `chunky_scramble` - Complex realistic scramble effect
- `spicy` - Spicy scrambling effect

### On-Screen Display (Logo) Properties

| Property | Type | Description |
|----------|------|-------------|
| `logo_dir` | string | Directory containing logo image files |
| `show_logo` | boolean | Whether to display station logo on screen |
| `default_logo` | string | Default logo filename (e.g., `"StationLogo.png"`) |
| `logo_permanent` | boolean | If `true`, logo stays on screen; if `false`, may appear/disappear |
| `multi_logo` | string | Multi-logo configuration identifier |

### Web Network Properties

| Property | Type | Description |
|----------|------|-------------|
| `web_url` | string | URL to display (e.g., `"http://localhost:4242/diagnostics.html"`) |
| `refresh_interval` | number | Seconds between automatic page reloads. Omit or set to `0` to disable. |

### Guide Network Properties

| Property | Type | Description |
|----------|------|-------------|
| `messages` | array of strings | Text messages to display |
| `images` | array of strings | Image paths to display |
| `play_sound` | boolean | Whether to play background sound |
| `sound_to_play` | string or array | Path to audio file, directory path, or array of files for shuffle playlist |
| `scroll_speed` | number | Speed of scrolling (e.g., `1.0`) |

#### Guide Audio Examples

Single audio file:
```json
{
  "network_type": "guide",
  "play_sound": true,
  "sound_to_play": "runtime/guide/background.mp3"
}
```

Directory of audio files (automatically finds all .mp3 files and shuffles):
```json
{
  "network_type": "guide",
  "play_sound": true,
  "sound_to_play": "runtime/guide/music"
}
```
**Note:** Trailing slash is optional - any valid directory path will be auto-detected and expanded

Explicit shuffle playlist (plays files in random order, looping indefinitely):
```json
{
  "network_type": "guide",
  "play_sound": true,
  "sound_to_play": [
    "runtime/guide/track1.mp3",
    "runtime/guide/track2.mp3",
    "runtime/guide/track3.mp3",
    "runtime/guide/track4.mp3"
  ]
}
```

### Streaming Network Properties

| Property | Type | Description |
|----------|------|-------------|
| `streams` | array of objects | Stream definitions |

Each stream object contains:
```json
{
  "url": "https://example.com/stream.m3u8",
  "duration": 30,
  "title": "Stream Title"
}
```

## Day Scheduling

**Standard networks require all 7 days to be defined** (even if they're empty `{}`). Days are specified using lowercase full names:

- `monday`
- `tuesday`
- `wednesday`
- `thursday`
- `friday`
- `saturday`
- `sunday`

### Direct Scheduling

Define hour-by-hour slots directly:

```json
"monday": {
  "0": {"tags": "late-night"},
  "1": {"tags": "late-night"},
  "6": {"tags": "morning"},
  "12": {"tags": "daytime"},
  "20": {"tags": "primetime"}
}
```

**Note:** Hours not specified are treated as **off-air**. Days can be empty objects `{}` if the entire day is off-air, but all 7 days must be present in the configuration.

### Template References

Create reusable schedules using `day_templates`:

```json
"day_templates": {
  "weekday": {
    "6": {"tags": "morning"},
    "12": {"tags": "daytime"},
    "20": {"tags": "primetime"}
  }
},
"monday": "weekday",
"tuesday": "weekday",
"wednesday": "weekday"
```

**Processing:** Template references are resolved during config preprocessing by `ConfigProcessor._process_templates()`.

## Time Slot Configuration

Each hour slot is an object that can contain:

### Basic Properties

| Property | Type | Description |
|----------|------|-------------|
| `tags` | string or array | Content tag(s) to select from catalog |
| `event` | string | Special event (`"signoff"`) |

### Tag Selection

Tags can be:
- **Single string**: `"tags": "sitcom"`
- **Array** (for half-hour splits): `"tags": ["show1", "show2"]`
  - First half-hour (0-29 minutes): uses first tag
  - Second half-hour (30-59 minutes): uses second tag
- **Array with `random_tags`**: Randomly selects from the array

### Bump/Commercial Overrides

| Property | Type | Description |
|----------|------|-------------|
| `start_bump` | string | Path to bump video before content |
| `end_bump` | string | Path to bump video after content |
| `bump_dir` | string or object | Override bump directory, or `{"tags": directory, "chance": 0-1}` to mix it with the station default |
| `commercial_dir` | string | Override commercial directory for this slot |
| `video_scramble_fx` | string or boolean | Apply video scrambling effect (see available effects above) or `false` to disable |

### Scheduling Overrides

| Property | Type | Description |
|----------|------|-------------|
| `schedule_increment` | integer | Override time increment for this slot |
| `break_strategy` | string | Override break strategy (`"standard"`, `"end"`, or `"center"`) |
| `min_duration` | number or array | Minimum content length in minutes (see [Duration Limits](#duration-limits)) |
| `max_duration` | number or array | Maximum content length in minutes (see [Duration Limits](#duration-limits)) |

### Duration Limits

`min_duration` and `max_duration` restrict which content can be picked for a slot, by length in minutes.

- **Number**: applies to every tag in the slot
- **Array**: applies by tag position - the first value to the first tag, and so on. Use `null` to leave a tag unrestricted
- Array positions follow the tag that was chosen: the time segment for split tags, or the randomly picked tag with `random_tags`
- If `min_duration` is greater than `max_duration`, the minimum is ignored and a warning is logged
- Limits apply to random selection only and are ignored for slots with a `sequence`

Cap movies at 135 minutes:
```json
"20": {
  "tags": ["movies/PG", "movies/PG-13", "movies/R"],
  "random_tags": true,
  "max_duration": 135
}
```

Keep the first show between 22 and 55 minutes and the second between 22 and 30 minutes, so nothing runs into the next hour:
```json
"9": {
  "tags": ["cartoons", "cartoons"],
  "schedule_increment": 30,
  "min_duration": 22,
  "max_duration": [55, 30]
}
```

If no content in the tag fits the limits, the slot falls back to `fallback_tag` when one is set.

### Sequences

Sequences allow playing episodes in order from a specific range:

| Property | Type | Description |
|----------|------|-------------|
| `sequence` | string | Sequence identifier |
| `sequence_start` | number | Starting point (0.0 to 1.0) |
| `sequence_end` | number | Ending point (0.0 to 1.0) |

Example:
```json
{
  "tags": "golden_girls",
  "sequence": "gg-season1",
  "sequence_start": 0.0,
  "sequence_end": 0.5
}
```

This plays the first half of the `gg-season1` sequence in order.

### Marathons

Trigger probabilistic multi-episode marathons:

| Property | Type | Description |
|----------|------|-------------|
| `marathon` | object | Marathon configuration |

Marathon object contains:
- `chance`: Probability (0.0 to 1.0) of marathon occurring
- `count`: Number of plays. The slot continues for that many items back to back, so 30-minute shows with `count: 5` run 2.5 hours and 2-hour movies run 10 hours
- `type` (optional): `standard` (default) picks a new title for each play; `repeat` picks one title and plays it `count` times
- `hint` (optional): Restrict the marathon to a date window, using the same formats as scheduling hints

Example:
```json
{
  "tags": "real_people",
  "marathon": {
    "chance": 0.5,
    "count": 6
  }
}
```

This has a 50% chance of playing 6 consecutive episodes.

Repeat example:
```json
{
  "tags": "movies",
  "marathon": {
    "chance": 1.0,
    "count": 12,
    "type": "repeat"
  }
}
```

This picks one movie and plays it 12 times in a row. On a sequence slot, a repeat marathon plays the next episode `count` times and advances the sequence once. Clip shows can't repeat a single title and run as a standard marathon.

**Processing:** Marathons are detected and executed by `MarathonAgent` during schedule building.

### Slot Overrides

Define named override sets for reuse across multiple time slots:

```json
"slot_overrides": {
  "prime_slots": {
    "start_bump": "caps/primetime_start.mp4",
    "end_bump": "caps/primetime_end.mp4",
    "break_strategy": "end",
    "schedule_increment": 60
  }
},
"monday": {
  "20": {"tags": "drama", "overrides": "prime_slots"},
  "21": {"tags": "sitcom", "overrides": "prime_slots"}
}
```

**Processing:** The `overrides` key is resolved by `ConfigProcessor._process_strategy()`, which inlines the properties and removes the `overrides` key.

**Overridable Properties:**
- `start_bump`, `end_bump`
- `bump_dir`, `commercial_dir`
- `break_strategy`
- `sequence`, `sequence_start`, `sequence_end`
- `schedule_increment`
- `random_tags`
- `video_scramble_fx`
- `marathon`

### Tag Overrides

Define tag-based overrides that are automatically applied when content from a specific tag path is selected:

```json
"tag_overrides": {
  "sitcoms/friends": {
    "start_bump": "extra/friends_start.mp4",
    "end_bump": "extra/friends_end.mp4",
    "bump_dir": "extra/friends_bumps",
    "commercial_dir": "extra/friends_commercials",
    "break_strategy": "end",
    "schedule_increment": 30
  },
  "movies/action": {
    "break_strategy": "center",
    "schedule_increment": 120
  }
}
```

To mix tag-specific bumps with the channel's default bumps, use an object instead of a string:

```json
"tag_overrides": {
  "sitcoms/70sShow": {
    "bump_dir": {"tags": "Special_Program_Bumpers/70sShow", "chance": 0.75}
  }
}
```

- `tags` (required string): the bump directory, the same as a plain `bump_dir` string.
- `chance` (optional number from `0` to `1`, default `1`): the probability of using `tags` for each bump.

No other keys are allowed. Each bump selection independently chooses the override with probability `0.75` and otherwise uses the station-level `bump_dir`, even if the scheduled slot has another bump override. The chance is a fraction from `0` to `1`, not a percentage from 0 to 100. `0` always uses the default; `1` always uses the override. A plain directory string remains unconditional. Other tag overrides, including commercial directories and explicit start/end bumps, remain unconditional.

The same object format is supported in day, date, and week schedule slots and in reusable `slot_overrides`, for example `"20": {"tags": "sitcoms", "bump_dir": {"tags": "extra/evening_bumps", "chance": 0.5}}`. The station-level `bump_dir` must remain a string. Both directories are cataloged, including when the chance is zero.

This chance chooses a bump source; it does not guarantee exact observed proportions. Existing duration and hint filtering, pre/post folders, coming-up-next augmentation, and autobump behavior still apply. An empty or ineligible chosen pool keeps the existing missing-content behavior; it does not trigger a retry from the other directory.

**How Tag Overrides Work:**

Tag overrides work similarly to slot overrides, but are applied automatically based on the content tag of the selected episode/video. The system detects when selected content has a more specific tag than what was scheduled and applies the corresponding override.

**Nested Tag Detection:**

Tags can be hierarchical (e.g., `sitcoms/friends`). When a slot schedules content using tag `"sitcoms"` and an episode from `"sitcoms/friends"` is selected, the system detects the difference and applies the `"sitcoms/friends"` tag override if one is defined.

**Example:**
```json
"tag_overrides": {
  "sitcoms/friends": {
    "start_bump": "friends_intro.mp4",
    "commercial_dir": "friends_commercials"
  }
},
"monday": {
  "20": {"tags": "sitcoms"}
}
```

If the scheduler picks an episode from `catalog/content/sitcoms/friends/`, the `"sitcoms/friends"` tag override will be applied automatically, using the Friends-specific bumps and commercials.

**Overridable Properties:**
Same as slot overrides:
- `start_bump`, `end_bump`
- `bump_dir`, `commercial_dir`
- `break_strategy`
- `sequence`, `sequence_start`, `sequence_end`
- `schedule_increment`
- `random_tags`
- `video_scramble_fx`
- `marathon`

### Random Tag Selection

```json
{
  "tags": ["show1", "show2", "show3"],
  "random_tags": true
}
```

Randomly selects one tag from the array for each scheduling operation.

### Continued Slots

Use `"continued": true` to inherit the previous hour's tags (applies tag smoothing):

```json
"monday": {
  "20": {"tags": "movie"},
  "21": {"continued": true},
  "22": {"continued": true}
}
```

**Processing:** Tag smoothing is applied by `SlotReader.smooth_tags()` during station initialization.

## Advanced Features

### Autobump

Automatically generate bump videos with metadata:

```json
"autobump": {
  "title": "NBC TV",
  "subtitle": "Classic Television",
  "variation": "retro",
  "detail1": "Line 1 of details",
  "detail2": "Line 2 of details",
  "detail3": "Line 3 of details",
  "bg_music": "logo1.mp3",
  "strategy": "both"
}
```

| Property | Description |
|----------|-------------|
| `strategy` | When to show autobumps: `"both"`, `"start"`, `"end"` |
| `variation` | Visual style variant |

### Configuration Processing Pipeline

1. **Load JSON** (`StationManager.load_json_stations()`)
2. **Preprocess** (`ConfigProcessor.preprocess()`)
   - Resolve template references
   - Inline slot overrides
3. **Apply Defaults** (from `__overwatch`)
4. **Normalize Clip Shows** (convert to duration objects)
5. **Smooth Tags** (for standard networks via `SlotReader.smooth_tags()`)
6. **Add Metadata** (`_has_catalog`, `_has_schedule`)


## Validation

A JSON Schema is provided at `station_config_schema.json` for validation. Use the included `validate_configs.py` script:

```bash
python3 validate_configs.py
```

## Notes

- **File paths** in configuration are relative to the FieldStation42 root directory
- **Hour keys** in day schedules are strings (`"0"` through `"23"`)
- **Off-air hours** are simply omitted from the schedule
- **Template and override references** are case-sensitive
- **Network types** without schedules: `guide`, `streaming`, `web`
- **Network types** without catalogs: `guide`, `streaming`, `web`

## See Also

- `docs/examples/` - Example configuration files
- `station_config_schema.json` - JSON Schema for validation
- `fs42/config_processor.py` - Configuration preprocessing logic
- `fs42/slot_reader.py` - Schedule slot reading logic
- `fs42/station_manager.py` - Station loading and initialization
