"""Measure fresh SparkPad reports and aggregate HCI ACL receive gaps, without recording controls."""
import argparse
import fcntl
import select
import socket
import statistics
import struct
import time
from pathlib import Path


def gaps(samples):
    return [(a,b) for a,b in zip(samples, samples[1:])]


def describe(name, samples, duration):
    if len(samples)<3:
        print(name, 'insufficient samples')
        return
    intervals=[(b-a)*1000 for a,b in gaps(samples)]
    q=statistics.quantiles(intervals,n=100,method='inclusive')
    print(f'{name}: {len(samples)/duration:.1f}/s, interval ms median {q[49]:.2f}, p95 {q[94]:.2f}, '
          f'p99 {q[98]:.2f}, max {max(intervals):.2f}, gaps >20 ms {sum(x>20 for x in intervals)}')


def run(seconds):
    devices=list(Path('/sys/devices/platform').glob('vhci_hcd.*/usb*/*/*/0003:054C:0CE6.*/hidraw/hidraw*'))
    if len(devices)!=1:
        raise SystemExit('Expected one SparkPad USB device')
    bt,usb,fresh=[],[],[]
    # Linux HCIGETDEVINFO, hci0. Only read the aggregate acl_rx count.
    info=bytearray(128)
    last=stamp=None
    with socket.socket(socket.AF_BLUETOOTH,socket.SOCK_RAW,socket.BTPROTO_HCI) as hci, \
         open('/dev/'+devices[0].name,'rb',buffering=0) as hid:
        start=prev=time.monotonic()
        worst=0
        while time.monotonic()-start<seconds:
            fcntl.ioctl(hci,0x800448d3,info)
            count=struct.unpack_from('I',info,72)[0]
            now=time.monotonic()
            worst=max(worst,now-prev)
            prev=now
            if count!=last:
                bt.append(now)
                last=count
            if select.select([hid],[],[],0.0007)[0]:
                data=hid.read(128)
                if not data:
                    raise SystemExit('Disconnected')
                if len(data)!=64 or data[0]!=1:
                    continue
                usb.append(time.monotonic())
                if data[28:32]!=stamp:
                    fresh.append(usb[-1])
                    stamp=data[28:32]
        duration=time.monotonic()-start
    describe('USB reports',usb,duration)
    describe('Fresh timestamps',fresh,duration)
    describe('BT adapter receive batches (all devices)',bt,duration)
    quiet=[(a,b) for a,b in gaps(bt) if b-a>=.012]
    overlap=sum(any(min(y,b)-max(x,a)>=.012 for a,b in quiet) for x,y in gaps(fresh) if y-x>.020)
    print(f'Fresh gaps >20 ms with >=12 ms of adapter silence: {overlap}. Longest observer step: {1000*worst:.2f} ms')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds',type=int,default=12)
    run(parser.parse_args().seconds)
