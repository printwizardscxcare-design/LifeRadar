"""Generate private per-node ESP-IDF projects outside the source tree."""
import argparse,getpass,os,shutil,json,subprocess,sys
from pathlib import Path
import wire

HERE=Path(__file__).resolve().parent

def generate(cfg,where,i,ssid,password):
    if not 1<=len(ssid)<=32 or not 8<=len(password)<=63:
        raise ValueError('Use a 1–32 byte SSID and an 8–63 byte WPA2 passphrase.')
    where=Path(where).resolve()
    if where==HERE or HERE in where.parents: raise ValueError('Build outside the source folder.')
    dest=where/wire.NAMES[i]
    src=dest/'main'
    src.mkdir(parents=True,exist_ok=True)
    for f in ('node.c','wire.h'):shutil.copyfile(HERE/f,src/f)
    (dest/'CMakeLists.txt').write_text('cmake_minimum_required(VERSION 3.16)\ninclude($ENV{IDF_PATH}/tools/cmake/project.cmake)\nproject(liferadar)\n')
    (src/'CMakeLists.txt').write_text('idf_component_register(SRCS "node.c" INCLUDE_DIRS "." REQUIRES esp_wifi esp_event esp_netif nvs_flash lwip mbedtls esp_timer esp_hw_support)\n')
    (dest/'sdkconfig.defaults').write_text('CONFIG_ESP_WIFI_CSI_ENABLED=y\n')
    def array(name,b):
        return 'static const uint8_t '+name+'[]={'+','.join(map(str,b))+'};\n'
    (src/'secrets.h').write_text(
        f'#define NODE_ID {i}\n#define PEERS {int(cfg["peers"])}\n#define SERVER_IP "{cfg["server"]}"\n'
        +array('station',bytes.fromhex(cfg['prefix'])+bytes([i+1]))
        +array('key',bytes.fromhex(cfg['keys'][i]))+array('ssid',ssid)+array('password',password))
    return dest

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--init',metavar='SERVER_LAN_IP')
    a.add_argument('--peers',action='store_true')
    a.add_argument('--config',type=Path,default=Path.home()/'LifeRadarPrivate'/'radio.json')
    a.add_argument('--board',choices=wire.NAMES)
    a.add_argument('--port',help='Flash this port after successful build')
    a.add_argument('--generate-only',action='store_true')
    args=a.parse_args()
    if os.name!='nt':os.umask(0o077)
    if HERE in args.config.resolve().parents:a.error('Store private configuration outside the repository.')
    if args.init:
        args.config.parent.mkdir(parents=True,exist_ok=True)
        cfg=wire.make_config(args.init,args.peers)
        with args.config.open('x') as f:json.dump(cfg,f,indent=2)
        print('Created',args.config)
        return
    if not args.board:a.error('Use --init or --board')
    cfg=wire.read_config(args.config)
    ssid=input('2.4 GHz Wi-Fi name: ').encode()
    password=getpass.getpass('Wi-Fi passphrase: ').encode()
    dest=generate(cfg,args.config.parent,wire.NAMES.index(args.board),ssid,password)
    print('Private ESP-IDF project:',dest)
    if args.generate_only:return
    idf=Path(os.environ.get('IDF_PATH',''))/'tools'/'idf.py'
    if not idf.is_file():a.error('Run from an activated ESP-IDF 5.5 terminal.')
    def run(*cmd):
        subprocess.run([sys.executable,str(idf.resolve()),*cmd],cwd=dest,check=True,env=dict(os.environ,IDF_COMPONENT_MANAGER='0'))
    if not (dest/'sdkconfig').exists():run('set-target','esp32')
    run('build')
    if args.port:run('-p',args.port,'flash')

if __name__=='__main__':main()
