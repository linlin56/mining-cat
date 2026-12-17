"""The sound of a capture card: its audio input found among the computer's, and recorded with FFmpeg."""

import shutil
import time

import numpy as np
import pytest

from miningcat.infrastructure.capture import CaptureError
from miningcat.infrastructure.capture import webcam_audio as wa
from miningcat.infrastructure.capture.webcam_audio import AudioInput


def inputs(*names):
    return [AudioInput(name, name) for name in names]


@pytest.mark.parametrize(
    "camera, expected",
    [
        ("Game Capture HD60 S+", "Game Capture HD60 S+ Audio"),  # Elgato uses the same name plus "Audio".
        ("USB3.0 Capture", "USB3.0 Capture"),  # MiraBox uses the same name.
        ("FaceTime HD Camera", None),  # A webcam's microphone isn't recorded unless chosen.
        ("USB Video", None),  # Only generic words give no guess.
    ],
)
def test_the_input_named_like_the_camera(camera, expected):
    available = inputs(
        "MacBook Pro Microphone",
        "Game Capture HD60 S+ Audio",
        "USB3.0 Capture",
        "Digital Audio Interface (USB Digital Audio)",
    )
    match = wa.match_by_name(camera, available)
    assert (match.id if match else None) == expected


def _sysfs(tmp_path):
    """A Linux sysfs with a capture card (USB device 1-2: video0 and ALSA card 1) and a laptop's sound (card 0)."""
    devices = tmp_path / "devices"
    card_usb = devices / "usb1" / "1-2"
    (card_usb / "1-2:1.0").mkdir(parents=True)
    (card_usb / "1-2:1.2").mkdir()
    (card_usb / "product").write_text("USB3.0 Capture\n")
    pci = devices / "pci0000:00" / "0000:00:1f.3"
    pci.mkdir(parents=True)
    v4l, sound = tmp_path / "video4linux", tmp_path / "sound"
    (v4l / "video0").mkdir(parents=True)
    (v4l / "video0" / "device").symlink_to(card_usb / "1-2:1.0")
    for card, card_id, device in ((0, "PCH", pci), (1, "MS2109", card_usb / "1-2:1.2")):
        (sound / f"card{card}").mkdir(parents=True)
        (sound / f"card{card}" / "id").write_text(f"{card_id}\n")
        (sound / f"card{card}" / "device").symlink_to(device)
    for pcm in ("pcmC0D0p", "pcmC0D0c", "pcmC1D0c"):  # Playback devices aren't inputs.
        (sound / pcm).mkdir()
    return sound, v4l


def test_linux_lists_the_alsa_capture_devices(tmp_path):
    sound, _ = _sysfs(tmp_path)
    assert wa.linux_inputs(sound) == [
        AudioInput("plughw:CARD=PCH,DEV=0", "PCH"),
        AudioInput("plughw:CARD=MS2109,DEV=0", "USB3.0 Capture (MS2109)"),
    ]


def test_linux_finds_the_capture_cards_sound_on_the_same_usb_device(tmp_path):
    sound, v4l = _sysfs(tmp_path)
    available = wa.linux_inputs(sound)
    # An input named differently from the camera ("USB Video") is found by its USB device.
    match = wa.suggested(0, "USB Video", available, platform="linux", sys_sound=sound, sys_v4l=v4l)
    assert match.id == "plughw:CARD=MS2109,DEV=0"
    assert wa.suggested(5, "USB Video", available, platform="linux", sys_sound=sound, sys_v4l=v4l) is None


def test_windows_lists_the_directshow_audio_devices():
    output = """[dshow @ 0x1] "USB Video" (video)
[dshow @ 0x1]   Alternative name "@device_pnp_\\\\?\\usb#vid_534d"
[dshow @ 0x1] "Digital Audio Interface (USB Digital Audio)" (audio)
[dshow @ 0x1] "Microphone (Realtek(R) Audio)" (audio)
"""
    assert [audio_input.id for audio_input in wa.parse_directshow_audio(output)] == [
        "Digital Audio Interface (USB Digital Audio)",
        "Microphone (Realtek(R) Audio)",
    ]


@pytest.mark.parametrize(
    "platform, expected",
    [
        ("darwin", ["-f", "avfoundation", "-i", ":USB3.0 Capture"]),
        ("linux", ["-f", "alsa", "-i", "USB3.0 Capture"]),
        ("win32", ["-f", "dshow", "-audio_buffer_size", "50", "-i", "audio=USB3.0 Capture"]),
    ],
)
def test_ffmpeg_opens_the_input_of_each_system(platform, expected):
    assert wa.ffmpeg_input("USB3.0 Capture", platform) == expected
    command = wa.ffmpeg_command(expected)
    assert command[5 : 5 + len(expected)] == expected
    assert command[-7:] == [
        "-ac",
        "1",
        "-ar",
        "48000",
        "-f",
        "f32le",
        "pipe:1",
    ]  # It is mono float32, as the ring keeps it.
    with pytest.raises(CaptureError):
        wa.ffmpeg_input("x", "freebsd")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_records_an_input_into_the_ring_as_it_plays():
    # A 440 Hz tone is played in real time (-re), as a capture card's sound arrives.
    tone = AudioInput("tone", "Tone")
    recorder = wa.FfmpegAudioRecorder(tone, ["-re", "-f", "lavfi", "-i", "sine=frequency=440:duration=10"])
    recorder.start()
    try:
        time.sleep(0.6)
        now = recorder.ring.now()
        start, samples = recorder.ring.read(now - 0.4, now - 0.1)
    finally:
        recorder.close()
    assert recorder.ring.rate == 48000
    assert len(samples) == pytest.approx(0.3 * 48000, rel=0.05)
    assert np.abs(samples).max() > 0.05  # This is the tone, not silence.
    assert start == pytest.approx(now - 0.4, abs=0.01)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_an_input_that_cant_be_opened_says_why():
    recorder = wa.FfmpegAudioRecorder(AudioInput("nope", "Nope"), ["-f", "lavfi", "-i", "nosuchfilter"])
    with pytest.raises(CaptureError, match="'Nope' can't be recorded"):
        recorder.start()
