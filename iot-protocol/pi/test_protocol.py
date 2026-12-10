#!/usr/bin/env python3
"""Run against the included diagnostic Arduino sketch and existing Pi config.
No config writes; one forced MQTT identity takeover tests reconnect. Do not run
while actual actuators or another controller are active. Requires mosquitto_pub.
"""
import argparse
import secrets
import subprocess
import time
from controller import Client, Controller, read_psk

DEVICE='esp8266-01'
ROOT='iot/'+DEVICE+'/'

def check(condition, message):
    if not condition: raise AssertionError(message)

def publish_cli(identity, topic, key=None):
    key=read_psk(identity) if key is None else key
    result=subprocess.run(['mosquitto_pub','-h','127.0.0.1','-p','8883','--psk-identity',identity,'--psk',key,
        '-V','mqttv5','-q','1','-d','-t',topic,'-m','{"test":"acl-negative"}'],
        capture_output=True,text=True,timeout=12)
    return result.returncode,result.stdout+result.stderr

def challenge(controller, timeout=45):
    token='suite-'+secrets.token_hex(12)
    payload=('{"test":"'+token+'"}').encode()
    # Retry to allow firmware reconnect and resubscription, without retained commands.
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        controller.publish(ROOT+'command',payload)
        try:
            return controller.wait_message(lambda m:m[0]==ROOT+'event' and m[1]==payload and not m[2],min(5,max(0,deadline-time.monotonic())))
        except TimeoutError: pass
    raise TimeoutError('No matching command echo')

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--skip-takeover',action='store_true',help='Skip disruptive duplicate-ID/recovery and ESP write ACL check')
    args=ap.parse_args()
    results=[]
    def test(name, fn):
        try: fn(); print('PASS',name,flush=True); results.append(True)
        except Exception as e: print('FAIL',name,':',e,flush=True); results.append(False)
    with Controller() as c:
        c.subscribe_devices()
        test('device telemetry',lambda:c.wait_message(lambda m:m[0]==ROOT+'telemetry' and m[1]==b'{"demo":true}' and not m[2],100))
        test('controller command -> device -> matching event',lambda:challenge(c))
        def wrong_key():
            key=read_psk(DEVICE); bad=('0' if key[0]!='0' else '1')+key[1:]
            rc,out=publish_cli(DEVICE,ROOT+'telemetry',bad)
            check(rc!=0 and 'received CONNACK (0)' not in out,'Wrong PSK was not rejected')
        test('incorrect TLS PSK rejected',wrong_key)
        def read_isolation():
            # Keep Arduino online; check reciprocal isolation using existing test-node.
            with Client('test-node') as other:
                other.subscribe('iot/+/command')
                nonce=secrets.token_hex(12).encode()
                c.publish(ROOT+'command',nonce)
                c.publish('iot/test-node/command',nonce)
                received=[]; end=time.monotonic()+3
                while time.monotonic()<end:
                    other.poll(); c.poll(0)
                    while other.messages: received.append(other.messages.popleft())
                check(any(m[0]=='iot/test-node/command' and m[1]==nonce for m in received),'Own command missing')
                check(not any(m[0]==ROOT+'command' for m in received),'Cross-device command leaked')
        test('wildcard read isolation (test-node)',read_isolation)
        if not args.skip_takeover:
            def deny():
                for topic in ('iot/test-node/telemetry',ROOT+'command'):
                    _,out=publish_cli(DEVICE,topic)
                    check('RC:135' in out or 'Not authorized' in out,'Expected PUBACK 135 for '+topic)
            test('ESP8266 cross-device and command write denial (takes over ID)',deny)
            test('automatic reconnect and resubscribe after takeover',lambda:challenge(c,90))
    print(f'{sum(results)}/{len(results)} tests passed',flush=True)
    return 0 if all(results) else 1

if __name__=='__main__': raise SystemExit(main())
