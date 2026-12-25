import asyncio
import unittest

from sparkpad import Pad


def report(stick=128, buttons=8):
    b = bytearray(64)
    b[0], b[1], b[8] = 1, stick, buttons
    return bytes(b)


class TestFreshInput(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.pad = Pad(None, {})

    async def test_only_fresh(self):
        self.pad.publish(report())
        self.assertEqual(await self.pad.next_input(), report())
        waiter = asyncio.create_task(self.pad.next_input())
        await asyncio.sleep(.012)
        self.assertFalse(waiter.done())
        self.pad.publish(report(200))
        self.assertEqual(await asyncio.wait_for(waiter, .2), report(200))

    async def test_burst_keeps_edges(self):
        for r in (report(1), report(2), report(5,40), report(6,40), report(7)):
            self.pad.publish(r)
        self.assertEqual(list(self.pad.pending_input), [report(2),report(6,40),report(7)])
        self.assertEqual(self.pad.control(bytes.fromhex('a101010103004000'), b''),report(7))

    async def test_slow_host(self):
        for i in range(100):
            self.pad.publish(report(i,8 if i%2 else 40))
        self.assertEqual(len(self.pad.pending_input),8)
        self.assertEqual(self.pad.pending_input[-1],report(99))

    async def test_unlink(self):
        waiter = asyncio.create_task(self.pad.next_input())
        await asyncio.sleep(0)
        waiter.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        self.pad.publish(report(9))
        self.assertEqual(await self.pad.next_input(),report(9))
