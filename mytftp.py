"""TFTP client — tftp2026.py 구조 기반, RFC 1350 octet 모드."""
## RFC 1350 TFTP의 기본 통신 규칙을 정의한 표준문서
## octet 파일의 원본 바이트를 그대로 전송하는 모드
import argparse
## argparse 터미널에 입력한 명령어를 분석하는 모듈
import socket
import struct
## struct 숫자 등의 값을 정해진 형식의 바이너리 데이터로 변환하거나 , 반대로
# 바이너리 데이터를 숫자로 해석하는 모듈
import sys
import time
from pathlib import Path
"""
py demo_server.py
py mytftp.py 127.0.0.1 -p 9988 get download.txt
py mytftp.py 127.0.0.1 -p 9988 put upload.txt
IP 주소로 다운로드
python mytftp.py 203.250.133.88 -p 1234 get tftp.conf
도메인 주소 및 포트를 지정해서 업로드
python mytftp.py genie.pcu.ac.kr -p 9988 put tftp.txt
"""
DEFAULT_PORT = 69 # TFTP 기본 요청 포트
BLOCK_SIZE = 512 # 한 블록의 최대 데이터 크기
TIMEOUT = 1.0 # 응답을 기다리는 시간
MAX_TRY = 5  # 최초 전송 이후 최대 재전송 횟수
RRQ, WRQ, DATA, ACK, ERROR = range(1, 6)
# RRQ = 1, WRQ = 2 ....
ERROR_CODE = {0:'Not defined', 1:'File not found', 2:'Access violation',
              3:'Disk full', 4:'Illegal TFTP operation', 5:'Unknown transfer ID',
              6:'File already exists', 7:'No such user'}
# ERROR_CODE[0] = NOT defined, ERROR_CODE [1] = File not found ...
class TFTPError(Exception):
    pass

# [과제 요구사항] RRQ/WRQ 패킷 생성: opcode + 파일명 + 0 + 모드 + 0
##request, ack, error_packet은 생성만함 실제로 전송하지 않음
def request(opcode, filename):
    return struct.pack('!H', opcode) + filename.encode('utf-8') + b'\0octet\0'
## H 는 opcode를 2바이트로 표현하게함
## ! 는 큰자릿수에 해당하는 바이트를 앞에 배치하는 방식 -> 서로 같은 순서로 통신하도록함
## encode 바이트 데이터로 변환 반대는 decode
## \0 = NULL 파일의 이름이 항상 다르기 때문에 사용
## octet 는 파일 내용을 변환하지 않고 그대로 보내는 전송모드
def ack(block):
    return struct.pack('!HH', ACK, block)
## ACK 1 이면 (!HH, 4, 1) -> 00 04 00 01
## opcode = 4 가 ack
def error_packet(code, message):
    return struct.pack('!HH', ERROR, code) + message.encode('ascii') + b'\0'
## code = 오류 번호 message = 오류 내용

class Session:
    def __init__(self, sock, server_ip, port):
        self.sock = sock
        self.initial = (server_ip, port)
        self.peer = None  # 첫 정상 응답에서 서버의 새로운 TID(포트)를 확정

    ## 타임아웃, 재전송, 파일없음, 파일 중복 오류 처리 기능
    #for문은 패킷을 다시 보내기 위한 반복문이다.
    #while문은 제한 시간 안에 정상적인 응답을 찾기 위한 반복문이다.
    def exchange(self, outgoing, expected_opcode, expected_block):
        ## outgoing = 서버에 보낼 패킷 , expected_opcode = 받아야하는 응답의 종류, expected_block= 받아야하는 응답의 블록번호
        # session.exchange(request(RRQ, "test.txt"), DATA, 1)
        # RRQ = outgoing, expected_opcode = DATA = 3, expected_block = 1
        # RRQ를 전송하고 DATA 1이 도착할때까지 처리
        # [과제 요구사항] 최초 RRQ/WRQ 및 이후 DATA/ACK 타임아웃 재전송
        for attempt in range(MAX_TRY + 1):
            self.sock.sendto(outgoing, self.peer or self.initial)
            #sendto UDP 소켓 데이터 전송 함수 sendto(전송할 데이터, 목적지 주소)
            # 처음엔 peer가 none 이므로 initial 사용후 서버가 응답하면 peer 사용
            deadline = time.monotonic() + TIMEOUT
            # 현재시간 +1 초로 응답 대기 마감시간 설정
            while True:
                remaining = deadline - time.monotonic()
                #응답을 기다릴 수 있는 남은 시간 계산
                if remaining <= 0:
                    break
                #시간이 모두 지나면 while 종료
                self.sock.settimeout(remaining)
                #남은 시간만큼 소켓의 응답 대기시간 설정
                try:
                    packet, addr = self.sock.recvfrom(65535)
                    #recvfrom UDP로 데이터를 받는 함수 (한번에 수신하는 데이터의 최대 크기) 주소도 받음
                except socket.timeout:
                    break
                if addr[0] != self.initial[0] or (self.peer and addr != self.peer):
                    #addr 에는 IP와 포트가 저장됌 addr[0] IP [1] 포트
                    # 앞은 ip 같은지 뒤는 포트가 같은지 확인
                    self.sock.sendto(error_packet(5, 'Unknown transfer ID'), addr)
                    # 잘못된 상대에게 오류 메시지 보내기
                    continue
                if len(packet) < 4:
                    # 정상적인 응답 해석에 필요한 최소 크기는 4바이트
                    # 4바이트 미만의 비정상 패킷은 무시
                    continue
                opcode, block = struct.unpack('!HH', packet[:4])
                # 패킷의 첫 4바이트를 추출
                # 앞의 2바이트는 opcode, 뒤의 2바이트는 블록 번호
                # unpack으로 바이트 데이터를 정수로 변환

                # [과제 요구사항] 서버 ERROR 코드 및 메시지 처리
                if opcode == ERROR:
                    message = packet[4:].split(b'\0', 1)[0].decode('utf-8', 'replace')
                    # opcode가 5이면 서버 오류 패킷
                    # packet[4:]로 오류 메시지 추출
                    # NULL 바이트 제거 후 문자열로 변환
                    raise TFTPError(f'ERROR {block}: {ERROR_CODE.get(block, "Unknown error")} ({message})')
                # ERROR_CODE 딕셔너리에서 오류 설명 검색
                # TFTPError 예외를 발생시켜 파일 전송 종료
                if opcode == DATA and len(packet) > 516 or opcode == ACK and len(packet) != 4:
                    # DATA는 헤더 4바이트 + 데이터 최대 512바이트
                    # ACK는 opcode 2바이트 + 블록 번호 2바이트
                    # 규격에 맞지 않는 패킷은 무시
                    continue
                if opcode == expected_opcode and block == expected_block:
                    # 기다리던 opcode와 블록 번호가 모두 일치하는지 확인
                    if self.peer is None:
                        self.peer = addr
                        # 최초 정상 응답이라면 실제 통신 주소(TID) 저장
                        print(f'Server TID: {addr[1]}')
                        #Server TID: 53439
                    return packet
                # 정상 패킷을 반환하고 exchange 함수 종료
                # 다운로드 중 이전 DATA가 중복 도착하면 ACK 재전송, 파일은 다시 쓰지 않음
                if self.peer and opcode == DATA and expected_opcode == DATA and block == (expected_block - 1) % 65536:
                    # 이전 DATA가 다시 도착했는지 검사
                    # self.peer	실제 통신 상대가 정해져 있음, opcode == DATA받은 메시지가 DATA임
                    # expected_opcode == DATA DATA를 기다리는 중임, block == (expected_block - 1) % 65536이전 블록이 다시 도착함
                    self.sock.sendto(ack(block), self.peer)
            # % 65536으로 2바이트 블록 번호 순환 처리
            # 중복 DATA는 반환하지 않고 해당 ACK만 재전송
            # 파일 내용의 중복 저장 방지
            if attempt < MAX_TRY:
                print(f'Timeout: retry {attempt + 1}/{MAX_TRY}')
                # 남은 재전송 기회가 있으면 재전송 횟수 출력
                # for 반복문으로 돌아가 동일한 패킷 재전송
        raise TFTPError('No response from server (timeout)')
        # 모든 전송 시도 실패 시 TFTPError 발생

    def finish_download(self, block):
        # 마지막 ACK 유실에 대비해 짧게 대기하고 중복 마지막 DATA에 재응답
        self.sock.sendto(ack(block), self.peer)
        deadline = time.monotonic() + 2 * TIMEOUT
        while time.monotonic() < deadline:
            self.sock.settimeout(max(0.001, deadline - time.monotonic()))
            #MAX 우리코드에서는남은대기시간이너무작거나음수가되는경우를방지하기위해사용했다.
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
    #server ip 서버 ip 주소 file 파일명  port 최초 요청 포트
    path = Path(file)
    # 실패 시 기존 파일을 덮어쓰거나 지우지 않도록 배타적 생성
    #예를 들어 file = 'download.txt'라면 path를 이용해서 해당 파일을 열거나,
    # 존재하는지 확인하거나, 삭제할 수 있다.
    if path.exists():
        raise TFTPError(f'Local file already exists: {path}')
    created = False
    #이번 다운로드에 파일을 생성하지않음
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            # 소켓 생성
            session = Session(sock, server_ip, port)
            #Session 생성
            #self.sock = sock
            #self.initial = (server_ip, port)
            #self.peer = None
            block = 1
            outgoing = request(RRQ, file)
            #RRQ 패킷 생성
            with path.open('xb') as fd:
                created = True
                # 파일 생성 성공
                while True:
                    packet = session.exchange(outgoing, DATA, block)
                    #타임아웃,재전송,주소검사,오류검사 처리
                    payload = packet[4:]
                    #opcode와 블록번호 제거
                    fd.write(payload)
                    #파일에 데이터 쓰기
                    print(f'DATA {block}: {len(payload)} bytes')
                    #몇번째 데이터를 몇바이트 받았는지
                    if len(payload) < BLOCK_SIZE:
                        #512보다 작은 블록에 바이트를 가지고있다면
                        #마지막 블록이라는뜻
                        fd.flush()
                        #버퍼에 남은 데이터를 운영체제쪽으로 내보내는 기능
                        session.finish_download(block)
                        #마지막 ACK을 전송하고 2초동안 추가대기하면서
                        #DATA가 중복도착하면 ACK를 다시 전송
                        break
                    outgoing = ack(block)
                    block = (block + 1) % 65536
    except (OSError, TFTPError, KeyboardInterrupt):
        #OSError 파일 또는 소켓 관련 오류
        # TFTPEroor 우리가 정의한 TFTP 오류
        # KeyboardInterrupt 사용자가 Ctrl + c 로 중단
        if created:
            path.unlink(missing_ok=True)
            #생성한 파일이 있으면 삭제한다
        raise
    print(f'Download complete: {file}')


# [과제 요구사항] put 업로드 — WRQ -> ACK 0 -> DATA 1 -> ACK 1 ...
def do_upload(server_ip, file, port=DEFAULT_PORT):
    with Path(file).open('rb') as fd, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        # 파일과 소캣 동시에 열림 기존파일을 바이너리 읽기모드로 열고 UDP소캣
        session = Session(sock, server_ip, port)
        session.exchange(request(WRQ, file), ACK, 0)
        # WRQ이기때문에 ACK0 부터 대기
        block = 1
        while True:
            payload = fd.read(BLOCK_SIZE)
            #BLOCK_SIZE 512
            outgoing = struct.pack('!HH', DATA, block) + payload
            #DATA 패킷 만들기 첫번째 반복이면 3,1
            session.exchange(outgoing, ACK, block)
            #DATA 전송 및 ACK 받기
            print(f'ACK {block}: {len(payload)} bytes uploaded')
            # 512의 정확한 배수이면 다음 반복에서 0바이트 DATA 전송
            if len(payload) < BLOCK_SIZE:
                break
            block = (block + 1) % 65536
    print(f'Upload complete: {file}')


# [과제 요구사항] 명령행 인수, IP/DNS, -p 옵션, get/put 분기
def main():
    parser = argparse.ArgumentParser(description='TFTP client')
    #명령어를 분석할 객체를 생성하고 parser라는 변수에 저장
    parser.add_argument('host')
    #ip주소 또는 도메인이름
    parser.add_argument('-p', '--port', type=int, default=DEFAULT_PORT)
    # 포트번호 지정, 동일한 기능 , 정수로 변환, 입력하지않으면 69번사용
    parser.add_argument('operation', choices=('get', 'put'))
    #choices 는 입력할수있는 값을 제한한다.
    parser.add_argument('filename')
    #전송할 파일 이름을 받는다.
    args = parser.parse_args()
    #설정한 규칙을 바탕으로 실제 입력된 명령어를 분석해 args에 저장
    #사용자가 입력한 값을 변수에 저장하는 단계
    if not 1 <= args.port <= 65535:
        parser.error('port must be 1..65535')
    if not args.filename or '\0' in args.filename:
        parser.error('invalid filename')
    #잘못된 입력 검사
    try:
        server_ip = socket.gethostbyname(args.host)
        #호스트 이름을 IPv4 주소로 변환하는 함수
        # ip 주소와 도메인 이름 모두 지원하는 기능
        #argparse는 입력값 분석, gethostbyname은 IP 주소 변환.
        print(f'Server: {server_ip}:{args.port}')
        (do_download if args.operation == 'get' else do_upload)(server_ip, args.filename, args.port)
        #py mytftp.py 127.0.0.1 -p 9988 get download.txt
        #do_download('127.0.0.1', 'download.txt', 9988)
        return 0
    except (OSError, TFTPError) as exc:
        # 발생한 오류를 exc에 저장
        print(f'Error: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
