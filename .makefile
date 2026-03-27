python.exe download_media.py --cookies-file "www.youtube.com_cookies.txt"

python.exe transcribe.py "downloads\audio\Kalau Lo Lagi BURNOUT, Coba Dengerin Ini! [xEah8NzNrGQ].mp4"

python make_captioned_cut.py

python.exe srt_to_audio.py .temp_caption_intro.srt -o intro_caption_id.wav --voice id

python.exe transcribe_and_analyze.py "downloads\audio\Kalau Lo Lagi BURNOUT, Coba Dengerin Ini! [xEah8NzNrGQ].mp4"