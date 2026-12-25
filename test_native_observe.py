import socket
import unittest

from native.observe import routes, sample


class TestObserve(unittest.TestCase):
    def test_aggregate_input(self):
        a, b = socket.socketpair(type=socket.SOCK_DGRAM)
        with a, b:
            report = bytearray(64)
            report[:3] = bytes([1,128,128])
            report[42:44] = bytes.fromhex('0909')
            a.send(report)
            report[1], report[6], report[8], report[42] = 30, 200, 0x28, 0x12
            a.send(report)
            a.send(bytes(12))
            self.assertEqual(sample(b.fileno(), .02), dict(reports=2, cross=1, stick=1,
                             R2_max=200, R2_L2_feedback=['0909','1209']))

    def test_routes(self):
        def node(i, **props):
            return dict(id=i, info=dict(props=props))
        def link(i, dest, state):
            return dict(id=i, info={'output-node-id':4,'input-port-id':3,
                                    'input-node-id':dest,'state':state})
        objects = [node(1, **{'media.class':'Audio/Sink','node.name':'alsa_output.usb-Sony_Interactive_Entertainment_DualSense'}),
                   node(2, **{'media.class':'Audio/Sink','node.name':'HDMI'}),
                   node(3, **{'audio.channel':'RL'}), node(4, **{'application.name':'probe'}),
                   link(5, 2, 'active'), link(6, 1, 'paused')]
        self.assertEqual(routes(objects), [])
        self.assertEqual(routes(objects+[link(7,1,'active')]), [('probe','RL')])
