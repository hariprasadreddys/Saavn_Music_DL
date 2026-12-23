# Audio Downloader (JioSaavn & YouTube Music)

Download songs, albums, and playlists from **JioSaavn** and **YouTube Music** as tagged **320 kbps MP3** files using a single URL or a `.txt` batch file.

## Step 1: Verify Python

Make sure Python 3.10+ is installed and accessible via the `py` launcher:

```bat
py --version

```bat

## Step 2: Install FFmpeg (Windows)


FFmpeg is required to transcode audio streams into MP3.


```bat
winget install --id Gyan.FFmpeg -e

```bat

After installation, close and reopen your terminal, then verify:


```bat
where ffmpeg
```bat

```bat
ffmpeg -version
```bat

If where ffmpeg returns nothing

Find where winget installed ffmpeg.exe (run in PowerShell):


```bat
Get-ChildItem -Path "$env:LOCALAPPDATA\Microsoft\WinGet\Packages", "C:\ffmpeg", "C:\Program Files" -Filter "ffmpeg.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName
```bat

Add the parent \bin folder to your permanent User PATH (replace the path below with yours if different):

```bat
$ffmpegBin = "C:\Users\<YourUsername>\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build\bin"
$current = [Environment]::GetEnvironmentVariable("Path", "User")
if ($current -notlike "*$ffmpegBin*") {
    [Environment]::SetEnvironmentVariable("Path", "$current;$ffmpegBin", "User")
}
```bat

Close and reopen your terminal, then run where ffmpeg again to confirm.

(Optional for YouTube Music): Installing a JS runtime like Node.js or Deno helps yt-dlp handle YouTube extraction smoothly.

**## Step 3: Set Up the Project Folder**

Keep everything in one directory:

```bat
music-dl/
├── jiosaavn_dl.py
├── ytmusic_dl.py
├── requirements.txt
├── saavn_urls.txt
└── ytm_urls.txt
```bat
**## Step 4: Create requirements.txt and Install Dependencies**

Create a file named requirements.txt in music-dl/ with:

```bat
requests
mutagen
yt-dlp[default]
```bat

Then install everything from inside the music-dl/ folder:


```bat
py -m pip install -r requirements.txt
```bat

(Note: Always use py -m pip install ..., not py install ....)

To update packages later (especially yt-dlp when YouTube changes):

**## Step 5: Prepare URL Input Files**

Create saavn_urls.txt and ytm_urls.txt saved as UTF-8, with one URL per line. Blank lines and lines starting with # are ignored.

# JioSaavn (saavn_urls.txt)
[https://www.jiosaavn.com/album/](https://www.jiosaavn.com/album/)...
[https://www.jiosaavn.com/s/playlist/](https://www.jiosaavn.com/s/playlist/)...
[https://www.jiosaavn.com/song/](https://www.jiosaavn.com/song/)...

# YouTube Music (ytm_urls.txt)
[https://music.youtube.com/playlist?list=](https://music.youtube.com/playlist?list=)...
[https://music.youtube.com/watch?v=](https://music.youtube.com/watch?v=)...
Step 6: Run the Downloaders
JioSaavn (jiosaavn_dl.py)

Download from a .txt batch file or a single URL:

py jiosaavn_dl.py saavn_urls.txt -b 320k
py jiosaavn_dl.py "[https://www.jiosaavn.com/s/playlist/](https://www.jiosaavn.com/s/playlist/)..." -o Downloads -b 320k


### Disclaimer
Note: I will not be responsible for any issues while using the application.