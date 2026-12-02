# SpotifyRecord
Navigate to folder where you want to record mp3 file to.
Then run
python3 cinch_linux.py

Make sure you've already installed 
sudo apt install ffmpeg playerctl pulseaudio-utils python3-mutagen

Record an entire playlist if you'd like
ctrl+c to stop recording

## What it does

Records your sound card output (the default sink's monitor) with ffmpeg.
Watches the player's now-playing info through MPRIS, so it works with Spotify, browsers, VLC and similar players. Each song change closes the current file and starts a new one.
Writes ID3 tags (title, artist, album, cover art) and names files Artist - Title.mp3, saved to ~/Music/Recordings.
Discards partial songs, such as the one already playing when you start, or songs you pause or skip. It also drops ads and clips under 30 seconds.

## Setup (Debian/Ubuntu)

sudo apt install ffmpeg playerctl pulseaudio-utils python3-mutagen
python3 cinch_linux.py

Then press play and let it run. It works on PulseAudio or PipeWire.

## Useful options

-p spotify records only that player, which stops other apps' track changes from triggering splits.  
-o ~/Music/Rips changes the output folder.    
--keep-partial also keeps incomplete songs.  

## Limitations

Splits and tags follow the player's track-change events, so there can be a fraction of a second of trimming at track boundaries.  
Tag accuracy depends on what the player reports. Browser players sometimes give poor metadata.  
Like Cinch, this records in real time, so a 4-minute song takes 4 minutes. The recording is re-encoded, so quality is slightly below the original stream.  

If your player doesn't report track info (run playerctl metadata while playing to check), tell me what you're streaming from and I can adapt it.
