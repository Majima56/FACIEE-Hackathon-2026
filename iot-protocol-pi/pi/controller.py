"""One TLS-PSK MQTT controller session via the installed libmosquitto.
Use from one thread: poll() regularly, or call wait_message(). No dependencies
beyond libmosquitto1. The PSK is kept in process memory, not command arguments.
"""
import ctypes as C
import ctypes.util
import json
import re
import time
from collections import deque

class Message(C.Structure):
    _fields_ = [('mid', C.c_int), ('topic', C.c_char_p), ('payload', C.c_void_p),
                ('payloadlen', C.c_int), ('qos', C.c_int), ('retain', C.c_bool)]

CONNECT = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_int)
SUBSCRIBE = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_int, C.c_int, C.POINTER(C.c_int))
PUBLISH = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_int)
MESSAGE = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.POINTER(Message))


def load_library():
    lib = C.CDLL(ctypes.util.find_library('mosquitto') or 'libmosquitto.so.1')
    P, I, S, B = C.c_void_p, C.c_int, C.c_char_p, C.c_bool
    IP = C.POINTER(I)
    signatures = {
        'lib_init': (I, []), 'new': (P, [S,B,P]), 'destroy': (None,[P]),
        'tls_psk_set': (I,[P,S,S,S]), 'connect': (I,[P,S,I,I]),
        'disconnect': (I,[P]), 'loop': (I,[P,I,I]), 'strerror': (S,[I]),
        'subscribe': (I,[P,IP,S,I]), 'publish': (I,[P,IP,S,I,P,I,B]),
        'connect_callback_set': (None,[P,CONNECT]), 'subscribe_callback_set': (None,[P,SUBSCRIBE]),
        'publish_callback_set': (None,[P,PUBLISH]), 'message_callback_set': (None,[P,MESSAGE]),
    }
    for name,(result,args) in signatures.items():
        fn=getattr(lib,'mosquitto_'+name); fn.restype=result; fn.argtypes=args
    if lib.mosquitto_lib_init(): raise RuntimeError('mosquitto_lib_init failed')
    return lib

_lib=None

def read_psk(identity, path='/etc/mosquitto/iot/psk'):
    with open(path,encoding='ascii') as f:
        for line in f:
            name, sep, key=line.strip().partition(':')
            if sep and name==identity:
                if not re.fullmatch(r'(?:[0-9a-fA-F]{2})+',key): raise ValueError('Invalid PSK encoding')
                return key
    raise KeyError(identity)

class Client:
    def __init__(self, identity='test-controller', psk=None, host='127.0.0.1', port=8883):
        global _lib
        if _lib is None: _lib=load_library()
        self.lib=_lib; self.handle=None
        self.messages=deque(maxlen=256); self.connect_rc=None; self.subacks={}; self.pubacks=set()
        self.identity=identity
        key=psk if psk is not None else read_psk(identity)
        self.handle=self.lib.mosquitto_new(identity.encode(),True,None)
        if not self.handle: raise RuntimeError('mosquitto_new failed')
        self.callbacks=(CONNECT(self._on_connect),SUBSCRIBE(self._on_subscribe),PUBLISH(self._on_publish),MESSAGE(self._on_message))
        try:
            for name,cb in zip(('connect','subscribe','publish','message'),self.callbacks):
                getattr(self.lib,'mosquitto_'+name+'_callback_set')(self.handle,cb)
            self.check(self.lib.mosquitto_tls_psk_set(self.handle,key.encode(),identity.encode(),None))
            self.check(self.lib.mosquitto_connect(self.handle,host.encode(),port,60))
            self.wait(lambda:self.connect_rc is not None,10,'CONNACK')
            if self.connect_rc!=0: raise RuntimeError(f'CONNACK {self.connect_rc}')
        except BaseException:
            self.close(); raise
    def check(self, rc):
        if rc: raise RuntimeError(self.lib.mosquitto_strerror(rc).decode())
    def _on_connect(self,_m,_o,rc): self.connect_rc=rc
    def _on_subscribe(self,_m,_o,mid,n,qos): self.subacks[mid]=tuple(qos[i] for i in range(n))
    def _on_publish(self,_m,_o,mid): self.pubacks.add(mid)
    def _on_message(self,_m,_o,msg):
        m=msg.contents
        self.messages.append((m.topic.decode(), C.string_at(m.payload,m.payloadlen), bool(m.retain)))
    def poll(self, timeout=100): self.check(self.lib.mosquitto_loop(self.handle,timeout,1))
    def wait(self, predicate, timeout, label):
        deadline=time.monotonic()+timeout
        while not predicate():
            if time.monotonic()>=deadline: raise TimeoutError(label)
            self.poll()
    def subscribe(self, topic):
        mid=C.c_int(); self.check(self.lib.mosquitto_subscribe(self.handle,C.byref(mid),topic.encode(),1))
        self.wait(lambda:mid.value in self.subacks,5,'SUBACK')
        qos=self.subacks.pop(mid.value)
        if qos!=(1,): raise RuntimeError(f'SUBACK {qos}')
    def publish(self, topic, payload, retain=False):
        if isinstance(payload,str): payload=payload.encode()
        if not isinstance(payload,bytes): raise TypeError('Expected bytes or str')
        mid=C.c_int(); buf=C.create_string_buffer(payload)
        self.check(self.lib.mosquitto_publish(self.handle,C.byref(mid),topic.encode(),len(payload),C.cast(buf,C.c_void_p),1,retain))
        self.wait(lambda:mid.value in self.pubacks,5,'PUBACK'); self.pubacks.remove(mid.value)
    def wait_message(self, predicate, timeout=15):
        deadline=time.monotonic()+timeout
        while True:
            for _ in range(len(self.messages)):
                m=self.messages.popleft()
                if predicate(m): return m
            if time.monotonic()>=deadline: raise TimeoutError('Expected MQTT message not received')
            self.poll()
    def close(self):
        if self.handle:
            self.lib.mosquitto_disconnect(self.handle)
            self.lib.mosquitto_loop(self.handle,100,1)
            self.lib.mosquitto_destroy(self.handle); self.handle=None
    def __enter__(self): return self
    def __exit__(self,*_): self.close()

class Controller(Client):
    def command(self, device, data):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,48}',device): raise ValueError('Invalid device ID')
        payload=json.dumps(data,separators=(',',':'),ensure_ascii=True).encode()
        if len(payload)>384: raise ValueError('Command exceeds firmware limit')
        self.publish(f'iot/{device}/command',payload)
    def subscribe_devices(self):
        for suffix in ('telemetry','event','state','status','capabilities'):
            self.subscribe('iot/+/'+suffix)
