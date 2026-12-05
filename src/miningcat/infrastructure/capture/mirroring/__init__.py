"""What the capture sources mirroring a device's screen and sound have in common (AirPlay, Android): a local service
receives and decodes them, and MiningCat's processes ask it for them on 127.0.0.1.

    server.py   the service's API (/status, /frame, /audio), from the source it receives (aiohttp)
    client.py   starting the service, and asking it for the screen and the sound (CaptureBackend's parts)
"""
