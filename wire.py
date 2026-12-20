"""LifeRadar LAN datagrams. Authenticate before accepting any measurements."""
import hmac,struct,secrets,math,ipaddress,json
from pathlib import Path

NAMES=('Main-A','Main-B','Basement-A','Basement-B')
HEADER=struct.Struct('!4sBBBb6s8s8sI')
ZERO=bytes(8)
def make_config(ip,peers=False):
    addr=ipaddress.IPv4Address(ip)
    if not any(addr in ipaddress.ip_network(net) for net in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
        raise ValueError('Use the private LAN IPv4 of your collector.')
    return dict(server=ip,peers=peers,prefix='02'+secrets.token_hex(4),
                keys=[secrets.token_hex(32) for _ in NAMES])

def read_config(path):
    cfg=json.loads(Path(path).read_text())
    make_config(cfg['server'])
    if len(cfg['keys'])!=4 or len(set(cfg['keys']))!=4 or any(len(bytes.fromhex(k))!=32 for k in cfg['keys']):
        raise ValueError('Expected four different 32-byte keys')
    if len(bytes.fromhex(cfg['prefix']))!=5 or not cfg['prefix'].startswith('02'):
        raise ValueError('Invalid prefix')
    return cfg

def sign(data,key):
    return data+hmac.digest(key,data,'sha256')

def packet(key,node,boot,cookie,seq,stream=255,channel=0,rssi=0,mac=bytes(6),iq=b''):
    return sign(HEADER.pack(b'LR04',node,stream,channel,rssi,mac,boot,cookie,seq)+iq,key)

class Receiver:
    def __init__(self,cfg):
        self.keys=list(map(bytes.fromhex,cfg['keys']))
        self.prefix=bytes.fromhex(cfg['prefix'])
        self.peers=cfg['peers']
        self.tokens=[secrets.token_bytes(8) for _ in NAMES]
        self.high=[-1]*4
        self.boots=[None]*4
        self.pending=[None]*4

    def accept(self,raw):
        if len(raw) not in (66,194):return None,None
        magic,node,stream,ch,rssi,mac,boot,cookie,seq=HEADER.unpack_from(raw)
        if magic!=b'LR04' or node>=4:return None,None
        key=self.keys[node]
        if not hmac.compare_digest(hmac.digest(key,raw[:-32],'sha256'),raw[-32:]):return None,None
        if stream==255 and len(raw)==66:
            if self.boots[node]!=boot or self.tokens[node]!=cookie:
                if not self.pending[node] or self.pending[node][0]!=boot:
                    self.pending[node]=(boot,secrets.token_bytes(8))
                nonce=self.pending[node][1]
            else:
                nonce=cookie
            if self.pending[node]==(boot,cookie):
                self.tokens[node],self.boots[node],self.high[node]=cookie,boot,seq
                self.pending[node]=None
            return sign(b'LRA4'+boot+nonce,key),None
        if len(raw)!=194 or self.boots[node]!=boot or cookie!=self.tokens[node] or seq<=self.high[node]:
            return None,None
        if not 1<=ch<=14 or not -128<=rssi<=0:return None,None
        if stream!=0 and not (self.peers and 1<=stream<=node and mac==self.prefix+bytes([stream])):
            return None,None
        self.high[node]=seq
        iq=struct.unpack_from('128b',raw,HEADER.size)
        amp=[math.hypot(x,y) for x,y in zip(iq[4::2],iq[5::2])]
        avg=math.fsum(amp)/len(amp)
        if not avg:return None,None
        zone=NAMES[node] if not stream else NAMES[stream-1]+'-to-'+NAMES[node]
        sender=mac.hex(':')+'-ch'+str(ch)
        return None,(zone,(sender,rssi,[v/avg for v in amp]))

