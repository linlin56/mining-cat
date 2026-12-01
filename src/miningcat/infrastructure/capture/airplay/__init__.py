"""AirPlay screen mirroring: MiningCat as the receiver of a phone or tablet's screen and sound (see receiver.py).

Its addresses are here, without the receiver's packages (the AirPlay component's), so that the capture source can say
it isn't installed."""

# The local service MiningCat's processes ask for the screen and sound (service.py).
HOST = "127.0.0.1"
PORT = 7110
# The port phones connect to: Apple's 7000 is the Mac's own AirPlay Receiver's. The mirroring's streams use the four
# next ones (see receiver.StreamPorts): the ports to open in a firewall that filters by port.
RECEIVER_PORT = 7100
NAME = "MiningCat"
