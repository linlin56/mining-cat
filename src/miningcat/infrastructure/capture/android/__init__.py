"""Android screen mirroring: MiningCat runs scrcpy's server on the phone or tablet through adb (USB or Wireless
debugging, in the Developer options), and receives its screen and sound (see scrcpy.py). Nothing stays installed on the
device: the server is sent again at each session, and removed when it ends.

    tools.py    adb (Google's platform-tools) and scrcpy's server, downloaded by the "android" component
    adb.py      the devices adb sees, pairing over Wi-Fi, the commands run on them
    scrcpy.py   a mirroring session: scrcpy's protocol, and its decoded screen and sound
    service.py  the local service (`python -m miningcat android`) keeping the session, with mirroring/server.py's API
    backend.py  the "Android (via USB or Wi-Fi)" capture source

Its addresses are here, without the component's packages, so that the capture source can say it isn't installed."""

# The local service MiningCat's processes ask for the screen and sound (service.py). AirPlay's is 7110.
HOST = "127.0.0.1"
PORT = 7111
LABEL = "Android (via USB or Wi-Fi)"

# Where the device's sound plays while it's mirrored (it's recorded for the cards either way).
SOUND_DEVICE, SOUND_COMPUTER = "device", "computer"
SOUNDS = (SOUND_DEVICE, SOUND_COMPUTER)
