"""让机器人说一句话: 把文字发给 X5 上的 tts_server.py.

用法:
  py -3.10 say.py 你好DDC2026
  py -3.10 say.py --host 127.0.0.1 --port 9100 摸摸头
"""
import argparse
import socket
import sys

ap = argparse.ArgumentParser()
ap.add_argument('text', nargs='+', help='要说的文字')
ap.add_argument('--host', default='127.0.0.1', help='X5 的地址')
ap.add_argument('--port', type=int, default=9100)
args = ap.parse_args()
text = ' '.join(args.text)

s = socket.create_connection((args.host, args.port), timeout=30)
s.sendall(text.encode('utf-8'))
s.shutdown(socket.SHUT_WR)
reply = s.recv(4096).decode('utf-8', 'replace').strip()
print(reply or 'no reply')
sys.exit(0 if reply == 'OK' else 1)
