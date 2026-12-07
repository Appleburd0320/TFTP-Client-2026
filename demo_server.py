"""시연 전용 로컬 TFTP 서버. tftpd-hpa가 아닌 자체 테스트 서버."""
import socket
import struct
from pathlib import Path
import threading

ROOT = Path(__file__).resolve().parent / 'server_files'
ROOT.mkdir(exist_ok=True)
PORT = 9988

def error(s, addr, code, msg):
    s.sendto(struct.pack('!HH', 5, code) + msg.encode() + b'\0', addr)

def exchange(s, addr, packet, opcode, block):
    for _ in range(6):
        s.sendto(packet, addr)
        try:
            data, peer = s.recvfrom(65535)
        except socket.timeout:
            continue
        if peer == addr and len(data) >= 4 and struct.unpack('!HH', data[:4]) == (opcode, block):
            return data
    raise TimeoutError('Client timeout')

def serve(req, addr):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(('127.0.0.1', 0)); s.settimeout(1)
        try:
            op = struct.unpack('!H', req[:2])[0]
            fields = req[2:].split(b'\0')
            name = fields[0].decode('utf-8')
            if not name or name in ('.', '..') or '/' in name or '\\' in name or ':' in name or fields[1].lower() != b'octet':
                error(s, addr, 4, 'Invalid request'); return
            path = ROOT / name
            if op == 1:
                if not path.is_file():
                    error(s, addr, 1, 'File not found'); return
                with path.open('rb') as f:
                    block = 1
                    while True:
                        payload = f.read(512)
                        exchange(s, addr, struct.pack('!HH', 3, block)+payload, 4, block)
                        if len(payload) < 512: break
                        block = (block+1)%65536
                print('GET complete:', path.name, flush=True)
            elif op == 2:
                if path.exists():
                    error(s, addr, 6, 'File already exists'); return
                with path.open('xb') as f:
                    block = 1
                    while True:
                        data = exchange(s, addr, struct.pack('!HH', 4, (block-1)%65536), 3, block)
                        payload = data[4:]
                        f.write(payload)
                        if len(payload) < 512:
                            s.sendto(struct.pack('!HH', 4, block), addr); break
                        block = (block+1)%65536
                print('PUT complete:', path.name, flush=True)
            else: error(s, addr, 4, 'Invalid operation')
        except (OSError, ValueError, IndexError, struct.error) as e:
            print('Demo error:', e, flush=True)

if __name__ == '__main__':
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
        listener.bind(('127.0.0.1', PORT))
        print(f'Demo server: 127.0.0.1:{PORT}\nServer folder: {ROOT}', flush=True)
        while True:
            req, addr = listener.recvfrom(2048)
            threading.Thread(target=serve, args=(req,addr), daemon=True).start()
