#!/usr/bin/env bash
python3 - <<'EOF'
import socket
s = socket.create_connection(("127.0.0.1", 18901), 5)
s.sendall(b"HELLO_MIC")
s.close()
print("sent ok")
EOF
