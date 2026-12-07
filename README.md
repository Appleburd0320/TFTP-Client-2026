# TFTP 클라이언트 기말과제

학습용 Python 3.10+ 프로그램. 외부 패키지 불필요. 교수님 제공 tftp2026.py의 do_download/do_upload/main 구조 기반.

## 실행 (PyCharm Terminal)

```sh
python test_local.py
python mytftp.py 203.250.133.88 get tftp.conf
python mytftp.py genie.pcu.ac.kr -p 9988 put tftp.txt
```

위 학교 서버 명령은 과제 문서 예시이며 서버의 실제 운영 여부, 업로드 허용 여부는 미확인. 교수님이 지정한 주소/포트/파일 사용. 업로드는 허가된 파일명만 사용. 파일은 현재 작업 디렉터리에 있어야 하며 다운로드 시 동일 이름의 로컬 파일이 있으면 덮어쓰지 않는다. Windows에서는 기존 Python 3.13 인터프리터 선택. `python` 대신 `py`도 가능.

## 구현
- UDP, 기본 69번 포트, -p 옵션, IPv4 주소 또는 DNS 이름
- octet 모드로 원본 바이트 전송 (교수 예제의 netascii와 달리 줄바꿈 변환 없음)
- RRQ/WRQ, DATA, ACK, ERROR; 512바이트 블록; 512의 배수일 때 마지막 빈 DATA
- 서버 첫 응답에서 TID(새 UDP 포트) 저장; 다른 TID 거부
- 타임아웃 1초, 최대 5회 재전송, 중복 DATA 재기록 방지
- 서버 오류 1~7 등의 메시지 출력 및 실패 시 다운로드 임시 결과 제거

## 검증
`test_local.py`는 로컬 모의 서버를 자동으로 실행하여 8개 경우를 검사한다. 실제 tftpd-hpa 및 학교 서버 테스트는 미수행. `TEST_RESULTS.txt`는 로컬 실행 기록. 1초 무응답에 따른 재전송은 검증했으나 최대 재시도 소진 및 모든 네트워크 장애는 아직 검증하지 않았다.

## 제출
GitHub에 mytftp.py, README.md 업로드. 테스트 코드와 결과는 선택적으로 함께 업로드. 보고서 표지에 실제 GitHub URL 기재 후 LMS 제출. 마지막 수업 시연.
