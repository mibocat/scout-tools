"""Check latest videos from YouTube channels and pull transcripts."""
import scrapetube
import json
import os
import sys
from youtube_transcript_api import YouTubeTranscriptApi

CHANNELS = {
    "JordiVisserLabs": "https://www.youtube.com/@JordiVisserLabs",
    "fxevolutionvideo": "https://www.youtube.com/@fxevolutionvideo",
    "ScottMelker": "https://www.youtube.com/@ScottMelker",
    "allin": "https://www.youtube.com/@allin",
    "AnthonyPompliano": "https://www.youtube.com/@AnthonyPompliano",
}

STATE_FILE = os.path.expanduser("~/.openclaw/workspace/memory/x-content/yt-state.json")
TRANSCRIPT_DIR = os.path.expanduser("~/.openclaw/workspace/memory/x-content/transcripts")

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return {"lastVideos": {}}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def get_latest_video(channel_url):
    videos = scrapetube.get_channel(channel_url=channel_url, limit=1)
    for v in videos:
        vid_id = v["videoId"]
        title = v["title"]["runs"][0]["text"]
        return vid_id, title
    return None, None

def get_transcript(video_id):
    try:
        ytt = YouTubeTranscriptApi()
        transcript = ytt.fetch(video_id)
        return " ".join([t.text for t in transcript])
    except Exception as e:
        return f"[Transcript unavailable: {e}]"

def main():
    os.makedirs(TRANSCRIPT_DIR, exist_ok=True)
    state = load_state()
    new_videos = []

    for name, url in CHANNELS.items():
        vid_id, title = get_latest_video(url)
        if not vid_id:
            continue
        
        last_id = state["lastVideos"].get(name)
        if vid_id == last_id:
            print(f"{name}: No new video (latest: {vid_id})")
            continue

        print(f"{name}: NEW video - {title} ({vid_id})")
        transcript = get_transcript(vid_id)
        
        # Save transcript
        fname = f"{name}_{vid_id}.txt"
        fpath = os.path.join(TRANSCRIPT_DIR, fname)
        with open(fpath, "w", encoding="utf-8") as f:
            f.write(f"Channel: {name}\nTitle: {title}\nVideo: https://youtu.be/{vid_id}\n\n")
            f.write(transcript)
        
        state["lastVideos"][name] = vid_id
        new_videos.append({"channel": name, "title": title, "id": vid_id, "file": fname})
        print(f"  Saved transcript: {fname} ({len(transcript)} chars)")

    save_state(state)
    
    if new_videos:
        print(json.dumps({"new": new_videos}, indent=2))
    else:
        print("No new videos.")

if __name__ == "__main__":
    main()
