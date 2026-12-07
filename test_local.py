"""로컬 모의 서버 테스트 (실제 tftpd-hpa와는 별도)."""
import socket, struct, threading, tempfile, os
from pathlib import Path
import mytftp as t

def case(op, payload, error=0):
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as listener:
        listener.bind(('127.0.0.1',0)); listener.settimeout(4)
        port=listener.getsockname()[1]; failures=[]
        def server():
            try:
                req,addr=listener.recvfrom(1024)
                assert req[:2]==struct.pack('!H',t.RRQ if op=='get' else t.WRQ)
                # 최초 요청 무시 후 동일 요청 재전송 확인
                assert listener.recvfrom(1024)==(req,addr)
                with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
                    s.bind(('127.0.0.1',0)); s.settimeout(4)
                    if error:
                        s.sendto(t.error_packet(error,'test error'),addr); return
                    if op=='get':
                        for i,offset in enumerate(range(0,len(payload)+1,512),1):
                            b=payload[offset:offset+512]
                            s.sendto(struct.pack('!HH',t.DATA,i)+b,addr)
                            assert s.recvfrom(1024)[0]==t.ack(i)
                            if len(b)<512: break
                    else:
                        s.sendto(t.ack(0),addr); result=bytearray(); i=1
                        while True:
                            p,a=s.recvfrom(1024)
                            assert p[:4]==struct.pack('!HH',t.DATA,i)
                            result.extend(p[4:]); s.sendto(t.ack(i),a)
                            if len(p)<516: break
                            i+=1
                        assert result==payload
            except Exception as e: failures.append(e)
        th=threading.Thread(target=server); th.start()
        try:
            with tempfile.TemporaryDirectory() as d:
                old=os.getcwd(); os.chdir(d)
                try:
                    if op=='put': Path('sample.bin').write_bytes(payload)
                    try:
                        (t.do_download if op=='get' else t.do_upload)('127.0.0.1','sample.bin',port)
                        assert not error
                        if op=='get': assert Path('sample.bin').read_bytes()==payload
                    except t.TFTPError as e:
                        assert error and f'ERROR {error}:' in str(e),str(e)
                        if op=='get': assert not Path('sample.bin').exists()
                finally: os.chdir(old)
        finally: th.join()
        assert not failures,failures
    print('PASS',op,len(payload),error)

if __name__=='__main__':
    for n in (0,512,1100):
        for op in ('get','put'): case(op,bytes(i%256 for i in range(n)))
    case('get',b'',1); case('put',b'abc',6)
    print('ALL 8 CASES PASSED')
