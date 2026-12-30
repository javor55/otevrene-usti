"""A mail server for tests: takes every message, keeps it, refuses the addresses it is told to."""

import socketserver
import threading
from email import message_from_bytes
from email.policy import default


class Server:
    def __init__(self, odmitni=(), port=0):
        self.dopisy, self.odmitni = [], set(odmitni)
        ven = self

        class Spojeni(socketserver.StreamRequestHandler):
            def rekni(self, s):
                self.wfile.write(s.encode() + b"\r\n")

            def handle(self):
                self.rekni("220 zkouska")
                komu = []
                while line := self.rfile.readline():
                    prikaz = line.decode().strip()
                    if prikaz.upper().startswith("RCPT"):
                        a = prikaz.partition("<")[2].rstrip(">")
                        if a in ven.odmitni:
                            self.rekni(f"550 5.1.1 <{a}> neni")
                        else:
                            komu.append(a)
                            self.rekni("250 ok")
                    elif prikaz.upper() == "DATA":
                        self.rekni("354 piste")
                        data = b""
                        while (line := self.rfile.readline()) != b".\r\n":
                            data += line[1:] if line.startswith(b"..") else line
                        ven.dopisy.append((komu, message_from_bytes(data, policy=default)))
                        komu = []
                        self.rekni("250 ok")
                    elif prikaz.upper() == "QUIT":
                        self.rekni("221 nashle")
                        return
                    else:
                        self.rekni("250 ok")
        self.srv = socketserver.ThreadingTCPServer(("127.0.0.1", port), Spojeni)
        self.srv.daemon_threads = True
        self.port = self.srv.server_address[1]

    def __enter__(self):
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.srv.shutdown()
        self.srv.server_close()
