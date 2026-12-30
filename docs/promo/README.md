# Promo video

- `promo-15s.mp4` – 14 s vertical (1080×1920) promo with music, for Reels / Shorts / LinkedIn.
  It still shows the old name *Satellite Data Downloader* and the old GitHub link; re-render after renaming.
- `make_promo_video.py` – draws the video frame by frame (Python + cairo + ffmpeg).
  To re-render: `pip install cairocffi opencv-python numpy`, have `ffmpeg` on PATH, change the
  title/URL texts in `scene5()` and the output paths at the bottom, then `python make_promo_video.py render`.
  `python make_promo_video.py frames 2 6 10` saves still frames to check first.
- `PROMPT.md` – a scene-by-scene prompt for AI video tools (Sora, Veo, Runway, Kling) or an editor.
