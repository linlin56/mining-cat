"""AirPlay screen mirroring: MiningCat as the receiver of a phone or tablet's screen and sound (see receiver.py).

Its addresses are here, without the receiver's packages (the AirPlay component's), so that the capture source can say
it isn't installed."""

# The local service MiningCat's processes ask for the screen and sound (service.py).
HOST = "127.0.0.1"
PORT = 7110
# Phones connect to this port, because Apple's 7000 belongs to the Mac's own AirPlay Receiver.
# The mirroring streams use the next four ports (see receiver.StreamPorts), which a port-filtering firewall must open.
RECEIVER_PORT = 7100
NAME = "MiningCat"
