"""TFTP client — tftp2026.py 구조 기반, RFC 1350 octet 모드."""
import argparse
import socket
import struct
import sys
import time
from pathlib import Path

DEFAULT_PORT = 69
BLOCK_SIZE = 512
TIMEOUT = 1.0
MAX_TRY = 5  # 최초 전송 이후 최대 재전송 횟수
RRQ, WRQ, DATA, ACK, ERROR = range(1, 6)
ERROR_CODE = {0:'Not defined', 1:'File not found', 2:'Access violation',
              3:'Disk full', 4:'Illegal TFTP operation', 5:'Unknown transfer ID',
              6:'File already exists', 7:'No such user'}

class TFTPError(Exception):
    pass

# [과제 요구사항] RRQ/WRQ 패킷 생성: opcode + 파일명 + 0 + 모드 + 0
def request(opcode, filename):
    return struct.pack('!H', opcode) + filename.encode('utf-8') + b'\0octet\0'


def ack(block):
    return struct.pack('!HH', ACK, block)


def error_packet(code, message):
    return struct.pack('!HH', ERROR, code) + message.encode('ascii') + b'\0'


class Session:
    def __init__(self, sock, server_ip, port):
        self.sock = sock
        self.initial = (server_ip, port)
        self.peer = None  # 첫 정상 응답에서 서버의 새로운 TID(포트)를 확정

    def exchange(self, outgoing, expected_opcode, expected_block):
        # [과제 요구사항] 최초 RRQ/WRQ 및 이후 DATA/ACK 타임아웃 재전송
        for attempt in range(MAX_TRY + 1):
            self.sock.sendto(outgoing, self.peer or self.initial)
            deadline = time.monotonic() + TIMEOUT
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.sock.settimeout(remaining)
                try:
                    packet, addr = self.sock.recvfrom(65535)
                except socket.timeout:
                    break
                if addr[0] != self.initial[0] or (self.peer and addr != self.peer):
                    self.sock.sendto(error_packet(5, 'Unknown transfer ID'), addr)
                    continue
                if len(packet) < 4:
                    continue
                opcode, block = struct.unpack('!HH', packet[:4])
                # [과제 요구사항] 서버 ERROR 코드 및 메시지 처리
                if opcode == ERROR:
                    message = packet[4:].split(b'\0', 1)[0].decode('utf-8', 'replace')
                    raise TFTPError(f'ERROR {block}: {ERROR_CODE.get(block, "Unknown error")} ({message})')
                if opcode == DATA and len(packet) > 516 or opcode == ACK and len(packet) != 4:
                    continue
                if opcode == expected_opcode and block == expected_block:
                    if self.peer is None:
                        self.peer = addr
                        print(f'Server TID: {addr[1]}')
                    return packet
                # 다운로드 중 이전 DATA가 중복 도착하면 ACK 재전송, 파일은 다시 쓰지 않음
                if self.peer and opcode == DATA and expected_opcode == DATA and block == (expected_block - 1) % 65536:
                    self.sock.sendto(ack(block), self.peer)
            if attempt < MAX_TRY:
                print(f'Timeout: retry {attempt + 1}/{MAX_TRY}')
        raise TFTPError('No response from server (timeout)')

    def finish_download(self, block):
        # 마지막 ACK 유실에 대비해 짧게 대기하고 중복 마지막 DATA에 재응답
        self.sock.sendto(ack(block), self.peer)
        deadline = time.monotonic() + 2 * TIMEOUT
        while time.monotonic() < deadline:
            self.sock.settimeout(max(0.001, deadline - time.monotonic()))
            try:
                packet, addr = self.sock.recvfrom(65535)
            except socket.timeout:
                break
            if addr != self.peer:
                self.sock.sendto(error_packet(5, 'Unknown transfer ID'), addr)
            elif 4 <= len(packet) <= 516 and packet[:4] == struct.pack('!HH', DATA, block):
                self.sock.sendto(ack(block), self.peer)


# [과제 요구사항] get 다운로드 — RRQ -> DATA 1 -> ACK 1 ...
def do_download(server_ip, file, port=DEFAULT_PORT):
    path = Path(file)
    # 실패 시 기존 파일을 덮어쓰거나 지우지 않도록 배타적 생성
    if path.exists():
        raise TFTPError(f'Local file already exists: {path}')
    created = False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            session = Session(sock, server_ip, port)
            block = 1
            outgoing = request(RRQ, file)
            with path.open('xb') as fd:
                created = True
                while True:
                    packet = session.exchange(outgoing, DATA, block)
                    payload = packet[4:]
                    fd.write(payload)
                    print(f'DATA {block}: {len(payload)} bytes')
                    if len(payload) < BLOCK_SIZE:
                        fd.flush()
                        session.finish_download(block)
                        break
                    outgoing = ack(block)
                    block = (block + 1) % 65536
    except (OSError, TFTPError, KeyboardInterrupt):
        if created:
            path.unlink(missing_ok=True)
        raise
    print(f'Download complete: {file}')


# [과제 요구사항] put 업로드 — WRQ -> ACK 0 -> DATA 1 -> ACK 1 ...
def do_upload(server_ip, file, port=DEFAULT_PORT):
    with Path(file).open('rb') as fd, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        session = Session(sock, server_ip, port)
        session.exchange(request(WRQ, file), ACK, 0)
        block = 1
        while True:
            payload = fd.read(BLOCK_SIZE)
            outgoing = struct.pack('!HH', DATA, block) + payload
            session.exchange(outgoing, ACK, block)
            print(f'ACK {block}: {len(payload)} bytes uploaded')
            # 512의 정확한 배수이면 다음 반복에서 0바이트 DATA 전송
            if len(payload) < BLOCK_SIZE:
                break
            block = (block + 1) % 65536
    print(f'Upload complete: {file}')


# [과제 요구사항] 명령행 인수, IP/DNS, -p 옵션, get/put 분기
def main():
    parser = argparse.ArgumentParser(description='TFTP client')
    parser.add_argument('host')
    parser.add_argument('-p', '--port', type=int, default=DEFAULT_PORT)
    parser.add_argument('operation', choices=('get', 'put'))
    parser.add_argument('filename')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('port must be 1..65535')
    if not args.filename or '\0' in args.filename:
        parser.error('invalid filename')
    try:
        server_ip = socket.gethostbyname(args.host)
        print(f'Server: {server_ip}:{args.port}')
        (do_download if args.operation == 'get' else do_upload)(server_ip, args.filename, args.port)
        return 0
    except (OSError, TFTPError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
