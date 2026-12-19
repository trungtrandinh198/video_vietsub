import subprocess
from array import array

from sqlalchemy import create_engine, inspect, text

from app.db import Database
from app.pipeline.dub import _mix, _speech_intervals, duck_expression


def pcm(*samples: int) -> bytes:
    return array("h", samples).tobytes()


def test_overlapping_lines_are_summed_and_clipped_instead_of_cut():
    track = bytearray(8 * 2)
    written = _mix(track, 1, pcm(100, 200, 30000), 0)
    written = _mix(track, 2, pcm(5, 10000, -7, -8, 9, 10), written)
    assert array("h", bytes(track)).tolist() == [0, 100, 205, 32767, -7, -8, 9, 10]
    assert written == 8


def test_audio_past_the_end_of_the_video_is_dropped():
    track = bytearray(3 * 2)
    assert _mix(track, 2, pcm(1, 2, 3), 0) == 3
    assert array("h", bytes(track)).tolist() == [0, 0, 1]


def test_existing_database_gets_the_dub_speed_column(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    with create_engine(url).begin() as conn:
        conn.execute(text("CREATE TABLE segments (id INTEGER PRIMARY KEY, job_id VARCHAR(32), idx INTEGER, "
                          "start_ms INTEGER, end_ms INTEGER, zh TEXT, vi TEXT, edited BOOLEAN)"))
        conn.execute(text("INSERT INTO segments VALUES (1, 'old', 0, 0, 1000, 'old', 'saved', 0)"))
    db = Database(url)
    assert {"dub_speed", "excluded", "dub_character"} <= {c["name"] for c in inspect(db.engine).get_columns("segments")}
    with db.engine.connect() as conn:
        assert conn.execute(text("SELECT vi, dub_character FROM segments WHERE id = 1")).one() == ("saved", None)
    Database(url)  # chạy lại không lỗi


def test_speech_intervals_merge_close_lines_and_stop_at_the_end():
    report = [{"start_ms": 1000, "voice_ms": 500}, {"start_ms": 1600, "voice_ms": 400},
              {"start_ms": 3000, "voice_ms": 900}, {"start_ms": 3500, "voice_ms": 2000}]
    assert _speech_intervals(report, 4.0) == [(1.0, 2.0), (3.0, 4.0)]


def test_background_is_lowered_smoothly_only_while_speaking():
    expr = duck_expression([(1.0, 2.0)], 0.25)

    def level(start: float) -> float:
        out = subprocess.run(
            ["ffmpeg", "-v", "info", "-f", "lavfi", "-i", "sine=frequency=1000:duration=3", "-af",
             f"volume='{expr}':eval=frame,atrim={start}:{start + 0.4},volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, check=True).stderr
        return float(out.split("mean_volume: ")[1].split(" dB")[0])

    assert abs(level(1.3) - level(0.2) + 12.0) < 0.5  # 25% = -12 dB
    assert abs(level(2.5) - level(0.2)) < 0.5
