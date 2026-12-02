#!/usr/bin/env python3
"""
cinch_linux.py - record system audio and auto-split/tag songs (a Cinch Audio Recorder-style tool).

How it works:
  * Records whatever your sound card is playing (the default output's "monitor") with ffmpeg.
  * Watches the media player's track info over MPRIS (via playerctl): Spotify, browsers,
    VLC, etc. Each time the song changes, the current file is closed and a new one starts.
  * Tags each MP3 (title, artist, album, cover art) and names it "Artist - Title.mp3".
  * Discards partial songs (the one in progress when you start, paused/skipped songs) and ads.

Requirements:
  sudo apt install ffmpeg playerctl pulseaudio-utils python3-mutagen
  (Fedora: dnf install ffmpeg playerctl pulseaudio-utils python3-mutagen)
  Works on PulseAudio or PipeWire (pipewire-pulse).

Usage:
  python3 cinch_linux.py                      # saves to ~/Music/Recordings
  python3 cinch_linux.py -o ~/Music/Rips -p spotify
  python3 cinch_linux.py --keep-partial       # also keep incomplete songs
Press Ctrl+C to stop.
"""
import argparse, os, re, subprocess, sys, tempfile, time, urllib.request, urllib.parse, shutil

from mutagen.id3 import ID3, TIT2, TPE1, TALB, APIC, ID3NoHeaderError

AD_TITLES = {"advertisement", "spotify", "ad"}


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()


def monitor_source():
    sink = sh(["pactl", "get-default-sink"])
    if not sink:
        sys.exit("Could not find default audio output (is pactl installed?)")
    return sink + ".monitor"


def safe(name):
    name = re.sub(r'[\\/:*?"<>|]', "_", name).strip(" .")
    return name or "Unknown"


def fetch_art(url):
    if not url:
        return None
    try:
        if url.startswith("file://"):
            with open(urllib.parse.unquote(url[7:]), "rb") as f:
                return f.read()
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read()
    except Exception:
        return None


class Recorder:
    def __init__(self, outdir, source, min_seconds, keep_partial):
        self.outdir, self.source = outdir, source
        self.min_seconds, self.keep_partial = min_seconds, keep_partial
        self.proc = None
        self.track = None
        self.tmp = None
        self.started = 0.0
        self.partial = True  # first track is always partial

    def start(self, track):
        fd, self.tmp = tempfile.mkstemp(suffix=".mp3", prefix="rec_")
        os.close(fd)
        self.proc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "pulse", "-i", self.source,
             "-ac", "2", "-c:a", "libmp3lame", "-q:a", "2", self.tmp],
            stdin=subprocess.PIPE)
        self.track, self.started = track, time.time()
        print(f"[rec ] {track['artist']} - {track['title']}")

    def stop(self, discard=False):
        if not self.proc:
            return
        elapsed = time.time() - self.started
        try:
            self.proc.stdin.write(b"q")
            self.proc.stdin.flush()
        except Exception:
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        track, tmp, partial = self.track, self.tmp, self.partial
        self.proc = self.track = self.tmp = None
        self.partial = False  # every track after the first starts at a track change

        reason = None
        if discard:
            reason = "interrupted"
        elif partial and not self.keep_partial:
            reason = "partial (started mid-song)"
        elif elapsed < self.min_seconds:
            reason = "too short"
        elif track["title"].lower() in AD_TITLES:
            reason = "ad"
        elif track["length"] and elapsed < track["length"] * 0.9 and not self.keep_partial:
            reason = "incomplete (skipped or paused)"
        if reason:
            print(f"[skip] {track['artist']} - {track['title']}: {reason}")
            os.remove(tmp)
            return
        self.finalize(track, tmp)

    def finalize(self, t, tmp):
        try:
            tags = ID3(tmp)
        except ID3NoHeaderError:
            tags = ID3()
        tags.add(TIT2(encoding=3, text=t["title"]))
        tags.add(TPE1(encoding=3, text=t["artist"]))
        if t["album"]:
            tags.add(TALB(encoding=3, text=t["album"]))
        art = fetch_art(t["art"])
        if art:
            mime = "image/png" if art[:4] == b"\x89PNG" else "image/jpeg"
            tags.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=art))
        tags.save(tmp, v2_version=3)

        os.makedirs(self.outdir, exist_ok=True)
        base = f"{safe(t['artist'])} - {safe(t['title'])}"
        dest, n = os.path.join(self.outdir, base + ".mp3"), 1
        while os.path.exists(dest):
            n += 1
            dest = os.path.join(self.outdir, f"{base} ({n}).mp3")
        shutil.move(tmp, dest)
        print(f"[save] {dest}")


def main():
    ap = argparse.ArgumentParser(description="Cinch-style recorder for Linux")
    ap.add_argument("-o", "--output", default=os.path.expanduser("~/Music/Recordings"))
    ap.add_argument("-p", "--player", help="MPRIS player name, e.g. spotify, firefox, vlc")
    ap.add_argument("--min-seconds", type=int, default=45, help="discard clips shorter than this")
    ap.add_argument("--keep-partial", action="store_true", help="also keep incomplete songs")
    args = ap.parse_args()

    for tool in ("ffmpeg", "playerctl", "pactl"):
        if not shutil.which(tool):
            sys.exit(f"Missing required program: {tool}")

    fmt = "{{status}}\t{{artist}}\t{{title}}\t{{album}}\t{{mpris:artUrl}}\t{{mpris:length}}"
    cmd = ["playerctl"] + (["-p", args.player] if args.player else []) + \
          ["--follow", "metadata", "--format", fmt]
    rec = Recorder(args.output, monitor_source(), args.min_seconds, args.keep_partial)
    print(f"Recording from {rec.source} -> {args.output}\nWaiting for music... (Ctrl+C to stop)")

    watcher = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    try:
        for line in watcher.stdout:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 6:
                continue
            status, artist, title, album, art, length = parts[:6]
            try:
                length = int(length) / 1_000_000
            except ValueError:
                length = 0
            track = {"artist": artist or "Unknown Artist", "title": title or "Unknown Title",
                     "album": album, "art": art, "length": length}

            if status != "Playing":
                # paused/stopped: whatever is recording is incomplete
                if rec.proc:
                    rec.stop(discard=(status == "Paused"))
                continue

            same = rec.track and (rec.track["artist"], rec.track["title"]) == \
                (track["artist"], track["title"])
            if same:
                continue
            if rec.proc:
                rec.stop()
            rec.start(track)
    except KeyboardInterrupt:
        pass
    finally:
        # the song in progress at exit is incomplete
        rec.stop(discard=True)
        watcher.terminate()
        print("Done.")


if __name__ == "__main__":
    main()
