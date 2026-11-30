import hashlib
import hmac
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer

WEBHOOK_SECRET = os.environ["WEBHOOK_HMAC_SECRET"].encode("utf-8")
ANSIBLE_DIR = os.path.expanduser("~/case-study-3/ansible")

IP_TO_HOST = {
    "192.168.56.11": "vm-eng-01",
    "192.168.56.12": "vm-fin-01",
}


class WebhookHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/hooks/innovatech-lifecycle":
            self.send_response(404)
            self.end_headers()
            return

        content_len = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_len)
        sig_header = self.headers.get("X-Innovatech-Signature-256", "")

        expected = "sha256=" + hmac.new(WEBHOOK_SECRET, raw_body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig_header, expected):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error":"invalid signature"}')
            return

        payload = json.loads(raw_body.decode("utf-8"))
        event = payload.get("event")
        emp = payload.get("employee", {})
        vm_ip = emp.get("workstation_vm")
        target_host = IP_TO_HOST.get(vm_ip, vm_ip)
        linux_user = emp.get("linux_username")

        if event == "employee.onboarded" and target_host and linux_user:
            extra_vars = json.dumps({
                "target_host": target_host,
                "target_linux_user": linux_user,
                "target_ssh_pubkey": emp.get("ssh_public_key", ""),
                "target_department": emp.get("department", ""),
            })
            subprocess.Popen(
                ["ansible-playbook", "playbooks/onboard.yml", "-e", extra_vars],
                cwd=ANSIBLE_DIR,
            )
        elif event == "employee.offboarded" and target_host and linux_user:
            extra_vars = json.dumps({
                "target_host": target_host,
                "target_linux_user": linux_user,
            })
            subprocess.Popen(
                ["ansible-playbook", "playbooks/offboard.yml", "-e", extra_vars],
                cwd=ANSIBLE_DIR,
            )

        self.send_response(202)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"accepted": True, "event": event, "target": target_host}).encode())


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 9000), WebhookHandler)
    print("Listening for Innovatech HMAC webhooks on 0.0.0.0:9000...")
    server.serve_forever()