#!/usr/bin/env python3
"""Tesla Fleet token exchange, run locally in Termux with Python 3."""
import argparse
import getpass
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request

AUTH = "https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token"
API = "https://fleet-api.prd.na.vn.cloud.tesla.com"
DOMAIN = "sksjskdke9293.github.io"
CALLBACK = "https://" + DOMAIN + "/callback.html"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, fields, token=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
        headers["Content-Type"] = "application/json"
        data = json.dumps(fields).encode()
    else:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        # Response bodies may include request details; never echo them.
        raise RuntimeError("Tesla 요청 실패 HTTP " + str(error.code) +
                           ". 앱 권한, 고객 ID/비밀번호, 코드 만료 여부를 확인하세요.") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise RuntimeError("Tesla 통신 실패. 인터넷 연결과 응답 형식을 확인하세요.") from None


def save_private(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", action="store_true", help="최초 Partner 등록")
    parser.add_argument("--refresh", action="store_true", help="저장한 refresh token으로 갱신")
    args = parser.parse_args()
    directory = Path.home() / ".tesla-near-key"
    client = input("고객 ID (Client ID): ").strip()
    secret = getpass.getpass("고객 비밀번호 (Client Secret, 입력 숨김): ").strip()
    if not client or not secret:
        raise RuntimeError("고객 ID와 고객 비밀번호가 필요합니다.")
    common = {"client_id": client, "client_secret": secret}
    if args.register:
        print("Partner 토큰 발급 및 공개키 도메인 등록 중…")
        partner = request(AUTH, dict(common, grant_type="client_credentials",
                                    audience=API, scope="vehicle_device_data vehicle_cmds"))
        request(API + "/api/1/partner_accounts", {"domain": DOMAIN}, partner["access_token"])
        print("Partner 등록 성공.")
    if args.refresh:
        saved = json.loads((directory / "tokens.json").read_text())
        refresh = saved.get("refresh_token")
        if not refresh:
            raise RuntimeError("저장된 refresh token이 없습니다. 다시 로그인하세요.")
        fields = dict(common, grant_type="refresh_token", refresh_token=refresh)
    else:
        print("브라우저에서 아래 페이지를 열고 Tesla 로그인 후 새 승인 코드를 복사하세요.")
        print("https://" + DOMAIN + "/")
        print("APK에는 다음 단계에서 발급되는 access_token을 입력합니다.")
        code = getpass.getpass("새 승인 코드 (입력 숨김): ").strip()
        if not code:
            raise RuntimeError("승인 코드가 필요합니다.")
        fields = dict(common, grant_type="authorization_code", code=code,
                      audience=API, redirect_uri=CALLBACK)
    tokens = request(AUTH, fields)
    access = tokens.get("access_token")
    if not isinstance(access, str) or not access:
        raise RuntimeError("응답에 access_token이 없습니다.")
    if args.refresh and not tokens.get("refresh_token"):
        raise RuntimeError("갱신 응답에 새 refresh_token이 없습니다. 다시 로그인하세요.")
    save_private(directory / "tokens.json", json.dumps(tokens))
    save_private(directory / "access-token.txt", access)
    print("발급 성공. 토큰은 휴대폰 내부 ~/.tesla-near-key 에 저장했습니다.")
    print("고객 비밀번호는 저장하지 않습니다.")
    clipboard = shutil.which("termux-clipboard-set")
    if clipboard and input("access_token을 클립보드에 복사할까요? [y/N]: ").lower() == "y":
        subprocess.run([clipboard], input=access, text=True, check=True)
        print("복사했습니다. APK의 Fleet API 진단창에 붙여 넣으세요.")
    else:
        print("access_token 확인 명령: cat ~/.tesla-near-key/access-token.txt")
    print("refresh token은 갱신할 때 교체됩니다. tokens.json을 외부에 공유하지 마세요.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        print(str(error) if isinstance(error, RuntimeError) else
              "로컬 파일 또는 응답 처리 실패. 저장 파일과 권한을 확인하세요.")
        raise SystemExit(1)
    except (KeyboardInterrupt, EOFError):
        print("\n취소했습니다.")
        raise SystemExit(1)
